from io import BytesIO

import pytest
from pypdf import PdfWriter
from pypdf.generic import (
    ArrayObject, DecodedStreamObject, DictionaryObject, NameObject, TextStringObject,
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
            filename="cv.pdf", content="Saved text",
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
