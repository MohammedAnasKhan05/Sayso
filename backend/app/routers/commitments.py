"""REST endpoints for managing commitments (strictly scoped to the authenticated user)."""

from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User
from app.schemas import CommitmentResponse, CommitmentUpdate
from app.services import commitment_service
from app.services.auth_service import get_current_user
from app.services.commitment_service import CommitmentDatabaseError, CommitmentNotFoundError

router = APIRouter(prefix="/api/commitments", tags=["commitments"])


@router.get("", response_model=List[CommitmentResponse])
def list_commitments(
    status_filter: Optional[str] = Query(default=None, alias="status"),
    priority: Optional[str] = Query(default=None),
    search: Optional[str] = Query(default=None),
    sort_by: str = Query(default="deadline"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> List[CommitmentResponse]:
    try:
        records = commitment_service.list_commitments(
            db,
            user_id=current_user.id,
            status=status_filter,
            priority=priority,
            search=search,
            sort_by=sort_by,
        )
        return [CommitmentResponse.model_validate(r) for r in records]
    except CommitmentDatabaseError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        ) from exc


@router.get("/{commitment_id}", response_model=CommitmentResponse)
def get_commitment(
    commitment_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> CommitmentResponse:
    try:
        record = commitment_service.get_commitment(db, commitment_id, user_id=current_user.id)
        return CommitmentResponse.model_validate(record)
    except CommitmentNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except CommitmentDatabaseError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        ) from exc


@router.patch("/{commitment_id}", response_model=CommitmentResponse)
def update_commitment(
    commitment_id: int,
    payload: CommitmentUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> CommitmentResponse:
    try:
        record = commitment_service.update_commitment(
            db, commitment_id, payload, user_id=current_user.id
        )
        return CommitmentResponse.model_validate(record)
    except CommitmentNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except CommitmentDatabaseError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        ) from exc


@router.delete("/{commitment_id}", status_code=status.HTTP_200_OK)
def delete_commitment(
    commitment_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    try:
        deleted = commitment_service.delete_commitment(db, commitment_id, user_id=current_user.id)
        return {"deleted": True, "id": deleted.id, "title": deleted.title}
    except CommitmentNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except CommitmentDatabaseError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        ) from exc


@router.post("/{commitment_id}/complete", response_model=CommitmentResponse)
def complete_commitment(
    commitment_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> CommitmentResponse:
    try:
        record = commitment_service.complete_commitment(db, commitment_id, user_id=current_user.id)
        return CommitmentResponse.model_validate(record)
    except CommitmentNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except CommitmentDatabaseError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        ) from exc
