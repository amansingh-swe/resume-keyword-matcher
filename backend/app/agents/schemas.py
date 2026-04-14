"""Pydantic models for LLM JSON outputs (Agent A / Agent B)."""

from __future__ import annotations

from pydantic import BaseModel, Field

from app.docx_pipeline import BlockRevision


class KeywordExtractionResult(BaseModel):
    """Agent A: normalized signals from the job description."""

    keywords: list[str] = Field(default_factory=list, description="Hard skills, tools, domains (deduped).")
    phrases: list[str] = Field(default_factory=list, description="Multi-word phrases worth mirroring.")
    priority_themes: list[str] | None = Field(
        default=None,
        description="Optional high-level themes (e.g. cloud, security, leadership).",
    )


class ResumeRewriteResult(BaseModel):
    """Agent B: revised editable blocks; ids must match the input block list."""

    blocks: list[BlockRevision] = Field(default_factory=list)
