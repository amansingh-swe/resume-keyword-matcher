from pydantic import BaseModel


class OllamaHealth(BaseModel):
    """Local Ollama daemon status (``llama3.2`` or configured model)."""

    host: str
    model: str
    reachable: bool
    model_available: bool
    detail: str | None = None


class PathHealth(BaseModel):
    path: str
    exists: bool
    usable: bool
    detail: str | None = None


class HealthResponse(BaseModel):
    ok: bool
    ollama: OllamaHealth
    base_resume: PathHealth
    output_dir: PathHealth
