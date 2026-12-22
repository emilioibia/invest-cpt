"""Isolated Administrative Console API routes.

All endpoints in this router require an authenticated user with `role == "admin"`.
Client secrets (Binance / Gemini API keys) are NEVER decrypted or returned here —
only boolean connection flags and masked previews from VaultSecret metadata.
"""

from datetime import timedelta
from decimal import Decimal
import json
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.billing.router import _add_llm_credit, get_llm_balance
from app.core.audit import record_audit
from app.core.deps import require_admin
from app.core.vault import list_user_secrets_metadata
from app.database import get_db
from app.models import (
    AuditLog,
    LlmCreditLedger,
    PaymentTransaction,
    Plan,
    Position,
    Subscription,
    SupportMessage,
    SupportTicket,
    User,
    VaultSecret,
    utcnow,
)
from app.schemas import SupportTicketStatusUpdate

router = APIRouter(
    prefix="/api/admin",
    tags=["admin"],
    dependencies=[Depends(require_admin)],
)


class AdminClientPatchRequest(BaseModel):
    is_active: bool | None = None
    subscription_status: Literal["active", "past_due", "canceled"] | None = None
    llm_credit_adjustment_brl: Decimal | None = None
    adjustment_reason: str | None = Field(default=None, max_length=255)


class AdminSupportReplyRequest(BaseModel):
    body: str = Field(min_length=1, max_length=4000)
    status: Literal["open", "in_progress", "resolved", "closed"] | None = None


def _get_latest_subscription(db: Session, user_id: str) -> tuple[Subscription | None, Plan | None]:
    sub = (
        db.query(Subscription)
        .filter(Subscription.user_id == user_id)
        .order_by(Subscription.created_at.desc())
        .first()
    )
    if not sub:
        return None, None
    plan = db.query(Plan).filter(Plan.id == sub.plan_id).first()
    return sub, plan


def _get_connection_flags(db: Session, user_id: str) -> tuple[bool, bool]:
    rows = (
        db.query(VaultSecret.secret_type, VaultSecret.is_valid)
        .filter(VaultSecret.user_id == user_id)
        .all()
    )
    valid_types = {secret_type for secret_type, is_valid in rows if is_valid}
    binance_connected = {"binance_api_key", "binance_api_secret"}.issubset(valid_types)
    gemini_connected = "gemini_api_key" in valid_types
    return binance_connected, gemini_connected


def _serialize_ticket_with_client(
    db: Session,
    ticket: SupportTicket,
    client_user: User | None = None,
) -> dict[str, Any]:
    if client_user is None:
        client_user = db.query(User).filter(User.id == ticket.user_id).first()

    messages = (
        db.query(SupportMessage)
        .filter(SupportMessage.ticket_id == ticket.id)
        .order_by(SupportMessage.created_at.asc())
        .all()
    )
    return {
        "id": ticket.id,
        "user_id": ticket.user_id,
        "client_name": client_user.full_name if client_user else "Cliente removido",
        "client_email": client_user.email if client_user else "",
        "subject": ticket.subject,
        "status": ticket.status,
        "priority": ticket.priority,
        "created_at": ticket.created_at.isoformat() if ticket.created_at else None,
        "updated_at": ticket.updated_at.isoformat() if ticket.updated_at else None,
        "messages": [
            {
                "id": m.id,
                "ticket_id": m.ticket_id,
                "sender_id": m.sender_id,
                "sender_role": m.sender_role,
                "body": m.body,
                "created_at": m.created_at.isoformat() if m.created_at else None,
            }
            for m in messages
        ],
    }


def _serialize_client_row(db: Session, user: User) -> dict[str, Any]:
    sub, plan = _get_latest_subscription(db, user.id)
    binance_connected, gemini_connected = _get_connection_flags(db, user.id)
    llm_balance = get_llm_balance(db, user.id)

    active_positions_count = (
        db.query(func.count(Position.id))
        .filter(
            Position.user_id == user.id,
            Position.status.in_(["open_oco", "open_unprotected"]),
        )
        .scalar()
        or 0
    )
    open_tickets_count = (
        db.query(func.count(SupportTicket.id))
        .filter(
            SupportTicket.user_id == user.id,
            SupportTicket.status.in_(["open", "in_progress"]),
        )
        .scalar()
        or 0
    )

    return {
        "id": user.id,
        "email": user.email,
        "full_name": user.full_name,
        "phone": user.phone,
        "is_active": user.is_active,
        "plan_slug": plan.slug if plan else None,
        "plan_name": plan.name if plan else None,
        "plan_price_brl": str(Decimal(str(plan.price_brl)).quantize(Decimal("0.01"))) if plan else None,
        "subscription_status": sub.status if sub else None,
        "payment_status": sub.payment_status if sub else None,
        "card_brand": sub.card_brand if sub else None,
        "card_last4": sub.card_last4 if sub else None,
        "current_period_end": sub.current_period_end.isoformat() if (sub and sub.current_period_end) else None,
        "llm_credit_balance_brl": str(llm_balance),
        "llm_mode": user.llm_mode,
        "trading_mode": user.trading_mode,
        "onboarding_step": user.onboarding_step,
        "order_authorized": user.order_authorized,
        "basket_count": user.basket_count,
        "binance_connected": binance_connected,
        "gemini_connected": gemini_connected,
        "active_positions_count": int(active_positions_count),
        "open_tickets_count": int(open_tickets_count),
        "created_at": user.created_at.isoformat() if user.created_at else None,
    }


@router.get("/overview")
def admin_overview(db: Session = Depends(get_db)):
    total_clients = (
        db.query(func.count(User.id))
        .filter(User.role == "client")
        .scalar()
        or 0
    )

    active_subscriptions = (
        db.query(func.count(Subscription.id))
        .filter(Subscription.status == "active")
        .scalar()
        or 0
    )

    pending_tx_count = (
        db.query(func.count(PaymentTransaction.id))
        .filter(PaymentTransaction.status == "pending")
        .scalar()
        or 0
    )
    pending_sub_without_tx = (
        db.query(func.count(Subscription.id))
        .filter(
            Subscription.payment_status == "pending",
            or_(
                Subscription.mp_payment_id.is_(None),
                ~Subscription.mp_payment_id.in_(
                    db.query(PaymentTransaction.external_id).filter(PaymentTransaction.status == "pending")
                ),
            ),
        )
        .scalar()
        or 0
    )
    pending_payments = int(pending_tx_count) + int(pending_sub_without_tx)

    mrr_raw = (
        db.query(func.coalesce(func.sum(Plan.price_brl), 0))
        .join(Subscription, Subscription.plan_id == Plan.id)
        .filter(Subscription.status == "active")
        .scalar()
    )
    mrr_brl = Decimal(str(mrr_raw)).quantize(Decimal("0.01"))

    credits_granted_raw = (
        db.query(func.coalesce(func.sum(LlmCreditLedger.amount_brl), 0))
        .filter(LlmCreditLedger.amount_brl > 0)
        .scalar()
    )
    total_llm_credits_granted_brl = Decimal(str(credits_granted_raw)).quantize(Decimal("0.0001"))

    credits_consumed_raw = (
        db.query(func.coalesce(func.sum(LlmCreditLedger.amount_brl), 0))
        .filter(LlmCreditLedger.entry_type == "usage_debit")
        .scalar()
    )
    total_llm_credits_consumed_brl = abs(Decimal(str(credits_consumed_raw))).quantize(Decimal("0.0001"))

    open_support_tickets = (
        db.query(func.count(SupportTicket.id))
        .filter(SupportTicket.status.in_(["open", "in_progress"]))
        .scalar()
        or 0
    )

    active_oco_positions = (
        db.query(func.count(Position.id))
        .filter(Position.status == "open_oco")
        .scalar()
        or 0
    )

    return {
        "total_clients": int(total_clients),
        "active_subscriptions": int(active_subscriptions),
        "pending_payments": int(pending_payments),
        "mrr_brl": str(mrr_brl),
        "total_llm_credits_granted_brl": str(total_llm_credits_granted_brl),
        "total_llm_credits_consumed_brl": str(total_llm_credits_consumed_brl),
        "open_support_tickets": int(open_support_tickets),
        "active_oco_positions": int(active_oco_positions),
    }


@router.get("/clients")
def list_clients(
    search: str | None = Query(default=None),
    payment_status: str | None = Query(default=None),
    plan_slug: str | None = Query(default=None),
    db: Session = Depends(get_db),
):
    query = db.query(User).filter(User.role == "client").order_by(User.created_at.desc())
    users = query.all()

    search_term = (search or "").strip().lower()
    payment_filter = (payment_status or "").strip().lower()
    plan_filter = (plan_slug or "").strip().lower()

    results: list[dict[str, Any]] = []
    for user in users:
        if search_term:
            haystack = f"{user.full_name} {user.email} {user.phone or ''}".lower()
            if search_term not in haystack:
                continue

        row = _serialize_client_row(db, user)

        if payment_filter:
            row_payment = (row["payment_status"] or "none").lower()
            if row_payment != payment_filter:
                continue

        if plan_filter:
            row_plan = (row["plan_slug"] or "none").lower()
            if row_plan != plan_filter:
                continue

        results.append(row)

    return results


@router.get("/clients/{user_id}")
def get_client_dossier(user_id: str, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.id == user_id, User.role == "client").first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cliente não encontrado.")

    sub, plan = _get_latest_subscription(db, user.id)
    binance_connected, gemini_connected = _get_connection_flags(db, user.id)
    llm_balance = get_llm_balance(db, user.id)

    transactions = (
        db.query(PaymentTransaction)
        .filter(PaymentTransaction.user_id == user.id)
        .order_by(PaymentTransaction.created_at.desc())
        .all()
    )
    ledger_rows = (
        db.query(LlmCreditLedger)
        .filter(LlmCreditLedger.user_id == user.id)
        .order_by(LlmCreditLedger.created_at.desc())
        .all()
    )
    positions = (
        db.query(Position)
        .filter(Position.user_id == user.id)
        .order_by(Position.opened_at.desc())
        .all()
    )
    tickets = (
        db.query(SupportTicket)
        .filter(SupportTicket.user_id == user.id)
        .order_by(SupportTicket.updated_at.desc())
        .all()
    )
    # Vault metadata previews ONLY — never decrypts secrets
    vault_meta = [
        {
            "secret_type": item["secret_type"],
            "masked_preview": item["masked_preview"],
            "is_valid": item["is_valid"],
            "permissions": item["permissions"],
            "updated_at": item["updated_at"].isoformat() if item["updated_at"] else None,
        }
        for item in list_user_secrets_metadata(db, user.id)
    ]

    return {
        "profile": {
            "id": user.id,
            "email": user.email,
            "full_name": user.full_name,
            "phone": user.phone,
            "role": user.role,
            "is_active": user.is_active,
            "onboarding_step": user.onboarding_step,
            "llm_mode": user.llm_mode,
            "trading_mode": user.trading_mode,
            "order_authorized": user.order_authorized,
            "bnb_fee_enabled": user.bnb_fee_enabled,
            "basket_count": user.basket_count,
            "llm_credit_balance_brl": str(llm_balance),
            "binance_connected": binance_connected,
            "gemini_connected": gemini_connected,
            "created_at": user.created_at.isoformat() if user.created_at else None,
            "updated_at": user.updated_at.isoformat() if user.updated_at else None,
        },
        "subscription": (
            {
                "id": sub.id,
                "plan_slug": plan.slug if plan else None,
                "plan_name": plan.name if plan else None,
                "price_brl": str(Decimal(str(plan.price_brl)).quantize(Decimal("0.01"))) if plan else None,
                "status": sub.status,
                "payment_status": sub.payment_status,
                "mp_subscription_id": sub.mp_subscription_id,
                "mp_payment_id": sub.mp_payment_id,
                "card_brand": sub.card_brand,
                "card_last4": sub.card_last4,
                "initial_bonus_granted": sub.initial_bonus_granted,
                "current_period_start": sub.current_period_start.isoformat() if sub.current_period_start else None,
                "current_period_end": sub.current_period_end.isoformat() if sub.current_period_end else None,
                "created_at": sub.created_at.isoformat() if sub.created_at else None,
            }
            if sub
            else None
        ),
        "transactions": [
            {
                "id": tx.id,
                "kind": tx.kind,
                "amount_brl": str(Decimal(str(tx.amount_brl)).quantize(Decimal("0.01"))),
                "status": tx.status,
                "provider": tx.provider,
                "external_id": tx.external_id,
                "card_brand": tx.card_brand,
                "card_last4": tx.card_last4,
                "created_at": tx.created_at.isoformat() if tx.created_at else None,
            }
            for tx in transactions
        ],
        "llm_ledger": [
            {
                "id": entry.id,
                "entry_type": entry.entry_type,
                "amount_brl": str(Decimal(str(entry.amount_brl)).quantize(Decimal("0.0001"))),
                "balance_after_brl": str(Decimal(str(entry.balance_after_brl)).quantize(Decimal("0.0001"))),
                "tokens_input": entry.tokens_input,
                "tokens_output": entry.tokens_output,
                "model_name": entry.model_name,
                "description": entry.description,
                "reference_id": entry.reference_id,
                "created_at": entry.created_at.isoformat() if entry.created_at else None,
            }
            for entry in ledger_rows
        ],
        "positions": [
            {
                "id": pos.id,
                "trading_mode": pos.trading_mode,
                "symbol": pos.symbol,
                "base_asset": pos.base_asset,
                "entry_price": str(pos.entry_price),
                "quantity": str(pos.quantity),
                "quote_spent_usdt": str(pos.quote_spent_usdt),
                "take_profit_price": str(pos.take_profit_price),
                "stop_trigger_price": str(pos.stop_trigger_price),
                "stop_limit_price": str(pos.stop_limit_price),
                "status": pos.status,
                "exit_price": str(pos.exit_price) if pos.exit_price is not None else None,
                "realized_pnl_usdt": str(pos.realized_pnl_usdt) if pos.realized_pnl_usdt is not None else None,
                "opened_at": pos.opened_at.isoformat() if pos.opened_at else None,
                "closed_at": pos.closed_at.isoformat() if pos.closed_at else None,
            }
            for pos in positions
        ],
        "vault_secrets": vault_meta,
        "support_tickets": [_serialize_ticket_with_client(db, t, user) for t in tickets],
    }


@router.patch("/clients/{user_id}")
def update_client(
    user_id: str,
    payload: AdminClientPatchRequest,
    request: Request,
    admin_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    user = db.query(User).filter(User.id == user_id, User.role == "client").first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cliente não encontrado.")

    audit_changes: dict[str, Any] = {}

    if payload.is_active is not None:
        audit_changes["is_active"] = {"from": user.is_active, "to": payload.is_active}
        user.is_active = payload.is_active

    if payload.subscription_status is not None:
        sub, _ = _get_latest_subscription(db, user.id)
        if not sub:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cliente não possui assinatura para alterar status.",
            )
        audit_changes["subscription_status"] = {"from": sub.status, "to": payload.subscription_status}
        sub.status = payload.subscription_status
        if payload.subscription_status == "active" and sub.current_period_end is None:
            now = utcnow()
            sub.current_period_start = now
            sub.current_period_end = now + timedelta(days=30)

    if payload.llm_credit_adjustment_brl is not None and payload.llm_credit_adjustment_brl != Decimal("0"):
        reason = (payload.adjustment_reason or "Ajuste manual administrativo de créditos IA").strip()
        adj_amount = Decimal(str(payload.llm_credit_adjustment_brl)).quantize(Decimal("0.0001"))
        entry = _add_llm_credit(
            db=db,
            user_id=user.id,
            amount_brl=adj_amount,
            entry_type="admin_adjustment",
            description=reason,
            reference_id=f"admin:{admin_user.id}",
        )
        audit_changes["llm_credit_adjustment_brl"] = {
            "amount_brl": str(adj_amount),
            "reason": reason,
            "ledger_entry_id": entry.id,
            "balance_after_brl": str(entry.balance_after_brl),
        }

    db.commit()
    db.refresh(user)

    record_audit(
        db,
        action="admin.client_updated",
        resource_type="user",
        user_id=admin_user.id,
        actor_role="admin",
        resource_id=user.id,
        ip_address=request.client.host if request.client else None,
        metadata={"target_user_id": user.id, "changes": audit_changes},
    )

    return {
        "client": _serialize_client_row(db, user),
        "changes": audit_changes,
    }


@router.get("/support/tickets")
def list_all_support_tickets(
    ticket_status: str | None = Query(default=None, alias="status"),
    db: Session = Depends(get_db),
):
    query = db.query(SupportTicket).order_by(SupportTicket.updated_at.desc())
    if ticket_status:
        query = query.filter(SupportTicket.status == ticket_status.strip().lower())
    tickets = query.all()

    user_ids = {t.user_id for t in tickets}
    users_by_id = (
        {u.id: u for u in db.query(User).filter(User.id.in_(user_ids)).all()}
        if user_ids
        else {}
    )
    return [_serialize_ticket_with_client(db, t, users_by_id.get(t.user_id)) for t in tickets]


@router.post("/support/tickets/{ticket_id}/reply", status_code=status.HTTP_201_CREATED)
def reply_support_ticket(
    ticket_id: str,
    payload: AdminSupportReplyRequest,
    request: Request,
    admin_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    ticket = db.query(SupportTicket).filter(SupportTicket.id == ticket_id).first()
    if not ticket:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Chamado não encontrado.")

    msg = SupportMessage(
        ticket_id=ticket.id,
        sender_id=admin_user.id,
        sender_role="admin",
        body=payload.body.strip(),
    )
    db.add(msg)

    new_status = payload.status or "in_progress"
    old_status = ticket.status
    ticket.status = new_status
    ticket.updated_at = utcnow()
    db.commit()
    db.refresh(msg)
    db.refresh(ticket)

    record_audit(
        db,
        action="admin.support_ticket_replied",
        resource_type="support_ticket",
        user_id=admin_user.id,
        actor_role="admin",
        resource_id=ticket.id,
        ip_address=request.client.host if request.client else None,
        metadata={
            "ticket_id": ticket.id,
            "client_user_id": ticket.user_id,
            "message_id": msg.id,
            "status_from": old_status,
            "status_to": new_status,
        },
    )

    return _serialize_ticket_with_client(db, ticket)


@router.patch("/support/tickets/{ticket_id}/status")
def update_support_ticket_status(
    ticket_id: str,
    payload: SupportTicketStatusUpdate,
    request: Request,
    admin_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    ticket = db.query(SupportTicket).filter(SupportTicket.id == ticket_id).first()
    if not ticket:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Chamado não encontrado.")

    old_status = ticket.status
    ticket.status = payload.status
    ticket.updated_at = utcnow()
    db.commit()
    db.refresh(ticket)

    record_audit(
        db,
        action="admin.support_ticket_status_updated",
        resource_type="support_ticket",
        user_id=admin_user.id,
        actor_role="admin",
        resource_id=ticket.id,
        ip_address=request.client.host if request.client else None,
        metadata={
            "ticket_id": ticket.id,
            "client_user_id": ticket.user_id,
            "status_from": old_status,
            "status_to": payload.status,
        },
    )

    return _serialize_ticket_with_client(db, ticket)


@router.get("/audit-logs")
def list_audit_logs(
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(AuditLog)
        .order_by(AuditLog.created_at.desc())
        .limit(limit)
        .all()
    )
    results = []
    for row in rows:
        try:
            meta = json.loads(row.metadata_json or "{}")
        except Exception:
            meta = {}
        results.append(
            {
                "id": row.id,
                "user_id": row.user_id,
                "actor_role": row.actor_role,
                "action": row.action,
                "resource_type": row.resource_type,
                "resource_id": row.resource_id,
                "ip_address": row.ip_address,
                "metadata": meta,
                "created_at": row.created_at.isoformat() if row.created_at else None,
            }
        )
    return results
