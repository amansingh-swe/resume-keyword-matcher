"""Orchestrate Agent A → Agent B → DOCX save → PDF export."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from pathlib import Path

from app.agents.runner import run_keyword_agent, run_resume_agent
from app.core.config import Settings
from app.docx_pipeline import BlockRevision, DocxPipelineError, apply_revisions_and_save, extract_editable_blocks_from_path
from app.llm.providers import get_llm_client


class TailoringError(Exception):
    """User-facing tailoring failure."""

    def __init__(self, message: str, *, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True)
class TailorOutcome:
    docx_path: Path
    pdf_path: Path
    run_id: str
    warnings: list[str]


def _normalize_revisions(block_count: int, raw: list[BlockRevision]) -> list[BlockRevision]:
    if block_count == 0:
        if raw:
            raise TailoringError("Model returned resume blocks but this template has no editable blocks.")
        return []

    by_id = {r.id: r for r in raw}
    if len(by_id) != len(raw):
        raise TailoringError("Duplicate block ids in rewrite output.")

    missing = [i for i in range(block_count) if i not in by_id]
    if missing:
        raise TailoringError(f"Rewrite output missing ids: {missing[:10]}{'...' if len(missing) > 10 else ''}")

    extra = sorted(i for i in by_id if i < 0 or i >= block_count)
    if extra:
        raise TailoringError(f"Rewrite output contains out-of-range ids: {extra[:10]}{'...' if len(extra) > 10 else ''}")

    return [by_id[i] for i in range(block_count)]


def run_tailor(
    *,
    job_description: str,
    settings: Settings,
) -> TailorOutcome:
    jd = job_description.strip()
    if not jd:
        raise TailoringError("Job description is empty.")

    warnings: list[str] = []

    client = get_llm_client(settings)

    base = settings.base_resume_path_resolved
    try:
        blocks = extract_editable_blocks_from_path(base, settings)
    except DocxPipelineError as e:
        raise TailoringError(str(e)) from e

    if not blocks:
        warnings.append(
            "No editable paragraphs were detected; output files will match the base resume text. "
            "Tune editable heading/list styles in settings if this is unexpected."
        )

    try:
        keywords = run_keyword_agent(client, jd)
    except Exception as e:
        raise TailoringError(f"Keyword extraction (Agent A) failed: {e}", status_code=502) from e

    try:
        rewrite = run_resume_agent(client, jd, keywords, blocks)
    except Exception as e:
        raise TailoringError(f"Resume rewrite (Agent B) failed: {e}", status_code=502) from e

    try:
        revisions = _normalize_revisions(len(blocks), rewrite.blocks)
    except TailoringError:
        raise
    except Exception as e:
        raise TailoringError(f"Invalid rewrite payload: {e}") from e

    run_id = uuid.uuid4().hex
    out_dir = settings.output_dir_resolved
    basename = f"resume_{run_id}.docx"

    try:
        docx_path = apply_revisions_and_save(
            base,
            out_dir,
            revisions,
            settings=settings,
            basename=basename,
        )
    except DocxPipelineError as e:
        raise TailoringError(str(e)) from e

    pdf_path = docx_path.with_suffix(".pdf")

    try:
        from docx2pdf import convert
    except ImportError as e:
        raise TailoringError("docx2pdf is not installed; cannot export PDF.", status_code=503) from e

    try:
        convert(str(docx_path), str(pdf_path))
    except Exception as e:
        raise TailoringError(
            "PDF export failed (Word must be installed and docx2pdf able to automate Word). "
            f"DOCX was saved at: {docx_path}. Error: {e}",
            status_code=502,
        ) from e

    if not pdf_path.is_file():
        raise TailoringError(f"PDF export did not create a file at {pdf_path}.", status_code=502)

    return TailorOutcome(docx_path=docx_path, pdf_path=pdf_path, run_id=run_id, warnings=warnings)
