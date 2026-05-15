"""Agent A (keywords) and Agent B (resume write-from-scratch) LLM calls."""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING

from app.agents.prompts import AGENT_A_SYSTEM, AGENT_B_SYSTEM
from app.agents.schemas import KeywordExtractionResult, ResumeRewriteResult
from app.docx_pipeline import EditableBlock, JobGroup

if TYPE_CHECKING:
    from app.llm.providers import LLMClient


def run_keyword_agent(
    client: LLMClient,
    job_description: str,
    *,
    prompt_dump_path: Path | None = None,
    output_dump_path: Path | None = None,
) -> KeywordExtractionResult:
    user = f"Job description:\n\n{job_description.strip()}"
    # if prompt_dump_path is not None:
        # prompt_dump_path.parent.mkdir(parents=True, exist_ok=True)
        # prompt_dump_path.write_text(
        #     json.dumps({"system": AGENT_A_SYSTEM, "user": user}, ensure_ascii=False, indent=2),
        #     encoding="utf-8",
        # )
    return client.complete_json(
        system=AGENT_A_SYSTEM,
        user=user,
        response_model=KeywordExtractionResult,
        raw_output_path=output_dump_path,
    )


def run_resume_agent(
    client: LLMClient,
    job_description: str,
    keywords: KeywordExtractionResult,
    summary_blocks: list[EditableBlock],
    job_groups: list[JobGroup],
    keyword_assignments: list[dict],
    *,
    prompt_dump_path: Path | None = None,
    output_dump_path: Path | None = None,
) -> ResumeRewriteResult:
    """Call Agent B to write completely new content for the summary and all job blocks.

    Args:
        summary_blocks: Blocks extracted from the summary section (ids 0..S-1).
        job_groups: Ordered list of job entries (ids start at S).
        keyword_assignments: Parallel list to ``job_groups``; each entry is a dict with
            ``mandatory_keywords`` and ``keywords_to_incorporate`` for that job.
    """
    jobs_payload = []
    for group, assignment in zip(job_groups, keyword_assignments):
        jobs_payload.append(
            {
                "job_index": group.job_index,
                "name": group.heading,
                "mandatory_keywords": assignment.get("mandatory_keywords", []),
                "keywords_to_incorporate": assignment.get("keywords_to_incorporate", []),
                "block_ids": [b.id for b in group.blocks],
                "bullet_count": len(group.blocks),
            }
        )

    payload = {
        "job_description": job_description.strip(),
        "keyword_extraction": keywords.model_dump(),
        "summary": {
            "block_ids": [b.id for b in summary_blocks],
            "bullet_count": len(summary_blocks),
        },
        "jobs": jobs_payload,
    }
    block_ids_flat = [b.id for b in summary_blocks] + [
        b.id for g in job_groups for b in g.blocks
    ]
    user = (
        f"Write new resume content for ALL {len(block_ids_flat)} block ids: {block_ids_flat}.\n"
        "Return ONLY the JSON object: {\"blocks\": [{\"id\": <int>, \"text\": <string>}, ...]}\n\n"
        + json.dumps(payload, ensure_ascii=False)
    )
    # if prompt_dump_path is not None:
        # prompt_dump_path.parent.mkdir(parents=True, exist_ok=True)
        # prompt_dump_path.write_text(
        #     json.dumps({"system": AGENT_B_SYSTEM, "user": payload}, ensure_ascii=False, indent=2),
        #     encoding="utf-8",
        # )
    return client.complete_json(
        system=AGENT_B_SYSTEM,
        user=user,
        response_model=ResumeRewriteResult,
        raw_output_path=output_dump_path,
    )
