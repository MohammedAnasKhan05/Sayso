"""Conversation orchestration service with strict confirmation & DB safety guards."""

import logging
import threading
from datetime import datetime, timezone
from typing import Dict, List, Optional

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models import Commitment, Conversation
from app.schemas import (
    CommitmentCreate,
    CommitmentResponse,
    CommitmentUpdate,
    ConversationResponse,
    ExtractedCommitmentFields,
    IntentType,
    PendingAction,
    ReasoningResult,
)
from app.services import commitment_service
from app.services.commitment_service import CommitmentDatabaseError, CommitmentNotFoundError
from app.services.mongodb_service import mongodb_service
from app.services.reasoning_service import ReasoningServiceError, reasoning_service

logger = logging.getLogger(__name__)


class PendingStateStore:
    """Thread-safe in-memory store for pending actions awaiting explicit user confirmation.

    If the backend restarts mid-flow, drafts safely vanish instead of prematurely saving.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._pending: Dict[str, PendingAction] = {}

    def get(self, session_id: str) -> Optional[PendingAction]:
        with self._lock:
            item = self._pending.get(session_id)
            return item.model_copy(deep=True) if item is not None else None

    def set(self, session_id: str, action: PendingAction) -> None:
        with self._lock:
            self._pending[session_id] = action.model_copy(deep=True)

    def clear(self, session_id: str) -> None:
        with self._lock:
            self._pending.pop(session_id, None)


pending_store = PendingStateStore()


def _scope_session(user_id: int, session_id: str) -> str:
    return f"u{user_id}:{session_id}"


def list_conversations(db: Session, *, user_id: int, limit: int = 100) -> List[Conversation]:
    return (
        db.query(Conversation)
        .filter(Conversation.user_id == user_id)
        .order_by(Conversation.created_at.desc(), Conversation.id.desc())
        .limit(limit)
        .all()
    )


def _get_recent_history(db: Session, *, user_id: int, limit: int = 10) -> List[Conversation]:
    rows = (
        db.query(Conversation)
        .filter(Conversation.user_id == user_id)
        .order_by(Conversation.created_at.desc(), Conversation.id.desc())
        .limit(limit)
        .all()
    )
    return list(reversed(rows))


def _save_conversation_turn(
    db: Session,
    *,
    user_id: int,
    user_message: str,
    assistant_message: str,
    intent: str,
) -> Optional[Conversation]:
    record = Conversation(
        user_id=user_id,
        user_message=user_message,
        assistant_message=assistant_message,
        intent=intent,
        created_at=datetime.now(timezone.utc),
    )
    try:
        db.add(record)
        db.commit()
        db.refresh(record)
        return record
    except SQLAlchemyError:
        db.rollback()
        logger.exception("Failed to save conversation turn.")
        return None


def _merge_fields(
    base: Optional[ExtractedCommitmentFields],
    incoming: Optional[ExtractedCommitmentFields],
) -> ExtractedCommitmentFields:
    merged = base.model_copy(deep=True) if base else ExtractedCommitmentFields()
    if incoming is None:
        return merged
    if incoming.title is not None:
        merged.title = incoming.title.strip() or merged.title
    if incoming.description is not None:
        merged.description = incoming.description.strip()
    if incoming.deadline is not None:
        merged.deadline = incoming.deadline.strip() or None
    if incoming.priority is not None:
        merged.priority = incoming.priority
    if incoming.status is not None:
        merged.status = incoming.status
    return merged


def _build_confirmation_prompt(action: PendingAction, existing: Optional[Commitment] = None) -> str:
    if action.action_type == "CREATE_COMMITMENT" and action.commitment:
        c = action.commitment
        title = c.title or "this task"
        deadline_phrase = f"due on {c.deadline}" if c.deadline else "with no specific deadline"
        priority_phrase = c.priority or "medium"
        return (
            f"I have a commitment to {title}, {deadline_phrase}, with {priority_phrase} priority. "
            "Should I save this commitment?"
        )
    if action.action_type == "DELETE_COMMITMENT":
        label = existing.title if existing else f"commitment {action.target_commitment_id}"
        return f"Just to confirm, do you want me to permanently delete {label}?"
    if action.action_type == "UPDATE_COMMITMENT" and action.commitment:
        label = existing.title if existing else f"commitment {action.target_commitment_id}"
        return f"Should I go ahead and update {label} with those changes?"
    return "Should I proceed with this action?"


def _format_commitments_speech(items: List[Commitment], status_filter: Optional[str]) -> str:
    if not items:
        if status_filter == "completed":
            return "You do not have any completed commitments yet."
        if status_filter == "pending":
            return "You have no pending commitments right now. Nice work!"
        return "You do not have any matching commitments saved yet."

    count = len(items)
    noun = "commitment" if count == 1 else "commitments"
    label = "" if not status_filter or status_filter == "all" else f"{status_filter} "
    parts = [f"You have {count} {label}{noun}."]
    for c in items[:5]:
        dl = f"due {c.deadline}" if c.deadline else "no deadline"
        parts.append(f"{c.title}, {dl}, {c.priority} priority.")
    if count > 5:
        parts.append(f"And {count - 5} more shown on your dashboard.")
    return " ".join(parts)


def process_message(
    db: Session,
    *,
    user_id: int,
    message: str,
    session_id: str = "default",
) -> ConversationResponse:
    """Run Gemini reasoning and execute DB mutations ONLY when strict safety guards pass."""
    cleaned_message = (message or "").strip()
    if not cleaned_message:
        return ConversationResponse(
            intent=IntentType.GENERAL_CONVERSATION,
            response_text="I did not catch anything to process. Please try speaking again.",
            error="Empty message.",
        )

    scoped_session = _scope_session(user_id, session_id)
    pending_before = pending_store.get(scoped_session)
    history = _get_recent_history(db, user_id=user_id, limit=10)
    all_commitments = commitment_service.list_commitments(db, user_id=user_id, sort_by="deadline")

    try:
        reasoning: ReasoningResult = reasoning_service.analyze(
            user_message=cleaned_message,
            history=history,
            commitments=all_commitments,
            pending_action=pending_before,
        )
    except ReasoningServiceError as exc:
        err_text = str(exc)
        saved = _save_conversation_turn(
            db,
            user_id=user_id,
            user_message=cleaned_message,
            assistant_message=f"I ran into an issue while processing your request. {err_text}",
            intent=IntentType.GENERAL_CONVERSATION.value,
        )
        return ConversationResponse(
            intent=IntentType.GENERAL_CONVERSATION,
            response_text=f"I ran into an issue while processing your request. {err_text}",
            pending_action=pending_before,
            error=err_text,
            conversation_id=saved.id if saved else None,
        )

    response = _execute_with_guards(
        db=db,
        user_id=user_id,
        session_id=scoped_session,
        reasoning=reasoning,
        pending_before=pending_before,
    )

    saved = _save_conversation_turn(
        db,
        user_id=user_id,
        user_message=cleaned_message,
        assistant_message=response.response_text,
        intent=response.intent.value,
    )
    response.conversation_id = saved.id if saved else None
    return response


async def process_message_async(
    db: Session,
    *,
    user_id: int,
    message: str,
    session_id: str = "default",
) -> ConversationResponse:
    """Process a conversation turn with strict confirmation guards, then persist
    conversation metadata & agent context to MongoDB Atlas (scoped per user).

    If MongoDB is unavailable or unconfigured, logs a warning and returns cleanly.
    """
    response = process_message(db, user_id=user_id, message=message, session_id=session_id)
    scoped_session = _scope_session(user_id, session_id)

    related_ids: List[int] = []
    if response.commitment is not None:
        related_ids.append(response.commitment.id)
    if response.commitments:
        related_ids.extend(c.id for c in response.commitments[:20])
    if response.pending_action and response.pending_action.target_commitment_id is not None:
        if response.pending_action.target_commitment_id not in related_ids:
            related_ids.append(response.pending_action.target_commitment_id)

    conv_status = (
        "awaiting_confirmation"
        if response.requires_confirmation
        else ("needs_clarification" if response.needs_clarification else ("error" if response.error else "active"))
    )

    try:
        await mongodb_service.log_conversation_turn(
            session_id=scoped_session,
            user_id=str(user_id),
            sqlite_conversation_id=response.conversation_id,
            user_message=(message or "").strip(),
            assistant_message=response.response_text,
            detected_intent=response.intent.value,
            related_commitment_ids=related_ids,
            conversation_status=conv_status,
        )
        await mongodb_service.upsert_agent_context(
            session_id=scoped_session,
            current_intent=response.intent.value,
            pending_action=response.pending_action,
            conversation_context={
                "user_id": str(user_id),
                "last_user_message": (message or "").strip(),
                "last_action_executed": response.action_executed,
                "last_action_type": response.action_type,
                "needs_clarification": response.needs_clarification,
                "related_commitment_ids": related_ids,
            },
        )
    except Exception:
        logger.warning("MongoDB persistence skipped for session=%s due to connection/runtime error.", scoped_session)

    return response


def _execute_with_guards(
    *,
    db: Session,
    user_id: int,
    session_id: str,
    reasoning: ReasoningResult,
    pending_before: Optional[PendingAction],
) -> ConversationResponse:
    intent = reasoning.intent
    conf_state = reasoning.confirmation_state

    # 1. Handle explicit cancellation of a pending action
    if conf_state == "cancelled" and pending_before is not None:
        pending_store.clear(session_id)
        return ConversationResponse(
            intent=IntentType(pending_before.action_type),
            response_text=reasoning.response_text or "Okay, I cancelled that and did not make any changes.",
            pending_action=None,
            action_executed=False,
        )

    # 2. CREATE_COMMITMENT — STRICT GUARD: never save unless a pending draft ALREADY existed
    if intent == IntentType.CREATE_COMMITMENT or (
        pending_before is not None
        and pending_before.action_type == "CREATE_COMMITMENT"
        and conf_state in ("confirmed", "awaiting_confirmation")
    ):
        base_fields = (
            pending_before.commitment
            if pending_before and pending_before.action_type == "CREATE_COMMITMENT"
            else None
        )
        merged = _merge_fields(base_fields, reasoning.commitment_data)

        # User confirmed AND there was already a pending CREATE draft presented for confirmation on the prior turn
        if (
            conf_state == "confirmed"
            and pending_before is not None
            and pending_before.action_type == "CREATE_COMMITMENT"
            and pending_before.presented_for_confirmation
            and merged.title
        ):
            try:
                created = commitment_service.create_commitment(
                    db,
                    CommitmentCreate(
                        title=merged.title,
                        description=merged.description or "",
                        deadline=merged.deadline,
                        priority=merged.priority or "medium",
                        status=merged.status or "pending",
                    ),
                    user_id=user_id,
                )
            except CommitmentDatabaseError as exc:
                # Keep pending draft so user can retry; NEVER pretend save succeeded
                return ConversationResponse(
                    intent=IntentType.CREATE_COMMITMENT,
                    response_text="I tried to save your commitment, but the database operation failed. Nothing was saved. Please try again.",
                    requires_confirmation=True,
                    pending_action=pending_before,
                    action_executed=False,
                    error=str(exc),
                )

            pending_store.clear(session_id)
            dl_phrase = f" for {created.deadline}" if created.deadline else ""
            return ConversationResponse(
                intent=IntentType.CREATE_COMMITMENT,
                response_text=reasoning.response_text
                or f"Done! I saved your commitment: {created.title}{dl_phrase}.",
                pending_action=None,
                action_executed=True,
                action_type="created",
                commitment=CommitmentResponse.model_validate(created),
            )

        # If information is still missing or date is ambiguous, ask clarifying question and do NOT save
        if reasoning.needs_clarification or not merged.title:
            if merged.title or merged.deadline or merged.description:
                draft = PendingAction(
                    action_type="CREATE_COMMITMENT",
                    commitment=merged,
                    presented_for_confirmation=False,
                )
                pending_store.set(session_id, draft)
            else:
                draft = pending_before
            return ConversationResponse(
                intent=IntentType.CREATE_COMMITMENT,
                response_text=reasoning.response_text or "Could you tell me the task and when it is due?",
                needs_clarification=True,
                requires_confirmation=False,
                pending_action=draft,
                action_executed=False,
            )

        # Complete draft — store in pending_store and REQUIRE explicit verbal confirmation before saving!
        if not merged.priority:
            merged.priority = "medium"
        if not merged.status:
            merged.status = "pending"
        draft = PendingAction(
            action_type="CREATE_COMMITMENT",
            commitment=merged,
            presented_for_confirmation=True,
        )
        pending_store.set(session_id, draft)

        reply = reasoning.response_text
        if not reply or "confirm" not in reply.lower() and "save" not in reply.lower() and "should i" not in reply.lower():
            reply = _build_confirmation_prompt(draft)

        return ConversationResponse(
            intent=IntentType.CREATE_COMMITMENT,
            response_text=reply,
            needs_clarification=False,
            requires_confirmation=True,
            pending_action=draft,
            action_executed=False,
        )

    # 3. LIST_COMMITMENTS
    if intent == IntentType.LIST_COMMITMENTS:
        pending_store.clear(session_id) if conf_state == "none" and not reasoning.needs_clarification else None
        status_filter = None
        if reasoning.list_filter_status and reasoning.list_filter_status != "all":
            status_filter = reasoning.list_filter_status
        try:
            items = commitment_service.list_commitments(
                db,
                user_id=user_id,
                status=status_filter,
                priority=reasoning.list_filter_priority,
            )
        except CommitmentDatabaseError as exc:
            return ConversationResponse(
                intent=IntentType.LIST_COMMITMENTS,
                response_text="Sorry, I could not load your commitments from the database right now.",
                error=str(exc),
            )
        return ConversationResponse(
            intent=IntentType.LIST_COMMITMENTS,
            response_text=_format_commitments_speech(items, status_filter),
            action_executed=True,
            action_type="listed",
            commitments=[CommitmentResponse.model_validate(item) for item in items],
        )

    # 4. COMPLETE_COMMITMENT
    if intent == IntentType.COMPLETE_COMMITMENT:
        target_id = reasoning.target_commitment_id
        if target_id is None or reasoning.needs_clarification:
            return ConversationResponse(
                intent=IntentType.COMPLETE_COMMITMENT,
                response_text=reasoning.response_text or "Which commitment would you like to mark as completed?",
                needs_clarification=True,
            )
        try:
            updated = commitment_service.complete_commitment(db, target_id, user_id=user_id)
        except CommitmentNotFoundError:
            return ConversationResponse(
                intent=IntentType.COMPLETE_COMMITMENT,
                response_text="I could not find that commitment in your list. Could you say its title again?",
                needs_clarification=True,
                error=f"Commitment {target_id} not found.",
            )
        except CommitmentDatabaseError as exc:
            return ConversationResponse(
                intent=IntentType.COMPLETE_COMMITMENT,
                response_text="The database failed while marking that commitment complete. No changes were made.",
                error=str(exc),
            )
        pending_store.clear(session_id)
        return ConversationResponse(
            intent=IntentType.COMPLETE_COMMITMENT,
            response_text=reasoning.response_text or f"Marked {updated.title} as completed.",
            action_executed=True,
            action_type="completed",
            commitment=CommitmentResponse.model_validate(updated),
        )

    # 5. UPDATE_COMMITMENT
    if intent == IntentType.UPDATE_COMMITMENT:
        target_id = reasoning.target_commitment_id
        if target_id is None and pending_before and pending_before.action_type == "UPDATE_COMMITMENT":
            target_id = pending_before.target_commitment_id
        if target_id is None or reasoning.needs_clarification:
            return ConversationResponse(
                intent=IntentType.UPDATE_COMMITMENT,
                response_text=reasoning.response_text or "Which commitment would you like to update, and what should change?",
                needs_clarification=True,
            )
        fields = reasoning.commitment_data or ExtractedCommitmentFields()
        update_payload = CommitmentUpdate(
            **{
                k: v
                for k, v in fields.model_dump().items()
                if v is not None
            }
        )
        if not update_payload.model_dump(exclude_unset=True):
            return ConversationResponse(
                intent=IntentType.UPDATE_COMMITMENT,
                response_text=reasoning.response_text or "What would you like to change on that commitment?",
                needs_clarification=True,
            )
        try:
            updated = commitment_service.update_commitment(db, target_id, update_payload, user_id=user_id)
        except CommitmentNotFoundError:
            return ConversationResponse(
                intent=IntentType.UPDATE_COMMITMENT,
                response_text="I could not find that commitment to update.",
                needs_clarification=True,
                error=f"Commitment {target_id} not found.",
            )
        except CommitmentDatabaseError as exc:
            return ConversationResponse(
                intent=IntentType.UPDATE_COMMITMENT,
                response_text="I tried to update that commitment, but the database operation failed.",
                error=str(exc),
            )
        pending_store.clear(session_id)
        return ConversationResponse(
            intent=IntentType.UPDATE_COMMITMENT,
            response_text=reasoning.response_text or f"Updated {updated.title}.",
            action_executed=True,
            action_type="updated",
            commitment=CommitmentResponse.model_validate(updated),
        )

    # 6. DELETE_COMMITMENT (also confirm before permanent deletion!)
    if intent == IntentType.DELETE_COMMITMENT or (
        pending_before is not None
        and pending_before.action_type == "DELETE_COMMITMENT"
        and conf_state in ("confirmed", "awaiting_confirmation")
    ):
        target_id = reasoning.target_commitment_id
        if target_id is None and pending_before and pending_before.action_type == "DELETE_COMMITMENT":
            target_id = pending_before.target_commitment_id
        if target_id is None or reasoning.needs_clarification:
            return ConversationResponse(
                intent=IntentType.DELETE_COMMITMENT,
                response_text=reasoning.response_text or "Which commitment would you like me to delete?",
                needs_clarification=True,
            )

        if (
            conf_state == "confirmed"
            and pending_before is not None
            and pending_before.action_type == "DELETE_COMMITMENT"
            and pending_before.presented_for_confirmation
            and pending_before.target_commitment_id == target_id
        ):
            try:
                deleted = commitment_service.delete_commitment(db, target_id, user_id=user_id)
            except CommitmentNotFoundError:
                pending_store.clear(session_id)
                return ConversationResponse(
                    intent=IntentType.DELETE_COMMITMENT,
                    response_text="That commitment no longer exists.",
                    error=f"Commitment {target_id} not found.",
                )
            except CommitmentDatabaseError as exc:
                return ConversationResponse(
                    intent=IntentType.DELETE_COMMITMENT,
                    response_text="The database failed while deleting that commitment. It has not been removed.",
                    requires_confirmation=True,
                    pending_action=pending_before,
                    error=str(exc),
                )
            pending_store.clear(session_id)
            return ConversationResponse(
                intent=IntentType.DELETE_COMMITMENT,
                response_text=reasoning.response_text or f"Deleted {deleted.title}.",
                action_executed=True,
                action_type="deleted",
                commitment=CommitmentResponse.model_validate(deleted),
            )

        # Require confirmation before deleting
        try:
            existing = commitment_service.get_commitment(db, target_id, user_id=user_id)
        except CommitmentNotFoundError:
            return ConversationResponse(
                intent=IntentType.DELETE_COMMITMENT,
                response_text="I could not find that commitment to delete.",
                needs_clarification=True,
                error=f"Commitment {target_id} not found.",
            )
        except CommitmentDatabaseError as exc:
            return ConversationResponse(
                intent=IntentType.DELETE_COMMITMENT,
                response_text="I could not check that commitment in the database right now.",
                error=str(exc),
            )

        draft = PendingAction(
            action_type="DELETE_COMMITMENT",
            target_commitment_id=target_id,
            presented_for_confirmation=True,
        )
        pending_store.set(session_id, draft)
        return ConversationResponse(
            intent=IntentType.DELETE_COMMITMENT,
            response_text=reasoning.response_text or _build_confirmation_prompt(draft, existing),
            requires_confirmation=True,
            pending_action=draft,
            action_executed=False,
        )

    # 7. GENERAL_CONVERSATION
    return ConversationResponse(
        intent=IntentType.GENERAL_CONVERSATION,
        response_text=reasoning.response_text or "How can I help you track your commitments today?",
        pending_action=pending_before,
        action_executed=False,
    )
