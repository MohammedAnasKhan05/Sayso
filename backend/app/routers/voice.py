"""Voice transcription (faster-whisper) and speech synthesis (Qwen3-TTS) endpoints.

Routes automatically to either the local model services (INFERENCE_MODE=local)
or Sayso's remote Hugging Face ZeroGPU Space (INFERENCE_MODE=remote) while
preserving identical API contracts and response schemas.
"""

import logging

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile, status
from starlette.concurrency import run_in_threadpool

from app.config import get_settings
from app.models import User
from app.schemas import SpeakRequest, TranscriptionResponse
from app.services.auth_service import get_current_user
from app.services.hf_inference_service import (
    HFAuthError,
    HFInferenceError,
    HFQuotaExceededError,
    hf_inference_service,
)
from app.services.speech_service import EmptyAudioError, SpeechServiceError, speech_service
from app.services.tts_service import TTSBusyError, TTSServiceError, tts_service

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/voice", tags=["voice"])


@router.post("/transcribe", response_model=TranscriptionResponse)
async def transcribe_audio(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
) -> TranscriptionResponse:
    try:
        audio_bytes = await file.read()
    except Exception as exc:
        logger.warning("Failed to read uploaded audio file: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Could not read uploaded audio file: {exc}",
        ) from exc

    filename = file.filename or "recording.webm"
    settings = get_settings()
    handler = (
        hf_inference_service.transcribe_bytes
        if settings.use_remote_inference
        else speech_service.transcribe_bytes
    )

    try:
        return await run_in_threadpool(handler, audio_bytes, filename)
    except EmptyAudioError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    except (HFAuthError, HFInferenceError, SpeechServiceError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except Exception:
        logger.exception("Unexpected error during audio transcription.")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Speech recognition encountered an unexpected error.",
        )


@router.post("/speak")
async def speak_text(
    payload: SpeakRequest,
    current_user: User = Depends(get_current_user),
) -> Response:
    settings = get_settings()
    try:
        if settings.use_remote_inference:
            wav_bytes = await run_in_threadpool(
                lambda: hf_inference_service.synthesize_wav(
                    payload.text,
                    speaker=payload.speaker,
                    language=payload.language,
                    instruct=payload.instruct,
                )
            )
        else:
            wav_bytes = await run_in_threadpool(
                lambda: tts_service.synthesize_wav(
                    payload.text,
                    speaker=payload.speaker,
                    language=payload.language,
                    instruct=payload.instruct,
                )
            )
    except (TTSBusyError, HFQuotaExceededError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
            headers={"Retry-After": "5"},
        ) from exc
    except (TTSServiceError, HFAuthError, HFInferenceError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except Exception:
        logger.exception("Unexpected error during Qwen3-TTS synthesis.")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Voice synthesis encountered an unexpected error.",
        )

    return Response(
        content=wav_bytes,
        media_type="audio/wav",
        headers={
            "Content-Disposition": 'inline; filename="response.wav"',
            "Cache-Control": "no-store",
        },
    )
