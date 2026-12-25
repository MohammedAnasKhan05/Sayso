"""Gemini structured reasoning service for intent detection and commitment extraction."""

import json
import logging
import time
from datetime import datetime, timedelta
from typing import List, Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import ValidationError

from app.config import get_settings
from app.models import Commitment, Conversation
from app.schemas import PendingAction, ReasoningResult

logger = logging.getLogger(__name__)


class ReasoningServiceError(Exception):
    """Raised when Gemini API is unconfigured, unreachable, or returns invalid output."""


def _get_timezone(tz_name: str):
    try:
        return ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        logger.warning("Timezone '%s' not found; falling back to UTC.", tz_name)
        return ZoneInfo("UTC")


def build_calendar_context(tz_name: str) -> str:
    """Build an explicit 14-day calendar lookup so relative dates like 'Friday' resolve reliably."""
    tz = _get_timezone(tz_name)
    now = datetime.now(tz)
    lines = [
        f"Current local date and time: {now.strftime('%Y-%m-%d %H:%M:%S %Z')} (ISO: {now.isoformat(timespec='seconds')})",
        f"Current day of week: {now.strftime('%A')}",
        f"Configured timezone: {tz_name}",
        "Upcoming 14-day calendar reference:",
    ]
    for offset in range(0, 15):
        day = now + timedelta(days=offset)
        label = "Today" if offset == 0 else ("Tomorrow" if offset == 1 else f"+{offset} days")
        lines.append(f"  - {day.strftime('%A, %Y-%m-%d')} ({label})")
    return "\n".join(lines)


def _format_commitments(commitments: List[Commitment]) -> str:
    if not commitments:
        return "No commitments currently saved in the database."
    lines = []
    for c in commitments:
        dl = c.deadline if c.deadline else "No deadline"
        lines.append(
            f"  - [ID={c.id}] title={json.dumps(c.title)} | status={c.status} | "
            f"priority={c.priority} | deadline={dl} | description={json.dumps(c.description or '')}"
        )
    return "\n".join(lines)


def _format_history(history: List[Conversation]) -> str:
    if not history:
        return "No previous conversation turns."
    lines = []
    for item in history:
        lines.append(f"User: {item.user_message}")
        lines.append(f"Assistant ({item.intent}): {item.assistant_message}")
    return "\n".join(lines)


def _format_pending_action(pending: Optional[PendingAction]) -> str:
    if pending is None:
        return "None."
    return pending.model_dump_json(indent=2)


SYSTEM_PROMPT_TEMPLATE = """You are PromiseTracker, a calm, concise, and reliable voice assistant that turns spoken conversations into tracked commitments.

Your response will be read aloud by a text-to-speech engine, so keep `response_text` natural, concise, conversational, and free of markdown, asterisks, bullet symbols, or emojis.

{calendar_context}

INTENTS (choose exactly one):
1. CREATE_COMMITMENT - User wants to record a new promise, task, reminder, or follow-up.
2. LIST_COMMITMENTS - User asks to view, read, or check their commitments/tasks/deadlines.
3. UPDATE_COMMITMENT - User wants to modify an existing commitment (title, description, deadline, priority, or status).
4. COMPLETE_COMMITMENT - User wants to mark an existing commitment as done/completed.
5. DELETE_COMMITMENT - User wants to remove/delete an existing commitment.
6. GENERAL_CONVERSATION - Greetings, small talk, questions about how you work, or anything unrelated to managing commitments.

CRITICAL RULES (never violate):
1. NEVER save a commitment before explicit user confirmation.
   - When the user introduces a NEW commitment and you have enough information (at least a clear `title` and unambiguous `deadline` or the user explicitly said no deadline), set:
     - `intent = "CREATE_COMMITMENT"`
     - `needs_clarification = false`
     - `confirmation_state = "awaiting_confirmation"`
     - Read back the title, deadline (spoken naturally with date), and priority in `response_text`, then explicitly ask the user to confirm before saving (e.g., "Should I save this commitment?").
   - Set `confirmation_state = "confirmed"` ONLY when there IS a non-null `PENDING ACTION AWAITING CONFIRMATION` below AND the user explicitly confirms it in the current message (e.g., "yes", "yeah", "save it", "confirm", "go ahead", "do it", "sounds good").
   - If the user declines or says "no", "cancel", "never mind", "don't save", set `confirmation_state = "cancelled"`.
   - If the user corrects a field while a pending action exists (e.g., "actually make it high priority" or "change it to Monday"), keep `intent` matching the pending action, update `commitment_data` with the merged/corrected fields, set `confirmation_state = "awaiting_confirmation"`, and ask them to confirm the updated commitment.
2. NEVER invent a deadline.
   - If the user didn't mention a deadline for a new commitment, keep `deadline = null`, set `needs_clarification = true`, add `"deadline"` to `missing_fields`, and ask when it is due (mentioning they can also say "no deadline").
   - Wait: if the user explicitly says "no deadline" / "no due date" / "anytime", accept `deadline = null` with `needs_clarification = false` and proceed to `awaiting_confirmation`!
3. Relative date resolution:
   - Use the upcoming 14-day calendar reference above to resolve clear relative dates such as "today", "tomorrow", "this Friday", "Friday", "next Monday".
   - For a weekday name like "Friday", resolve to the nearest upcoming Friday using the calendar above (if today IS Friday, clarify whether they mean today or next Friday).
   - If only a date is given (no clock time), output `YYYY-MM-DD`. Do NOT invent a time like 09:00 or 17:00.
   - If both a date and time are explicitly given, output `YYYY-MM-DDTHH:MM:SS` with the configured timezone offset (e.g., `+05:30` for Asia/Kolkata).
4. Ambiguous dates:
   - Phrases like "soon", "next week", "later", "sometime", "eventually", "end of the month" (if unclear) or "Friday" when today is Friday are AMBIGUOUS.
   - For ambiguous dates, set `deadline = null`, `needs_clarification = true`, `missing_fields` containing `"deadline"`, `confirmation_state = "none"`, and ask a brief clarifying question.
5. Priority:
   - Infer priority only if clearly stated (e.g., "urgent/ASAP/high priority" -> `"high"`, "low priority/whenever" -> `"low"`), otherwise default to `"medium"` when presenting a draft for confirmation.
6. Existing commitments:
   - Always match `target_commitment_id` strictly against the database IDs listed below.
   - If multiple commitments could match or none match, set `needs_clarification = true`, `target_commitment_id = null`, and ask the user which one they mean.
   - For `DELETE_COMMITMENT`, ALWAYS ask for confirmation first (`confirmation_state = "awaiting_confirmation"`) unless the pending action is already that delete and the user just explicitly confirmed it.
   - For `LIST_COMMITMENTS`, populate `list_filter_status` (`"all"`, `"pending"`, `"completed"`, `"cancelled"`) and optional `list_filter_priority`. Give a helpful intro line in `response_text`; the backend will ensure the spoken summary accurately matches the database results.

CURRENT PENDING ACTION AWAITING CONFIRMATION:
{pending_action}

EXISTING COMMITMENTS IN DATABASE:
{commitments_context}

RECENT CONVERSATION HISTORY:
{history_context}
"""


class ReasoningService:
    """Wrapper around the official google-genai SDK with Pydantic structured outputs."""

    def __init__(self) -> None:
        self._client = None
        self._configured_key: Optional[str] = None

    def _get_client(self):
        settings = get_settings()
        if not settings.gemini_configured:
            raise ReasoningServiceError(
                "GEMINI_API_KEY is not configured. Add your Gemini API key to .env and restart the backend."
            )
        if self._client is None or self._configured_key != settings.gemini_api_key:
            from google import genai

            self._client = genai.Client(api_key=settings.gemini_api_key)
            self._configured_key = settings.gemini_api_key
        return self._client

    def analyze(
        self,
        *,
        user_message: str,
        history: List[Conversation],
        commitments: List[Commitment],
        pending_action: Optional[PendingAction],
    ) -> ReasoningResult:
        settings = get_settings()
        client = self._get_client()

        system_instruction = SYSTEM_PROMPT_TEMPLATE.format(
            calendar_context=build_calendar_context(settings.app_timezone),
            pending_action=_format_pending_action(pending_action),
            commitments_context=_format_commitments(commitments),
            history_context=_format_history(history),
        )

        last_exc: Optional[Exception] = None
        response = None
        max_attempts = 3
        from google.genai import types

        gen_config = types.GenerateContentConfig(
            system_instruction=system_instruction,
            temperature=0.1,
            response_mime_type="application/json",
            response_schema=ReasoningResult,
        )

        for attempt in range(1, max_attempts + 1):
            try:
                response = client.models.generate_content(
                    model=settings.gemini_model,
                    contents=user_message,
                    config=gen_config,
                )
                last_exc = None
                break
            except Exception as exc:
                last_exc = exc
                err_str = str(exc)
                is_transient = any(
                    marker in err_str
                    for marker in ("503", "UNAVAILABLE", "429", "RESOURCE_EXHAUSTED", "DEADLINE_EXCEEDED")
                )
                if is_transient and attempt < max_attempts:
                    delay = 1.0 * attempt
                    logger.warning(
                        "Transient Gemini error on attempt %d/%d (%s); retrying in %.1fs...",
                        attempt,
                        max_attempts,
                        settings.gemini_model,
                        delay,
                    )
                    time.sleep(delay)
                    continue
                logger.exception("Gemini API call failed.")
                raise ReasoningServiceError(f"Gemini reasoning failed: {exc}") from exc

        if response is None or last_exc is not None:
            raise ReasoningServiceError(f"Gemini reasoning failed: {last_exc}")

        parsed = getattr(response, "parsed", None)
        if isinstance(parsed, ReasoningResult):
            return parsed

        raw_text = (getattr(response, "text", None) or "").strip()
        if not raw_text:
            raise ReasoningServiceError("Gemini returned an empty response.")

        try:
            data = json.loads(raw_text)
            return ReasoningResult.model_validate(data)
        except (json.JSONDecodeError, ValidationError) as exc:
            logger.error("Invalid Gemini structured output: %s", raw_text)
            raise ReasoningServiceError(f"Gemini returned invalid structured JSON: {exc}") from exc

    def health(self) -> dict:
        settings = get_settings()
        if settings.gemini_configured:
            return {
                "status": "ready",
                "detail": f"Configured ({settings.gemini_model})",
                "loaded": True,
            }
        return {
            "status": "missing_key",
            "detail": "GEMINI_API_KEY is not set in environment or .env file.",
            "loaded": False,
        }


reasoning_service = ReasoningService()
