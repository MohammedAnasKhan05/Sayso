"""Mocked unit & router contract tests for remote Hugging Face Space inference client."""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import httpx
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.schemas import TranscriptionResponse
from app.services.auth_service import get_current_user
from app.services.hf_inference_service import (
    HFAuthError,
    HFConfigError,
    HFInferenceError,
    HFInferenceService,
    HFQuotaExceededError,
    HFUnavailableError,
)
from app.services.speech_service import EmptyAudioError

FAKE_SPACE_URL = "https://example-user-sayso-inference.hf.space"
FAKE_HF_TOKEN = "hf_secret_test_token_12345"
FAKE_API_KEY = "inf_secret_test_key_67890"
FAKE_WAV = b"RIFF" + b"\x00" * 128


def _make_settings(**overrides):
    defaults = {
        "inference_mode": "remote",
        "use_remote_inference": True,
        "hf_space_url": FAKE_SPACE_URL,
        "hf_token": FAKE_HF_TOKEN,
        "inference_api_key": FAKE_API_KEY,
        "hf_request_timeout_seconds": 30.0,
        "hf_health_timeout_seconds": 5.0,
        "tts_speaker": "Ryan",
        "tts_language": "English",
        "tts_instruct": "Speak clearly.",
    }
    defaults.update(overrides)
    return SimpleNamespace(**defaults)


def _mock_stream_response(status_code: int, events: list[dict]):
    resp = MagicMock()
    resp.status_code = status_code
    lines = [f"data: {json.dumps(ev)}" for ev in events]
    resp.iter_lines.return_value = iter(lines)
    ctx = MagicMock()
    ctx.__enter__.return_value = resp
    ctx.__exit__.return_value = False
    return ctx


def _build_mock_client(
    *,
    config_status: int = 200,
    upload_status: int = 200,
    join_status: int = 200,
    stream_events: list[dict] | None = None,
    wav_status: int = 200,
    wav_content: bytes = FAKE_WAV,
):
    client = MagicMock()

    def _get(url, headers=None, timeout=None):
        r = MagicMock()
        if url.endswith("/config"):
            r.status_code = config_status
            r.json.return_value = {
                "dependencies": [
                    {"id": 0, "api_name": "transcribe"},
                    {"id": 1, "api_name": "synthesize"},
                    {"id": 2, "api_name": "health"},
                ]
            }
            return r
        # WAV download
        r.status_code = wav_status
        r.content = wav_content
        r.text = ""
        return r

    def _post(url, headers=None, files=None, json=None, timeout=None):
        r = MagicMock()
        if url.endswith("/gradio_api/upload"):
            r.status_code = upload_status
            r.json.return_value = ["/tmp/gradio/uploaded.wav"]
            r.text = ""
            return r
        r.status_code = join_status
        r.text = ""
        return r

    client.get.side_effect = _get
    client.post.side_effect = _post
    client.stream.return_value = _mock_stream_response(200, stream_events or [])
    client.__enter__.return_value = client
    client.__exit__.return_value = False
    return client


def test_missing_credentials_raise_config_error():
    svc = HFInferenceService()
    with patch("app.services.hf_inference_service.get_settings", return_value=_make_settings(hf_token="")):
        with pytest.raises(HFConfigError, match="HF_TOKEN"):
            svc._get_credentials()

    with patch("app.services.hf_inference_service.get_settings", return_value=_make_settings(inference_api_key="")):
        with pytest.raises(HFConfigError, match="INFERENCE_API_KEY"):
            svc._get_credentials()


def test_auth_failure_and_secret_redaction():
    svc = HFInferenceService()
    client = _build_mock_client(config_status=401)
    with (
        patch("app.services.hf_inference_service.get_settings", return_value=_make_settings()),
        patch("app.services.hf_inference_service.httpx.Client", return_value=client),
    ):
        with pytest.raises(HFAuthError, match="401") as exc_info:
            svc.synthesize_wav("Hello", speaker="ryan")
    assert FAKE_HF_TOKEN not in str(exc_info.value)
    assert FAKE_API_KEY not in str(exc_info.value)

    # Space-level Unauthorized error redacts secrets
    client2 = _build_mock_client(
        stream_events=[
            {
                "msg": "process_completed",
                "success": False,
                "output": {"error": f"Unauthorized: bad {FAKE_API_KEY} and {FAKE_HF_TOKEN}"},
            }
        ]
    )
    with (
        patch("app.services.hf_inference_service.get_settings", return_value=_make_settings()),
        patch("app.services.hf_inference_service.httpx.Client", return_value=client2),
    ):
        with pytest.raises(HFAuthError) as exc_info2:
            svc.synthesize_wav("Hello", speaker="ryan")
    assert FAKE_HF_TOKEN not in str(exc_info2.value)
    assert FAKE_API_KEY not in str(exc_info2.value)


def test_quota_and_unavailable_errors():
    svc = HFInferenceService()
    quota_client = _build_mock_client(
        stream_events=[
            {
                "msg": "process_completed",
                "success": False,
                "output": {"error": "You have exceeded your ZeroGPU quota"},
            }
        ]
    )
    with (
        patch("app.services.hf_inference_service.get_settings", return_value=_make_settings()),
        patch("app.services.hf_inference_service.httpx.Client", return_value=quota_client),
    ):
        with pytest.raises(HFQuotaExceededError):
            svc.synthesize_wav("Hello", speaker="ryan")

    sleeping_client = _build_mock_client(config_status=503)
    with (
        patch("app.services.hf_inference_service.get_settings", return_value=_make_settings()),
        patch("app.services.hf_inference_service.httpx.Client", return_value=sleeping_client),
    ):
        with pytest.raises(HFUnavailableError):
            svc.synthesize_wav("Hello", speaker="ryan")

    timeout_client = MagicMock()
    timeout_client.post.side_effect = httpx.ReadTimeout("timed out")
    timeout_client.get.side_effect = httpx.ReadTimeout("timed out")
    timeout_client.__enter__.return_value = timeout_client
    timeout_client.__exit__.return_value = False
    with (
        patch("app.services.hf_inference_service.get_settings", return_value=_make_settings()),
        patch("app.services.hf_inference_service.httpx.Client", return_value=timeout_client),
    ):
        with pytest.raises(HFUnavailableError):
            svc.transcribe_bytes(b"RIFF" + b"\x00" * 512, "clip.wav")


def test_transcribe_success_sends_auth_header_and_maps_schema():
    svc = HFInferenceService()
    client = _build_mock_client(
        stream_events=[
            {
                "msg": "process_completed",
                "success": True,
                "output": {
                    "data": [
                        {
                            "text": "Submit my report on Friday.",
                            "language": "en",
                            "language_probability": 0.99,
                            "duration": 2.1,
                            "segments": [{"start": 0.0, "end": 2.1, "text": "Submit my report on Friday."}],
                        }
                    ]
                },
            }
        ]
    )
    with (
        patch("app.services.hf_inference_service.get_settings", return_value=_make_settings()),
        patch("app.services.hf_inference_service.httpx.Client", return_value=client),
    ):
        res = svc.transcribe_bytes(b"RIFF" + b"\x00" * 512, "clip.wav")

    assert isinstance(res, TranscriptionResponse)
    assert res.text == "Submit my report on Friday."
    assert res.language == "en"
    assert len(res.segments) == 1
    # Verify X-HF-Authorization header sent on config and upload calls
    for call in client.get.call_args_list:
        assert call.kwargs["headers"]["X-HF-Authorization"] == f"Bearer {FAKE_HF_TOKEN}"
    for call in client.post.call_args_list:
        assert call.kwargs["headers"]["X-HF-Authorization"] == f"Bearer {FAKE_HF_TOKEN}"


def test_transcribe_empty_audio_and_no_speech():
    svc = HFInferenceService()
    with pytest.raises(EmptyAudioError):
        svc.transcribe_bytes(b"short", "tiny.wav")

    no_speech_client = _build_mock_client(
        stream_events=[
            {
                "msg": "process_completed",
                "success": False,
                "output": {"error": "No speech was detected in the recording."},
            }
        ]
    )
    with (
        patch("app.services.hf_inference_service.get_settings", return_value=_make_settings()),
        patch("app.services.hf_inference_service.httpx.Client", return_value=no_speech_client),
    ):
        with pytest.raises(EmptyAudioError):
            svc.transcribe_bytes(b"RIFF" + b"\x00" * 512, "silence.wav")


def test_synthesize_wav_normalizes_speaker_and_rejects_bad_audio():
    svc = HFInferenceService()
    with pytest.raises(HFInferenceError, match="Unsupported speaker"):
        svc.synthesize_wav("Hello", speaker="NotARealSpeaker")

    client = _build_mock_client(
        stream_events=[
            {
                "msg": "process_completed",
                "success": True,
                "output": {
                    "data": [
                        {"path": "/tmp/sayso_test.wav", "url": f"{FAKE_SPACE_URL}/gradio_api/file=/tmp/sayso_test.wav"},
                        {"speaker": "ryan", "sample_rate": 24000},
                    ]
                },
            }
        ],
        wav_content=FAKE_WAV,
    )
    with (
        patch("app.services.hf_inference_service.get_settings", return_value=_make_settings()),
        patch("app.services.hf_inference_service.httpx.Client", return_value=client),
    ):
        wav = svc.synthesize_wav("Hello Sayso", speaker="Ryan")
    assert wav == FAKE_WAV
    join_payload = client.post.call_args.kwargs["json"]
    assert join_payload["data"][1] == "ryan"

    # Reject non-WAV corrupt bytes honestly
    bad_wav_client = _build_mock_client(
        stream_events=[
            {
                "msg": "process_completed",
                "success": True,
                "output": {"data": [{"path": "/tmp/bad.wav"}, {}]},
            }
        ],
        wav_content=b"not-a-wav-file" * 10,
    )
    with (
        patch("app.services.hf_inference_service.get_settings", return_value=_make_settings()),
        patch("app.services.hf_inference_service.httpx.Client", return_value=bad_wav_client),
    ):
        with pytest.raises(HFInferenceError, match="invalid or empty WAV"):
            svc.synthesize_wav("Hello Sayso", speaker="ryan")


def test_health_maps_remote_readiness_and_auth_error():
    svc = HFInferenceService()
    client = _build_mock_client(
        stream_events=[
            {
                "msg": "process_completed",
                "success": True,
                "output": {
                    "data": [
                        {
                            "status": "ok",
                            "whisper": {"ready": True, "model": "small", "device": "cpu", "compute_type": "int8"},
                            "tts": {"ready": True, "model": "Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice", "dtype": "bfloat16", "attn_implementation": "sdpa"},
                        }
                    ]
                },
            }
        ]
    )
    with (
        patch("app.services.hf_inference_service.get_settings", return_value=_make_settings()),
        patch("app.services.hf_inference_service.httpx.Client", return_value=client),
    ):
        h = svc.health()
    assert h["whisper"]["status"] == "ready"
    assert h["tts"]["status"] == "ready"
    assert h["whisper"]["loaded"] is True
    assert h["tts"]["loaded"] is True
    assert FAKE_HF_TOKEN not in str(h)
    assert FAKE_API_KEY not in str(h)


def test_fastapi_routes_use_remote_service_without_loading_local_models():
    remote_settings = _make_settings(
        app_name="Sayso",
        app_timezone="Asia/Kolkata",
        mongodb_configured=False,
        gemini_configured=True,
        gemini_model="gemini-3.5-flash-lite",
        whisper_preload_on_startup=True,
        tts_preload_on_startup=True,
    )
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
        id=1, name="Test User", email="test@example.com"
    )
    try:
        with (
            patch("app.main.init_db"),
            patch("app.main.get_settings", return_value=remote_settings),
            patch("app.routers.voice.get_settings", return_value=remote_settings),
            patch("app.routers.health.get_settings", return_value=remote_settings),
            patch("app.main.speech_service.load_model") as local_w_load,
            patch("app.main.tts_service.load_model") as local_t_load,
            patch("app.routers.voice.speech_service.transcribe_bytes") as local_w_run,
            patch("app.routers.voice.tts_service.synthesize_wav") as local_t_run,
            patch(
                "app.routers.voice.hf_inference_service.transcribe_bytes",
                return_value=TranscriptionResponse(text="Call Alex Friday", language="en", segments=[]),
            ) as remote_tr,
            patch("app.routers.voice.hf_inference_service.synthesize_wav", return_value=FAKE_WAV) as remote_sy,
            patch(
                "app.routers.health.hf_inference_service.health",
                return_value={
                    "whisper": {"status": "ready", "detail": "Remote HF Space", "loaded": True},
                    "tts": {"status": "ready", "detail": "Remote HF Space", "loaded": True},
                },
            ),
        ):
            with TestClient(app) as client:
                assert local_w_load.call_count == 0
                assert local_t_load.call_count == 0

                tr = client.post(
                    "/api/voice/transcribe",
                    files={"file": ("clip.wav", b"RIFF" + b"\x00" * 512, "audio/wav")},
                )
                assert tr.status_code == 200
                assert tr.json()["text"] == "Call Alex Friday"
                assert remote_tr.call_count == 1
                assert local_w_run.call_count == 0

                sp = client.post("/api/voice/speak", json={"text": "Saved!", "speaker": "Ryan"})
                assert sp.status_code == 200
                assert sp.headers["content-type"] == "audio/wav"
                assert sp.content == FAKE_WAV
                assert remote_sy.call_count == 1
                assert local_t_run.call_count == 0

                hl = client.get("/api/health")
                assert hl.status_code == 200
                assert hl.json()["whisper"]["status"] == "ready"
                assert hl.json()["tts"]["status"] == "ready"

                # Quota exhaustion returns 503 with Retry-After
                remote_sy.side_effect = HFQuotaExceededError("Quota exceeded")
                sp_q = client.post("/api/voice/speak", json={"text": "Again", "speaker": "Ryan"})
                assert sp_q.status_code == 503
                assert sp_q.headers.get("retry-after") == "5"
    finally:
        app.dependency_overrides.clear()
