from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from app.api.schemas.tailor import TailorRequest, TailorResponse
from app.core.config import Settings
from app.core.deps import get_settings
from app.services.tailoring import TailoringError, run_tailor

router = APIRouter()


@router.post("/tailor", response_model=TailorResponse)
def tailor(body: TailorRequest, settings: Settings = Depends(get_settings)) -> TailorResponse:
    try:
        outcome = run_tailor(job_description=body.job_description, settings=settings)
    except TailoringError as e:
        raise HTTPException(status_code=e.status_code, detail={"ok": False, "error": str(e)}) from e
    return TailorResponse(
        docx_path=str(outcome.docx_path),
        pdf_path=str(outcome.pdf_path),
        run_id=outcome.run_id,
        warnings=outcome.warnings or None,
    )
