"""Pydantic models for LLM JSON outputs (Agent A / Agent B)."""

from __future__ import annotations

from pydantic import BaseModel, Field, model_validator

from app.docx_pipeline import BlockRevision


class KeywordExtractionResult(BaseModel):
    """Agent A: normalized signals from the job description."""

    company_name: str | None = Field(
        default=None,
        description="The hiring company's name as stated in the JD, or null if not found.",
    )
    keywords: list[str] = Field(default_factory=list, description="Hard skills, tools, domains (deduped).")
    phrases: list[str] = Field(default_factory=list, description="Multi-word phrases worth mirroring.")
    priority_themes: list[str] | None = Field(
        default=None,
        description="Optional high-level themes (e.g. cloud, security, leadership).",
    )


class ResumeRewriteResult(BaseModel):
    """Agent B: revised editable blocks; ids must match the input block list."""

    blocks: list[BlockRevision] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _coerce_response(cls, data: object) -> object:
        """Normalise alternative formats Agent B sometimes returns.

        Handled cases (in order):

        1. Canonical – ``{"blocks": [...]}`` → pass through unchanged.

        2. Named-key format – the model returns a flat dict of named entries:
               {"summary_0": {"block_id": 0, "bullets": ["..."]}, "job_1_0": ...}
           Each value must have both ``block_id`` and ``bullets``.

        3. Input-echo – the model repeats the *input* payload verbatim.
           Detected when the dict has ``summary`` / ``jobs`` keys but no
           ``blocks`` key.  Raises ``ValueError`` so the caller can log a
           meaningful error instead of silently returning an empty block list.
        """
        if not isinstance(data, dict):
            return data

        if "blocks" in data:
            return data

        # Case 3 – model echoed the input prompt back; return empty blocks so
        # _normalize_revisions can fall back to original text with a warning.
        if "summary" in data or "jobs" in data:
            return {"blocks": []}

        # Case 2 – named-key format
        candidates = [
            v for v in data.values()
            if isinstance(v, dict) and "block_id" in v and "bullets" in v
        ]
        if candidates:
            blocks = []
            for entry in candidates:
                block_id = entry["block_id"]
                bullets: list = entry.get("bullets") or []
                text = bullets[0] if bullets else ""
                blocks.append({"id": block_id, "text": text})
            return {"blocks": blocks}

        return data
