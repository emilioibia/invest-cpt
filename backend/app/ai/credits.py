"""LLM FinOps Credit Ledger for Clean B Invest.

Tracks platform AI credit grants (50% initial plan bonus, top-ups, admin adjustments)
and transparent per-turn BRL usage debits per tenant.
"""

from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models import LlmCreditLedger

# Transparent BRL pricing per token (Gemini 2.5 Flash tier + platform orchestration)
INPUT_COST_PER_TOKEN_BRL = Decimal("0.000004")
OUTPUT_COST_PER_TOKEN_BRL = Decimal("0.000016")
MIN_TURN_COST_BRL = Decimal("0.01")

BRL_BALANCE_QUANT = Decimal("0.0001")
BRL_CENT_QUANT = Decimal("0.01")


def get_credit_balance(db: Session, user_id: str) -> Decimal:
    """Return the current net LLM credit balance (in BRL) for a user."""
    total = (
        db.query(func.coalesce(func.sum(LlmCreditLedger.amount_brl), 0))
        .filter(LlmCreditLedger.user_id == user_id)
        .scalar()
    )
    return Decimal(str(total)).quantize(BRL_BALANCE_QUANT, rounding=ROUND_HALF_UP)


def add_llm_credit(
    db: Session,
    user_id: str,
    amount_brl: Decimal,
    entry_type: str,
    description: str,
    reference_id: str | None = None,
) -> LlmCreditLedger:
    """Add a credit entry (or admin adjustment) to the user's LLM credit ledger."""
    amount = Decimal(str(amount_brl)).quantize(BRL_BALANCE_QUANT, rounding=ROUND_HALF_UP)
    if entry_type != "admin_adjustment" and amount <= Decimal("0"):
        raise ValueError("Credit amount must be positive.")

    current_balance = get_credit_balance(db, user_id)
    new_balance = (current_balance + amount).quantize(BRL_BALANCE_QUANT, rounding=ROUND_HALF_UP)

    entry = LlmCreditLedger(
        user_id=user_id,
        entry_type=entry_type,
        amount_brl=amount,
        balance_after_brl=new_balance,
        tokens_input=0,
        tokens_output=0,
        model_name=None,
        description=description[:255],
        reference_id=reference_id,
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return entry


def grant_initial_plan_credit(
    db: Session,
    user_id: str,
    plan_price_brl: Decimal,
    reference_id: str,
) -> LlmCreditLedger:
    """Grant the one-time 50% initial plan LLM credit bonus idempotently.

    If an `initial_plan_bonus` entry already exists for this user, returns the
    existing entry without granting a duplicate bonus.
    """
    existing = (
        db.query(LlmCreditLedger)
        .filter(
            LlmCreditLedger.user_id == user_id,
            LlmCreditLedger.entry_type == "initial_plan_bonus",
        )
        .first()
    )
    if existing:
        return existing

    price = Decimal(str(plan_price_brl))
    bonus_brl = (price * Decimal("0.50")).quantize(BRL_CENT_QUANT, rounding=ROUND_HALF_UP)

    return add_llm_credit(
        db=db,
        user_id=user_id,
        amount_brl=bonus_brl,
        entry_type="initial_plan_bonus",
        description=f"Bônus inicial de IA (50% do 1º plano de R$ {price.quantize(BRL_CENT_QUANT)})",
        reference_id=reference_id,
    )


def calculate_usage_cost_brl(tokens_input: int, tokens_output: int) -> Decimal:
    """Calculate transparent BRL cost for an LLM turn.

    Pricing: R$ 0.000004 / input token + R$ 0.000016 / output token,
    with a predictable minimum of R$ 0.01 per platform-billed turn.
    """
    in_tokens = max(0, int(tokens_input))
    out_tokens = max(0, int(tokens_output))
    raw_cost = (
        Decimal(in_tokens) * INPUT_COST_PER_TOKEN_BRL
        + Decimal(out_tokens) * OUTPUT_COST_PER_TOKEN_BRL
    )
    effective = max(MIN_TURN_COST_BRL, raw_cost)
    return effective.quantize(BRL_CENT_QUANT, rounding=ROUND_HALF_UP)


def debit_llm_usage(
    db: Session,
    user_id: str,
    tokens_input: int,
    tokens_output: int,
    model_name: str,
    description: str,
) -> tuple[Decimal, Decimal]:
    """Debit platform LLM credit usage for a turn and return (cost_brl, balance_after_brl)."""
    current_balance = get_credit_balance(db, user_id)
    if current_balance <= Decimal("0"):
        return Decimal("0.00"), current_balance

    computed_cost = calculate_usage_cost_brl(tokens_input, tokens_output)
    actual_debit = min(computed_cost, current_balance).quantize(
        BRL_BALANCE_QUANT, rounding=ROUND_HALF_UP
    )
    balance_after = (current_balance - actual_debit).quantize(
        BRL_BALANCE_QUANT, rounding=ROUND_HALF_UP
    )

    entry = LlmCreditLedger(
        user_id=user_id,
        entry_type="usage_debit",
        amount_brl=-actual_debit,
        balance_after_brl=balance_after,
        tokens_input=max(0, int(tokens_input)),
        tokens_output=max(0, int(tokens_output)),
        model_name=model_name[:64] if model_name else None,
        description=description[:255],
        reference_id=None,
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return actual_debit, balance_after


def list_ledger_entries(db: Session, user_id: str, limit: int = 50) -> list[LlmCreditLedger]:
    """Return the user's most recent LLM credit ledger entries."""
    return (
        db.query(LlmCreditLedger)
        .filter(LlmCreditLedger.user_id == user_id)
        .order_by(LlmCreditLedger.created_at.desc(), LlmCreditLedger.id.desc())
        .limit(limit)
        .all()
    )
