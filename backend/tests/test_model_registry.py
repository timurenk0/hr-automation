import os
from pathlib import Path
import subprocess
import sys

import pytest


@pytest.mark.parametrize("first_module", ["", "pdf.models", "scraper.models", "ai.models"])
def test_load_models_registers_existing_relationships_once_without_external_work(
    tmp_path, first_module,
):
    script = """
import importlib
import sys
from unittest.mock import patch

from sqlalchemy import inspect
from sqlalchemy.orm import configure_mappers

from core.database import Base
from core.model_registry import load_models

assert not Base.metadata.tables
assert 'pdf.models' not in sys.modules
assert 'scraper.models' not in sys.modules

with (
    patch('core.database.get_engine', side_effect=AssertionError('Unexpected engine')),
    patch('core.config.get_settings', side_effect=AssertionError('Unexpected settings')),
    patch('sqlalchemy.create_engine', side_effect=AssertionError('Unexpected engine')),
    patch('socket.socket.connect', side_effect=AssertionError('Unexpected network')),
):
    if sys.argv[1]:
        importlib.import_module(sys.argv[1])
        other_module = 'scraper.models' if sys.argv[1] == 'pdf.models' else 'pdf.models'
        assert other_module not in sys.modules

    load_models()
    tables = dict(Base.metadata.tables)
    assert set(tables) == {
        'pdf_documents', 'pdf_links', 'scrape_results', 'document_ai_analyses', 'document_evaluations',
    }
    load_models()
    assert all(Base.metadata.tables[name] is table for name, table in tables.items())
    assert {mapper.class_.__name__ for mapper in Base.registry.mappers} == {
        'PDFDocument', 'PDFLink', 'ScrapeResult', 'DocumentAIAnalysis', 'DocumentEvaluation',
    }

    from pdf.models import PDFDocument, PDFLink
    from scraper.models import ScrapeResult
    from ai.models import DocumentAIAnalysis, DocumentEvaluation

    configure_mappers()
    assert inspect(PDFDocument).relationships['links'].mapper.class_ is PDFLink
    assert inspect(PDFLink).relationships['scrape_result'].mapper.class_ is ScrapeResult
    assert inspect(ScrapeResult).relationships['link'].mapper.class_ is PDFLink
    assert inspect(PDFDocument).relationships['ai_analyses'].mapper.class_ is DocumentAIAnalysis
    assert inspect(DocumentAIAnalysis).relationships['document'].mapper.class_ is PDFDocument
    assert inspect(PDFDocument).relationships['evaluations'].mapper.class_ is DocumentEvaluation
    assert inspect(DocumentEvaluation).relationships['document'].mapper.class_ is PDFDocument

assert 'main' not in sys.modules
assert 'pdf.parser' not in sys.modules
assert not any(name.startswith('scraper.adapters') for name in sys.modules)
"""
    result = subprocess.run(
        [sys.executable, "-c", script, first_module], cwd=tmp_path,
        env={**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1])},
        capture_output=True, text=True, timeout=15,
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout == ""
    assert result.stderr == ""


def test_lifespan_loads_models_without_router_imports_or_database_access(tmp_path):
    script = """
import asyncio
from types import SimpleNamespace
from unittest.mock import Mock, patch

from fastapi import FastAPI
from sqlalchemy.orm import configure_mappers

from core import lifespan as lifecycle
from core.database import Base

assert not Base.metadata.tables
engine = Mock()
settings = SimpleNamespace(openai_api_key=None, ai_max_concurrent_requests=4)
app = FastAPI(lifespan=lifecycle.lifespan)

async def run():
    async with app.router.lifespan_context(app):
        assert set(Base.metadata.tables) == {
            'pdf_documents', 'pdf_links', 'scrape_results', 'document_ai_analyses', 'document_evaluations',
        }
        configure_mappers()

with (
    patch.object(lifecycle, 'get_engine', return_value=engine),
    patch.object(lifecycle, 'get_settings', return_value=settings),
    patch('sqlalchemy.create_engine', side_effect=AssertionError('Unexpected engine')),
    patch('socket.socket.connect', side_effect=AssertionError('Unexpected network')),
):
    asyncio.run(run())

engine.connect.assert_not_called()
engine.dispose.assert_called_once_with()
"""
    result = subprocess.run(
        [sys.executable, "-c", script], cwd=tmp_path,
        env={**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1])},
        capture_output=True, text=True, timeout=15,
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout == ""
    assert result.stderr == ""
