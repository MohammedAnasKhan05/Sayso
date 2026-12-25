"""Conversation reasoning and history endpoints."""

from typing import List

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas import ConversationRecord, ConversationRequest, ConversationResponse
from app.services import conversation_service

router = APIRouter(prefix="/api", tags=["conversation"])


@router.post("/conversation", response_model=ConversationResponse)
async def handle_conversation(
    payload: ConversationRequest,
    db: Session = Depends(get_db),
) -> ConversationResponse:
    return await conversation_service.process_message_async(
        db,
        message=payload.message,
        session_id=payload.session_id,
    )


@router.get("/conversations", response_model=List[ConversationRecord])
def get_conversations(
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
) -> List[ConversationRecord]:
    try:
        rows = conversation_service.list_conversations(db, limit=limit)
        return [ConversationRecord.model_validate(r) for r in rows]
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to load conversation history: {exc}",
        ) from exc
