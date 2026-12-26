"""Speech-to-text service powered by faster-whisper."""

import logging
import os
import tempfile
import threading
import time
from pathlib import Path
from typing import Optional

from app.config import get_settings
from app.schemas import TranscriptionResponse, TranscriptionSegment

logger = logging.getLogger(__name__)


class SpeechServiceError(Exception):
    """Raised when transcription fails or the model cannot be loaded."""


class EmptyAudioError(SpeechServiceError):
    """Raised when uploaded audio is empty or contains no recognizable speech."""


class SpeechService:
    """Singleton wrapper around faster-whisper WhisperModel."""

    @staticmethod
    def _detect_suffix(audio_bytes: bytes, filename: str) -> str:
        """Detect actual container format from magic bytes before falling back to filename."""
        header = audio_bytes[:16]
        if header.startswith(b"RIFF") and header[8:12] == b"WAVE":
            return ".wav"
        if header.startswith(b"\x1a\x45\xdf\xa3"):
            return ".webm"
        if header.startswith(b"OggS"):
            return ".ogg"
        if header.startswith(b"fLaC"):
            return ".flac"
        if len(header) >= 8 and header[4:8] == b"ftyp":
            return ".m4a"
        if header.startswith(b"ID3") or (len(header) >= 2 and header[0] == 0xFF and (header[1] & 0xE0) == 0xE0):
            return ".mp3"
        return Path(filename or "audio.webm").suffix or ".webm"

    @staticmethod
    def _is_invalid_audio_error(exc: Exception) -> bool:
        msg = str(exc).lower()
        return (
            "1094995529" in msg
            or "invalid data found" in msg
            or "end of file" in msg
            or exc.__class__.__name__ in {"InvalidDataError", "EOFError", "ValueError"}
            and ("av" in type(exc).__module__ or "decode" in msg or "invalid data" in msg)
        )

    def __init__(self) -> None:
        self._model = None
        self._load_lock = threading.Lock()
        self._infer_lock = threading.Lock()
        self._load_error: Optional[str] = None

    @property
    def is_loaded(self) -> bool:
        return self._model is not None

    @property
    def load_error(self) -> Optional[str]:
        return self._load_error

    def load_model(self) -> None:
        """Load the faster-whisper model once and reuse it."""
        if self._model is not None:
            return
        with self._load_lock:
            if self._model is not None:
                return
            settings = get_settings()
            t0 = time.perf_counter()
            try:
                # Import torch first on Windows so torch's bundled cuDNN 9.1 DLLs initialize cleanly
                # before ctranslate2 loads its separate cuDNN 9.10 DLL into the same process.
                try:
                    import torch  # noqa: F401
                except Exception:
                    pass
                from faster_whisper import WhisperModel

                logger.info(
                    "Loading faster-whisper model=%s device=%s compute_type=%s",
                    settings.whisper_model_size,
                    settings.whisper_device,
                    settings.whisper_compute_type,
                )
                self._model = WhisperModel(
                    settings.whisper_model_size,
                    device=settings.whisper_device,
                    compute_type=settings.whisper_compute_type,
                )
                self._load_error = None
                logger.info("faster-whisper model loaded in %.2fs.", time.perf_counter() - t0)
            except Exception as exc:
                self._load_error = str(exc)
                logger.exception("Failed to load faster-whisper model.")
                raise SpeechServiceError(f"Failed to load faster-whisper model: {exc}") from exc

    def transcribe_bytes(self, audio_bytes: bytes, filename: str = "audio.webm") -> TranscriptionResponse:
        if not audio_bytes or len(audio_bytes) < 128:
            raise EmptyAudioError("The uploaded audio file is empty or too short to transcribe.")

        self.load_model()
        assert self._model is not None

        suffix = self._detect_suffix(audio_bytes, filename)
        tmp_path: Optional[str] = None
        t0 = time.perf_counter()
        try:
            with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
                tmp.write(audio_bytes)
                tmp_path = tmp.name

            with self._infer_lock:
                segments_iter, info = self._model.transcribe(
                    tmp_path,
                    beam_size=5,
                    vad_filter=True,
                    vad_parameters={"min_silence_duration_ms": 400},
                )
                segments = []
                text_parts = []
                for seg in segments_iter:
                    cleaned = (seg.text or "").strip()
                    if cleaned:
                        segments.append(
                            TranscriptionSegment(
                                start=round(float(seg.start), 2),
                                end=round(float(seg.end), 2),
                                text=cleaned,
                            )
                        )
                        text_parts.append(cleaned)

            full_text = " ".join(text_parts).strip()
            if not full_text:
                raise EmptyAudioError(
                    "No speech was detected in the recording. Please try speaking clearly and closer to the microphone."
                )

            logger.info(
                "Whisper transcribed %d bytes (%s) in %.2fs (lang=%s, chars=%d)",
                len(audio_bytes),
                suffix,
                time.perf_counter() - t0,
                getattr(info, "language", None),
                len(full_text),
            )

            return TranscriptionResponse(
                text=full_text,
                language=getattr(info, "language", None),
                language_probability=(
                    round(float(info.language_probability), 3)
                    if getattr(info, "language_probability", None) is not None
                    else None
                ),
                duration=(
                    round(float(info.duration), 2)
                    if getattr(info, "duration", None) is not None
                    else None
                ),
                segments=segments,
            )
        except EmptyAudioError:
            raise
        except Exception as exc:
            if self._is_invalid_audio_error(exc):
                logger.warning(
                    "Invalid/corrupted audio upload: name=%s detected_suffix=%s size=%d header_hex=%s err=%s",
                    filename,
                    suffix,
                    len(audio_bytes),
                    audio_bytes[:16].hex(),
                    exc,
                )
                raise EmptyAudioError(
                    "The audio recording could not be decoded (incomplete or corrupted audio data). "
                    "Please record again and speak for at least one second."
                ) from exc
            logger.exception("Whisper transcription error.")
            raise SpeechServiceError(f"Speech recognition failed: {exc}") from exc
        finally:
            if tmp_path and os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    logger.warning("Could not remove temporary audio file: %s", tmp_path)

    def health(self) -> dict:
        settings = get_settings()
        if self._model is not None:
            return {
                "status": "ready",
                "detail": f"faster-whisper ({settings.whisper_model_size}, {settings.whisper_device}/{settings.whisper_compute_type})",
                "loaded": True,
            }
        if self._load_error:
            return {
                "status": "error",
                "detail": self._load_error,
                "loaded": False,
            }
        return {
            "status": "lazy",
            "detail": f"Configured: {settings.whisper_model_size} ({settings.whisper_device}/{settings.whisper_compute_type}); loads on first request.",
            "loaded": False,
        }


speech_service = SpeechService()
