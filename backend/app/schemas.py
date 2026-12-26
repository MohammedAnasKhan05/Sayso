"""Pydantic schemas for REST API and Gemini structured reasoning."""

from datetime import datetime
from enum import Enum
from typing import List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class IntentType(str, Enum):
    CREATE_COMMITMENT = "CREATE_COMMITMENT"
    LIST_COMMITMENTS = "LIST_COMMITMENTS"
    UPDATE_COMMITMENT = "UPDATE_COMMITMENT"
    COMPLETE_COMMITMENT = "COMPLETE_COMMITMENT"
    DELETE_COMMITMENT = "DELETE_COMMITMENT"
    GENERAL_CONVERSATION = "GENERAL_CONVERSATION"


PriorityLiteral = Literal["low", "medium", "high"]
StatusLiteral = Literal["pending", "completed", "cancelled"]
ConfirmationStateLiteral = Literal[
    "none",
    "awaiting_confirmation",
    "confirmed",
    "cancelled",
]


# ---------------------------------------------------------------------------
# Commitments REST Schemas
# ---------------------------------------------------------------------------

class CommitmentBase(BaseModel):
    title: str = Field(..., min_length=1, max_length=255)
    description: str = Field(default="")
    deadline: Optional[str] = Field(
        default=None,
        description="ISO-8601 date (YYYY-MM-DD) or datetime (YYYY-MM-DDTHH:MM:SS+ZZ:ZZ), or null if unspecified.",
    )
    priority: PriorityLiteral = "medium"
    status: StatusLiteral = "pending"


class CommitmentCreate(CommitmentBase):
    pass


class CommitmentUpdate(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=255)
    description: Optional[str] = None
    deadline: Optional[str] = None
    priority: Optional[PriorityLiteral] = None
    status: Optional[StatusLiteral] = None


class CommitmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    description: str
    deadline: Optional[str]
    priority: str
    status: str
    created_at: datetime
    updated_at: datetime


# ---------------------------------------------------------------------------
# Conversations REST Schemas
# ---------------------------------------------------------------------------

class ConversationRecord(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_message: str
    assistant_message: str
    intent: str
    created_at: datetime


class ConversationRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=4000)
    session_id: str = Field(default="default", min_length=1, max_length=100)


# ---------------------------------------------------------------------------
# Gemini Structured Reasoning Output Schema
# ---------------------------------------------------------------------------

class ExtractedCommitmentFields(BaseModel):
    """Fields extracted for creating or updating a commitment."""

    title: Optional[str] = Field(
        default=None,
        description="Concise action-oriented commitment title (e.g., 'Send project proposal to Alex'). Null if unknown.",
    )
    description: Optional[str] = Field(
        default=None,
        description="Additional context or details mentioned by the user. Null or empty if none.",
    )
    deadline: Optional[str] = Field(
        default=None,
        description=(
            "Resolved ISO-8601 date (YYYY-MM-DD) if only a date is given, or ISO-8601 datetime "
            "(YYYY-MM-DDTHH:MM:SS+ZZ:ZZ) if a specific time is given. MUST be null if missing or ambiguous. "
            "NEVER invent a deadline."
        ),
    )
    priority: Optional[PriorityLiteral] = Field(
        default=None,
        description="Priority level: 'low', 'medium', or 'high'. Default to null if not mentioned or inferred.",
    )
    status: Optional[StatusLiteral] = Field(
        default=None,
        description="Status: 'pending', 'completed', or 'cancelled'. Defaults to 'pending' for new commitments.",
    )


class PendingAction(BaseModel):
    """Server-tracked draft awaiting explicit user confirmation."""

    action_type: Literal["CREATE_COMMITMENT", "UPDATE_COMMITMENT", "DELETE_COMMITMENT", "COMPLETE_COMMITMENT"]
    target_commitment_id: Optional[int] = None
    commitment: Optional[ExtractedCommitmentFields] = None
    presented_for_confirmation: bool = False


class ReasoningResult(BaseModel):
    """Validated JSON structure returned by Gemini."""

    intent: IntentType = Field(
        description=(
            "Primary user intent. Must be one of: CREATE_COMMITMENT, LIST_COMMITMENTS, "
            "UPDATE_COMMITMENT, COMPLETE_COMMITMENT, DELETE_COMMITMENT, GENERAL_CONVERSATION."
        )
    )
    response_text: str = Field(
        description=(
            "Natural, concise spoken response for the user (will be read aloud by TTS). "
            "Avoid markdown, bullet symbols, asterisks, or emojis."
        )
    )
    commitment_data: Optional[ExtractedCommitmentFields] = Field(
        default=None,
        description="Extracted commitment fields for CREATE_COMMITMENT or UPDATE_COMMITMENT.",
    )
    target_commitment_id: Optional[int] = Field(
        default=None,
        description="Database ID of the referenced commitment for UPDATE, COMPLETE, or DELETE intents.",
    )
    list_filter_status: Optional[Literal["all", "pending", "completed", "cancelled"]] = Field(
        default=None,
        description="Optional status filter when intent is LIST_COMMITMENTS.",
    )
    list_filter_priority: Optional[Literal["low", "medium", "high"]] = Field(
        default=None,
        description="Optional priority filter when intent is LIST_COMMITMENTS.",
    )
    missing_fields: List[str] = Field(
        default_factory=list,
        description="Names of required/ambiguous fields that still need clarification (e.g., ['title', 'deadline']).",
    )
    needs_clarification: bool = Field(
        default=False,
        description="True if required information is missing or a date/target commitment is ambiguous.",
    )
    confirmation_state: ConfirmationStateLiteral = Field(
        default="none",
        description=(
            "'awaiting_confirmation' when presenting a complete commitment summary for the user to confirm; "
            "'confirmed' ONLY when the user explicitly confirmed a pending action already presented on the previous turn; "
            "'cancelled' when the user declined or cancelled the pending action; "
            "'none' otherwise."
        ),
    )


class ConversationResponse(BaseModel):
    intent: IntentType
    response_text: str
    needs_clarification: bool = False
    requires_confirmation: bool = False
    pending_action: Optional[PendingAction] = None
    action_executed: bool = False
    action_type: Optional[str] = None
    commitment: Optional[CommitmentResponse] = None
    commitments: Optional[List[CommitmentResponse]] = None
    error: Optional[str] = None
    conversation_id: Optional[int] = None


# ---------------------------------------------------------------------------
# Voice Endpoints Schemas
# ---------------------------------------------------------------------------

class TranscriptionSegment(BaseModel):
    start: float
    end: float
    text: str


class TranscriptionResponse(BaseModel):
    text: str
    language: Optional[str] = None
    language_probability: Optional[float] = None
    duration: Optional[float] = None
    segments: List[TranscriptionSegment] = Field(default_factory=list)


SupportedSpeakerLiteral = Literal[
    "Vivian",
    "Serena",
    "Uncle_Fu",
    "Dylan",
    "Eric",
    "Ryan",
    "Aiden",
    "Ono_Anna",
    "Sohee",
]


class SpeakRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=2000)
    speaker: Optional[SupportedSpeakerLiteral] = None
    language: Optional[str] = None
    instruct: Optional[str] = None


# ---------------------------------------------------------------------------
# Health Schema
# ---------------------------------------------------------------------------

class ServiceHealth(BaseModel):
    status: str
    detail: Optional[str] = None
    loaded: bool = False


class HealthResponse(BaseModel):
    status: str
    app_name: str
    timezone: str
    database: ServiceHealth
    mongodb: ServiceHealth
    gemini: ServiceHealth
    whisper: ServiceHealth
    tts: ServiceHealth


# ---------------------------------------------------------------------------
# Authentication Schemas
# ---------------------------------------------------------------------------

class RegisterRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    email: str = Field(..., min_length=5, max_length=255)
    password: str = Field(..., min_length=6, max_length=128)


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=255)
    password: str = Field(..., min_length=1, max_length=128)


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    email: str
    created_at: datetime


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse
