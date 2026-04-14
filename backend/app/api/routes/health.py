from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.schemas.health import HealthResponse
from app.core.config import Settings
from app.core.deps import get_settings
from app.services.health import build_health_response

router = APIRouter()


@router.get("/health", response_model=HealthResponse)
def health(settings: Settings = Depends(get_settings)) -> HealthResponse:
    return build_health_response(settings)
