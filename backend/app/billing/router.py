"""Billing (Mercado Pago), LLM credit ledger, and client support endpoints."""

from datetime import datetime, timedelta
from decimal import Decimal
import json
from typing import Any, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.billing import mercado_pago
from app.billing.mercado_pago import PaymentError
from app.config import get_settings
from app.core.audit import record_audit
from app.core.deps import get_current_user
from app.database import get_db
from app.models import (
    LlmCreditLedger,
    PaymentTransaction,
    Plan,
    Subscription,
    SupportMessage,
    SupportTicket,
    User,
    utcnow,
)
from app.schemas import (
    LlmTopupRequest,
    PixSubscribeRequest,
    PixTopupRequest,
    PlanOut,
    SubscribeCardRequest,
    SupportMessageCreate,
    SupportTicketCreate,
)

router = APIRouter(tags=["billing-support"])


class MercadoPagoWebhookPayload(BaseModel):
    external_id: str = Field(min_length=1, max_length=128)
    user_id: str | None = None
    status: Literal["pending", "approved", "rejected", "refunded"]
    kind: Literal["subscription", "llm_topup"] | None = None
    plan_slug: str | None = None
    amount_brl: Decimal | None = None


def get_llm_balance(db: Session, user_id: str) -> Decimal:
    total = (
        db.query(func.coalesce(func.sum(LlmCreditLedger.amount_brl), 0))
        .filter(LlmCreditLedger.user_id == user_id)
        .scalar()
    )
    return Decimal(str(total)).quantize(Decimal("0.0001"))


def _add_llm_credit(
    db: Session,
    user_id: str,
    amount_brl: Decimal,
    entry_type: str,
    description: str,
    reference_id: str | None = None,
) -> LlmCreditLedger:
    """Append a credit/adjustment entry to LlmCreditLedger with accurate running balance."""
    delta = Decimal(str(amount_brl)).quantize(Decimal("0.000001"))
    current_balance = get_llm_balance(db, user_id)
    balance_after = (current_balance + delta).quantize(Decimal("0.000001"))

    entry = LlmCreditLedger(
        user_id=user_id,
        entry_type=entry_type,
        amount_brl=delta,
        balance_after_brl=balance_after,
        description=description[:255],
        reference_id=reference_id,
    )
    db.add(entry)
    db.flush()
    return entry


def _grant_initial_50pct_bonus(
    db: Session,
    user_id: str,
    plan: Plan,
    reference_id: str,
) -> Decimal:
    """Grant the one-time 50% initial LLM credit bonus for a user (strictly idempotent)."""
    existing = (
        db.query(LlmCreditLedger)
        .filter(
            LlmCreditLedger.user_id == user_id,
            LlmCreditLedger.entry_type == "initial_plan_bonus",
        )
        .first()
    )
    if existing is not None:
        return Decimal("0.00")

    expected_50pct = (Decimal(str(plan.price_brl)) * Decimal("0.50")).quantize(Decimal("0.01"))
    plan_bonus = (
        Decimal(str(plan.initial_llm_credit_brl)).quantize(Decimal("0.01"))
        if plan.initial_llm_credit_brl is not None
        else expected_50pct
    )

    _add_llm_credit(
        db=db,
        user_id=user_id,
        amount_brl=plan_bonus,
        entry_type="initial_plan_bonus",
        description=f"Bônus inicial de 50% em créditos IA — Plano {plan.name}",
        reference_id=reference_id,
    )
    return plan_bonus


def _serialize_plan(plan: Plan) -> PlanOut:
    try:
        features = json.loads(plan.features_json or "[]")
        if not isinstance(features, list):
            features = []
    except Exception:
        features = []

    return PlanOut(
        id=plan.id,
        slug=plan.slug,
        name=plan.name,
        description=plan.description,
        price_brl=Decimal(str(plan.price_brl)).quantize(Decimal("0.01")),
        initial_llm_credit_brl=Decimal(str(plan.initial_llm_credit_brl)).quantize(Decimal("0.01")),
        max_baskets=plan.max_baskets,
        features=[str(f) for f in features],
        is_active=plan.is_active,
    )


def _serialize_subscription(sub: Subscription, plan: Plan | None) -> dict[str, Any]:
    return {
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


def _serialize_transaction(tx: PaymentTransaction) -> dict[str, Any]:
    return {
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


def _serialize_support_message(msg: SupportMessage) -> dict[str, Any]:
    return {
        "id": msg.id,
        "ticket_id": msg.ticket_id,
        "sender_id": msg.sender_id,
        "sender_role": msg.sender_role,
        "body": msg.body,
        "created_at": msg.created_at.isoformat() if msg.created_at else None,
    }


def _serialize_support_ticket(db: Session, ticket: SupportTicket) -> dict[str, Any]:
    messages = (
        db.query(SupportMessage)
        .filter(SupportMessage.ticket_id == ticket.id)
        .order_by(SupportMessage.created_at.asc())
        .all()
    )
    return {
        "id": ticket.id,
        "user_id": ticket.user_id,
        "subject": ticket.subject,
        "status": ticket.status,
        "priority": ticket.priority,
        "created_at": ticket.created_at.isoformat() if ticket.created_at else None,
        "updated_at": ticket.updated_at.isoformat() if ticket.updated_at else None,
        "messages": [_serialize_support_message(m) for m in messages],
    }


def _apply_transaction_status_change(
    db: Session,
    existing_tx: PaymentTransaction,
    new_status: str,
    now: datetime,
) -> Decimal:
    """Idempotently apply a payment status transition to subscriptions and LLM credits."""
    bonus_granted = Decimal("0.00")
    existing_tx.status = new_status
    user = db.query(User).filter(User.id == existing_tx.user_id).first()

    if existing_tx.kind == "subscription":
        sub = (
            db.query(Subscription)
            .filter(Subscription.mp_payment_id == existing_tx.external_id)
            .first()
        )
        if sub is None and user is not None:
            sub = (
                db.query(Subscription)
                .filter(Subscription.user_id == user.id)
                .order_by(Subscription.created_at.desc())
                .first()
            )
        if sub is not None:
            sub.payment_status = new_status
            if new_status == "approved":
                prior_active = (
                    db.query(Subscription)
                    .filter(
                        Subscription.user_id == sub.user_id,
                        Subscription.status == "active",
                        Subscription.id != sub.id,
                    )
                    .all()
                )
                for old_sub in prior_active:
                    old_sub.status = "canceled"

                sub.status = "active"
                if sub.current_period_start is None:
                    sub.current_period_start = now
                    sub.current_period_end = now + timedelta(days=30)

                plan = db.query(Plan).filter(Plan.id == sub.plan_id).first()
                if plan is not None:
                    bonus_granted = _grant_initial_50pct_bonus(
                        db=db,
                        user_id=sub.user_id,
                        plan=plan,
                        reference_id=existing_tx.external_id,
                    )
                    if bonus_granted > Decimal("0.00"):
                        sub.initial_bonus_granted = True
                    if user is not None:
                        user.basket_count = min(user.basket_count, plan.max_baskets)
            elif new_status == "rejected":
                sub.status = "past_due"
            elif new_status == "refunded":
                sub.status = "canceled"
    elif existing_tx.kind == "llm_topup" and new_status == "approved":
        already_credited = (
            db.query(LlmCreditLedger)
            .filter(
                LlmCreditLedger.user_id == existing_tx.user_id,
                LlmCreditLedger.entry_type == "topup",
                LlmCreditLedger.reference_id == existing_tx.external_id,
            )
            .first()
        )
        if already_credited is None:
            _add_llm_credit(
                db=db,
                user_id=existing_tx.user_id,
                amount_brl=Decimal(str(existing_tx.amount_brl)),
                entry_type="topup",
                description=f"Recarga de créditos IA confirmada (R$ {existing_tx.amount_brl:.2f})",
                reference_id=existing_tx.external_id,
            )

    return bonus_granted


def _charge_card_payload(
    *,
    payload: SubscribeCardRequest | LlmTopupRequest,
    amount_brl: Decimal,
    payer_email: str,
    description: str,
    external_reference: str,
) -> dict[str, Any]:
    """Route card checkout through PCI-compliant Card Brick token or sandbox simulator."""
    if payload.card_token:
        return mercado_pago.charge_tokenized_card(
            amount_brl=amount_brl,
            card_token=payload.card_token,
            payer_email=payload.payer_email or payer_email,
            description=description,
            payment_method_id=payload.payment_method_id,
            issuer_id=str(payload.issuer_id) if payload.issuer_id is not None else None,
            installments=payload.installments,
            payer_doc_type=payload.payer_doc_type,
            payer_doc_number=payload.payer_doc_number,
            external_reference=external_reference,
        )

    if (
        payload.card_number
        and payload.card_holder_name
        and payload.expiration_month is not None
        and payload.expiration_year is not None
        and payload.security_code
    ):
        return mercado_pago.charge_credit_card(
            amount_brl=amount_brl,
            card_number=payload.card_number,
            card_holder_name=payload.card_holder_name,
            exp_month=payload.expiration_month,
            exp_year=payload.expiration_year,
            security_code=payload.security_code,
            payer_email=payer_email,
            description=description,
            payer_doc_number=payload.payer_doc_number,
        )

    raise PaymentError(
        "Informe o token do checkout Mercado Pago (Card Payment Brick) ou utilize Pix.",
        status_code=400,
    )


@router.get("/api/billing/config")
def get_billing_config():
    """Public checkout configuration so frontend activates MP Card Brick at runtime."""
    settings = get_settings()
    mp_pub = (settings.mercado_pago_public_key or "").strip()
    mp_tok = (settings.mercado_pago_access_token or "").strip()
    configured = bool(mp_pub and mp_tok)
    return {
        "mercado_pago_public_key": mp_pub or None,
        "mercado_pago_configured": configured,
        "card_brick_enabled": bool(mp_pub),
        "sandbox_mode": bool(settings.allow_sandbox_payments and not mp_tok),
        "pix_enabled": True,
        "webhook_url": mercado_pago.public_webhook_url(),
    }


@router.get("/api/billing/plans", response_model=list[PlanOut])
def list_plans(db: Session = Depends(get_db)):
    plans = (
        db.query(Plan)
        .filter(Plan.is_active.is_(True))
        .order_by(Plan.price_brl.asc())
        .all()
    )
    return [_serialize_plan(p) for p in plans]


@router.post("/api/billing/subscribe")
def subscribe_plan(
    payload: SubscribeCardRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    plan = (
        db.query(Plan)
        .filter(Plan.slug == payload.plan_slug.strip(), Plan.is_active.is_(True))
        .first()
    )
    if not plan:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Plano selecionado não encontrado ou inativo.",
        )

    try:
        charge = _charge_card_payload(
            payload=payload,
            amount_brl=Decimal(str(plan.price_brl)),
            payer_email=current_user.email,
            description=f"Assinatura Bclean Invest — {plan.name}",
            external_reference=f"bclean:subscription:{current_user.id}:{plan.slug}",
        )
    except PaymentError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

    tx = PaymentTransaction(
        user_id=current_user.id,
        kind="subscription",
        amount_brl=plan.price_brl,
        status=charge["status"],
        provider="mercado_pago",
        external_id=charge["mp_payment_id"],
        card_brand=charge["card_brand"],
        card_last4=charge["card_last4"],
        metadata_json=json.dumps(
            {
                "plan_slug": plan.slug,
                "plan_name": plan.name,
                "payment_method": charge.get("payment_method", "credit_card"),
                "status_detail": charge.get("status_detail", ""),
                "sandbox": bool(charge.get("sandbox", False)),
            }
        ),
    )
    db.add(tx)
    db.flush()

    ip_address = request.client.host if request.client else None

    if charge["status"] == "rejected":
        db.commit()
        record_audit(
            db,
            action="billing.subscription_rejected",
            resource_type="payment_transaction",
            user_id=current_user.id,
            actor_role=current_user.role,
            resource_id=tx.id,
            ip_address=ip_address,
            metadata={
                "plan_slug": plan.slug,
                "external_id": tx.external_id,
                "card_brand": tx.card_brand,
                "card_last4": tx.card_last4,
                "status_detail": charge.get("status_detail", ""),
            },
        )
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail="Pagamento recusado pela operadora do cartão. Verifique os dados ou utilize outro cartão.",
        )

    now = utcnow()
    granted_bonus = Decimal("0.00")

    if charge["status"] == "approved":
        prior_active = (
            db.query(Subscription)
            .filter(Subscription.user_id == current_user.id, Subscription.status == "active")
            .all()
        )
        for old_sub in prior_active:
            old_sub.status = "canceled"

        granted_bonus = _grant_initial_50pct_bonus(
            db=db,
            user_id=current_user.id,
            plan=plan,
            reference_id=tx.external_id,
        )
        sub = Subscription(
            user_id=current_user.id,
            plan_id=plan.id,
            status="active",
            payment_status="approved",
            mp_subscription_id=f"sub_{tx.external_id}",
            mp_payment_id=tx.external_id,
            card_brand=charge["card_brand"],
            card_last4=charge["card_last4"],
            initial_bonus_granted=granted_bonus > Decimal("0.00"),
            current_period_start=now,
            current_period_end=now + timedelta(days=30),
        )
        current_user.basket_count = min(current_user.basket_count, plan.max_baskets)
    else:
        sub = Subscription(
            user_id=current_user.id,
            plan_id=plan.id,
            status="pending",
            payment_status=charge["status"],
            mp_subscription_id=f"sub_{tx.external_id}",
            mp_payment_id=tx.external_id,
            card_brand=charge["card_brand"],
            card_last4=charge["card_last4"],
            initial_bonus_granted=False,
        )

    db.add(sub)
    db.commit()
    db.refresh(sub)
    db.refresh(tx)

    balance = get_llm_balance(db, current_user.id)

    record_audit(
        db,
        action="billing.subscription_created",
        resource_type="subscription",
        user_id=current_user.id,
        actor_role=current_user.role,
        resource_id=sub.id,
        ip_address=ip_address,
        metadata={
            "plan_slug": plan.slug,
            "amount_brl": str(plan.price_brl),
            "status": sub.status,
            "payment_status": sub.payment_status,
            "card_brand": sub.card_brand,
            "card_last4": sub.card_last4,
            "external_id": tx.external_id,
            "llm_credit_granted_brl": str(granted_bonus),
        },
    )

    return {
        "subscription": _serialize_subscription(sub, plan),
        "transaction": _serialize_transaction(tx),
        "llm_credit_granted_brl": str(granted_bonus.quantize(Decimal("0.01"))),
        "llm_credit_balance_brl": str(balance),
    }


@router.post("/api/billing/topup-llm")
def topup_llm_credits(
    payload: LlmTopupRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    amount_brl = Decimal(str(payload.amount_brl)).quantize(Decimal("0.01"))
    try:
        charge = _charge_card_payload(
            payload=payload,
            amount_brl=amount_brl,
            payer_email=current_user.email,
            description=f"Recarga de créditos IA Bclean Invest — R$ {amount_brl:.2f}",
            external_reference=f"bclean:llm_topup:{current_user.id}",
        )
    except PaymentError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

    tx = PaymentTransaction(
        user_id=current_user.id,
        kind="llm_topup",
        amount_brl=amount_brl,
        status=charge["status"],
        provider="mercado_pago",
        external_id=charge["mp_payment_id"],
        card_brand=charge["card_brand"],
        card_last4=charge["card_last4"],
        metadata_json=json.dumps(
            {
                "payment_method": charge.get("payment_method", "credit_card"),
                "status_detail": charge.get("status_detail", ""),
                "sandbox": bool(charge.get("sandbox", False)),
            }
        ),
    )
    db.add(tx)
    db.flush()

    ip_address = request.client.host if request.client else None

    if charge["status"] == "rejected":
        db.commit()
        record_audit(
            db,
            action="billing.llm_topup_rejected",
            resource_type="payment_transaction",
            user_id=current_user.id,
            actor_role=current_user.role,
            resource_id=tx.id,
            ip_address=ip_address,
            metadata={
                "amount_brl": str(amount_brl),
                "external_id": tx.external_id,
                "card_brand": tx.card_brand,
                "card_last4": tx.card_last4,
            },
        )
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail="Recarga recusada pela operadora do cartão.",
        )

    if charge["status"] == "approved":
        _add_llm_credit(
            db=db,
            user_id=current_user.id,
            amount_brl=amount_brl,
            entry_type="topup",
            description=f"Recarga de créditos IA via cartão (R$ {amount_brl:.2f})",
            reference_id=tx.external_id,
        )

    db.commit()
    db.refresh(tx)

    balance = get_llm_balance(db, current_user.id)

    record_audit(
        db,
        action="billing.llm_topup",
        resource_type="payment_transaction",
        user_id=current_user.id,
        actor_role=current_user.role,
        resource_id=tx.id,
        ip_address=ip_address,
        metadata={
            "amount_brl": str(amount_brl),
            "status": tx.status,
            "card_brand": tx.card_brand,
            "card_last4": tx.card_last4,
            "external_id": tx.external_id,
            "llm_credit_balance_brl": str(balance),
        },
    )

    return {
        "transaction": _serialize_transaction(tx),
        "llm_credit_balance_brl": str(balance),
    }


@router.post("/api/billing/pix/subscribe", status_code=status.HTTP_201_CREATED)
def pix_subscribe_plan(
    payload: PixSubscribeRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    plan = (
        db.query(Plan)
        .filter(Plan.slug == payload.plan_slug.strip(), Plan.is_active.is_(True))
        .first()
    )
    if not plan:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Plano selecionado não encontrado ou inativo.",
        )

    amount_brl = Decimal(str(plan.price_brl)).quantize(Decimal("0.01"))
    try:
        pix = mercado_pago.create_pix_payment(
            amount_brl=amount_brl,
            payer_email=current_user.email,
            payer_name=current_user.full_name,
            description=f"Assinatura Bclean Invest — {plan.name}",
            payer_doc_number=payload.payer_doc_number,
            payer_doc_type=payload.payer_doc_type,
            external_reference=f"bclean:subscription:{current_user.id}:{plan.slug}",
        )
    except PaymentError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

    tx = PaymentTransaction(
        user_id=current_user.id,
        kind="subscription",
        amount_brl=amount_brl,
        status=pix["status"],
        provider="mercado_pago",
        external_id=pix["mp_payment_id"],
        card_brand="Pix",
        card_last4=None,
        metadata_json=json.dumps(
            {
                "plan_slug": plan.slug,
                "plan_name": plan.name,
                "payment_method": "pix",
                "status_detail": pix.get("status_detail", ""),
                "expires_at": pix.get("expires_at"),
                "sandbox": bool(pix.get("sandbox", False)),
            }
        ),
    )
    db.add(tx)
    db.flush()

    sub = Subscription(
        user_id=current_user.id,
        plan_id=plan.id,
        status="pending",
        payment_status=pix["status"],
        mp_subscription_id=f"sub_{tx.external_id}",
        mp_payment_id=tx.external_id,
        card_brand="Pix",
        card_last4=None,
        initial_bonus_granted=False,
    )
    db.add(sub)
    db.commit()
    db.refresh(tx)
    db.refresh(sub)

    record_audit(
        db,
        action="billing.pix_subscription_created",
        resource_type="payment_transaction",
        user_id=current_user.id,
        actor_role=current_user.role,
        resource_id=tx.id,
        ip_address=request.client.host if request.client else None,
        metadata={
            "plan_slug": plan.slug,
            "amount_brl": str(amount_brl),
            "external_id": tx.external_id,
            "sandbox": bool(pix.get("sandbox", False)),
        },
    )

    return {
        "subscription": _serialize_subscription(sub, plan),
        "transaction": _serialize_transaction(tx),
        "pix": {
            "qr_code": pix.get("qr_code"),
            "qr_code_base64": pix.get("qr_code_base64"),
            "ticket_url": pix.get("ticket_url"),
            "expires_at": pix.get("expires_at"),
            "sandbox": bool(pix.get("sandbox", False)),
        },
    }


@router.post("/api/billing/pix/topup-llm", status_code=status.HTTP_201_CREATED)
def pix_topup_llm(
    payload: PixTopupRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    amount_brl = Decimal(str(payload.amount_brl)).quantize(Decimal("0.01"))
    try:
        pix = mercado_pago.create_pix_payment(
            amount_brl=amount_brl,
            payer_email=current_user.email,
            payer_name=current_user.full_name,
            description=f"Recarga de créditos IA Bclean Invest — R$ {amount_brl:.2f}",
            payer_doc_number=payload.payer_doc_number,
            payer_doc_type=payload.payer_doc_type,
            external_reference=f"bclean:llm_topup:{current_user.id}",
        )
    except PaymentError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

    tx = PaymentTransaction(
        user_id=current_user.id,
        kind="llm_topup",
        amount_brl=amount_brl,
        status=pix["status"],
        provider="mercado_pago",
        external_id=pix["mp_payment_id"],
        card_brand="Pix",
        card_last4=None,
        metadata_json=json.dumps(
            {
                "payment_method": "pix",
                "status_detail": pix.get("status_detail", ""),
                "expires_at": pix.get("expires_at"),
                "sandbox": bool(pix.get("sandbox", False)),
            }
        ),
    )
    db.add(tx)
    db.commit()
    db.refresh(tx)

    record_audit(
        db,
        action="billing.pix_topup_created",
        resource_type="payment_transaction",
        user_id=current_user.id,
        actor_role=current_user.role,
        resource_id=tx.id,
        ip_address=request.client.host if request.client else None,
        metadata={
            "amount_brl": str(amount_brl),
            "external_id": tx.external_id,
            "sandbox": bool(pix.get("sandbox", False)),
        },
    )

    return {
        "transaction": _serialize_transaction(tx),
        "pix": {
            "qr_code": pix.get("qr_code"),
            "qr_code_base64": pix.get("qr_code_base64"),
            "ticket_url": pix.get("ticket_url"),
            "expires_at": pix.get("expires_at"),
            "sandbox": bool(pix.get("sandbox", False)),
        },
    }


@router.get("/api/billing/transactions/{tx_id}/status")
def get_transaction_status(
    tx_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tx = (
        db.query(PaymentTransaction)
        .filter(
            PaymentTransaction.id == tx_id,
            PaymentTransaction.user_id == current_user.id,
        )
        .first()
    )
    if not tx:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transação não encontrada.")

    # When MP is live and payment is still pending, reconcile directly against MP API
    settings = get_settings()
    if (
        tx.status == "pending"
        and settings.mercado_pago_access_token
        and tx.external_id
        and not tx.external_id.startswith("mp_sandbox_")
    ):
        try:
            remote = mercado_pago.fetch_payment(tx.external_id)
            if remote["status"] != tx.status:
                _apply_transaction_status_change(db, tx, remote["status"], utcnow())
                db.commit()
                db.refresh(tx)
        except PaymentError:
            pass

    return {
        "transaction": _serialize_transaction(tx),
        "llm_credit_balance_brl": str(get_llm_balance(db, current_user.id)),
    }


@router.post("/api/billing/transactions/{tx_id}/simulate-pix-approve")
def simulate_pix_approve(
    tx_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Sandbox-only helper to confirm a pending Pix payment when MP credentials are not set."""
    settings = get_settings()
    if settings.mercado_pago_access_token or not settings.allow_sandbox_payments:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Simulação de Pix disponível apenas em modo sandbox local.",
        )

    tx = (
        db.query(PaymentTransaction)
        .filter(
            PaymentTransaction.id == tx_id,
            PaymentTransaction.user_id == current_user.id,
        )
        .first()
    )
    if not tx:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transação não encontrada.")

    bonus = _apply_transaction_status_change(db, tx, "approved", utcnow())
    db.commit()
    db.refresh(tx)

    record_audit(
        db,
        action="billing.sandbox_pix_approved",
        resource_type="payment_transaction",
        user_id=current_user.id,
        actor_role=current_user.role,
        resource_id=tx.id,
        ip_address=request.client.host if request.client else None,
        metadata={"external_id": tx.external_id, "llm_credit_granted_brl": str(bonus)},
    )

    return {
        "transaction": _serialize_transaction(tx),
        "llm_credit_granted_brl": str(bonus.quantize(Decimal("0.01"))),
        "llm_credit_balance_brl": str(get_llm_balance(db, current_user.id)),
    }


@router.post("/api/billing/webhooks/mercado-pago")
async def mercado_pago_webhook(
    request: Request,
    x_signature: str | None = Header(default=None, alias="x-signature"),
    x_request_id: str | None = Header(default=None, alias="x-request-id"),
    x_webhook_signature: str | None = Header(default=None, alias="X-Webhook-Signature"),
    db: Session = Depends(get_db),
):
    raw_body = await request.body()
    now = utcnow()

    # 1. Official Mercado Pago Webhook v1 (x-signature + x-request-id)
    if x_signature is not None:
        try:
            body_data = json.loads(raw_body.decode("utf-8")) if raw_body else {}
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Payload de webhook inválido.",
            ) from exc

        qp = request.query_params
        body_data_obj = body_data.get("data") if isinstance(body_data, dict) else None
        data_id = (
            qp.get("data.id")
            or qp.get("id")
            or (str(body_data_obj.get("id")) if isinstance(body_data_obj, dict) and body_data_obj.get("id") is not None else None)
        )

        if not mercado_pago.verify_official_webhook_signature(x_signature, x_request_id, data_id):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Assinatura oficial do webhook Mercado Pago inválida.",
            )

        topic = (
            (body_data.get("type") if isinstance(body_data, dict) else None)
            or qp.get("type")
            or qp.get("topic")
            or ""
        ).strip().lower()
        if topic and topic != "payment":
            return {"received": True, "ignored": True, "type": topic}
        if not data_id:
            return {"received": True, "ignored": True, "reason": "missing_data_id"}

        try:
            mp_payment = mercado_pago.fetch_payment(str(data_id))
        except PaymentError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

        ext_id = str(mp_payment["mp_payment_id"])
        new_status = mp_payment["status"]
        existing_tx = (
            db.query(PaymentTransaction)
            .filter(PaymentTransaction.external_id == ext_id)
            .first()
        )
        if existing_tx is None:
            return {
                "received": True,
                "ignored": True,
                "external_id": ext_id,
                "reason": "transaction_not_found",
            }

        bonus_granted = _apply_transaction_status_change(db, existing_tx, new_status, now)
        db.commit()

        record_audit(
            db,
            action="billing.webhook_processed",
            resource_type="payment_transaction",
            user_id=existing_tx.user_id,
            actor_role="system",
            resource_id=existing_tx.id,
            ip_address=request.client.host if request.client else None,
            metadata={
                "external_id": ext_id,
                "status": new_status,
                "source": "mercado_pago_official",
                "x_request_id": x_request_id,
                "llm_credit_granted_brl": str(bonus_granted),
            },
        )

        return {
            "received": True,
            "external_id": ext_id,
            "status": new_status,
            "idempotent_replay": True,
            "llm_credit_granted_brl": str(bonus_granted.quantize(Decimal("0.01"))),
            "llm_credit_balance_brl": str(get_llm_balance(db, existing_tx.user_id)),
        }

    # 2. Legacy/Sandbox webhook format (X-Webhook-Signature over raw body)
    if not mercado_pago.verify_webhook_signature(raw_body, x_webhook_signature):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Assinatura do webhook Mercado Pago inválida.",
        )

    try:
        body_data = json.loads(raw_body.decode("utf-8"))
        payload = MercadoPagoWebhookPayload.model_validate(body_data)
    except (UnicodeDecodeError, json.JSONDecodeError, ValidationError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Payload de webhook inválido.",
        ) from exc

    bonus_granted = Decimal("0.00")
    existing_tx = (
        db.query(PaymentTransaction)
        .filter(PaymentTransaction.external_id == payload.external_id)
        .first()
    )
    idempotent_replay = existing_tx is not None

    if existing_tx is not None:
        bonus_granted = _apply_transaction_status_change(db, existing_tx, payload.status, now)
        tx_id = existing_tx.id
        target_user_id = existing_tx.user_id
    else:
        if not payload.user_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="user_id é obrigatório para novas transações via webhook.",
            )
        user = db.query(User).filter(User.id == payload.user_id).first()
        if not user:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Usuário não encontrado.")

        kind = payload.kind or "subscription"
        if kind == "subscription":
            if not payload.plan_slug:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="plan_slug é obrigatório para webhook de assinatura.",
                )
            plan = db.query(Plan).filter(Plan.slug == payload.plan_slug).first()
            if not plan:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Plano não encontrado.")

            amount = (
                Decimal(str(payload.amount_brl)).quantize(Decimal("0.01"))
                if payload.amount_brl is not None
                else Decimal(str(plan.price_brl)).quantize(Decimal("0.01"))
            )
            new_tx = PaymentTransaction(
                user_id=user.id,
                kind="subscription",
                amount_brl=amount,
                status=payload.status,
                provider="mercado_pago",
                external_id=payload.external_id,
                metadata_json=json.dumps({"plan_slug": plan.slug, "source": "webhook"}),
            )
            db.add(new_tx)
            db.flush()

            if payload.status == "approved":
                prior_active = (
                    db.query(Subscription)
                    .filter(Subscription.user_id == user.id, Subscription.status == "active")
                    .all()
                )
                for old_sub in prior_active:
                    old_sub.status = "canceled"

                bonus_granted = _grant_initial_50pct_bonus(
                    db=db,
                    user_id=user.id,
                    plan=plan,
                    reference_id=payload.external_id,
                )
                sub = Subscription(
                    user_id=user.id,
                    plan_id=plan.id,
                    status="active",
                    payment_status="approved",
                    mp_subscription_id=f"sub_{payload.external_id}",
                    mp_payment_id=payload.external_id,
                    initial_bonus_granted=bonus_granted > Decimal("0.00"),
                    current_period_start=now,
                    current_period_end=now + timedelta(days=30),
                )
                user.basket_count = min(user.basket_count, plan.max_baskets)
            else:
                sub_status = (
                    "past_due"
                    if payload.status == "rejected"
                    else ("canceled" if payload.status == "refunded" else "pending")
                )
                sub = Subscription(
                    user_id=user.id,
                    plan_id=plan.id,
                    status=sub_status,
                    payment_status=payload.status,
                    mp_subscription_id=f"sub_{payload.external_id}",
                    mp_payment_id=payload.external_id,
                    initial_bonus_granted=False,
                )
            db.add(sub)
            tx_id = new_tx.id
            target_user_id = user.id
        else:
            if payload.amount_brl is None or payload.amount_brl <= Decimal("0"):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="amount_brl positivo é obrigatório para recarga via webhook.",
                )
            amount = Decimal(str(payload.amount_brl)).quantize(Decimal("0.01"))
            new_tx = PaymentTransaction(
                user_id=user.id,
                kind="llm_topup",
                amount_brl=amount,
                status=payload.status,
                provider="mercado_pago",
                external_id=payload.external_id,
                metadata_json=json.dumps({"source": "webhook"}),
            )
            db.add(new_tx)
            db.flush()

            if payload.status == "approved":
                _add_llm_credit(
                    db=db,
                    user_id=user.id,
                    amount_brl=amount,
                    entry_type="topup",
                    description=f"Recarga de créditos IA via webhook (R$ {amount:.2f})",
                    reference_id=payload.external_id,
                )
            tx_id = new_tx.id
            target_user_id = user.id

    db.commit()

    record_audit(
        db,
        action="billing.webhook_processed",
        resource_type="payment_transaction",
        user_id=target_user_id,
        actor_role="system",
        resource_id=tx_id,
        ip_address=request.client.host if request.client else None,
        metadata={
            "external_id": payload.external_id,
            "status": payload.status,
            "idempotent_replay": idempotent_replay,
            "llm_credit_granted_brl": str(bonus_granted),
        },
    )

    return {
        "received": True,
        "external_id": payload.external_id,
        "status": payload.status,
        "idempotent_replay": idempotent_replay,
        "llm_credit_granted_brl": str(bonus_granted.quantize(Decimal("0.01"))),
        "llm_credit_balance_brl": str(get_llm_balance(db, target_user_id)),
    }


@router.get("/api/billing/transactions")
def list_my_transactions(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(PaymentTransaction)
        .filter(PaymentTransaction.user_id == current_user.id)
        .order_by(PaymentTransaction.created_at.desc())
        .all()
    )
    return [_serialize_transaction(tx) for tx in rows]


# ---------------------------------------------------------------------------
# Client Support endpoints
# ---------------------------------------------------------------------------


@router.get("/api/support/tickets")
def list_my_support_tickets(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tickets = (
        db.query(SupportTicket)
        .filter(SupportTicket.user_id == current_user.id)
        .order_by(SupportTicket.updated_at.desc())
        .all()
    )
    return [_serialize_support_ticket(db, t) for t in tickets]


@router.post("/api/support/tickets", status_code=status.HTTP_201_CREATED)
def create_support_ticket(
    payload: SupportTicketCreate,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ticket = SupportTicket(
        user_id=current_user.id,
        subject=payload.subject.strip(),
        priority=payload.priority,
        status="open",
    )
    db.add(ticket)
    db.flush()

    first_msg = SupportMessage(
        ticket_id=ticket.id,
        sender_id=current_user.id,
        sender_role="client",
        body=payload.message.strip(),
    )
    db.add(first_msg)
    db.commit()
    db.refresh(ticket)

    record_audit(
        db,
        action="support.ticket_created",
        resource_type="support_ticket",
        user_id=current_user.id,
        actor_role=current_user.role,
        resource_id=ticket.id,
        ip_address=request.client.host if request.client else None,
        metadata={"subject": ticket.subject, "priority": ticket.priority},
    )

    return _serialize_support_ticket(db, ticket)


@router.post("/api/support/tickets/{ticket_id}/messages", status_code=status.HTTP_201_CREATED)
def add_client_support_message(
    ticket_id: str,
    payload: SupportMessageCreate,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ticket = db.query(SupportTicket).filter(SupportTicket.id == ticket_id).first()
    if not ticket:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Chamado não encontrado.")
    if ticket.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Você não tem permissão para acessar este chamado.",
        )

    msg = SupportMessage(
        ticket_id=ticket.id,
        sender_id=current_user.id,
        sender_role="client",
        body=payload.body.strip(),
    )
    db.add(msg)

    if ticket.status in ("resolved", "closed"):
        ticket.status = "open"
    ticket.updated_at = utcnow()
    db.commit()
    db.refresh(msg)
    db.refresh(ticket)

    record_audit(
        db,
        action="support.message_created",
        resource_type="support_ticket",
        user_id=current_user.id,
        actor_role=current_user.role,
        resource_id=ticket.id,
        ip_address=request.client.host if request.client else None,
        metadata={"message_id": msg.id},
    )

    return {
        "message": _serialize_support_message(msg),
        "ticket": _serialize_support_ticket(db, ticket),
    }
