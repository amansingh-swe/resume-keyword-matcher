"""Agent A (keywords) and Agent B (resume rewrite) LLM calls."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from app.agents.prompts import AGENT_A_SYSTEM, AGENT_B_SYSTEM
from app.agents.schemas import KeywordExtractionResult, ResumeRewriteResult
from app.docx_pipeline import EditableBlock

if TYPE_CHECKING:
    from app.llm.providers import LLMClient


def run_keyword_agent(client: LLMClient, job_description: str) -> KeywordExtractionResult:
    user = f"Job description:\n\n{job_description.strip()}"
    return client.complete_json(system=AGENT_A_SYSTEM, user=user, response_model=KeywordExtractionResult)


def run_resume_agent(
    client: LLMClient,
    job_description: str,
    keywords: KeywordExtractionResult,
    blocks: list[EditableBlock],
) -> ResumeRewriteResult:
    payload = {
        "job_description": job_description.strip(),
        "keyword_extraction": keywords.model_dump(),
        "resume_blocks": [b.model_dump() for b in blocks],
    }
    user = json.dumps(payload, ensure_ascii=False)
    return client.complete_json(system=AGENT_B_SYSTEM, user=user, response_model=ResumeRewriteResult)
