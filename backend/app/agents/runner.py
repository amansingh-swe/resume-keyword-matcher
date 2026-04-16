"""Agent A (keywords) and Agent B (resume rewrite) LLM calls."""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING

from app.agents.prompts import AGENT_A_SYSTEM, AGENT_B_SYSTEM
from app.agents.schemas import KeywordExtractionResult, ResumeRewriteResult
from app.docx_pipeline import EditableBlock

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
    if prompt_dump_path is not None:
        prompt_dump_path.parent.mkdir(parents=True, exist_ok=True)
        prompt_dump_path.write_text(
            json.dumps({"system": AGENT_A_SYSTEM, "user": user}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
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
    blocks: list[EditableBlock],
    *,
    prompt_dump_path: Path | None = None,
    output_dump_path: Path | None = None,
) -> ResumeRewriteResult:
    payload = {
        "job_description": job_description.strip(),
        "keyword_extraction": keywords.model_dump(),
        "resume_blocks": [b.model_dump() for b in blocks],
    }
    print(blocks)
    user = json.dumps(payload, ensure_ascii=False)
    if prompt_dump_path is not None:
        prompt_dump_path.parent.mkdir(parents=True, exist_ok=True)
        prompt_dump_path.write_text(
            json.dumps({"system": AGENT_B_SYSTEM, "user": payload}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    return client.complete_json(
        system=AGENT_B_SYSTEM,
        user=user,
        response_model=ResumeRewriteResult,
        raw_output_path=output_dump_path,
    )
