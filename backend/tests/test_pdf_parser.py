from io import BytesIO
import os
from pathlib import Path
import subprocess
import sys
from unittest.mock import Mock

import pytest

from pdf.exceptions import PDFEncryptedError, PDFInvalidError
from pdf.parser import PDFParser, _validate_and_normalize_hostname


def test_multiple_links_custom_domains_and_case_sensitive_deduplication(make_pdf):
    urls = (
        "HTTPS://GitHub.COM/Alice", "https://github.com/Alice",
        "https://github.com/alice", "https://github.com/Alice",
        "https://Portfolio.Example/Contact?ref=ABC",
        "https://portfolio.example/Contact?ref=abc",
        "https://tel.example/mailto/help",
    )
    parsed = PDFParser(BytesIO(make_pdf(urls=urls))).parse()

    assert [(link.platform, link.url) for link in parsed.links] == [
        ("github", urls[0]), ("github", urls[2]),
        ("other", urls[4]), ("other", urls[5]),
        ("other", urls[6]),
    ]
    assert parsed.content == "First page\n\nSecond page"


@pytest.mark.parametrize("url", [
    "mailto:alice@example.com", "tel:+12345", "ftp://example.com/file",
    "javascript:alert(1)", "file:///tmp/cv.pdf", "example.com",
    "//example.com/path", "https:///missing", "http://", "https://[broken/path",
    "https://bad host.example/path", "https://example.com:bad/path",
    "https://example.com:70000/path", "https://-bad.example/path",
    "https://bad..example/path", "https://example.com\n/path", "https://%zz/path",
    "https://example.com\\evil/path", "",
    "https://github.com:/alice", "https://example.com:/alice",
    "https://[2001:db8::1]:/alice",
])
def test_malformed_and_non_web_urls_are_ignored(make_pdf, url):
    parsed = PDFParser(BytesIO(make_pdf(urls=(url,)))).parse()

    assert parsed.links == []


@pytest.mark.parametrize("url", [
    "https://example.com/path\\other",
    "https://example.com/alice?ref=\\other",
    "https://example.com/alice#\\other",
    "https://github.com/alice\\",
    "https://github.com/alice?ref=\\other",
    "https://www.linkedin.com/in/alice?ref=\\other",
])
def test_literal_backslashes_are_rejected_without_losing_valid_links(make_pdf, url):
    valid = "https://github.com/alice"
    parser = PDFParser(BytesIO(make_pdf(urls=(url, valid))))

    assert [link.url for link in parser.extract_links(parser.reader.pages[0])] == [valid]
    assert [link.url for link in parser.parse().links] == [valid]


@pytest.mark.parametrize("url", [
    "https://example.com/alice?ref=%zz",
    "https://github.com/alice?ref=%zz",
    "https://example.com/alice?ref=%",
    "https://example.com/alice?ref=%2",
    "https://example.com/alice?ref=%G0",
    "https://example.com/alice?ref=%0G",
    "https://example.com/%zz",
    "https://example.com/alice#%zz",
])
def test_malformed_percent_escapes_are_ignored_without_losing_valid_links(make_pdf, url):
    valid = "https://example.com/alice?ref=%25zz"
    parser = PDFParser(BytesIO(make_pdf(urls=(url, valid))))

    assert [link.url for link in parser.extract_links(parser.reader.pages[0])] == [valid]
    assert [link.url for link in parser.parse().links] == [valid]


@pytest.mark.parametrize("url", [
    "https://example.com/alice?ref=%20",
    "https://example.com/alice?ref=%2f%2F",
    "https://example.com/%E2%82%AC?ref=%25zz#%23",
    "https://example.com/path%5Cother?ref=%5cother",
])
def test_valid_percent_escapes_preserve_original_url(make_pdf, url):
    links = PDFParser(BytesIO(make_pdf(urls=(url,)))).parse().links

    assert [(link.url, link.platform) for link in links] == [(url, "other")]


@pytest.mark.parametrize("url, platform", [
    ("https://GitHub.COM/Alice", "github"),
    ("https://www.github.com/Alice", "github"),
    ("https://linkedin.com/in/alice", "linkedin"),
    ("https://www.linkedin.com/in/alice", "linkedin"),
    ("https://Example.COM:8443/Case", "other"),
    ("https://example.org/portfolio", "other"),
    ("https://docs.python.org/path", "other"),
    ("https://github.com.evil.org/alice", "other"),
    ("https://fakegithub.com/alice", "other"),
    ("https://linkedin.com.evil.org/in/alice", "other"),
    ("https://fakelinkedin.com/in/alice", "other"),
    ("http://localhost/path", "other"),
    ("http://127.0.0.1/path", "other"),
    ("https://[2001:db8::1]/path", "other"),
    ("https://b\u00fccher.example/path", "other"),
])
def test_normalized_platforms_preserve_original_urls(make_pdf, url, platform):
    link = PDFParser(BytesIO(make_pdf(urls=(url,)))).parse().links[0]

    assert link.platform == platform
    assert link.url == url


@pytest.mark.parametrize("hostname, normalized", [
    ("github.com", "github.com"), ("www.github.com", "www.github.com"),
    ("example.com", "example.com"), ("example.org", "example.org"),
    ("docs.python.org", "docs.python.org"),
    ("github.com.evil.org", "github.com.evil.org"),
    ("WWW.GitHub.COM", "www.github.com"),
    ("Example.COM.", "example.com"),
    ("b\u00fccher.example", "xn--bcher-kva.example"),
    ("XN--BCHER-KVA.example", "xn--bcher-kva.example"),
    ("127.0.0.1", "127.0.0.1"),
    ("2001:0DB8:0000::1", "2001:db8::1"),
    ("localhost", "localhost"),
])
def test_hostname_normalization_preserves_complete_host(hostname, normalized):
    assert _validate_and_normalize_hostname(hostname) == normalized


@pytest.mark.parametrize("hostname", [
    "", "-bad.example", "bad-.example", "bad..example", "bad_host.example",
    "bad host.example", "example.com:bad", "2001:db8::broken", "%zz",
    "a" * 64 + ".com", ".".join(["a" * 63] * 4), "\ud800.example",
    "github.com.", "www.github.com.", "linkedin.com.", "www.linkedin.com.",
    "ｇｉｔｈｕｂ.com", "www.ｇｉｔｈｕｂ.com", "ｌｉｎｋｅｄｉｎ.com",
    "github。com", "github.com。",
])
def test_malformed_hostnames_raise_validation_errors(hostname):
    with pytest.raises((ValueError, UnicodeError)):
        _validate_and_normalize_hostname(hostname)


def test_distinct_url_components_and_hosts_survive_in_first_occurrence_order(make_pdf):
    unique = [
        "https://example.com/alice", "https://example.org/alice",
        "https://github.com/alice", "https://github.com.evil.org/alice",
        "https://docs.python.org/alice", "https://docs.python.com/alice",
        "https://example.com/Alice", "https://example.com/alice?q=1",
        "https://example.com/alice?q=2", "https://example.com/alice#one",
        "https://example.com/alice#two", "http://example.com/alice",
        "https://example.com:443/alice", "https://example.com:8443/alice",
        "https://www.example.com/alice", "https://other.org/alice",
        "https://alice@example.com/alice", "https://bob@example.com/alice",
        "https://alice:first@example.com/alice", "https://alice:second@example.com/alice",
    ]
    urls = [unique[0], "HTTPS://EXAMPLE.COM/alice", *unique[1:], unique[2], unique[0]]

    parsed = PDFParser(BytesIO(make_pdf(urls=urls))).parse()

    assert [link.url for link in parsed.links] == unique
    assert [link.platform for link in parsed.links] == [
        "github" if url == unique[2] else "other" for url in unique
    ]


@pytest.mark.parametrize("first, duplicate", [
    ("https://b\u00fccher.example/path", "https://xn--bcher-kva.example/path"),
    ("https://[2001:0DB8::1]/path", "https://[2001:db8::1]/path"),
    ("https://example.com./path", "https://EXAMPLE.COM/path"),
])
def test_existing_host_normalization_controls_deduplication(make_pdf, first, duplicate):
    links = PDFParser(BytesIO(make_pdf(urls=(first, duplicate)))).parse().links

    assert [(link.platform, link.url) for link in links] == [("other", first)]


@pytest.mark.parametrize("hostname, path, platform", [
    ("github.com", "/alice", "github"),
    ("linkedin.com", "/in/alice", "linkedin"),
    ("github.com", "/topics/python", "github"),
    ("linkedin.com", "/company/example", "linkedin"),
])
@pytest.mark.parametrize("reverse", [False, True])
def test_explicit_host_aliases_deduplicate_and_preserve_first_url(
    make_pdf, hostname, path, platform, reverse,
):
    urls = [f"https://{hostname}{path}", f"https://WWW.{hostname.upper()}{path}"]
    if reverse:
        urls.reverse()

    links = PDFParser(BytesIO(make_pdf(urls=urls))).parse().links

    assert [(link.url, link.platform) for link in links] == [(urls[0], platform)]


@pytest.mark.parametrize("rejected, eligible", [
    ("https://github.com./alice", "https://github.com/alice"),
    ("https://www.github.com./alice", "https://github.com/alice"),
    ("https://ｇｉｔｈｕｂ.com/alice", "https://github.com/alice"),
    ("https://linkedin.com./in/alice", "https://www.linkedin.com/in/alice"),
    ("https://ｌｉｎｋｅｄｉｎ.com/in/alice", "https://www.linkedin.com/in/alice"),
    ("https://www.linkedin.com./in/alice", "https://www.linkedin.com/in/alice"),
    ("https://www.ｇｉｔｈｕｂ.com/alice", "https://github.com/alice"),
    ("https://github.com./topics/python", "https://github.com/topics/python"),
    ("https://ｌｉｎｋｅｄｉｎ.com/company/example", "https://linkedin.com/company/example"),
])
@pytest.mark.parametrize("reverse", [False, True])
def test_nonstandard_provider_hosts_are_rejected_without_hiding_valid_original(
    make_pdf, rejected, eligible, reverse,
):
    from scraper.url_classifier import classify_url

    urls = [rejected, eligible]
    if reverse:
        urls.reverse()

    parser = PDFParser(BytesIO(make_pdf(urls=urls)))

    assert [link.url for link in parser.extract_links(parser.reader.pages[0])] == [eligible]
    assert [link.url for link in parser.parse().links] == [eligible]
    assert classify_url(rejected) is None
    assert (classify_url(eligible) is not None) is (
        "/topics/" not in eligible and "/company/" not in eligible
    )


@pytest.mark.parametrize("reverse", [False, True])
def test_empty_port_cannot_hide_valid_link(make_pdf, reverse):
    valid = "https://github.com/alice"
    urls = ["https://github.com:/alice", valid]
    if reverse:
        urls.reverse()

    assert [link.url for link in PDFParser(BytesIO(make_pdf(urls=urls))).parse().links] == [valid]


@pytest.mark.parametrize("url, platform, supported", [
    ("https://github.com/alice", "github", True),
    ("https://www.linkedin.com/in/alice", "linkedin", True),
    ("https://github.com/topics/python", "github", False),
    ("https://linkedin.com/company/example", "linkedin", False),
    ("https://github.com.evil.org/alice", "other", False),
    ("https://fakegithub.com/alice", "other", False),
    ("http://localhost/alice", "other", False),
])
def test_platform_metadata_is_independent_from_scraper_support(make_pdf, url, platform, supported):
    from scraper.provider_registry import ProviderRegistry

    github, linkedin = Mock(), Mock()
    registry = ProviderRegistry(github=github, linkedin_apify=linkedin)
    link = PDFParser(BytesIO(make_pdf(urls=(url,)))).parse().links[0]

    assert link.platform == platform
    classification = registry.classify(link.url)
    adapter = registry.resolve(classification)
    assert (adapter is not None) is supported
    if supported:
        assert adapter is (github if platform == "github" else linkedin)
    github.execute.assert_not_called()
    linkedin.execute.assert_not_called()


def test_encrypted_byte_stream_is_rejected(make_pdf):
    with pytest.raises(PDFEncryptedError):
        PDFParser(BytesIO(make_pdf(encrypted=True)))


def test_none_page_text_is_safe_and_page_separators_remain(make_pdf, monkeypatch):
    from pypdf._page import PageObject

    monkeypatch.setattr(
        PageObject,
        "extract_text",
        Mock(side_effect=["first", None, "third"]),
    )
    parsed = PDFParser(BytesIO(make_pdf(texts=("", "", "")))).parse()

    assert parsed.content == "first\n\n\n\nthird"


def test_import_has_no_file_access_or_output(tmp_path):
    backend = str(Path(__file__).resolve().parents[1])
    result = subprocess.run(
        [sys.executable, "-c", "import pdf.parser"], cwd=tmp_path,
        env={**os.environ, "PYTHONPATH": backend}, capture_output=True, text=True,
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout == ""
    assert result.stderr == ""


def test_invalid_pdf_preserves_parser_cause():
    from pypdf.errors import PdfReadError

    with pytest.raises(PDFInvalidError) as caught:
        PDFParser(BytesIO(b"not a PDF"))

    assert isinstance(caught.value.__cause__, PdfReadError)


def test_extraction_errors_are_invalid_but_programming_errors_are_not(
    make_pdf,
    monkeypatch,
):
    from pypdf._page import PageObject
    from pypdf.errors import PdfReadError

    original = PdfReadError("private-document-text")
    parser = PDFParser(BytesIO(make_pdf()))
    monkeypatch.setattr(PageObject, "extract_text", Mock(side_effect=original))

    with pytest.raises(PDFInvalidError) as caught:
        parser.parse()

    assert caught.value.__cause__ is original
    monkeypatch.setattr(
        PageObject,
        "extract_text",
        Mock(side_effect=ValueError("programming failure")),
    )

    with pytest.raises(ValueError):
        parser.parse()


def test_broken_link_reference_is_skipped(make_pdf):
    from pypdf.errors import PdfReadError

    parser = PDFParser(BytesIO(make_pdf()))
    reference = Mock()
    reference.get_object.side_effect = PdfReadError("broken annotation")

    assert parser.extract_links({"/Annots": [reference]}) == []
