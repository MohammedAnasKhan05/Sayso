"""Unit and integration tests for PromiseTracker backend REST API, MongoDB resilience, and guards."""

from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.models import User
from app.schemas import CommitmentCreate, ExtractedCommitmentFields, IntentType, ReasoningResult
from app.services import commitment_service
from app.services.auth_service import get_current_user, hash_password
from app.services.commitment_service import CommitmentDatabaseError
from app.services.conversation_service import pending_store
from app.services.reasoning_service import ReasoningServiceError
from app.services.tts_service import TTSServiceError


@pytest.fixture()
def test_db():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    Base.metadata.create_all(bind=engine)
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()
        Base.metadata.drop_all(bind=engine)


@pytest.fixture()
def test_user(test_db):
    user = User(
        name="Test User",
        email="tester@example.com",
        password_hash=hash_password("secret123"),
    )
    test_db.add(user)
    test_db.commit()
    test_db.refresh(user)
    return user


@pytest.fixture()
def client(test_db, test_user):
    def override_get_db():
        try:
            yield test_db
        finally:
            pass

    def override_get_current_user():
        return test_user

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = override_get_current_user
    pending_store.clear(f"u{test_user.id}:test-session")
    pending_store.clear(f"u{test_user.id}:default")
    with patch("app.main.init_db"):
        with TestClient(app) as c:
            yield c
    app.dependency_overrides.clear()
    pending_store.clear(f"u{test_user.id}:test-session")
    pending_store.clear(f"u{test_user.id}:default")


def test_health_endpoint_includes_mongodb(client):
    res = client.get("/api/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["database"]["status"] == "ready"
    assert "mongodb" in body
    assert "gemini" in body and "whisper" in body and "tts" in body


def test_commitments_crud_and_complete(client, test_db, test_user):
    created = commitment_service.create_commitment(
        test_db,
        CommitmentCreate(
            title="Send Q4 report",
            description="Email PDF to manager",
            deadline="2026-12-28",
            priority="high",
            status="pending",
        ),
        user_id=test_user.id,
    )

    assert len(client.get("/api/commitments").json()) == 1
    assert client.get(f"/api/commitments/{created.id}").json()["priority"] == "high"

    res = client.patch(f"/api/commitments/{created.id}", json={"priority": "medium", "title": "Send Q4 deck"})
    assert res.status_code == 200
    assert res.json()["title"] == "Send Q4 deck"

    res = client.post(f"/api/commitments/{created.id}/complete")
    assert res.status_code == 200
    assert res.json()["status"] == "completed"
    assert len(client.get("/api/commitments?status=completed").json()) == 1

    res = client.delete(f"/api/commitments/{created.id}")
    assert res.status_code == 200
    assert res.json()["deleted"] is True
    assert client.get(f"/api/commitments/{created.id}").status_code == 404


def test_create_guard_blocks_premature_save_even_if_llm_says_confirmed(client):
    turn1 = ReasoningResult(
        intent=IntentType.CREATE_COMMITMENT,
        response_text="Got it, I will save submitting the project report by Friday.",
        commitment_data=ExtractedCommitmentFields(
            title="Submit project report",
            description="",
            deadline="2026-12-25",
            priority="medium",
            status="pending",
        ),
        needs_clarification=False,
        confirmation_state="confirmed",
    )
    with patch("app.services.conversation_service.reasoning_service.analyze", return_value=turn1):
        res1 = client.post(
            "/api/conversation",
            json={"message": "I need to submit my project report by Friday.", "session_id": "test-session"},
        )
    body1 = res1.json()
    assert body1["action_executed"] is False
    assert body1["requires_confirmation"] is True
    assert body1["pending_action"]["presented_for_confirmation"] is True
    assert len(client.get("/api/commitments").json()) == 0

    turn2 = ReasoningResult(
        intent=IntentType.CREATE_COMMITMENT,
        response_text="Saved! I added Submit project report for Friday.",
        needs_clarification=False,
        confirmation_state="confirmed",
    )
    with patch("app.services.conversation_service.reasoning_service.analyze", return_value=turn2):
        res2 = client.post(
            "/api/conversation",
            json={"message": "Yes, please.", "session_id": "test-session"},
        )
    body2 = res2.json()
    assert body2["action_executed"] is True
    assert body2["action_type"] == "created"
    assert body2["commitment"]["title"] == "Submit project report"
    assert len(client.get("/api/commitments").json()) == 1


def test_user_says_no_to_confirmation(client):
    turn1 = ReasoningResult(
        intent=IntentType.CREATE_COMMITMENT,
        response_text="Should I save Call vendor on Friday?",
        commitment_data=ExtractedCommitmentFields(title="Call vendor", deadline="2026-12-25", priority="medium"),
        confirmation_state="awaiting_confirmation",
    )
    with patch("app.services.conversation_service.reasoning_service.analyze", return_value=turn1):
        client.post("/api/conversation", json={"message": "Call vendor Friday", "session_id": "test-session"})

    turn2 = ReasoningResult(
        intent=IntentType.CREATE_COMMITMENT,
        response_text="Okay, cancelled. Nothing was saved.",
        confirmation_state="cancelled",
    )
    with patch("app.services.conversation_service.reasoning_service.analyze", return_value=turn2):
        res2 = client.post("/api/conversation", json={"message": "No, cancel it", "session_id": "test-session"})

    assert res2.json()["action_executed"] is False
    assert res2.json()["pending_action"] is None
    assert len(client.get("/api/commitments").json()) == 0


def test_user_changes_deadline_mid_confirmation(client):
    turn1 = ReasoningResult(
        intent=IntentType.CREATE_COMMITMENT,
        response_text="Should I save Submit report for Friday?",
        commitment_data=ExtractedCommitmentFields(title="Submit report", deadline="2026-12-25", priority="medium"),
        confirmation_state="awaiting_confirmation",
    )
    with patch("app.services.conversation_service.reasoning_service.analyze", return_value=turn1):
        client.post("/api/conversation", json={"message": "Submit report by Friday", "session_id": "test-session"})

    turn2 = ReasoningResult(
        intent=IntentType.CREATE_COMMITMENT,
        response_text="Updated to Monday, December 28. Should I save this commitment?",
        commitment_data=ExtractedCommitmentFields(deadline="2026-12-28"),
        confirmation_state="awaiting_confirmation",
    )
    with patch("app.services.conversation_service.reasoning_service.analyze", return_value=turn2):
        res2 = client.post("/api/conversation", json={"message": "Change it to Monday", "session_id": "test-session"})
    assert res2.json()["action_executed"] is False
    assert res2.json()["requires_confirmation"] is True
    assert res2.json()["pending_action"]["commitment"]["deadline"] == "2026-12-28"
    assert res2.json()["pending_action"]["commitment"]["title"] == "Submit report"

    turn3 = ReasoningResult(
        intent=IntentType.CREATE_COMMITMENT,
        response_text="Saved!",
        confirmation_state="confirmed",
    )
    with patch("app.services.conversation_service.reasoning_service.analyze", return_value=turn3):
        res3 = client.post("/api/conversation", json={"message": "Yes", "session_id": "test-session"})
    assert res3.json()["action_executed"] is True
    assert res3.json()["commitment"]["deadline"] == "2026-12-28"


def test_list_and_complete_via_conversation(client, test_db, test_user):
    created = commitment_service.create_commitment(
        test_db,
        CommitmentCreate(title="Review PR", deadline="2026-12-26", priority="high", status="pending"),
        user_id=test_user.id,
    )
    list_turn = ReasoningResult(
        intent=IntentType.LIST_COMMITMENTS,
        response_text="Here are your commitments.",
        list_filter_status="pending",
    )
    with patch("app.services.conversation_service.reasoning_service.analyze", return_value=list_turn):
        res = client.post("/api/conversation", json={"message": "List my commitments", "session_id": "test-session"})
    assert res.json()["action_executed"] is True
    assert len(res.json()["commitments"]) == 1
    assert "Review PR" in res.json()["response_text"]

    complete_turn = ReasoningResult(
        intent=IntentType.COMPLETE_COMMITMENT,
        response_text="Marked Review PR as completed.",
        target_commitment_id=created.id,
    )
    with patch("app.services.conversation_service.reasoning_service.analyze", return_value=complete_turn):
        res2 = client.post("/api/conversation", json={"message": "Mark Review PR done", "session_id": "test-session"})
    assert res2.json()["action_executed"] is True
    assert res2.json()["commitment"]["status"] == "completed"


def test_db_failure_does_not_pretend_success(client):
    turn1 = ReasoningResult(
        intent=IntentType.CREATE_COMMITMENT,
        response_text="Should I save this commitment?",
        commitment_data=ExtractedCommitmentFields(title="Backup server", deadline="2026-12-29", priority="high"),
        confirmation_state="awaiting_confirmation",
    )
    with patch("app.services.conversation_service.reasoning_service.analyze", return_value=turn1):
        client.post("/api/conversation", json={"message": "Backup server on Dec 29", "session_id": "test-session"})

    turn2 = ReasoningResult(
        intent=IntentType.CREATE_COMMITMENT,
        response_text="Saved!",
        confirmation_state="confirmed",
    )
    with (
        patch("app.services.conversation_service.reasoning_service.analyze", return_value=turn2),
        patch(
            "app.services.conversation_service.commitment_service.create_commitment",
            side_effect=CommitmentDatabaseError("Disk full"),
        ),
    ):
        r2 = client.post("/api/conversation", json={"message": "Yes", "session_id": "test-session"})

    body = r2.json()
    assert body["action_executed"] is False
    assert body["error"] == "Disk full"
    assert "nothing was saved" in body["response_text"].lower()


def test_missing_gemini_key_handled_honestly(client):
    with patch(
        "app.services.conversation_service.reasoning_service.analyze",
        side_effect=ReasoningServiceError("GEMINI_API_KEY is not configured."),
    ):
        res = client.post("/api/conversation", json={"message": "Hello", "session_id": "test-session"})
    assert res.status_code == 200
    assert res.json()["error"] is not None
    assert "GEMINI_API_KEY" in res.json()["error"]


def test_mongodb_failure_does_not_crash_conversation_or_sqlite(client):
    turn1 = ReasoningResult(
        intent=IntentType.GENERAL_CONVERSATION,
        response_text="Hello! Still working.",
        confirmation_state="none",
    )
    with (
        patch("app.services.conversation_service.reasoning_service.analyze", return_value=turn1),
        patch(
            "app.services.conversation_service.mongodb_service.log_conversation_turn",
            new=AsyncMock(side_effect=RuntimeError("Atlas unreachable")),
        ),
        patch(
            "app.services.conversation_service.mongodb_service.upsert_agent_context",
            new=AsyncMock(side_effect=RuntimeError("Atlas unreachable")),
        ),
    ):
        res = client.post("/api/conversation", json={"message": "Hi", "session_id": "test-session"})

    assert res.status_code == 200
    assert res.json()["response_text"] == "Hello! Still working."
    assert len(client.get("/api/conversations").json()) == 1


def test_tts_failure_returns_503(client):
    with patch(
        "app.routers.voice.tts_service.synthesize_wav",
        side_effect=TTSServiceError("CUDA out of memory"),
    ):
        res = client.post("/api/voice/speak", json={"text": "Hello"})
    assert res.status_code == 503
    assert "CUDA out of memory" in res.json()["detail"]


def test_tts_speaker_validation_accepts_all_nine_and_rejects_invalid(client):
    valid_speakers = [
        "Vivian", "Serena", "Uncle_Fu", "Dylan", "Eric",
        "Ryan", "Aiden", "Ono_Anna", "Sohee",
    ]
    with patch("app.routers.voice.tts_service.synthesize_wav", return_value=b"RIFF0000WAVE") as mocked:
        for speaker in valid_speakers:
            res = client.post("/api/voice/speak", json={"text": "Hello", "speaker": speaker})
            assert res.status_code == 200, f"Expected 200 for {speaker}, got {res.status_code}"
            assert mocked.call_args.kwargs["speaker"] == speaker

    bad = client.post("/api/voice/speak", json={"text": "Hello", "speaker": "UnknownVoice"})
    assert bad.status_code == 422


def test_tts_busy_and_unexpected_error_keep_api_alive(client):
    from app.services.tts_service import TTSBusyError

    with patch("app.routers.voice.tts_service.synthesize_wav", side_effect=TTSBusyError("Busy")):
        r1 = client.post("/api/voice/speak", json={"text": "Hello"})
    assert r1.status_code == 503
    assert r1.headers.get("retry-after") == "5"

    with patch("app.routers.voice.tts_service.synthesize_wav", side_effect=RuntimeError("boom")):
        r2 = client.post("/api/voice/speak", json={"text": "Hello"})
    assert r2.status_code == 503

    # Health & commitments remain completely responsive after TTS failures
    assert client.get("/api/health").status_code == 200
    assert client.get("/api/commitments").status_code == 200


def test_tts_concurrent_load_initializes_once():
    import threading
    import time
    from app.services.tts_service import TTSService

    svc = TTSService()
    calls = {"count": 0}
    counter_lock = threading.Lock()

    class FakeModel:
        @staticmethod
        def from_pretrained(*args, **kwargs):
            with counter_lock:
                calls["count"] += 1
            time.sleep(0.05)
            return FakeModel()

        def get_supported_speakers(self):
            return ["ryan"]

        def get_supported_languages(self):
            return ["english"]

    with patch.dict("sys.modules", {"qwen_tts": type("M", (), {"Qwen3TTSModel": FakeModel})}):
        with patch("app.services.tts_service._resolve_model_source", return_value="fake-local"):
            threads = [threading.Thread(target=svc.load_model) for _ in range(5)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()

    assert calls["count"] == 1
    assert svc.is_loaded is True


def test_empty_audio_transcribe_handled_gracefully(client):
    res = client.post(
        "/api/voice/transcribe",
        files={"file": ("empty.webm", b"tiny", "audio/webm")},
    )
    assert res.status_code == 422
    assert "empty" in res.json()["detail"].lower()


def test_corrupt_webm_audio_returns_422_and_detects_magic_bytes(client):
    from app.services.speech_service import SpeechService

    assert SpeechService._detect_suffix(b"RIFF\x00\x00\x00\x00WAVEfmt ", "recording.webm") == ".wav"
    assert SpeechService._detect_suffix(b"\x1a\x45\xdf\xa3" + b"\x00" * 12, "audio.bin") == ".webm"
    assert SpeechService._detect_suffix(b"OggS" + b"\x00" * 12, "recording.webm") == ".ogg"
    assert SpeechService._detect_suffix(b"\x00\x00\x00\x1cftypM4A ", "recording.webm") == ".m4a"

    fake_model = type(
        "FakeWhisper",
        (),
        {
            "transcribe": lambda *args, **kwargs: (_ for _ in ()).throw(
                RuntimeError("[Errno 1094995529] Invalid data found when processing input: 'tmp.webm'")
            )
        },
    )()
    with patch("app.services.speech_service.speech_service._model", fake_model):
        res = client.post(
            "/api/voice/transcribe",
            files={"file": ("bad.webm", b"not-a-valid-webm-container" * 20, "audio/webm")},
        )
    assert res.status_code == 422
    assert "could not be decoded" in res.json()["detail"].lower()


def test_clarification_then_confirmation_flow(client):
    turn1 = ReasoningResult(
        intent=IntentType.CREATE_COMMITMENT,
        response_text="When is the invoice due? You can also say no deadline.",
        commitment_data=ExtractedCommitmentFields(title="Send invoice to client"),
        missing_fields=["deadline"],
        needs_clarification=True,
        confirmation_state="none",
    )
    with patch("app.services.conversation_service.reasoning_service.analyze", return_value=turn1):
        r1 = client.post(
            "/api/conversation",
            json={"message": "I promised to send the invoice to the client", "session_id": "test-session"},
        )
    assert r1.json()["needs_clarification"] is True
    assert r1.json()["pending_action"]["presented_for_confirmation"] is False

    turn2 = ReasoningResult(
        intent=IntentType.CREATE_COMMITMENT,
        response_text="Friday works. Should I save Send invoice to client for December 25?",
        commitment_data=ExtractedCommitmentFields(deadline="2026-12-25", priority="medium"),
        needs_clarification=False,
        confirmation_state="confirmed",
    )
    with patch("app.services.conversation_service.reasoning_service.analyze", return_value=turn2):
        r2 = client.post("/api/conversation", json={"message": "This Friday", "session_id": "test-session"})
    assert r2.json()["action_executed"] is False
    assert r2.json()["requires_confirmation"] is True

    turn3 = ReasoningResult(
        intent=IntentType.CREATE_COMMITMENT,
        response_text="Done, I saved that commitment.",
        confirmation_state="confirmed",
    )
    with patch("app.services.conversation_service.reasoning_service.analyze", return_value=turn3):
        r3 = client.post("/api/conversation", json={"message": "Yes please", "session_id": "test-session"})
    assert r3.json()["action_executed"] is True
    saved = client.get("/api/commitments").json()
    assert len(saved) == 1
    assert saved[0]["deadline"] == "2026-12-25"
