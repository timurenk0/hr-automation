from io import BytesIO

import pytest
from pypdf import PdfWriter
from pypdf.generic import (
    ArrayObject, DecodedStreamObject, DictionaryObject, NameObject, NumberObject, TextStringObject,
)

from core.model_registry import load_models


load_models()


@pytest.fixture
def make_pdf():
    def build(texts=("First page", "Second page"), urls=(), encrypted=False):
        writer = PdfWriter()

        for text in texts:
            page = writer.add_blank_page(width=300, height=300)
            if text:
                font = DictionaryObject({
                    NameObject("/Type"): NameObject("/Font"),
                    NameObject("/Subtype"): NameObject("/Type1"),
                    NameObject("/BaseFont"): NameObject("/Helvetica"),
                })
                page[NameObject("/Resources")] = DictionaryObject({
                    NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})
                })
                stream = DecodedStreamObject()
                stream.set_data(f"BT /F1 12 Tf 10 100 Td ({text}) Tj ET".encode())
                page[NameObject("/Contents")] = writer._add_object(stream)

            annotations = [
                DictionaryObject({NameObject("/Subtype"): NameObject("/Link")}),
                DictionaryObject({
                    NameObject("/Subtype"): NameObject("/Link"),
                    NameObject("/A"): DictionaryObject(),
                }),
            ]

            for url in urls:
                annotations.append(DictionaryObject({
                    NameObject("/Subtype"): NameObject("/Link"),
                    NameObject("/A"): DictionaryObject({
                        NameObject("/S"): NameObject("/URI"),
                        NameObject("/URI"): TextStringObject(url),
                    }),
                }))

            page[NameObject("/Annots")] = ArrayObject([
                writer._add_object(annotation) for annotation in annotations
            ])
        if encrypted:
            writer.encrypt("secret")

        output = BytesIO()
        writer.write(output)

        return output.getvalue()

    return build


@pytest.fixture
def postgres_engine():
    import os
    from uuid import uuid4

    import sqlalchemy as sa

    url = os.environ.get("PDF_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set PDF_TEST_DATABASE_URL to run isolated PostgreSQL migration tests")

    schema = f"pdf_test_{uuid4().hex}"
    admin = sa.create_engine(url, connect_args={"connect_timeout": 5})
    engine = sa.create_engine(url, connect_args={
        "options": f"-csearch_path={schema}", "connect_timeout": 5,
    })
    with admin.begin() as connection:
        connection.exec_driver_sql(f'CREATE SCHEMA "{schema}"')

    try:
        yield engine
    finally:
        engine.dispose()
        with admin.begin() as connection:
            connection.exec_driver_sql(f'DROP SCHEMA "{schema}" CASCADE')
        admin.dispose()


@pytest.fixture
def make_heading_pdf():
    """Build real positioned Unicode text with fixed half-em glyph widths."""
    def build(pages=None):
        if pages is None:
            pages = [[("Alice Example", 30, 750, 24), ("Engineer", 30, 500, 12)]]
        writer = PdfWriter()
        characters = sorted({character for page in pages for text, *_ in page for character in text})
        codes = {character: index for index, character in enumerate(characters, start=1)}
        mappings = "\n".join(
            f"<{code:04x}> <{character.encode('utf-16-be').hex()}>"
            for character, code in codes.items()
        )
        cmap = DecodedStreamObject()
        cmap.set_data((
            "/CIDInit /ProcSet findresource begin\n12 dict begin\nbegincmap\n"
            "/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def\n"
            "/CMapName /TestUnicode def\n/CMapType 2 def\n"
            "1 begincodespacerange\n<0000> <ffff>\nendcodespacerange\n"
            f"{len(codes)} beginbfchar\n{mappings}\nendbfchar\n"
            "endcmap\nCMapName currentdict /CMap defineresource pop\nend\nend"
        ).encode())
        descendant = DictionaryObject({
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/CIDFontType2"),
            NameObject("/BaseFont"): NameObject("/TestFont"),
            NameObject("/CIDSystemInfo"): DictionaryObject({
                NameObject("/Registry"): TextStringObject("Adobe"),
                NameObject("/Ordering"): TextStringObject("Identity"),
                NameObject("/Supplement"): NumberObject(0),
            }),
            NameObject("/DW"): NumberObject(500),
        })
        font = DictionaryObject({
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type0"),
            NameObject("/BaseFont"): NameObject("/TestFont"),
            NameObject("/Encoding"): NameObject("/Identity-H"),
            NameObject("/DescendantFonts"): ArrayObject([writer._add_object(descendant)]),
            NameObject("/ToUnicode"): writer._add_object(cmap),
        })
        for fragments in pages:
            page = writer.add_blank_page(width=600, height=800)
            page[NameObject("/Resources")] = DictionaryObject({
                NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)}),
            })
            stream = DecodedStreamObject()
            stream.set_data("\n".join(
                f"BT /F1 {size} Tf 1 0 0 1 {x} {y} Tm <{''.join(f'{codes[char]:04x}' for char in text)}> Tj ET"
                for text, x, y, size in fragments
            ).encode())
            page[NameObject("/Contents")] = writer._add_object(stream)
        output = BytesIO()
        writer.write(output)
        return output.getvalue()
    return build


@pytest.fixture
def migrated_postgres_engine(postgres_engine):
    from pathlib import Path

    from alembic import command
    from alembic.config import Config

    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    with postgres_engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "head")

    return postgres_engine


@pytest.fixture
def saved_pdf(migrated_postgres_engine):
    from types import SimpleNamespace

    from sqlalchemy.orm import Session

    from pdf.models import PDFDocument, PDFLink

    with Session(migrated_postgres_engine) as session:
        document = PDFDocument(
            filename="cv.pdf", identifier="cv.pdf", content="Saved text",
            links=[
                PDFLink(platform="github", url="https://github.com/alice"),
                PDFLink(platform="linkedin", url="https://www.linkedin.com/in/alice"),
                PDFLink(platform="portfolio", url="https://example.com/alice"),
            ],
        )
        session.add(document)
        session.flush()
        saved = SimpleNamespace(
            document_id=document.id, link_ids=[link.id for link in document.links],
        )
        session.commit()

    return saved


@pytest.fixture
def linkedin_payload():
    return {
        "firstName": "Alice", "lastName": "Example",
        "experience": [{
            "companyName": "Example Ltd", "position": "Engineer",
            "startDate": {"year": 2023, "month": 4},
        }],
        "skills": [{"name": "Python"}],
    }


@pytest.fixture
def github_profile_payload():
    return {"profile": {
        "user": {"username": "alice", "bio": "Developer", "followers": 12},
        "repos": [{
            "name": "project", "description": "Example", "stars": 3,
            "language": "Python", "topics": ["api"],
        }],
    }}


@pytest.fixture
def github_repo_payload():
    return {"mentioned_repo": {
        "languages": {"Python": 1234}, "topics": ["api"], "readme": "# Project",
    }}


def evaluation_stage_outputs(evaluation):
    """Split existing combined fixtures into provider outputs for the two stages.

    Root validation is bypassed deliberately: malformed total/duplicate/empty
    rubric fixtures must reach the service so its validation boundary is tested.
    """
    from ai.schemas import CandidateAssessment, CriterionAssessment, EvaluationRubric, RubricCriterion

    definitions = [RubricCriterion.model_validate(item.model_dump(include={
        "criterion_id", "name", "description", "weight", "required",
    })) for item in evaluation.criteria]
    assessments = [CriterionAssessment.model_validate(item.model_dump(include={
        "criterion_id", "status", "evidence", "explanation",
    })) for item in evaluation.criteria]
    return (
        EvaluationRubric.model_construct(criteria=definitions),
        CandidateAssessment.model_construct(assessments=assessments, summary=evaluation.summary),
    )


def raw_ai_response(output):
    """Model the SDK's deferred parse boundary for non-transport unit tests."""
    import json
    from types import SimpleNamespace

    body = {"status": "completed", "output": []}
    if output is not None:
        body["output"] = [{"type": "message", "status": "completed", "content": [{
            "type": "output_text", "text": output.model_dump_json(warnings=False),
        }]}]
    return SimpleNamespace(
        content=json.dumps(body).encode(), request_id="req_mock",
        parse=lambda: SimpleNamespace(output_parsed=output, status="completed"),
    )
