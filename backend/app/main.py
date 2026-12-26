"""FastAPI application entrypoint for PromiseTracker."""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.database import init_db
from app.routers import auth, commitments, conversation, health, voice
from app.services.mongodb_service import mongodb_service
from app.services.speech_service import speech_service
from app.services.tts_service import tts_service

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    logger.info("Initializing Sayso SQLite database...")
    init_db()

    if settings.mongodb_configured:
        logger.info("Connecting to MongoDB Atlas (db=%s)...", settings.mongodb_db_name)
        await mongodb_service.connect_and_ensure_indexes()
    else:
        logger.info("MONGODB_URI not configured; running with SQLite only until configured.")

    if settings.use_remote_inference:
        logger.info("INFERENCE_MODE=remote; local Whisper and Qwen3-TTS loading disabled.")
    else:
        if settings.whisper_preload_on_startup:
            try:
                speech_service.load_model()
            except Exception:
                logger.exception("Whisper preload failed; will retry on first transcription request.")

        if settings.tts_preload_on_startup:
            try:
                tts_service.load_model()
            except Exception:
                logger.exception("Qwen3-TTS preload failed; will retry on first speech request.")

    logger.info("PromiseTracker API ready (timezone=%s).", settings.app_timezone)
    yield
    await mongodb_service.close()
    logger.info("PromiseTracker API shutting down.")


settings = get_settings()

app = FastAPI(
    title="PromiseTracker API",
    description="Turn conversations into tracked commitments using faster-whisper, Gemini, Qwen3-TTS, SQLite, and MongoDB Atlas.",
    version="1.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list or ["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health.router)
app.include_router(auth.router)
app.include_router(voice.router)
app.include_router(conversation.router)
app.include_router(commitments.router)
