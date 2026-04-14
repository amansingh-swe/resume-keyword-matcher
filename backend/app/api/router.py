from __future__ import annotations

from fastapi import APIRouter

from app.api.routes import health, tailor

api_router = APIRouter()
api_router.include_router(health.router, tags=["health"])
api_router.include_router(tailor.router, tags=["tailor"])
