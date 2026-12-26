"""Database operations for commitments (strictly isolated per user_id)."""

from datetime import datetime, timezone
from typing import List, Optional

from sqlalchemy import asc, desc, or_
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models import Commitment
from app.schemas import CommitmentCreate, CommitmentUpdate


class CommitmentNotFoundError(Exception):
    """Raised when a commitment with the given ID does not exist for this user."""


class CommitmentDatabaseError(Exception):
    """Raised when a database operation fails."""


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def list_commitments(
    db: Session,
    *,
    user_id: int,
    status: Optional[str] = None,
    priority: Optional[str] = None,
    search: Optional[str] = None,
    sort_by: str = "deadline",
) -> List[Commitment]:
    try:
        query = db.query(Commitment).filter(Commitment.user_id == user_id)
        if status and status.lower() != "all":
            query = query.filter(Commitment.status == status.lower())
        if priority and priority.lower() != "all":
            query = query.filter(Commitment.priority == priority.lower())
        if search and search.strip():
            pattern = f"%{search.strip()}%"
            query = query.filter(
                or_(
                    Commitment.title.ilike(pattern),
                    Commitment.description.ilike(pattern),
                )
            )

        if sort_by == "created_at":
            query = query.order_by(desc(Commitment.created_at))
        elif sort_by == "updated_at":
            query = query.order_by(desc(Commitment.updated_at))
        else:
            # Show non-null deadlines first in ascending order, then newest records
            query = query.order_by(
                Commitment.deadline.is_(None).asc(),
                asc(Commitment.deadline),
                desc(Commitment.created_at),
            )
        return query.all()
    except SQLAlchemyError as exc:
        raise CommitmentDatabaseError(f"Failed to list commitments: {exc}") from exc


def get_commitment(db: Session, commitment_id: int, *, user_id: int) -> Commitment:
    try:
        record = (
            db.query(Commitment)
            .filter(Commitment.id == commitment_id, Commitment.user_id == user_id)
            .first()
        )
    except SQLAlchemyError as exc:
        raise CommitmentDatabaseError(f"Failed to fetch commitment {commitment_id}: {exc}") from exc
    if record is None:
        raise CommitmentNotFoundError(f"Commitment {commitment_id} was not found.")
    return record


def create_commitment(db: Session, data: CommitmentCreate, *, user_id: int) -> Commitment:
    now = _now_utc()
    record = Commitment(
        user_id=user_id,
        title=data.title.strip(),
        description=(data.description or "").strip(),
        deadline=data.deadline.strip() if isinstance(data.deadline, str) and data.deadline.strip() else None,
        priority=data.priority,
        status=data.status,
        created_at=now,
        updated_at=now,
    )
    try:
        db.add(record)
        db.commit()
        db.refresh(record)
        return record
    except SQLAlchemyError as exc:
        db.rollback()
        raise CommitmentDatabaseError(f"Failed to save commitment: {exc}") from exc


def update_commitment(
    db: Session,
    commitment_id: int,
    data: CommitmentUpdate,
    *,
    user_id: int,
) -> Commitment:
    record = get_commitment(db, commitment_id, user_id=user_id)
    updates = data.model_dump(exclude_unset=True)

    if "title" in updates and updates["title"] is not None:
        record.title = updates["title"].strip()
    if "description" in updates and updates["description"] is not None:
        record.description = updates["description"].strip()
    if "deadline" in updates:
        raw_dl = updates["deadline"]
        record.deadline = raw_dl.strip() if isinstance(raw_dl, str) and raw_dl.strip() else None
    if "priority" in updates and updates["priority"] is not None:
        record.priority = updates["priority"]
    if "status" in updates and updates["status"] is not None:
        record.status = updates["status"]

    record.updated_at = _now_utc()
    try:
        db.add(record)
        db.commit()
        db.refresh(record)
        return record
    except SQLAlchemyError as exc:
        db.rollback()
        raise CommitmentDatabaseError(f"Failed to update commitment {commitment_id}: {exc}") from exc


def complete_commitment(db: Session, commitment_id: int, *, user_id: int) -> Commitment:
    record = get_commitment(db, commitment_id, user_id=user_id)
    record.status = "completed"
    record.updated_at = _now_utc()
    try:
        db.add(record)
        db.commit()
        db.refresh(record)
        return record
    except SQLAlchemyError as exc:
        db.rollback()
        raise CommitmentDatabaseError(f"Failed to complete commitment {commitment_id}: {exc}") from exc


def delete_commitment(db: Session, commitment_id: int, *, user_id: int) -> Commitment:
    record = get_commitment(db, commitment_id, user_id=user_id)
    try:
        db.delete(record)
        db.commit()
        return record
    except SQLAlchemyError as exc:
        db.rollback()
        raise CommitmentDatabaseError(f"Failed to delete commitment {commitment_id}: {exc}") from exc
