"""FastAPI router for Clean B Invest conversational AI sessions and LLM credit ledger."""

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.ai.credits import get_credit_balance, list_ledger_entries
from app.ai.orchestrator import (
    build_welcome_message_for_user,
    handle_chat_turn,
    serialize_chat_message,
)
from app.core.deps import get_current_user
from app.database import get_db
from app.models import ChatMessage, ChatSession, User
import json

router = APIRouter(tags=["ai-chat"])


class ChatSessionCreateRequest(BaseModel):
    title: str | None = Field(default=None, max_length=160)


class ChatMessageCreateRequest(BaseModel):
    content: str = Field(min_length=1, max_length=8000)


def _get_user_session_or_404(db: Session, user_id: str, session_id: str) -> ChatSession:
    session = (
        db.query(ChatSession)
        .filter(ChatSession.id == session_id, ChatSession.user_id == user_id)
        .first()
    )
    if not session:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Sessão de chat não encontrada.",
        )
    return session


def _serialize_session(session: ChatSession) -> dict:
    return {
        "id": session.id,
        "title": session.title,
        "created_at": session.created_at.isoformat() if session.created_at else None,
        "updated_at": session.updated_at.isoformat() if session.updated_at else None,
    }


@router.get("/api/chat/sessions")
def list_chat_sessions(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    sessions = (
        db.query(ChatSession)
        .filter(ChatSession.user_id == current_user.id)
        .order_by(ChatSession.updated_at.desc(), ChatSession.created_at.desc())
        .all()
    )
    return [_serialize_session(s) for s in sessions]


@router.post("/api/chat/sessions", status_code=status.HTTP_201_CREATED)
def create_chat_session(
    payload: ChatSessionCreateRequest | None = Body(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    title = (payload.title.strip() if payload and payload.title else None) or "Nova conversa"
    session = ChatSession(user_id=current_user.id, title=title)
    db.add(session)
    db.commit()
    db.refresh(session)

    # Seed tailored welcome assistant message based on onboarding step & vaulted keys
    welcome_text, card_type, card_payload = build_welcome_message_for_user(db, current_user)
    welcome_msg = ChatMessage(
        session_id=session.id,
        user_id=current_user.id,
        role="assistant",
        content=welcome_text,
        redacted_secrets_count=0,
        card_type=card_type,
        card_payload_json=(
            json.dumps(card_payload, ensure_ascii=False, default=str)
            if card_payload is not None
            else None
        ),
        tokens_used=0,
    )
    db.add(welcome_msg)
    db.commit()
    db.refresh(welcome_msg)

    result = _serialize_session(session)
    result["welcome_message"] = serialize_chat_message(welcome_msg)
    return result


@router.get("/api/chat/sessions/{session_id}/messages")
def get_session_messages(
    session_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    session = _get_user_session_or_404(db, current_user.id, session_id)
    messages = (
        db.query(ChatMessage)
        .filter(ChatMessage.session_id == session.id, ChatMessage.user_id == current_user.id)
        .order_by(ChatMessage.created_at.asc(), ChatMessage.id.asc())
        .all()
    )
    return [serialize_chat_message(m) for m in messages]


@router.delete("/api/chat/sessions/{session_id}")
def delete_chat_session(
    session_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    session = _get_user_session_or_404(db, current_user.id, session_id)
    db.delete(session)
    db.commit()
    return {"deleted": True, "session_id": session_id}


@router.post("/api/chat/sessions/{session_id}/messages")
def post_chat_message(
    session_id: str,
    payload: ChatMessageCreateRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    session = _get_user_session_or_404(db, current_user.id, session_id)
    ip_address = request.client.host if request.client else None
    return handle_chat_turn(
        db=db,
        user=current_user,
        session=session,
        raw_content=payload.content,
        ip_address=ip_address,
    )


@router.get("/api/ai/credits/ledger")
def get_ai_credits_ledger(
    limit: int = Query(default=50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    balance = get_credit_balance(db, current_user.id)
    entries = list_ledger_entries(db, current_user.id, limit=limit)
    return {
        "balance_brl": str(balance),
        "llm_mode": current_user.llm_mode,
        "entries": [
            {
                "id": e.id,
                "entry_type": e.entry_type,
                "amount_brl": str(e.amount_brl),
                "balance_after_brl": str(e.balance_after_brl),
                "tokens_input": e.tokens_input,
                "tokens_output": e.tokens_output,
                "model_name": e.model_name,
                "description": e.description,
                "reference_id": e.reference_id,
                "created_at": e.created_at.isoformat() if e.created_at else None,
            }
            for e in entries
        ],
    }
