"""Health check endpoint."""

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.config import get_settings
from app.database import get_db
from app.schemas import HealthResponse, ServiceHealth
from app.services.hf_inference_service import hf_inference_service
from app.services.mongodb_service import mongodb_service
from app.services.reasoning_service import reasoning_service
from app.services.speech_service import speech_service
from app.services.tts_service import tts_service

router = APIRouter(prefix="/api", tags=["health"])


@router.get("/health", response_model=HealthResponse)
async def health_check(db: Session = Depends(get_db)) -> HealthResponse:
    settings = get_settings()

    try:
        db.execute(text("SELECT 1"))
        dialect_label = "PostgreSQL" if settings.resolved_database_url.startswith("postgresql") else "SQLite"
        db_health = ServiceHealth(status="ready", detail=f"{dialect_label} connected", loaded=True)
    except Exception as exc:
        db_health = ServiceHealth(status="error", detail=str(exc), loaded=False)

    mongo_h = ServiceHealth(**(await mongodb_service.health()))
    gemini_h = ServiceHealth(**reasoning_service.health())

    if settings.use_remote_inference:
        remote_health = await run_in_threadpool(hf_inference_service.health)
        whisper_h = ServiceHealth(**remote_health["whisper"])
        tts_h = ServiceHealth(**remote_health["tts"])
    else:
        whisper_h = ServiceHealth(**speech_service.health())
        tts_h = ServiceHealth(**tts_service.health())

    overall = "ok" if db_health.status == "ready" else "degraded"
    return HealthResponse(
        status=overall,
        app_name=settings.app_name,
        timezone=settings.app_timezone,
        database=db_health,
        mongodb=mongo_h,
        gemini=gemini_h,
        whisper=whisper_h,
        tts=tts_h,
    )
