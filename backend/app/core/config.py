import re
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# `app/core/config.py` -> repository `backend/` is three levels up from this file
_BACKEND_ROOT = Path(__file__).resolve().parent.parent.parent


def _resolve_path(value: str) -> Path:
    p = Path(value).expanduser()
    if not p.is_absolute():
        p = (Path.cwd() / p).resolve()
    return p


class Settings(BaseSettings):
    """Application configuration from environment (and optional `.env`)."""

    model_config = SettingsConfigDict(
        env_file=str(_BACKEND_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    base_resume_path: str = Field(
        default=str(_BACKEND_ROOT / "data" / "base_resume.docx"),
        description="Path to the base resume .docx (absolute or relative to cwd).",
    )
    output_dir: str = Field(
        default=str(_BACKEND_ROOT / "outputs"),
        description="Directory for generated files (absolute or relative to cwd).",
    )

    ollama_host: str = Field(
        default="http://127.0.0.1:11434",
        description="Ollama server URL (no trailing /v1). Used for health checks and to derive the OpenAI-compatible base URL.",
    )
    ollama_model: str = Field(
        default="llama3.2",
        description="Model name as shown by `ollama list` (e.g. llama3.2, llama3.2:latest).",
    )
    ollama_api_key: str = Field(
        default="ollama",
        description="Dummy API key for the OpenAI client (Ollama ignores it).",
    )

    libreoffice_soffice: str = Field(
        default="soffice",
        description="LibreOffice ``soffice`` executable for DOCX→PDF (name on PATH or full path, e.g. ``/usr/lib/libreoffice/program/soffice``).",
    )

    # Summary section
    summary_heading_pattern: str = Field(
        default=r"Summary",
        description="Regex matched against Heading 1 text to identify the professional summary section.",
    )

    # DOCX editable-block rules (see app.docx_pipeline)
    editable_section_heading_pattern: str = Field(
        default=r"(Experience|Employment|Work History|Projects)",
        description="Regex matched against Heading 2 paragraph text to open an editable section.",
    )
    editable_list_style_substrings: str = Field(
        default="list bullet,list paragraph,list number",
        description="Comma-separated case-insensitive substrings matched against paragraph style names.",
    )
    editable_body_style_substrings: str = Field(
        default="normal,body text,body",
        description="Style name substrings for in-section body paragraphs (non-list).",
    )
    job_entry_heading_level: int = Field(
        default=3,
        description="Heading level used for individual job entries within experience sections (e.g. 3 for Heading 3).",
    )
    max_job_groups: int = Field(
        default=2,
        description=(
            "Maximum number of job-entry headings to treat as editable. "
            "Headings beyond this count (e.g. a Projects section at the same level) are left untouched."
        ),
    )

    # Multi-job keyword distribution
    job1_mandatory_keywords: str = Field(
        default="",
        description=(
            "Comma-separated keywords that MUST appear in the first job's bullet points "
            "(e.g. 'Research,Data Analysis,Python'). These are always included regardless of the JD."
        ),
    )
    job1_keyword_count: int = Field(
        default=0,
        description=(
            "How many extracted JD keywords to assign to the first job role. "
            "The remaining extracted keywords are assigned to the last (primary) job role."
        ),
    )

    @field_validator(
        "base_resume_path",
        "output_dir",
        "ollama_host",
        "ollama_model",
        "ollama_api_key",
        "libreoffice_soffice",
    )
    @classmethod
    def strip_whitespace(cls, v: str) -> str:
        return v.strip()

    @property
    def job1_mandatory_keyword_list(self) -> list[str]:
        return [k.strip() for k in self.job1_mandatory_keywords.split(",") if k.strip()]

    @property
    def base_resume_path_resolved(self) -> Path:
        return _resolve_path(self.base_resume_path)

    @property
    def output_dir_resolved(self) -> Path:
        return _resolve_path(self.output_dir)

    @property
    def summary_heading_regex(self) -> re.Pattern[str]:
        return re.compile(self.summary_heading_pattern, re.IGNORECASE)

    @property
    def editable_section_heading_regex(self) -> re.Pattern[str]:
        return re.compile(self.editable_section_heading_pattern, re.IGNORECASE)

    @property
    def editable_list_style_tokens(self) -> tuple[str, ...]:
        return tuple(s.strip().lower() for s in self.editable_list_style_substrings.split(",") if s.strip())

    @property
    def editable_body_style_tokens(self) -> tuple[str, ...]:
        return tuple(s.strip().lower() for s in self.editable_body_style_substrings.split(",") if s.strip())

    @property
    def ollama_host_normalized(self) -> str:
        return self.ollama_host.rstrip("/")

    @property
    def ollama_openai_base_url(self) -> str:
        """OpenAI SDK ``base_url`` (must end with ``/v1``)."""
        return f"{self.ollama_host_normalized}/v1"


def load_settings() -> Settings:
    return Settings()
