import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from pydantic import SecretStr
import pytest

from ai import main as cli
from ai.schemas.cv_analysis import CandidateIdentity, CVAnalysis


@pytest.fixture
def context(monkeypatch):
    settings = SimpleNamespace(
        openai_api_key=SecretStr("test-only-key"), openai_model="configured-model",
        ai_max_retries=0,
    )
    expected = CVAnalysis(identity=CandidateIdentity(name="Alice"))
    client = AsyncMock()
    client.__aenter__.return_value = client
    client.responses.parse.return_value = SimpleNamespace(output_parsed=expected)
    factory = Mock(return_value=client)
    monkeypatch.setattr(cli, "get_settings", lambda: settings)
    monkeypatch.setattr(cli, "AsyncOpenAI", factory)
    return SimpleNamespace(settings=settings, client=client, factory=factory, expected=expected)


@pytest.mark.parametrize("relative", [False, True])
def test_cli_parses_local_pdf_and_prints_structured_analysis(
    context, tmp_path, make_pdf, monkeypatch, capsys, relative,
):
    path = tmp_path / "cv.pdf"
    path.write_bytes(make_pdf(texts=("Alice",), urls=("https://github.com/alice",)))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(cli.sys, "argv", ["ai.main", path.name if relative else str(path)])

    asyncio.run(cli.main())

    output = capsys.readouterr().out
    assert "Found 1 links" in output
    assert json.loads(output.split("CV ANALYSIS RESULT:\n", 1)[1]) == context.expected.model_dump(mode="json")
    context.factory.assert_called_once_with(api_key="test-only-key", max_retries=0)
    context.client.responses.parse.assert_awaited_once()
    assert context.client.responses.parse.await_args.kwargs["input"] == "Alice"
    assert context.client.responses.parse.await_args.kwargs["text_format"] is CVAnalysis
    context.client.__aexit__.assert_awaited_once()


@pytest.mark.parametrize("key", [None, "", "   "])
def test_cli_missing_credentials_fail_before_parsing_or_client_creation(context, monkeypatch, key):
    context.settings.openai_api_key = SecretStr(key) if key is not None else None
    parser = Mock(side_effect=AssertionError("Unexpected PDF parsing"))
    monkeypatch.setattr(cli, "PDFParser", parser)

    with pytest.raises(RuntimeError, match="OPENAI_API_KEY is not configured"):
        asyncio.run(cli.main())

    parser.assert_not_called()
    context.factory.assert_not_called()


@pytest.mark.parametrize("failure", ["missing_argument", "missing_file", "empty_pdf"])
def test_cli_invalid_inputs_do_not_execute_ai(context, tmp_path, make_pdf, monkeypatch, failure):
    path = tmp_path / "cv.pdf"
    arguments = ["ai.main", str(path)]
    if failure == "missing_argument":
        arguments = ["ai.main"]
    elif failure == "empty_pdf":
        path.write_bytes(make_pdf(texts=("",)))
    monkeypatch.setattr(cli.sys, "argv", arguments)

    with pytest.raises(FileNotFoundError if failure == "missing_file" else ValueError):
        asyncio.run(cli.main())

    context.factory.assert_not_called()


def test_cli_closes_client_when_provider_fails(context, tmp_path, make_pdf, monkeypatch):
    path = tmp_path / "cv.pdf"
    path.write_bytes(make_pdf(texts=("Alice",)))
    monkeypatch.setattr(cli.sys, "argv", ["ai.main", str(path)])
    context.client.responses.parse.side_effect = RuntimeError("Mock provider failure")

    with pytest.raises(RuntimeError, match="Mock provider failure"):
        asyncio.run(cli.main())

    context.client.responses.parse.assert_awaited_once()
    context.client.__aexit__.assert_awaited_once()
