from io import BytesIO
from unittest.mock import Mock

import pytest
from pypdf import PdfReader, PdfWriter, Transformation
from pypdf._page import PageObject

from pdf.identifier import HeadingCollector
from pdf.parser import PDFParser


def parse(data, filename="original.pdf"):
    return PDFParser(BytesIO(data), filename=filename).parse()


def test_prominent_heading_is_identifier_and_content_is_preserved(make_heading_pdf):
    data = make_heading_pdf()
    parsed = parse(data)
    assert parsed.identifier == "Alice Example"
    assert parsed.content == PdfReader(BytesIO(data)).pages[0].extract_text()


def test_fragments_join_glyphs_and_words_in_visual_order(make_heading_pdf):
    data = make_heading_pdf([[(' Example', 90, 750, 24), ('ce', 66, 750.5, 24),
                              ('Ali', 30, 750, 24), ('Body text', 30, 500, 12)]])
    assert parse(data).identifier == "Alice Example"


@pytest.mark.parametrize("dx,dy,size", [(0, 0, 24), (0.2, 0.1, 24), (-0.4, -0.3, 24), (0.4, 0.3, 24.2)])
def test_overlapping_duplicate_heading_is_used_once_without_changing_content(make_heading_pdf, dx, dy, size):
    data = make_heading_pdf([[
        ('Amin Yadigarli', 30, 750, 24),
        ('Amin Yadigarli', 30 + dx, 750 + dy, size),
        ('Amin Yadigarli', 30, 750, 24),
        ('Developer', 30, 500, 12),
    ]])
    parsed = parse(data)
    assert parsed.identifier == 'Amin Yadigarli'
    assert parsed.content == PdfReader(BytesIO(data)).pages[0].extract_text()
    assert parsed.content.count('Amin Yadigarli') == 3


def test_repeated_words_at_distinct_positions_are_preserved(make_heading_pdf):
    data = make_heading_pdf([[
        ('Very', 30, 750, 24), ('Very', 90, 750, 24), ('qualified', 150, 750, 24),
        ('Body', 30, 500, 12),
    ]])
    assert parse(data).identifier == 'Very Very qualified'


@pytest.mark.parametrize('size', [24, 0.2])
def test_adjacent_repeated_glyphs_are_preserved(make_heading_pdf, size):
    data = make_heading_pdf([[
        ('A', 30, 750, size), ('n', 30 + size * 0.5, 750, size),
        ('n', 30 + size, 750, size), ('a', 30 + size * 1.5, 750, size),
        ('Body', 30, 500, size * 0.5),
    ]])
    assert parse(data).identifier == 'Anna'


@pytest.mark.parametrize("second_x,second_size", [(42, 24), (30, 36)])
def test_partial_overlap_or_different_font_size_is_not_a_duplicate(make_heading_pdf, second_x, second_size):
    data = make_heading_pdf([[
        ('Go', 30, 750, 24), ('Go', second_x, 750, second_size), ('Body', 30, 500, 12),
    ]])
    assert parse(data).identifier == 'GoGo'


def test_repeated_text_inside_one_fragment_is_not_rewritten(make_heading_pdf):
    heading = 'Amin YadigarliAmin Yadigarli'
    data = make_heading_pdf([[(heading, 30, 750, 24), ('Body', 30, 500, 12)]])
    assert parse(data).identifier == heading


def test_unicode_whitespace_and_punctuation_are_preserved(make_heading_pdf):
    data = make_heading_pdf([[('  Zoe\u0308\u00a0 O’Neill–Łukasz!  ', 30, 750, 24),
                              ('Body text', 30, 500, 12)]])
    assert parse(data).identifier == "Zoë O’Neill–Łukasz!"


@pytest.mark.parametrize("heading", [
    'alice@example.com', 'Email: alice@example.com', 'https://example.com/profile',
    'www.example.com', 'github.com/alice', 'example.com', '123456', '2025 / 2026',
    '---', 'Long heading ' * 15,
])
def test_unsuitable_lines_fall_back_to_filename(make_heading_pdf, heading):
    data = make_heading_pdf([[(heading, 30, 750, 24), ('Body text', 30, 500, 12)]])
    assert parse(data).identifier == "original.pdf"


def test_contacts_do_not_hide_smaller_suitable_heading(make_heading_pdf):
    data = make_heading_pdf([[('alice@example.com', 30, 760, 32),
                              ('Application heading', 30, 700, 24), ('Body', 30, 500, 12)]])
    assert parse(data).identifier == "Application heading"


@pytest.mark.parametrize("second_size", [24, 23, 20])
def test_competing_headings_are_ambiguous(make_heading_pdf, second_size):
    data = make_heading_pdf([[('First heading', 30, 750, 24),
                              ('Second heading', 30, 700, second_size), ('Body', 30, 500, 12)]])
    assert parse(data).identifier == "original.pdf"


def test_separate_columns_on_same_baseline_are_ambiguous(make_heading_pdf):
    data = make_heading_pdf([[('Alice', 30, 750, 24), ('Bob', 400, 750, 24),
                              ('Body', 30, 500, 12)]])
    assert parse(data).identifier == "original.pdf"


def test_heading_at_exact_top_quarter_boundary_is_allowed(make_heading_pdf):
    assert parse(make_heading_pdf([[('Heading', 30, 600, 24), ('Body', 30, 500, 12)]])).identifier == "Heading"


def test_heading_outside_top_quarter_is_ignored(make_heading_pdf):
    assert parse(make_heading_pdf([[('Heading', 30, 599, 24), ('Body', 30, 500, 12)]])).identifier == "original.pdf"


def test_heading_must_be_prominent_against_body_text(make_heading_pdf):
    data = make_heading_pdf([[('Heading', 30, 750, 12), ('Body', 30, 500, 12)]])
    assert parse(data).identifier == "original.pdf"


@pytest.mark.parametrize("font", [None, {}])
def test_missing_header_font_information_falls_back_without_losing_text(make_heading_pdf, monkeypatch, font):
    original = HeadingCollector.visit

    def missing_font(self, text, cm, tm, _font, size):
        original(self, text, cm, tm, font, size)

    monkeypatch.setattr(HeadingCollector, "visit", missing_font)
    parsed = parse(make_heading_pdf())
    assert parsed.identifier == "original.pdf"
    assert "Alice Example" in parsed.content


def test_filename_fallback_is_normalized_but_original_input_is_not_modified(make_heading_pdf):
    filename = '  re\u0301sume\u0301\u00a0  – final.pdf  '
    assert parse(make_heading_pdf([[]]), filename=filename).identifier == 'résumé – final.pdf'


def test_blank_scanned_and_zero_page_pdfs_use_filename(make_pdf):
    assert parse(make_pdf(texts=("",))).identifier == "original.pdf"
    output = BytesIO()
    PdfWriter().write(output)
    assert parse(output.getvalue()).identifier == "original.pdf"


def test_scanned_first_page_cannot_take_heading_from_second_page(make_heading_pdf, monkeypatch):
    extract_text = Mock(side_effect=[None, 'Second-page heading'])
    monkeypatch.setattr(PageObject, "extract_text", extract_text)
    data = make_heading_pdf([[], [('Second-page heading', 30, 750, 30)]])
    parsed = parse(data)
    assert parsed.identifier == "original.pdf"
    assert parsed.content == '\n\nSecond-page heading'


def test_text_visitor_only_runs_on_first_page_without_reading_twice(make_heading_pdf, monkeypatch):
    original = PageObject.extract_text
    visitors = []

    def extract(page, **kwargs):
        visitors.append(kwargs.get('visitor_text'))
        return original(page, **kwargs)

    monkeypatch.setattr(PageObject, 'extract_text', extract)
    parsed = parse(make_heading_pdf([[('First heading', 30, 750, 24)],
                                     [('Second heading', 30, 750, 36)]]))
    assert parsed.identifier == 'First heading'
    assert len(visitors) == 2 and visitors[0] is not None and visitors[1] is None


def test_combined_text_and_user_transformations_define_header_position(make_heading_pdf):
    data = make_heading_pdf([[('Transformed heading', 15, 375, 12)]])
    writer = PdfWriter(clone_from=BytesIO(data))
    writer.pages[0].add_transformation(Transformation().scale(2))
    output = BytesIO()
    writer.write(output)
    assert parse(output.getvalue()).identifier == 'Transformed heading'


def test_rotated_page_uses_filename(make_heading_pdf):
    page = PdfReader(BytesIO(make_heading_pdf())).pages[0]
    page.rotate(90)
    output = BytesIO()
    writer = PdfWriter()
    writer.add_page(page)
    writer.write(output)
    assert parse(output.getvalue()).identifier == 'original.pdf'


def test_image_only_scanned_pdf_uses_filename():
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject, NumberObject

    writer = PdfWriter()
    page = writer.add_blank_page(width=600, height=800)
    image = DecodedStreamObject()
    image.update({
        NameObject('/Type'): NameObject('/XObject'), NameObject('/Subtype'): NameObject('/Image'),
        NameObject('/Width'): NumberObject(1), NameObject('/Height'): NumberObject(1),
        NameObject('/ColorSpace'): NameObject('/DeviceGray'), NameObject('/BitsPerComponent'): NumberObject(8),
    })
    image.set_data(b'\xff')
    page[NameObject('/Resources')] = DictionaryObject({
        NameObject('/XObject'): DictionaryObject({NameObject('/Im0'): writer._add_object(image)}),
    })
    stream = DecodedStreamObject()
    stream.set_data(b'q 600 0 0 800 0 0 cm /Im0 Do Q')
    page[NameObject('/Contents')] = writer._add_object(stream)
    output = BytesIO()
    writer.write(output)
    parsed = parse(output.getvalue())
    assert parsed.identifier == 'original.pdf'
    assert parsed.content == ''


def test_cropbox_defines_visible_top_quarter(make_heading_pdf):
    writer = PdfWriter(clone_from=BytesIO(make_heading_pdf([[('Cropped heading', 30, 500, 24)]])))
    writer.pages[0].cropbox.upper_right = (600, 600)
    output = BytesIO()
    writer.write(output)
    assert parse(output.getvalue()).identifier == 'Cropped heading'


def test_multiple_lines_in_one_visitor_fragment_are_not_guessed(make_heading_pdf):
    data = make_heading_pdf([[('Heading\nSubtitle', 30, 750, 24), ('Body', 30, 500, 12)]])
    assert parse(data).identifier == 'original.pdf'


@pytest.mark.parametrize('size', [0, float('nan')])
def test_invalid_font_size_falls_back_without_failing_upload(make_heading_pdf, monkeypatch, size):
    original = HeadingCollector.visit

    def invalid_size(self, text, cm, tm, font, _size):
        original(self, text, cm, tm, font, size)

    monkeypatch.setattr(HeadingCollector, 'visit', invalid_size)
    assert parse(make_heading_pdf()).identifier == 'original.pdf'
