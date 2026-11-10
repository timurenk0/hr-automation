from uuid import UUID

from pydantic import AwareDatetime, BaseModel

from ai.output_schemas import CVAnalysis


class AnalyzeDocumentRequest(BaseModel):
    refresh: bool = False


class DocumentAIAnalysisRead(BaseModel):
    """A persisted analysis and the input/model versions used to generate it."""

    id: UUID
    document_id: UUID
    result: CVAnalysis
    source_hash: str
    model_name: str
    prompt_version: str
    schema_version: str
    created_at: AwareDatetime
