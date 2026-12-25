"""Asynchronous MongoDB Atlas service using the official PyMongo AsyncMongoClient.

Database: promisetracker
Collections:
  - conversations: full multi-turn conversation logs referencing SQLite commitment IDs.
  - agent_context: per-session agent state, extracted commitment draft, and confirmation flags.

Important guarantees:
  - Reads MONGODB_URI from environment variables (never hardcoded or logged).
  - Singleton client reused across requests.
  - Indexes on session_id and created_at.
  - Fails gracefully when MongoDB is unconfigured or unavailable so SQLite/REST endpoints keep working.
  - Never stores raw audio recordings or duplicates full SQLite commitment records.
  - Never bypasses the backend SQLite confirmation guard.
"""

import logging
import threading
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from pymongo import ASCENDING, DESCENDING, AsyncMongoClient
from pymongo.errors import PyMongoError

from app.config import get_settings
from app.schemas import PendingAction

logger = logging.getLogger(__name__)


class MongoDBService:
    """Singleton wrapper around pymongo.AsyncMongoClient."""

    def __init__(self) -> None:
        self._client: Optional[AsyncMongoClient] = None
        self._db = None
        self._indexes_created: bool = False
        self._last_error: Optional[str] = None
        self._configured_uri: Optional[str] = None
        self._init_lock = threading.Lock()

    @property
    def is_connected(self) -> bool:
        return self._client is not None and self._db is not None and self._last_error is None

    def _get_db_sync(self):
        """Return (client, db) creating the singleton AsyncMongoClient lazily."""
        settings = get_settings()
        if not settings.mongodb_configured:
            return None, None

        with self._init_lock:
            resolved_uri = settings.resolved_mongodb_uri
            if self._client is None or self._configured_uri != resolved_uri:
                self._client = AsyncMongoClient(
                    resolved_uri,
                    serverSelectionTimeoutMS=5000,
                    connectTimeoutMS=5000,
                    socketTimeoutMS=10000,
                )
                self._db = self._client[settings.mongodb_db_name]
                self._indexes_created = False
                self._configured_uri = resolved_uri
            return self._client, self._db

    async def connect_and_ensure_indexes(self) -> bool:
        """Verify connectivity and create required indexes once."""
        settings = get_settings()
        if not settings.mongodb_configured:
            self._last_error = None
            return False

        try:
            client, db = self._get_db_sync()
            if client is None or db is None:
                return False

            await client.admin.command("ping")
            if not self._indexes_created:
                conversations = db["conversations"]
                await conversations.create_index([("session_id", ASCENDING)], name="idx_conv_session_id")
                await conversations.create_index([("created_at", DESCENDING)], name="idx_conv_created_at")

                agent_context = db["agent_context"]
                await agent_context.create_index(
                    [("session_id", ASCENDING)],
                    unique=True,
                    name="idx_ctx_session_id_unique",
                )
                await agent_context.create_index([("updated_at", DESCENDING)], name="idx_ctx_updated_at")
                self._indexes_created = True

            self._last_error = None
            logger.info("MongoDB connected and indexes ensured (db=%s).", settings.mongodb_db_name)
            return True
        except Exception as exc:
            # Never log raw URI or credentials
            self._last_error = f"{type(exc).__name__}: {self._sanitize_error(str(exc))}"
            logger.warning("MongoDB unavailable: %s", self._last_error)
            return False

    async def close(self) -> None:
        """Close the singleton AsyncMongoClient cleanly on app shutdown."""
        if self._client is not None:
            try:
                await self._client.close()
            except Exception as exc:
                logger.warning("Error closing MongoDB client: %s", type(exc).__name__)
            finally:
                self._client = None
                self._db = None
                self._indexes_created = False

    def _sanitize_error(self, message: str) -> str:
        """Redact MONGODB_URI and credentials if ever echoed in a driver exception."""
        settings = get_settings()
        for secret in (
            settings.mongodb_uri,
            settings.resolved_mongodb_uri,
            settings.mongodb_password,
            settings.mongodb_username,
        ):
            val = (secret or "").strip()
            if val and val in message:
                message = message.replace(val, "<redacted>")
        return message

    async def log_conversation_turn(
        self,
        *,
        session_id: str,
        user_message: str,
        assistant_message: str,
        detected_intent: str,
        related_commitment_ids: Optional[List[int]] = None,
        conversation_status: str = "active",
        user_id: Optional[str] = None,
        sqlite_conversation_id: Optional[int] = None,
    ) -> bool:
        """Record a conversation exchange in MongoDB `conversations` collection.

        Only stores SQLite commitment ID references—never raw audio or full commitment duplicates.
        """
        settings = get_settings()
        if not settings.mongodb_configured:
            return False

        try:
            if not self._indexes_created:
                ok = await self.connect_and_ensure_indexes()
                if not ok:
                    return False

            _, db = self._get_db_sync()
            if db is None:
                return False

            now = datetime.now(timezone.utc)
            doc: Dict[str, Any] = {
                "session_id": session_id,
                "user_id": user_id,
                "sqlite_conversation_id": sqlite_conversation_id,
                "user_message": user_message,
                "assistant_message": assistant_message,
                "messages": [
                    {"role": "user", "content": user_message, "timestamp": now},
                    {"role": "assistant", "content": assistant_message, "timestamp": now},
                ],
                "detected_intent": detected_intent,
                "related_commitment_ids": [int(cid) for cid in (related_commitment_ids or [])],
                "conversation_status": conversation_status,
                "created_at": now,
                "updated_at": now,
            }
            await db["conversations"].insert_one(doc)
            self._last_error = None
            return True
        except PyMongoError as exc:
            self._last_error = f"{type(exc).__name__}: {self._sanitize_error(str(exc))}"
            logger.warning("Failed to log conversation turn to MongoDB: %s", self._last_error)
            return False
        except Exception as exc:
            self._last_error = f"{type(exc).__name__}: {self._sanitize_error(str(exc))}"
            logger.warning("Unexpected error logging conversation to MongoDB: %s", self._last_error)
            return False

    async def upsert_agent_context(
        self,
        *,
        session_id: str,
        current_intent: str,
        pending_action: Optional[PendingAction],
        conversation_context: Optional[Dict[str, Any]] = None,
    ) -> bool:
        """Persist per-session agent reasoning & confirmation state in `agent_context`."""
        settings = get_settings()
        if not settings.mongodb_configured:
            return False

        try:
            if not self._indexes_created:
                ok = await self.connect_and_ensure_indexes()
                if not ok:
                    return False

            _, db = self._get_db_sync()
            if db is None:
                return False

            now = datetime.now(timezone.utc)
            extracted = (
                pending_action.commitment.model_dump(exclude_none=False)
                if pending_action and pending_action.commitment
                else None
            )
            doc: Dict[str, Any] = {
                "session_id": session_id,
                "current_intent": current_intent,
                "extracted_commitment_details": extracted,
                "pending_confirmation": pending_action is not None,
                "presented_for_confirmation": bool(
                    pending_action.presented_for_confirmation if pending_action else False
                ),
                "target_commitment_id": pending_action.target_commitment_id if pending_action else None,
                "pending_action_type": pending_action.action_type if pending_action else None,
                "conversation_context": conversation_context or {},
                "updated_at": now,
            }
            await db["agent_context"].update_one(
                {"session_id": session_id},
                {"$set": doc, "$setOnInsert": {"created_at": now}},
                upsert=True,
            )
            self._last_error = None
            return True
        except PyMongoError as exc:
            self._last_error = f"{type(exc).__name__}: {self._sanitize_error(str(exc))}"
            logger.warning("Failed to update agent_context in MongoDB: %s", self._last_error)
            return False
        except Exception as exc:
            self._last_error = f"{type(exc).__name__}: {self._sanitize_error(str(exc))}"
            logger.warning("Unexpected error updating agent_context in MongoDB: %s", self._last_error)
            return False

    async def get_agent_context(self, session_id: str) -> Optional[Dict[str, Any]]:
        """Retrieve persisted session context from `agent_context` (returns None if unavailable)."""
        settings = get_settings()
        if not settings.mongodb_configured:
            return None

        try:
            if not self._indexes_created:
                ok = await self.connect_and_ensure_indexes()
                if not ok:
                    return None

            _, db = self._get_db_sync()
            if db is None:
                return None

            return await db["agent_context"].find_one({"session_id": session_id}, {"_id": 0})
        except Exception as exc:
            self._last_error = f"{type(exc).__name__}: {self._sanitize_error(str(exc))}"
            logger.warning("Failed to fetch agent_context from MongoDB: %s", self._last_error)
            return None

    async def health(self) -> Dict[str, Any]:
        """Return safe health metadata (never exposes MONGODB_URI or credentials)."""
        settings = get_settings()
        if not settings.mongodb_configured:
            return {
                "status": "not_configured",
                "detail": "MONGODB_URI is not set in environment or .env file.",
                "loaded": False,
            }

        try:
            client, _ = self._get_db_sync()
            if client is None:
                return {
                    "status": "not_configured",
                    "detail": "MONGODB_URI is not set.",
                    "loaded": False,
                }
            await client.admin.command("ping")
            self._last_error = None
            return {
                "status": "ready",
                "detail": f"Connected to MongoDB (db={settings.mongodb_db_name})",
                "loaded": True,
            }
        except Exception as exc:
            self._last_error = f"{type(exc).__name__}: {self._sanitize_error(str(exc))}"
            return {
                "status": "error",
                "detail": self._last_error,
                "loaded": False,
            }


mongodb_service = MongoDBService()
