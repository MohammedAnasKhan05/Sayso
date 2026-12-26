"""Authentication and strict multi-user data isolation tests for Sayso."""

from datetime import datetime, timezone
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.models import Commitment, Conversation
from app.schemas import CommitmentCreate, ExtractedCommitmentFields, IntentType, ReasoningResult
from app.services import commitment_service
from app.services.conversation_service import pending_store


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
def client(test_db):
    def override_get_db():
        try:
            yield test_db
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    with patch("app.main.init_db"):
        with TestClient(app) as c:
            yield c
    app.dependency_overrides.clear()
    with pending_store._lock:
        pending_store._pending.clear()


def _register(client: TestClient, name: str, email: str, password: str = "securepass1"):
    res = client.post(
        "/api/auth/register",
        json={"name": name, "email": email, "password": password},
    )
    assert res.status_code == 201, res.text
    data = res.json()
    return data["user"], {"Authorization": f"Bearer {data['access_token']}"}


def test_protected_endpoints_reject_unauthenticated_requests(client):
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/commitments").status_code == 401
    assert client.get("/api/commitments/1").status_code == 401
    assert client.patch("/api/commitments/1", json={"title": "Nope"}).status_code == 401
    assert client.post("/api/commitments/1/complete").status_code == 401
    assert client.delete("/api/commitments/1").status_code == 401
    assert client.get("/api/conversations").status_code == 401
    assert client.post("/api/conversation", json={"message": "Hi"}).status_code == 401
    assert client.post(
        "/api/voice/transcribe",
        files={"file": ("clip.wav", b"RIFF" + b"\x00" * 200, "audio/wav")},
    ).status_code == 401
    assert client.post("/api/voice/speak", json={"text": "Hello"}).status_code == 401
    # Bad token also rejected
    assert client.get("/api/auth/me", headers={"Authorization": "Bearer invalid.jwt.token"}).status_code == 401


def test_register_login_and_validation(client):
    user_a, headers_a = _register(client, "Alice", "Alice@Example.com", "password123")
    assert user_a["email"] == "alice@example.com"

    # Duplicate email (case-insensitive)
    dup = client.post(
        "/api/auth/register",
        json={"name": "Alice Two", "email": "alice@example.com", "password": "password123"},
    )
    assert dup.status_code == 409

    # Bad email
    bad_email = client.post(
        "/api/auth/register",
        json={"name": "Bob", "email": "not-an-email", "password": "password123"},
    )
    assert bad_email.status_code == 400

    # Short password rejected by schema validation
    short_pw = client.post(
        "/api/auth/register",
        json={"name": "Bob", "email": "bob@example.com", "password": "123"},
    )
    assert short_pw.status_code in (400, 422)

    # Wrong password rejected
    bad_login = client.post(
        "/api/auth/login",
        json={"email": "alice@example.com", "password": "wrongpassword"},
    )
    assert bad_login.status_code == 401

    # Good login succeeds and /me returns Alice
    ok_login = client.post(
        "/api/auth/login",
        json={"email": "alice@example.com", "password": "password123"},
    )
    assert ok_login.status_code == 200
    assert ok_login.json()["user"]["id"] == user_a["id"]

    me = client.get("/api/auth/me", headers=headers_a)
    assert me.status_code == 200
    assert me.json()["email"] == "alice@example.com"


def test_strict_cross_user_isolation_for_commitments_and_conversations(client, test_db):
    user_a, headers_a = _register(client, "Alice", "alice@example.com")
    user_b, headers_b = _register(client, "Bob", "bob@example.com")

    # Alice creates a commitment directly
    c_alice = commitment_service.create_commitment(
        test_db,
        CommitmentCreate(
            title="Alice private task",
            description="Secret notes",
            deadline="2026-12-30",
            priority="high",
            status="pending",
        ),
        user_id=user_a["id"],
    )

    # Alice logs a conversation turn
    conv_turn = ReasoningResult(
        intent=IntentType.GENERAL_CONVERSATION,
        response_text="Hello Alice!",
        confirmation_state="none",
    )
    with patch("app.services.conversation_service.reasoning_service.analyze", return_value=conv_turn):
        client.post(
            "/api/conversation",
            headers=headers_a,
            json={"message": "Alice secret message", "session_id": "s1"},
        )

    # Alice sees her own data
    assert len(client.get("/api/commitments", headers=headers_a).json()) == 1
    assert len(client.get("/api/conversations", headers=headers_a).json()) == 1

    # Bob sees NONE of Alice's data via REST
    assert client.get("/api/commitments", headers=headers_b).json() == []
    assert client.get("/api/conversations", headers=headers_b).json() == []
    assert client.get(f"/api/commitments/{c_alice.id}", headers=headers_b).status_code == 404
    assert client.patch(
        f"/api/commitments/{c_alice.id}",
        headers=headers_b,
        json={"title": "Hijacked"},
    ).status_code == 404
    assert client.post(f"/api/commitments/{c_alice.id}/complete", headers=headers_b).status_code == 404
    assert client.delete(f"/api/commitments/{c_alice.id}", headers=headers_b).status_code == 404

    # Bob sees NONE of Alice's commitments via LIST_COMMITMENTS conversation
    list_turn = ReasoningResult(
        intent=IntentType.LIST_COMMITMENTS,
        response_text="Here are your commitments.",
        list_filter_status="all",
    )
    with patch("app.services.conversation_service.reasoning_service.analyze", return_value=list_turn):
        res_b = client.post(
            "/api/conversation",
            headers=headers_b,
            json={"message": "List my commitments", "session_id": "s1"},
        )
    assert res_b.status_code == 200
    assert res_b.json()["commitments"] == []

    # Alice's commitment remained completely untouched
    still_alice = client.get(f"/api/commitments/{c_alice.id}", headers=headers_a).json()
    assert still_alice["title"] == "Alice private task"
    assert still_alice["status"] == "pending"


def test_pending_confirmation_drafts_are_isolated_across_users(client):
    _, headers_a = _register(client, "Alice", "alice@example.com")
    _, headers_b = _register(client, "Bob", "bob@example.com")

    turn1 = ReasoningResult(
        intent=IntentType.CREATE_COMMITMENT,
        response_text="Should I save Alice confidential draft?",
        commitment_data=ExtractedCommitmentFields(
            title="Alice confidential draft",
            deadline="2026-12-30",
            priority="high",
        ),
        confirmation_state="awaiting_confirmation",
    )
    with patch("app.services.conversation_service.reasoning_service.analyze", return_value=turn1):
        r_a1 = client.post(
            "/api/conversation",
            headers=headers_a,
            json={"message": "Save Alice confidential draft by Dec 30", "session_id": "shared-session"},
        )
    assert r_a1.json()["requires_confirmation"] is True

    # Bob sends "Yes" on the exact same session_id — MUST NOT save Alice's draft!
    turn_confirm = ReasoningResult(
        intent=IntentType.CREATE_COMMITMENT,
        response_text="Confirmed!",
        confirmation_state="confirmed",
    )
    with patch("app.services.conversation_service.reasoning_service.analyze", return_value=turn_confirm):
        r_b = client.post(
            "/api/conversation",
            headers=headers_b,
            json={"message": "Yes please", "session_id": "shared-session"},
        )
    assert r_b.json()["action_executed"] is False
    assert client.get("/api/commitments", headers=headers_b).json() == []
    assert client.get("/api/commitments", headers=headers_a).json() == []

    # Alice can still confirm her own draft
    with patch("app.services.conversation_service.reasoning_service.analyze", return_value=turn_confirm):
        r_a2 = client.post(
            "/api/conversation",
            headers=headers_a,
            json={"message": "Yes please", "session_id": "shared-session"},
        )
    assert r_a2.json()["action_executed"] is True
    assert r_a2.json()["commitment"]["title"] == "Alice confidential draft"
    assert client.get("/api/commitments", headers=headers_b).json() == []


def test_legacy_null_user_rows_never_leak_to_new_users(client, test_db):
    now = datetime.now(timezone.utc)
    legacy_c = Commitment(
        user_id=None,
        title="Legacy unowned commitment",
        description="",
        deadline="2026-12-25",
        priority="medium",
        status="pending",
        created_at=now,
        updated_at=now,
    )
    legacy_conv = Conversation(
        user_id=None,
        user_message="Legacy private chat",
        assistant_message="Legacy assistant reply",
        intent="GENERAL_CONVERSATION",
        created_at=now,
    )
    test_db.add_all([legacy_c, legacy_conv])
    test_db.commit()

    _, headers_new = _register(client, "New User", "new@example.com")
    assert client.get("/api/commitments", headers=headers_new).json() == []
    assert client.get(f"/api/commitments/{legacy_c.id}", headers=headers_new).status_code == 404
    assert client.get("/api/conversations", headers=headers_new).json() == []
