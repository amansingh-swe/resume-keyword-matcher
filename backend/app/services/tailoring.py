"""Orchestrate Agent A → Agent B → DOCX save → PDF export."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from app.agents.runner import run_keyword_agent, run_resume_agent
from app.agents.schemas import KeywordExtractionResult
from app.core.config import Settings
from app.docx_pipeline import BlockRevision, DocxPipelineError, JobGroup, apply_revisions_and_save, extract_job_groups_from_path, extract_summary_blocks_from_path
from app.llm.providers import get_llm_client
from app.services.libreoffice_pdf import LibreOfficePdfError, convert_docx_to_pdf


def _sanitize_for_filename(name: str, max_len: int = 40) -> str:
    """Strip special characters and collapse whitespace into hyphens."""
    cleaned = re.sub(r"[^\w\s-]", "", name)
    cleaned = re.sub(r"[\s_]+", "-", cleaned).strip("-")
    return cleaned[:max_len] if cleaned else "Company"


class TailoringError(Exception):
    """User-facing tailoring failure."""

    def __init__(self, message: str, *, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True)
class TailorOutcome:
    pdf_path: Path
    run_id: str
    warnings: list[str]


def _distribute_keywords(
    keywords: KeywordExtractionResult,
    job_groups: list[JobGroup],
    mandatory_job1: list[str],
    job1_keyword_count: int,
) -> list[dict]:
    """Return one assignment dict per job group.

    - Job 0 (first / oldest): ``mandatory_job1`` + first ``job1_keyword_count`` extracted terms.
    - Job N-1 (last / primary): the bulk of remaining extracted terms.
    - Middle jobs (if any): a roughly equal share of what's left after job 0's slice.

    When there is only one group, all keywords go to that group.
    """
    all_extracted = keywords.keywords + keywords.phrases
    num_jobs = len(job_groups)

    if num_jobs == 0:
        return []

    if num_jobs == 1:
        return [{"mandatory_keywords": mandatory_job1, "keywords_to_incorporate": all_extracted}]

    job0_extracted = all_extracted[:job1_keyword_count]
    remaining = all_extracted[job1_keyword_count:]

    if num_jobs == 2:
        return [
            {"mandatory_keywords": mandatory_job1, "keywords_to_incorporate": job0_extracted},
            {"mandatory_keywords": [], "keywords_to_incorporate": remaining},
        ]

    # 3+ jobs: split the middle portion evenly among middle jobs
    middle_count = num_jobs - 2
    last_share = max(1, len(remaining) * 2 // 3)
    middle_share = len(remaining) - last_share
    per_middle = max(1, middle_share // middle_count)

    assignments: list[dict] = [
        {"mandatory_keywords": mandatory_job1, "keywords_to_incorporate": job0_extracted}
    ]
    for m in range(middle_count):
        start = m * per_middle
        end = start + per_middle
        assignments.append({"mandatory_keywords": [], "keywords_to_incorporate": remaining[start:end]})

    assignments.append({"mandatory_keywords": [], "keywords_to_incorporate": remaining[middle_count * per_middle:]})
    return assignments


def _normalize_revisions(
    original_blocks: list,
    raw: list[BlockRevision],
    warnings: list[str],
) -> list[BlockRevision]:
    block_count = len(original_blocks)
    if block_count == 0:
        if raw:
            raise TailoringError("Model returned resume blocks but this template has no editable blocks.")
        return []

    by_id = {r.id: r for r in raw}
    if len(by_id) != len(raw):
        raise TailoringError("Duplicate block ids in rewrite output.")

    extra = sorted(i for i in by_id if i < 0 or i >= block_count)
    if extra:
        raise TailoringError(f"Rewrite output contains out-of-range ids: {extra[:10]}{'...' if len(extra) > 10 else ''}")

    missing = [i for i in range(block_count) if i not in by_id]
    if missing:
        if len(missing) == block_count:
            warnings.append(
                "Agent B returned no usable blocks (the model likely echoed the input prompt "
                "instead of generating content). Original resume text was kept for all blocks."
            )
        else:
            label = f"{missing[:10]}{'...' if len(missing) > 10 else ''}"
            warnings.append(
                f"Rewrite output was missing {len(missing)} block(s) (ids {label}); "
                "original text was kept for those blocks."
            )
        for i in missing:
            by_id[i] = BlockRevision(id=i, text=original_blocks[i].text)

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
    run_id = uuid.uuid4().hex
    out_dir = settings.output_dir_resolved
    out_dir.mkdir(parents=True, exist_ok=True)

    client = get_llm_client(settings)

    base = settings.base_resume_path_resolved
    try:
        summary_blocks = extract_summary_blocks_from_path(base, settings)
        job_groups = extract_job_groups_from_path(base, settings, start_id=len(summary_blocks))
    except DocxPipelineError as e:
        raise TailoringError(str(e)) from e

    if not summary_blocks:
        warnings.append(
            f"No summary paragraphs found under a Heading 1 matching '{settings.summary_heading_pattern}'. "
            "The summary section will not be rewritten."
        )

    original_blocks = list(summary_blocks) + [b for g in job_groups for b in g.blocks]
    total_blocks = len(original_blocks)

    if not job_groups or sum(len(g.blocks) for g in job_groups) == 0:
        warnings.append(
            "No editable job paragraphs were detected; output files will match the base resume text. "
            "Tune editable heading/list styles or job_entry_heading_level in settings if this is unexpected."
        )

    if job_groups and not any(g.heading for g in job_groups):
        warnings.append(
            f"No Heading {settings.job_entry_heading_level} job-entry headings were found inside the "
            "experience section. All blocks are treated as one job group. "
            "Set job_entry_heading_level to the heading level used for individual job entries in your DOCX."
        )

    try:
        keywords = run_keyword_agent(
            client,
            jd,
            prompt_dump_path=out_dir / f"agent_a_prompt_{run_id}.json",
            output_dump_path=out_dir / f"agent_a_output_{run_id}.txt",
        )
    except Exception as e:
        raise TailoringError(f"Keyword extraction (Agent A) failed: {e}", status_code=502) from e
    keyword_assignments = _distribute_keywords(
        keywords,
        job_groups,
        mandatory_job1=settings.job1_mandatory_keyword_list,
        job1_keyword_count=settings.job1_keyword_count,
    )

    try:
        rewrite = run_resume_agent(
            client,
            jd,
            keywords,
            summary_blocks,
            job_groups,
            keyword_assignments,
            prompt_dump_path=out_dir / f"agent_b_prompt_{run_id}.json",
            output_dump_path=out_dir / f"agent_b_output_{run_id}.txt",
        )
    except Exception as e:
        raise TailoringError(f"Resume rewrite (Agent B) failed: {e}", status_code=502) from e

    try:
        revisions = _normalize_revisions(original_blocks, rewrite.blocks, warnings)
    except TailoringError:
        raise
    except Exception as e:
        raise TailoringError(f"Invalid rewrite payload: {e}") from e

    company = _sanitize_for_filename(keywords.company_name or "")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    stem = f"Resume-{company}-{stamp}" if company else f"Resume-{stamp}"

    # DOCX is a temporary artefact needed only for PDF conversion; it is deleted afterwards.
    try:
        docx_path = apply_revisions_and_save(
            base,
            out_dir,
            revisions,
            settings=settings,
            basename=f"{stem}.docx",
        )
    except DocxPipelineError as e:
        raise TailoringError(str(e)) from e

    pdf_path = docx_path.with_suffix(".pdf")

    try:
        convert_docx_to_pdf(
            docx_path,
            pdf_path,
            soffice_executable=settings.libreoffice_soffice,
        )
    except LibreOfficePdfError as e:
        status = 503 if "executable not found" in str(e).lower() else 502
        raise TailoringError(
            f"PDF export failed: {e} "
            "Install LibreOffice if needed (e.g. sudo apt install libreoffice-writer on Debian/Ubuntu). "
            "If `soffice` is not on PATH, set LIBREOFFICE_SOFFICE to the full path to the LibreOffice binary.",
            status_code=status,
        ) from e
    finally:
        # Remove the intermediate DOCX whether conversion succeeded or failed.
        try:
            docx_path.unlink(missing_ok=True)
        except OSError:
            pass

    return TailorOutcome(pdf_path=pdf_path, run_id=run_id, warnings=warnings)
