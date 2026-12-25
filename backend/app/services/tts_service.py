"""Text-to-speech service using the official Qwen3-TTS-12Hz-1.7B-CustomVoice model.

Loads the model once as a singleton and reuses it across API requests.
Returns WAV audio bytes. No substitute TTS engine or browser speech synthesis is used.
"""

import importlib.util
import inspect
import io
import logging
import os
import threading
import time
from pathlib import Path
from typing import Optional

from app.config import get_settings

logger = logging.getLogger(__name__)

SUPPORTED_CUSTOM_VOICE_SPEAKERS: tuple[str, ...] = (
    "Vivian",
    "Serena",
    "Uncle_Fu",
    "Dylan",
    "Eric",
    "Ryan",
    "Aiden",
    "Ono_Anna",
    "Sohee",
)

# Max seconds a concurrent /api/voice/speak call waits for an in-flight GPU synthesis
TTS_INFER_LOCK_TIMEOUT_SECONDS = 30.0


class TTSServiceError(Exception):
    """Raised when Qwen3-TTS fails to load or synthesize speech."""


class TTSBusyError(TTSServiceError):
    """Raised when another GPU synthesis is already running and the queue wait timed out."""


def _memory_snapshot() -> str:
    """Return compact VRAM / process RSS diagnostics for logs."""
    parts = []
    try:
        import psutil

        rss_mb = psutil.Process(os.getpid()).memory_info().rss / (1024 * 1024)
        sys_mem = psutil.virtual_memory()
        parts.append(f"rss={rss_mb:.0f}MB sys_ram={sys_mem.percent:.0f}%")
    except Exception:
        pass
    try:
        import torch

        if torch.cuda.is_available():
            alloc_mb = torch.cuda.memory_allocated(0) / (1024 * 1024)
            free_mb, total_mb = (v / (1024 * 1024) for v in torch.cuda.mem_get_info(0))
            parts.append(f"vram_alloc={alloc_mb:.0f}MB vram_free={free_mb:.0f}/{total_mb:.0f}MB")
    except Exception:
        pass
    return " ".join(parts) if parts else "mem=unavailable"


def _resolve_model_source(model_id: str) -> str:
    """Prefer an already-cached local snapshot path so transformers skips online model_info calls."""
    raw = (model_id or "").strip()
    if not raw:
        return raw
    if Path(raw).exists():
        return raw
    try:
        from huggingface_hub import snapshot_download

        local_dir = snapshot_download(raw, local_files_only=True)
        if local_dir and Path(local_dir).exists():
            logger.info("Using cached local Qwen3-TTS snapshot: %s", local_dir)
            return local_dir
    except Exception:
        # Not fully cached locally yet — let Qwen3TTSModel download from Hugging Face Hub.
        pass
    return raw


class TTSService:
    """Singleton wrapper around qwen_tts.Qwen3TTSModel with separate load/inference locks."""

    def __init__(self) -> None:
        self._model = None
        self._load_lock = threading.Lock()
        self._infer_lock = threading.Lock()
        self._load_error: Optional[str] = None
        self._device_info: Optional[str] = None
        self._supported_speakers: list[str] = []
        self._supported_languages: list[str] = []

    @property
    def is_loaded(self) -> bool:
        return self._model is not None

    @property
    def load_error(self) -> Optional[str]:
        return self._load_error

    def _resolve_runtime_options(self):
        import torch

        settings = get_settings()

        # Device
        if settings.tts_device.lower() == "auto":
            device_map = "cuda:0" if torch.cuda.is_available() else "cpu"
        else:
            device_map = settings.tts_device

        is_cuda = "cuda" in device_map.lower()

        # Dtype
        dtype_setting = settings.tts_dtype.lower()
        if dtype_setting == "auto":
            if is_cuda and torch.cuda.is_bf16_supported():
                dtype = torch.bfloat16
            elif is_cuda:
                dtype = torch.float16
            else:
                dtype = torch.float32
        elif dtype_setting == "bfloat16":
            dtype = torch.bfloat16
        elif dtype_setting == "float16":
            dtype = torch.float16
        else:
            dtype = torch.float32

        # Attention implementation (only use flash_attention_2 if installed & CUDA)
        attn_setting = settings.tts_attn_implementation.lower()
        if attn_setting == "auto":
            if is_cuda and importlib.util.find_spec("flash_attn") is not None:
                attn_impl = "flash_attention_2"
            else:
                attn_impl = "sdpa"
        else:
            attn_impl = settings.tts_attn_implementation

        return device_map, dtype, attn_impl

    def load_model(self) -> None:
        """Initialize Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice exactly once and keep it in memory."""
        if self._model is not None:
            return
        with self._load_lock:
            if self._model is not None:
                return
            settings = get_settings()
            t0 = time.perf_counter()
            try:
                # Ensure torch's bundled CUDA/cuDNN libraries initialize before qwen_tts imports
                import torch
                from qwen_tts import Qwen3TTSModel

                model_source = _resolve_model_source(settings.tts_model_id)
                device_map, dtype, attn_impl = self._resolve_runtime_options()
                logger.info(
                    "Loading TTS model=%s source=%s device_map=%s dtype=%s attn=%s (%s)",
                    settings.tts_model_id,
                    model_source,
                    device_map,
                    dtype,
                    attn_impl,
                    _memory_snapshot(),
                )

                kwargs = {
                    "device_map": device_map,
                    "attn_implementation": attn_impl,
                }
                sig = inspect.signature(Qwen3TTSModel.from_pretrained)
                if "dtype" in sig.parameters or "torch_dtype" not in sig.parameters:
                    kwargs["dtype"] = dtype
                else:
                    kwargs["torch_dtype"] = dtype

                try:
                    model = Qwen3TTSModel.from_pretrained(model_source, **kwargs)
                except Exception as first_exc:
                    if attn_impl != "eager":
                        logger.warning(
                            "TTS load failed with attn_implementation=%s (%s); retrying with eager.",
                            attn_impl,
                            first_exc,
                        )
                        if torch.cuda.is_available():
                            torch.cuda.empty_cache()
                        kwargs["attn_implementation"] = "eager"
                        model = Qwen3TTSModel.from_pretrained(model_source, **kwargs)
                    else:
                        raise

                self._model = model
                self._device_info = f"{device_map}, {str(dtype).replace('torch.', '')}, {kwargs['attn_implementation']}"
                self._load_error = None

                try:
                    if hasattr(model, "get_supported_speakers"):
                        self._supported_speakers = list(model.get_supported_speakers() or [])
                    if hasattr(model, "get_supported_languages"):
                        self._supported_languages = list(model.get_supported_languages() or [])
                except Exception:
                    pass

                logger.info(
                    "Qwen3-TTS loaded in %.2fs (%s) speakers=%s (%s)",
                    time.perf_counter() - t0,
                    self._device_info,
                    self._supported_speakers or "default",
                    _memory_snapshot(),
                )
            except Exception as exc:
                self._load_error = str(exc)
                try:
                    import torch

                    if isinstance(exc, torch.cuda.OutOfMemoryError):
                        torch.cuda.empty_cache()
                        msg = (
                            "Insufficient GPU VRAM to load Qwen3-TTS-12Hz-1.7B-CustomVoice on CUDA "
                            "(RTX 4050 has 6 GB VRAM). Close other GPU applications or set TTS_ALLOW_CPU_FALLBACK=true."
                        )
                        self._load_error = msg
                        logger.error("%s (%s)", msg, _memory_snapshot())
                        if (
                            settings.tts_allow_cpu_fallback
                            and ("cuda" in str(settings.tts_device).lower() or settings.tts_device.lower() == "auto")
                        ):
                            logger.warning("Attempting explicit CPU fallback for Qwen3-TTS (slow).")
                            from qwen_tts import Qwen3TTSModel

                            model_source = _resolve_model_source(settings.tts_model_id)
                            fallback_kwargs = {"device_map": "cpu", "attn_implementation": "eager"}
                            sig = inspect.signature(Qwen3TTSModel.from_pretrained)
                            if "dtype" in sig.parameters or "torch_dtype" not in sig.parameters:
                                fallback_kwargs["dtype"] = torch.float32
                            else:
                                fallback_kwargs["torch_dtype"] = torch.float32
                            self._model = Qwen3TTSModel.from_pretrained(model_source, **fallback_kwargs)
                            self._device_info = "cpu, float32, eager (OOM fallback)"
                            self._load_error = None
                            return
                        raise TTSServiceError(msg) from exc
                except TTSServiceError:
                    raise
                except Exception:
                    pass
                logger.exception("Failed to load Qwen3-TTS model (%s).", _memory_snapshot())
                raise TTSServiceError(f"Failed to load Qwen3-TTS model: {exc}") from exc

    def synthesize_wav(
        self,
        text: str,
        *,
        speaker: Optional[str] = None,
        language: Optional[str] = None,
        instruct: Optional[str] = None,
    ) -> bytes:
        cleaned_text = (text or "").strip()
        if not cleaned_text:
            raise TTSServiceError("Cannot synthesize empty text.")

        settings = get_settings()
        chosen_speaker = (speaker or settings.tts_speaker or "Ryan").strip()
        chosen_language = (language or settings.tts_language or "English").strip()
        chosen_instruct = (instruct if instruct is not None else settings.tts_instruct).strip()

        canonical_allowed = {s.lower(): s for s in SUPPORTED_CUSTOM_VOICE_SPEAKERS}
        if chosen_speaker.lower() not in canonical_allowed:
            raise TTSServiceError(
                f"Unsupported speaker '{chosen_speaker}'. Available speakers: {', '.join(SUPPORTED_CUSTOM_VOICE_SPEAKERS)}"
            )

        self.load_model()
        assert self._model is not None

        # Qwen3-TTS returns lowercase speaker IDs from get_supported_speakers() (e.g., 'ryan', 'ono_anna')
        if self._supported_speakers:
            model_speaker_map = {s.lower(): s for s in self._supported_speakers}
            matched = model_speaker_map.get(chosen_speaker.lower())
            if matched is None:
                raise TTSServiceError(
                    f"Unsupported speaker '{chosen_speaker}'. Available speakers: {', '.join(self._supported_speakers)}"
                )
            chosen_speaker = matched

        acquired = self._infer_lock.acquire(timeout=TTS_INFER_LOCK_TIMEOUT_SECONDS)
        if not acquired:
            logger.warning(
                "Rejecting overlapping TTS request: GPU synthesis lock busy > %.0fs (%s)",
                TTS_INFER_LOCK_TIMEOUT_SECONDS,
                _memory_snapshot(),
            )
            raise TTSBusyError(
                "Voice synthesis is currently busy with another request. Please try again in a few seconds."
            )

        t0 = time.perf_counter()
        try:
            import numpy as np
            import soundfile as sf
            import torch

            logger.info(
                "Starting TTS synthesis speaker=%s chars=%d (%s)",
                chosen_speaker,
                len(cleaned_text),
                _memory_snapshot(),
            )
            with torch.inference_mode():
                wavs, sample_rate = self._model.generate_custom_voice(
                    text=cleaned_text,
                    language=chosen_language,
                    speaker=chosen_speaker,
                    instruct=chosen_instruct or None,
                )

            if not wavs or len(wavs) == 0:
                raise TTSServiceError("Qwen3-TTS returned no audio waveform.")

            audio_array = np.asarray(wavs[0], dtype=np.float32)
            if audio_array.size == 0:
                raise TTSServiceError("Qwen3-TTS returned an empty audio waveform.")

            buffer = io.BytesIO()
            sf.write(buffer, audio_array, int(sample_rate), format="WAV", subtype="PCM_16")
            wav_bytes = buffer.getvalue()
            logger.info(
                "TTS synthesis finished in %.2fs speaker=%s sr=%dHz bytes=%d (%s)",
                time.perf_counter() - t0,
                chosen_speaker,
                int(sample_rate),
                len(wav_bytes),
                _memory_snapshot(),
            )
            return wav_bytes
        except TTSServiceError:
            raise
        except Exception as exc:
            try:
                import torch

                if torch.cuda.is_available():
                    torch.cuda.empty_cache()
                if isinstance(exc, torch.cuda.OutOfMemoryError):
                    logger.error("CUDA OOM during TTS synthesis (%s)", _memory_snapshot())
                    raise TTSServiceError(
                        "CUDA ran out of GPU memory during Qwen3-TTS generation. "
                        "Try closing GPU-heavy apps or using shorter responses."
                    ) from exc
            except TTSServiceError:
                raise
            except Exception:
                pass
            logger.exception("Qwen3-TTS synthesis failed (%s).", _memory_snapshot())
            raise TTSServiceError(f"Qwen3-TTS synthesis failed: {exc}") from exc
        finally:
            self._infer_lock.release()

    def health(self) -> dict:
        settings = get_settings()
        if self._model is not None:
            return {
                "status": "ready",
                "detail": f"{settings.tts_model_id} ({self._device_info})",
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
            "detail": f"Configured: {settings.tts_model_id} (speaker={settings.tts_speaker}); loads on first speech request.",
            "loaded": False,
        }


tts_service = TTSService()
