"""Remote inference client for Sayso's private Hugging Face ZeroGPU Gradio Space.

Connects to the Space's Gradio HTTP queue API using `httpx`:
  - Sends `X-HF-Authorization: Bearer <HF_TOKEN>` on every request (per Space agents.md).
  - Passes `INFERENCE_API_KEY` to `/transcribe`, `/synthesize`, and `/health`.
  - Redacts both secrets from all exceptions and log messages.
  - Never fabricates transcripts or audio on error.
"""

from __future__ import annotations

import json
import logging
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import httpx

from app.config import get_settings
from app.schemas import TranscriptionResponse, TranscriptionSegment
from app.services.speech_service import EmptyAudioError
from app.services.tts_service import SUPPORTED_CUSTOM_VOICE_SPEAKERS

logger = logging.getLogger(__name__)

MIN_AUDIO_BYTES = 128
MAX_AUDIO_BYTES = 15 * 1024 * 1024  # 15 MB
MAX_TEXT_CHARS = 2000

CONTENT_TYPES = {
    ".wav": "audio/wav",
    ".webm": "audio/webm",
    ".ogg": "audio/ogg",
    ".mp3": "audio/mpeg",
    ".m4a": "audio/mp4",
    ".mp4": "audio/mp4",
    ".flac": "audio/flac",
}


class HFInferenceError(Exception):
    """Base error for remote Hugging Face Space inference failures."""


class HFConfigError(HFInferenceError):
    """Raised when required server-side HF Space settings are missing."""


class HFAuthError(HFInferenceError):
    """Raised when HF_TOKEN or INFERENCE_API_KEY is rejected."""


class HFQuotaExceededError(HFInferenceError):
    """Raised when ZeroGPU quota is exhausted or temporarily unavailable."""


class HFUnavailableError(HFInferenceError):
    """Raised when the HF Space is sleeping, unreachable, or timing out."""


class HFInferenceService:
    """Thread-safe HTTP client for Sayso's Gradio ZeroGPU Space."""

    def __init__(self) -> None:
        self._fn_lock = threading.Lock()
        self._fn_map: Dict[str, int] = {}
        self._fn_map_url: Optional[str] = None

    def _get_credentials(self) -> Tuple[str, str, str, float, float]:
        settings = get_settings()
        base_url = (settings.hf_space_url or "").strip().rstrip("/")
        hf_token = (settings.hf_token or "").strip()
        api_key = (settings.inference_api_key or "").strip()
        if not base_url:
            raise HFConfigError("HF_SPACE_URL is not configured.")
        if not hf_token:
            raise HFConfigError("HF_TOKEN is not configured on the backend.")
        if not api_key:
            raise HFConfigError("INFERENCE_API_KEY is not configured on the backend.")
        return (
            base_url,
            hf_token,
            api_key,
            float(settings.hf_request_timeout_seconds),
            float(settings.hf_health_timeout_seconds),
        )

    @staticmethod
    def _sanitize(text: str, hf_token: str = "", api_key: str = "") -> str:
        out = str(text)
        for secret in (hf_token, api_key):
            if secret and secret in out:
                out = out.replace(secret, "<redacted>")
        return out

    @staticmethod
    def _auth_headers(hf_token: str) -> Dict[str, str]:
        return {"X-HF-Authorization": f"Bearer {hf_token}"}

    def _classify_remote_error(self, message: str, hf_token: str, api_key: str) -> HFInferenceError:
        clean = self._sanitize(message, hf_token, api_key)
        lowered = clean.lower()
        if "unauthorized" in lowered or "invalid or missing inference api key" in lowered:
            return HFAuthError("Remote inference rejected INFERENCE_API_KEY.")
        if "quota" in lowered or "zerogpu runs limit" in lowered:
            return HFQuotaExceededError(
                "ZeroGPU daily quota is temporarily exhausted. Please try again later."
            )
        if "no speech was detected" in lowered:
            return HFInferenceError(clean)
        if "unavailable" in lowered or "not initialized" in lowered or "allocation" in lowered:
            return HFUnavailableError(clean)
        return HFInferenceError(clean)

    def _fetch_fn_map(
        self,
        client: httpx.Client,
        base_url: str,
        hf_token: str,
        api_key: str,
        timeout: float,
        *,
        force_refresh: bool = False,
    ) -> Dict[str, int]:
        with self._fn_lock:
            if self._fn_map and self._fn_map_url == base_url and not force_refresh:
                return dict(self._fn_map)

        try:
            res = client.get(
                f"{base_url}/config",
                headers=self._auth_headers(hf_token),
                timeout=timeout,
            )
        except httpx.TimeoutException as exc:
            raise HFUnavailableError("Remote inference Space timed out during startup.") from exc
        except httpx.HTTPError as exc:
            raise HFUnavailableError(
                f"Could not reach remote inference Space: {self._sanitize(str(exc), hf_token, api_key)}"
            ) from exc

        if res.status_code in (401, 403):
            raise HFAuthError(f"Hugging Face Space authentication failed (HTTP {res.status_code}).")
        if res.status_code >= 500:
            raise HFUnavailableError(
                f"Remote inference Space is unavailable or waking up (HTTP {res.status_code})."
            )
        if res.status_code != 200:
            raise HFInferenceError(f"Failed to read Space config (HTTP {res.status_code}).")

        try:
            cfg = res.json()
        except ValueError as exc:
            raise HFInferenceError("Remote inference Space returned invalid config JSON.") from exc

        mapping: Dict[str, int] = {}
        for dep in cfg.get("dependencies", []):
            name = dep.get("api_name")
            dep_id = dep.get("id")
            if isinstance(name, str) and isinstance(dep_id, int):
                mapping[name] = dep_id

        with self._fn_lock:
            self._fn_map = mapping
            self._fn_map_url = base_url
        return dict(mapping)

    def _call_queue(
        self,
        client: httpx.Client,
        *,
        base_url: str,
        hf_token: str,
        api_key: str,
        endpoint_name: str,
        data: list,
        timeout: float,
    ) -> list:
        fn_map = self._fetch_fn_map(client, base_url, hf_token, api_key, timeout=min(timeout, 30.0))
        fn_index = fn_map.get(endpoint_name)
        if fn_index is None:
            fn_map = self._fetch_fn_map(
                client, base_url, hf_token, api_key, timeout=min(timeout, 30.0), force_refresh=True
            )
            fn_index = fn_map.get(endpoint_name)
        if fn_index is None:
            raise HFUnavailableError(f"Remote Space does not expose endpoint '/{endpoint_name}'.")

        session_hash = uuid.uuid4().hex
        headers = self._auth_headers(hf_token)
        try:
            join_res = client.post(
                f"{base_url}/gradio_api/queue/join",
                headers={**headers, "Content-Type": "application/json"},
                json={"data": data, "fn_index": fn_index, "session_hash": session_hash},
                timeout=min(timeout, 30.0),
            )
        except httpx.TimeoutException as exc:
            raise HFUnavailableError("Remote inference Space timed out while joining queue.") from exc
        except httpx.HTTPError as exc:
            raise HFUnavailableError(
                f"Network error contacting remote inference Space: {self._sanitize(str(exc), hf_token, api_key)}"
            ) from exc

        if join_res.status_code in (401, 403):
            raise HFAuthError(f"Hugging Face Space authentication failed (HTTP {join_res.status_code}).")
        if join_res.status_code in (502, 503, 504):
            raise HFUnavailableError(
                f"Remote inference Space is unavailable or waking up (HTTP {join_res.status_code})."
            )
        if join_res.status_code != 200:
            raise HFInferenceError(
                f"Remote inference queue join failed (HTTP {join_res.status_code})."
            )

        try:
            with client.stream(
                "GET",
                f"{base_url}/gradio_api/queue/data",
                params={"session_hash": session_hash},
                headers=headers,
                timeout=timeout,
            ) as stream:
                if stream.status_code in (401, 403):
                    raise HFAuthError(
                        f"Hugging Face Space authentication failed (HTTP {stream.status_code})."
                    )
                if stream.status_code != 200:
                    raise HFUnavailableError(
                        f"Remote inference stream failed (HTTP {stream.status_code})."
                    )

                for line in stream.iter_lines():
                    if not line or not line.startswith("data: "):
                        continue
                    event = json.loads(line[6:])
                    if event.get("msg") != "process_completed":
                        continue
                    if not event.get("success", False):
                        raw_err = str(event.get("output", {}).get("error") or "Unknown Space error")
                        raise self._classify_remote_error(raw_err, hf_token, api_key)
                    return event.get("output", {}).get("data", [])
        except HFInferenceError:
            raise
        except httpx.TimeoutException as exc:
            raise HFUnavailableError(
                f"Remote inference Space timed out on '/{endpoint_name}'."
            ) from exc
        except httpx.HTTPError as exc:
            raise HFUnavailableError(
                f"Connection lost while waiting for '/{endpoint_name}': "
                f"{self._sanitize(str(exc), hf_token, api_key)}"
            ) from exc
        except ValueError as exc:
            raise HFInferenceError("Remote inference Space returned malformed event JSON.") from exc

        raise HFUnavailableError("Remote inference stream ended before completion.")

    def _upload_audio(
        self,
        client: httpx.Client,
        *,
        base_url: str,
        hf_token: str,
        api_key: str,
        audio_bytes: bytes,
        filename: str,
        timeout: float,
    ) -> Dict[str, Any]:
        safe_name = Path(filename or "recording.webm").name or "recording.webm"
        ext = Path(safe_name).suffix.lower() or ".webm"
        content_type = CONTENT_TYPES.get(ext, "application/octet-stream")
        try:
            res = client.post(
                f"{base_url}/gradio_api/upload",
                headers=self._auth_headers(hf_token),
                files={"files": (safe_name, audio_bytes, content_type)},
                timeout=min(timeout, 60.0),
            )
        except httpx.TimeoutException as exc:
            raise HFUnavailableError("Timed out uploading audio to remote inference Space.") from exc
        except httpx.HTTPError as exc:
            raise HFUnavailableError(
                f"Failed to upload audio to remote Space: {self._sanitize(str(exc), hf_token, api_key)}"
            ) from exc

        if res.status_code in (401, 403):
            raise HFAuthError(f"Hugging Face Space authentication failed (HTTP {res.status_code}).")
        if res.status_code >= 500:
            raise HFUnavailableError(
                f"Remote inference Space failed to accept upload (HTTP {res.status_code})."
            )
        if res.status_code != 200:
            raise HFInferenceError(f"Audio upload rejected by remote Space (HTTP {res.status_code}).")

        paths = res.json()
        if not isinstance(paths, list) or not paths or not isinstance(paths[0], str):
            raise HFInferenceError("Remote Space returned an invalid upload response.")
        return {
            "path": paths[0],
            "meta": {"_type": "gradio.FileData"},
            "orig_name": safe_name,
        }

    def transcribe_bytes(self, audio_bytes: bytes, filename: str = "recording.webm") -> TranscriptionResponse:
        if not audio_bytes or len(audio_bytes) < MIN_AUDIO_BYTES:
            raise EmptyAudioError("The uploaded audio file is empty or too short to transcribe.")
        if len(audio_bytes) > MAX_AUDIO_BYTES:
            raise EmptyAudioError("The uploaded audio file exceeds the 15 MB size limit.")

        base_url, hf_token, api_key, timeout, _ = self._get_credentials()
        t0 = time.perf_counter()

        with httpx.Client(follow_redirects=True) as client:
            file_ref = self._upload_audio(
                client,
                base_url=base_url,
                hf_token=hf_token,
                api_key=api_key,
                audio_bytes=audio_bytes,
                filename=filename,
                timeout=timeout,
            )
            try:
                data = self._call_queue(
                    client,
                    base_url=base_url,
                    hf_token=hf_token,
                    api_key=api_key,
                    endpoint_name="transcribe",
                    data=[file_ref, api_key],
                    timeout=timeout,
                )
            except HFInferenceError as exc:
                if "no speech was detected" in str(exc).lower():
                    raise EmptyAudioError(str(exc)) from exc
                raise

        if not data or not isinstance(data[0], dict):
            raise HFInferenceError("Remote Space returned an unexpected transcription payload.")

        payload = data[0]
        full_text = (payload.get("text") or "").strip()
        if not full_text:
            raise EmptyAudioError(
                "No speech was detected in the recording. Please try speaking clearly and try again."
            )

        segments = [
            TranscriptionSegment(
                start=float(seg.get("start", 0.0)),
                end=float(seg.get("end", 0.0)),
                text=str(seg.get("text", "")),
            )
            for seg in (payload.get("segments") or [])
            if isinstance(seg, dict)
        ]
        logger.info(
            "Remote transcription completed in %.2fs (lang=%s, chars=%d)",
            time.perf_counter() - t0,
            payload.get("language"),
            len(full_text),
        )
        return TranscriptionResponse(
            text=full_text,
            language=payload.get("language"),
            language_probability=payload.get("language_probability"),
            duration=payload.get("duration"),
            segments=segments,
        )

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
            raise HFInferenceError("Cannot synthesize empty text.")
        if len(cleaned_text) > MAX_TEXT_CHARS:
            raise HFInferenceError(f"Text exceeds the maximum length of {MAX_TEXT_CHARS} characters.")

        settings = get_settings()
        canonical_map = {s.lower(): s.lower() for s in SUPPORTED_CUSTOM_VOICE_SPEAKERS}
        raw_speaker = (speaker or settings.tts_speaker or "ryan").strip().lower()
        chosen_speaker = canonical_map.get(raw_speaker)
        if chosen_speaker is None:
            raise HFInferenceError(
                f"Unsupported speaker '{speaker}'. Available speakers: {', '.join(SUPPORTED_CUSTOM_VOICE_SPEAKERS)}"
            )

        chosen_language = (language or settings.tts_language or "English").strip()
        chosen_instruct = (instruct if instruct is not None else settings.tts_instruct).strip()

        base_url, hf_token, api_key, timeout, _ = self._get_credentials()
        t0 = time.perf_counter()

        with httpx.Client(follow_redirects=True) as client:
            data = self._call_queue(
                client,
                base_url=base_url,
                hf_token=hf_token,
                api_key=api_key,
                endpoint_name="synthesize",
                data=[cleaned_text, chosen_speaker, chosen_language, chosen_instruct, api_key],
                timeout=timeout,
            )
            if not data or not isinstance(data[0], dict):
                raise HFInferenceError("Remote Space returned an unexpected synthesis payload.")

            file_info = data[0]
            dl_url = file_info.get("url")
            if not dl_url:
                remote_path = file_info.get("path", "")
                if not remote_path:
                    raise HFInferenceError("Remote Space returned no WAV file location.")
                dl_url = f"{base_url}/gradio_api/file={remote_path}"

            try:
                wav_res = client.get(
                    dl_url,
                    headers=self._auth_headers(hf_token),
                    timeout=min(timeout, 60.0),
                )
            except httpx.TimeoutException as exc:
                raise HFUnavailableError("Timed out downloading WAV audio from remote Space.") from exc
            except httpx.HTTPError as exc:
                raise HFUnavailableError(
                    f"Failed to download WAV audio: {self._sanitize(str(exc), hf_token, api_key)}"
                ) from exc

        if wav_res.status_code in (401, 403):
            raise HFAuthError(f"Hugging Face Space audio download rejected (HTTP {wav_res.status_code}).")
        if wav_res.status_code != 200:
            raise HFUnavailableError(f"Failed to download WAV audio (HTTP {wav_res.status_code}).")

        wav_bytes = wav_res.content
        if len(wav_bytes) <= 44 or wav_bytes[:4] != b"RIFF":
            raise HFInferenceError("Remote Space returned invalid or empty WAV audio data.")

        logger.info(
            "Remote TTS synthesis completed in %.2fs speaker=%s bytes=%d",
            time.perf_counter() - t0,
            chosen_speaker,
            len(wav_bytes),
        )
        return wav_bytes

    def health(self) -> Dict[str, Any]:
        """Query authenticated remote Space /health and map to ServiceHealth dicts."""
        try:
            base_url, hf_token, api_key, _, health_timeout = self._get_credentials()
        except HFConfigError as exc:
            err = {"status": "not_configured", "detail": str(exc), "loaded": False}
            return {"whisper": err, "tts": err}

        try:
            with httpx.Client(follow_redirects=True) as client:
                data = self._call_queue(
                    client,
                    base_url=base_url,
                    hf_token=hf_token,
                    api_key=api_key,
                    endpoint_name="health",
                    data=[api_key],
                    timeout=health_timeout,
                )
        except HFInferenceError as exc:
            status_label = "auth_error" if isinstance(exc, HFAuthError) else "error"
            detail = self._sanitize(str(exc), hf_token, api_key)
            err = {"status": status_label, "detail": detail, "loaded": False}
            return {"whisper": err, "tts": err}

        payload = data[0] if data and isinstance(data[0], dict) else {}
        w_info = payload.get("whisper") or {}
        t_info = payload.get("tts") or {}

        whisper_ready = bool(w_info.get("ready"))
        tts_ready = bool(t_info.get("ready"))
        return {
            "whisper": {
                "status": "ready" if whisper_ready else "error",
                "detail": (
                    f"Remote HF Space ({w_info.get('model', 'small')}, "
                    f"{w_info.get('device', 'cpu')}/{w_info.get('compute_type', 'int8')})"
                ),
                "loaded": whisper_ready,
            },
            "tts": {
                "status": "ready" if tts_ready else "error",
                "detail": (
                    f"Remote HF Space ({t_info.get('model', 'Qwen3-TTS')}, "
                    f"{t_info.get('dtype', 'bfloat16')}, {t_info.get('attn_implementation', 'sdpa')})"
                ),
                "loaded": tts_ready,
            },
        }


hf_inference_service = HFInferenceService()
