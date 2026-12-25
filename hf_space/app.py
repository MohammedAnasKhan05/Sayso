"""Sayso Cloud Inference Space — Hugging Face ZeroGPU (Gradio SDK).

Architecture:
  - Faster-Whisper (small, CPU, INT8) loads once outside @spaces.GPU so speech
    transcription consumes zero ZeroGPU allocation.
  - Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice loads once at module startup onto
    cuda:0 (bfloat16, sdpa with eager fallback) per official ZeroGPU startup
    emulation, and ONLY synthesis executes inside @spaces.GPU(duration=...).
  - INFERENCE_API_KEY is REQUIRED in production (fail-closed startup unless
    SAYSO_ALLOW_INSECURE_LOCAL_TEST=1 is explicitly enabled for local tests).
  - Never fabricates transcripts or audio on error.
  - Automatically prunes temporary generated WAV files using TTL + count bounds.

Exposed Gradio API endpoints (for FastAPI gradio_client):
  - /transcribe  -> transcribe(audio_file, api_key)
  - /synthesize  -> synthesize(text, speaker, language, instruct, api_key)
  - /health      -> health(api_key)
"""

from __future__ import annotations

import hmac
import importlib.util
import inspect
import logging
import os
import tempfile
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any, Deque, Dict, List, Optional, Tuple

import gradio as gr
import numpy as np
import soundfile as sf
import spaces
import torch

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
)
logger = logging.getLogger("sayso.hf_space")

# ---------------------------------------------------------------------------
# Configuration (via Environment Variables / HF Space Secrets)
# ---------------------------------------------------------------------------

WHISPER_MODEL_SIZE = os.getenv("WHISPER_MODEL_SIZE", "small").strip()
WHISPER_DEVICE = "cpu"
WHISPER_COMPUTE_TYPE = os.getenv("WHISPER_COMPUTE_TYPE", "int8").strip()

TTS_MODEL_ID = os.getenv("TTS_MODEL_ID", "Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice").strip()
TTS_DEFAULT_SPEAKER = os.getenv("TTS_SPEAKER", "ryan").strip().lower()
TTS_DEFAULT_LANGUAGE = os.getenv("TTS_LANGUAGE", "English").strip()
TTS_DEFAULT_INSTRUCT = os.getenv(
    "TTS_INSTRUCT",
    "Speak naturally in a calm, warm, and helpful assistant tone.",
).strip()

ZEROGPU_TTS_DURATION = max(10, min(120, int(os.getenv("ZEROGPU_TTS_DURATION", "25"))))
MAX_AUDIO_BYTES = int(os.getenv("MAX_AUDIO_BYTES", str(15 * 1024 * 1024)))  # 15 MB
MIN_AUDIO_BYTES = 128
MAX_TEXT_CHARS = int(os.getenv("MAX_TEXT_CHARS", "2000"))
ALLOWED_AUDIO_EXTS = {".wav", ".webm", ".ogg", ".mp3", ".m4a", ".flac", ".mp4"}

# Temp WAV lifecycle bounds (enough time for gradio_client download, prevents disk leak)
TEMP_WAV_TTL_SECONDS = max(30, int(os.getenv("TEMP_WAV_TTL_SECONDS", "300")))
MAX_TEMP_WAVS = max(5, int(os.getenv("MAX_TEMP_WAVS", "20")))

# Exact 9 speakers supported by Qwen3-TTS-12Hz-1.7B-CustomVoice (canonical lowercase IDs)
SUPPORTED_SPEAKERS: Tuple[str, ...] = (
    "aiden",
    "dylan",
    "eric",
    "ono_anna",
    "ryan",
    "serena",
    "sohee",
    "uncle_fu",
    "vivian",
)
DEFAULT_SPEAKER = TTS_DEFAULT_SPEAKER if TTS_DEFAULT_SPEAKER in SUPPORTED_SPEAKERS else "ryan"

# Fail-closed authentication: INFERENCE_API_KEY MUST be set unless explicitly running local tests
INFERENCE_API_KEY = os.getenv("INFERENCE_API_KEY", "").strip()
ALLOW_INSECURE_LOCAL_TEST = os.getenv("SAYSO_ALLOW_INSECURE_LOCAL_TEST", "").lower() in (
    "1",
    "true",
    "yes",
)


def _assert_auth_configured() -> None:
    """Fail startup cleanly when INFERENCE_API_KEY is missing in production."""
    if not INFERENCE_API_KEY and not ALLOW_INSECURE_LOCAL_TEST:
        raise RuntimeError(
            "INFERENCE_API_KEY is required in production. Set it in Hugging Face Space Secrets "
            "(or set SAYSO_ALLOW_INSECURE_LOCAL_TEST=1 strictly for isolated local unit tests)."
        )


_assert_auth_configured()

# ---------------------------------------------------------------------------
# Safe Temp WAV Lifecycle Manager
# ---------------------------------------------------------------------------

_temp_wav_dir = Path(tempfile.mkdtemp(prefix="sayso_tts_"))
_temp_wav_lock = threading.Lock()
_temp_wav_entries: Deque[Tuple[float, Path]] = deque()


def _cleanup_stale_wavs(now: Optional[float] = None) -> int:
    """Delete temp WAV files past TTL or exceeding MAX_TEMP_WAVS."""
    ts = now if now is not None else time.time()
    removed = 0
    with _temp_wav_lock:
        while _temp_wav_entries:
            created_at, path = _temp_wav_entries[0]
            expired = (ts - created_at) > TEMP_WAV_TTL_SECONDS
            over_cap = len(_temp_wav_entries) > MAX_TEMP_WAVS
            if not expired and not over_cap:
                break
            _temp_wav_entries.popleft()
            try:
                if path.exists():
                    path.unlink()
                    removed += 1
            except OSError:
                logger.warning("Could not delete stale temp WAV file.")
    return removed


def _write_temp_wav(audio_array: np.ndarray, sample_rate: int) -> Path:
    """Write PCM_16 WAV safely into the managed temp dir and prune expired files."""
    if int(sample_rate) <= 0:
        raise RuntimeError(f"Invalid sample rate returned by TTS model: {sample_rate}")
    _cleanup_stale_wavs()
    fd, raw_path = tempfile.mkstemp(prefix="sayso_", suffix=".wav", dir=str(_temp_wav_dir))
    os.close(fd)
    path = Path(raw_path)
    try:
        sf.write(str(path), audio_array, int(sample_rate), format="WAV", subtype="PCM_16")
        if path.stat().st_size <= 44:
            raise RuntimeError("Generated WAV file is empty or missing audio frames.")
    except Exception:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    with _temp_wav_lock:
        _temp_wav_entries.append((time.time(), path))
    _cleanup_stale_wavs()
    return path


# ---------------------------------------------------------------------------
# Auth & Input Validation Helpers
# ---------------------------------------------------------------------------


def _verify_api_key(provided_key: Optional[str]) -> None:
    """Verify INFERENCE_API_KEY using constant-time comparison (fail-closed)."""
    if not INFERENCE_API_KEY:
        if ALLOW_INSECURE_LOCAL_TEST:
            return
        raise gr.Error("Unauthorized: inference authentication is not configured.")
    candidate = (provided_key or "").strip()
    if not candidate or not hmac.compare_digest(candidate, INFERENCE_API_KEY):
        raise gr.Error("Unauthorized: invalid or missing inference API key.")


def _validate_speaker(speaker: Optional[str]) -> str:
    raw = (speaker or DEFAULT_SPEAKER).strip().lower()
    if raw not in SUPPORTED_SPEAKERS:
        raise gr.Error(
            f"Unsupported speaker '{speaker}'. Allowed speakers: {', '.join(SUPPORTED_SPEAKERS)}"
        )
    return raw


def _validate_audio_path(audio_file: Optional[str]) -> Path:
    if not audio_file or not isinstance(audio_file, str):
        raise gr.Error("No audio file was provided for transcription.")
    path = Path(audio_file)
    if not path.exists() or not path.is_file():
        raise gr.Error("Audio file path does not exist or cannot be read.")
    ext = path.suffix.lower()
    if ext not in ALLOWED_AUDIO_EXTS:
        raise gr.Error(
            f"Unsupported audio format '{ext or 'none'}'. Allowed: {', '.join(sorted(ALLOWED_AUDIO_EXTS))}"
        )
    size = path.stat().st_size
    if size < MIN_AUDIO_BYTES:
        raise gr.Error("Audio file is empty or too short to transcribe.")
    if size > MAX_AUDIO_BYTES:
        max_mb = MAX_AUDIO_BYTES / (1024 * 1024)
        raise gr.Error(f"Audio file exceeds the {max_mb:.0f} MB size limit.")
    return path


def _validate_text(text: Optional[str]) -> str:
    cleaned = (text or "").strip()
    if not cleaned:
        raise gr.Error("Text cannot be empty for speech synthesis.")
    if len(cleaned) > MAX_TEXT_CHARS:
        raise gr.Error(f"Text exceeds the maximum length of {MAX_TEXT_CHARS} characters.")
    return cleaned


def _format_gpu_error(exc: Exception) -> str:
    msg = str(exc)
    lowered = msg.lower()
    if "quota" in lowered or "zerogpu" in lowered:
        return (
            "ZeroGPU quota is exhausted or temporarily unavailable. "
            "Please wait for quota reset and try again."
        )
    if "allocation" in lowered or "no gpu" in lowered or "unavailable" in lowered:
        return "GPU allocation is temporarily unavailable. Please try again shortly."
    if "out of memory" in lowered:
        return "GPU ran out of memory during Qwen3-TTS synthesis. Try shorter text."
    return "Qwen3-TTS synthesis failed. Check server logs for details."


# ---------------------------------------------------------------------------
# Singleton Model Initialization (Loaded Once at Startup)
# ---------------------------------------------------------------------------

_whisper_lock = threading.Lock()
_whisper_model = None
_whisper_has_error = False
_whisper_load_seconds: Optional[float] = None

_tts_lock = threading.Lock()
_tts_model = None
_tts_has_error = False
_tts_load_seconds: Optional[float] = None
_tts_dtype_name: Optional[str] = None
_tts_attn_name: Optional[str] = None
_tts_model_speakers: List[str] = []


def _init_whisper() -> None:
    """Load Faster-Whisper (small, CPU, INT8) once — strictly on CPU."""
    global _whisper_model, _whisper_has_error, _whisper_load_seconds
    if _whisper_model is not None:
        return
    with _whisper_lock:
        if _whisper_model is not None:
            return
        t0 = time.perf_counter()
        try:
            from faster_whisper import WhisperModel

            logger.info(
                "Loading faster-whisper model=%s device=%s compute_type=%s",
                WHISPER_MODEL_SIZE,
                WHISPER_DEVICE,
                WHISPER_COMPUTE_TYPE,
            )
            _whisper_model = WhisperModel(
                WHISPER_MODEL_SIZE,
                device=WHISPER_DEVICE,
                compute_type=WHISPER_COMPUTE_TYPE,
            )
            _whisper_load_seconds = round(time.perf_counter() - t0, 2)
            _whisper_has_error = False
            logger.info("faster-whisper loaded in %.2fs", _whisper_load_seconds)
        except Exception:
            _whisper_has_error = True
            logger.exception("Failed to initialize faster-whisper.")


def _init_tts() -> None:
    """Load Qwen3-TTS-12Hz-1.7B-CustomVoice once at module startup for ZeroGPU.

    ZeroGPU emulates CUDA during module initialization so model weights are
    snapshotted before physical GPUs attach inside @spaces.GPU calls.
    """
    global _tts_model, _tts_has_error, _tts_load_seconds, _tts_dtype_name, _tts_attn_name, _tts_model_speakers
    if _tts_model is not None:
        return
    with _tts_lock:
        if _tts_model is not None:
            return
        t0 = time.perf_counter()
        try:
            from qwen_tts import Qwen3TTSModel

            attn_impl = (
                "flash_attention_2"
                if importlib.util.find_spec("flash_attn") is not None
                else "sdpa"
            )
            kwargs: Dict[str, Any] = {
                "device_map": "cuda:0",
                "attn_implementation": attn_impl,
            }
            sig = inspect.signature(Qwen3TTSModel.from_pretrained)
            if "dtype" in sig.parameters or "torch_dtype" not in sig.parameters:
                kwargs["dtype"] = torch.bfloat16
            else:
                kwargs["torch_dtype"] = torch.bfloat16

            logger.info(
                "Loading %s device_map=cuda:0 dtype=bfloat16 attn=%s",
                TTS_MODEL_ID,
                attn_impl,
            )
            try:
                model = Qwen3TTSModel.from_pretrained(TTS_MODEL_ID, **kwargs)
            except Exception as first_exc:
                if attn_impl != "eager":
                    logger.warning(
                        "TTS load failed with attn=%s (%s); retrying with eager.",
                        attn_impl,
                        first_exc,
                    )
                    kwargs["attn_implementation"] = "eager"
                    model = Qwen3TTSModel.from_pretrained(TTS_MODEL_ID, **kwargs)
                else:
                    raise

            _tts_model = model
            _tts_dtype_name = "bfloat16"
            _tts_attn_name = kwargs["attn_implementation"]
            _tts_load_seconds = round(time.perf_counter() - t0, 2)
            _tts_has_error = False
            try:
                if hasattr(model, "get_supported_speakers"):
                    _tts_model_speakers = [s.lower() for s in (model.get_supported_speakers() or [])]
            except Exception:
                _tts_model_speakers = list(SUPPORTED_SPEAKERS)

            logger.info(
                "Qwen3-TTS loaded in %.2fs (dtype=%s attn=%s) speakers=%s",
                _tts_load_seconds,
                _tts_dtype_name,
                _tts_attn_name,
                _tts_model_speakers,
            )
        except Exception:
            _tts_has_error = True
            logger.exception("Failed to initialize Qwen3-TTS.")


# Perform one-time initialization at Space startup (skipped only in isolated local tests).
if os.getenv("SAYSO_SKIP_STARTUP_LOAD", "").lower() not in ("1", "true", "yes"):
    _init_whisper()
    _init_tts()

# ---------------------------------------------------------------------------
# GPU-Only Synthesis Function (ZeroGPU Boundary — Picklable Inputs/Outputs)
# ---------------------------------------------------------------------------


@spaces.GPU(duration=ZEROGPU_TTS_DURATION)
def _synthesize_on_gpu(
    text: str,
    speaker: str,
    language: str,
    instruct: str,
) -> Tuple[np.ndarray, int, float]:
    """Run ONLY Qwen3-TTS synthesis inside ZeroGPU allocation.

    Accepts and returns picklable primitives/NumPy arrays across ZeroGPU's
    isolated worker boundary.
    """
    if _tts_model is None:
        raise RuntimeError("Qwen3-TTS model is not initialized.")
    t0 = time.perf_counter()
    try:
        with torch.inference_mode():
            wavs, sample_rate = _tts_model.generate_custom_voice(
                text=text,
                language=language,
                speaker=speaker,
                instruct=instruct or None,
            )
        if not wavs or len(wavs) == 0:
            raise RuntimeError("Qwen3-TTS returned no audio waveform.")
        audio_array = np.asarray(wavs[0], dtype=np.float32)
        if audio_array.size == 0:
            raise RuntimeError("Qwen3-TTS returned an empty audio waveform.")
        elapsed = round(time.perf_counter() - t0, 3)
        return audio_array, int(sample_rate), elapsed
    except Exception:
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
        raise


# ---------------------------------------------------------------------------
# Public Gradio API Functions
# ---------------------------------------------------------------------------


def transcribe(
    audio_file: Optional[str],
    api_key: str = "",
) -> Dict[str, Any]:
    """CPU-only Faster-Whisper transcription (uses zero ZeroGPU allocation)."""
    _verify_api_key(api_key)
    path = _validate_audio_path(audio_file)

    if _whisper_model is None:
        _init_whisper()
    if _whisper_model is None:
        raise gr.Error("Speech recognition model is currently unavailable.")

    t0 = time.perf_counter()
    try:
        with _whisper_lock:
            segments_iter, info = _whisper_model.transcribe(
                str(path),
                beam_size=5,
                vad_filter=True,
                vad_parameters={"min_silence_duration_ms": 400},
            )
            segments: List[Dict[str, Any]] = []
            parts: List[str] = []
            for seg in segments_iter:
                cleaned = (seg.text or "").strip()
                if cleaned:
                    segments.append(
                        {
                            "start": round(float(seg.start), 2),
                            "end": round(float(seg.end), 2),
                            "text": cleaned,
                        }
                    )
                    parts.append(cleaned)
    except Exception as exc:
        logger.exception("Whisper transcription failed.")
        raise gr.Error("Speech recognition failed. Please verify the audio format and try again.") from exc

    full_text = " ".join(parts).strip()
    if not full_text:
        raise gr.Error(
            "No speech was detected in the recording. Please speak clearly and try again."
        )

    elapsed = round(time.perf_counter() - t0, 3)
    logger.info(
        "Transcribed %d bytes in %.2fs (lang=%s, chars=%d)",
        path.stat().st_size,
        elapsed,
        getattr(info, "language", None),
        len(full_text),
    )
    return {
        "text": full_text,
        "language": getattr(info, "language", None),
        "language_probability": (
            round(float(info.language_probability), 3)
            if getattr(info, "language_probability", None) is not None
            else None
        ),
        "duration": (
            round(float(info.duration), 2)
            if getattr(info, "duration", None) is not None
            else None
        ),
        "segments": segments,
        "elapsed_seconds": elapsed,
    }


def synthesize(
    text: str,
    speaker: str = DEFAULT_SPEAKER,
    language: str = TTS_DEFAULT_LANGUAGE,
    instruct: str = TTS_DEFAULT_INSTRUCT,
    api_key: str = "",
) -> Tuple[str, Dict[str, Any]]:
    """ZeroGPU Qwen3-TTS synthesis returning a real PCM_16 WAV file path + metadata."""
    _verify_api_key(api_key)
    cleaned_text = _validate_text(text)
    canonical_speaker = _validate_speaker(speaker)

    if _tts_model is None:
        raise gr.Error("Qwen3-TTS model is currently unavailable.")

    if _tts_model_speakers and canonical_speaker not in _tts_model_speakers:
        raise gr.Error(
            f"Unsupported speaker '{canonical_speaker}'. Available: {', '.join(_tts_model_speakers)}"
        )

    chosen_language = (language or TTS_DEFAULT_LANGUAGE).strip()
    chosen_instruct = (instruct if instruct is not None else TTS_DEFAULT_INSTRUCT).strip()

    try:
        audio_array, sample_rate, elapsed = _synthesize_on_gpu(
            cleaned_text,
            canonical_speaker,
            chosen_language,
            chosen_instruct,
        )
    except gr.Error:
        raise
    except Exception as exc:
        logger.exception("ZeroGPU TTS synthesis failed.")
        raise gr.Error(_format_gpu_error(exc)) from exc

    # Write WAV outside the GPU worker boundary and prune expired temp files
    wav_path = _write_temp_wav(audio_array, sample_rate)
    audio_duration = round(float(audio_array.size) / float(sample_rate), 3)
    wav_bytes = wav_path.stat().st_size

    logger.info(
        "Synthesized speaker=%s chars=%d audio_s=%.2f elapsed_s=%.2f bytes=%d",
        canonical_speaker,
        len(cleaned_text),
        audio_duration,
        elapsed,
        wav_bytes,
    )
    meta = {
        "speaker": canonical_speaker,
        "language": chosen_language,
        "sample_rate": sample_rate,
        "audio_duration_seconds": audio_duration,
        "wav_bytes": wav_bytes,
        "elapsed_seconds": elapsed,
        "zerogpu_duration_seconds": ZEROGPU_TTS_DURATION,
    }
    return str(wav_path), meta


def health(api_key: str = "") -> Dict[str, Any]:
    """Authenticated readiness check returning non-sensitive model states only."""
    _verify_api_key(api_key)
    whisper_ready = _whisper_model is not None
    tts_ready = _tts_model is not None
    overall = "ok" if (whisper_ready and tts_ready) else "degraded"
    return {
        "status": overall,
        "whisper": {
            "ready": whisper_ready,
            "model": WHISPER_MODEL_SIZE,
            "device": WHISPER_DEVICE,
            "compute_type": WHISPER_COMPUTE_TYPE,
            "load_seconds": _whisper_load_seconds,
            "has_error": _whisper_has_error,
        },
        "tts": {
            "ready": tts_ready,
            "model": TTS_MODEL_ID,
            "dtype": _tts_dtype_name,
            "attn_implementation": _tts_attn_name,
            "supported_speakers": list(SUPPORTED_SPEAKERS),
            "default_speaker": DEFAULT_SPEAKER,
            "zerogpu_duration_seconds": ZEROGPU_TTS_DURATION,
            "load_seconds": _tts_load_seconds,
            "has_error": _tts_has_error,
        },
    }


# ---------------------------------------------------------------------------
# Gradio Interface & Named API Endpoints
# ---------------------------------------------------------------------------


def build_demo() -> gr.Blocks:
    with gr.Blocks(title="Sayso Inference API") as demo:
        gr.Markdown(
            "# Sayso Cloud Inference Service\n"
            "Provides CPU **Faster-Whisper** transcription (`/transcribe`), "
            "ZeroGPU **Qwen3-TTS-12Hz-1.7B-CustomVoice** speech synthesis (`/synthesize`), "
            "and authenticated readiness checks (`/health`)."
        )

        with gr.Tab("Transcribe (CPU)"):
            audio_in = gr.Audio(sources=["upload", "microphone"], type="filepath", label="Audio file")
            tr_key = gr.Textbox(label="INFERENCE_API_KEY", type="password")
            tr_btn = gr.Button("Transcribe")
            tr_out = gr.JSON(label="Transcription result")
            tr_btn.click(
                fn=transcribe,
                inputs=[audio_in, tr_key],
                outputs=[tr_out],
                api_name="transcribe",
            )

        with gr.Tab("Synthesize (ZeroGPU)"):
            text_in = gr.Textbox(label="Text to speak", lines=3, max_lines=6)
            speaker_in = gr.Dropdown(
                choices=list(SUPPORTED_SPEAKERS),
                value=DEFAULT_SPEAKER,
                label="Speaker",
            )
            lang_in = gr.Textbox(value=TTS_DEFAULT_LANGUAGE, label="Language")
            instruct_in = gr.Textbox(value=TTS_DEFAULT_INSTRUCT, label="Style instruction")
            sy_key = gr.Textbox(label="INFERENCE_API_KEY", type="password")
            sy_btn = gr.Button("Synthesize WAV")
            wav_out = gr.Audio(type="filepath", label="Generated WAV")
            meta_out = gr.JSON(label="Synthesis metadata")
            sy_btn.click(
                fn=synthesize,
                inputs=[text_in, speaker_in, lang_in, instruct_in, sy_key],
                outputs=[wav_out, meta_out],
                api_name="synthesize",
            )

        with gr.Tab("Health"):
            hl_key = gr.Textbox(label="INFERENCE_API_KEY", type="password")
            hl_btn = gr.Button("Check health")
            hl_out = gr.JSON(label="Health status")
            hl_btn.click(
                fn=health,
                inputs=[hl_key],
                outputs=[hl_out],
                api_name="health",
            )

    return demo


demo = build_demo()

if __name__ == "__main__":
    demo.queue(max_size=10, default_concurrency_limit=1).launch()
