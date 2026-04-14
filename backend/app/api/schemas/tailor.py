from typing import Literal

from pydantic import BaseModel, Field


class TailorRequest(BaseModel):
    job_description: str = Field(min_length=1)


class TailorResponse(BaseModel):
    ok: Literal[True] = True
    docx_path: str
    pdf_path: str
    run_id: str
    message: str | None = None
    warnings: list[str] | None = None
