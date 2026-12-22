"""Quantitative trading business logic, Paper Trading engine, OCO reconciliation & portfolio service."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hmac
import json
import secrets
import time
from typing import Any, Sequence

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.audit import record_audit
from app.core.bootstrap import init_paper_balances
from app.core.vault import get_user_secret
from app.models import PaperBalance, Position, TradeProposal, User, utcnow
from app.trading.binance_client import BinanceAPIError, BinanceSpotClient
from app.trading.precision import (
    BNB_FEE_RATE,
    STANDARD_FEE_RATE,
    PrecisionError,
    calculate_oco_prices,
    floor_to_step,
    format_decimal,
    to_decimal,
    validate_notional,
)
from app.trading.scanner import get_symbol_reference, scan_market_candidates

PROPOSAL_TTL_MINUTES = 5
DUST_MAX_USDT_VALUE = Decimal("10.00")
DUST_CONVERSION_FEE_RATE = Decimal("0.02")  # Binance dust-to-BNB conversion fee (~2%)

GLOSSARY_ITEMS: list[dict[str, str]] = [
    {
        "term": "RSI",
        "title": "RSI (Índice de Força Relativa)",
        "summary": (
            "Mede de 0 a 100 a velocidade e intensidade recente das altas e quedas de um ativo. "
            "Acima de 75-85 indica euforia/sobrecompra (alto risco de correção imediata); abaixo de 40 indica fraqueza."
        ),
        "how_clean_b_uses": (
            "O scanner da Clean B exige RSI(1h) entre 40 e 75, descartando automaticamente ativos esticados "
            "(ex.: RSI 88+) para evitar comprar no topo."
        ),
        "example": "Se um token subiu +30% em poucas horas com RSI 88.4, o filtro bloqueia a entrada.",
    },
    {
        "term": "OCO",
        "title": "OCO (One-Cancels-the-Other)",
        "summary": (
            "Ordem dupla automática enviada à Binance logo após a compra: combina uma ordem de realização de lucro "
            "(Take Profit) e uma ordem de proteção de perda (Stop-Loss Limit). Quando uma executa, a outra é cancelada."
        ),
        "how_clean_b_uses": (
            "Toda entrada gera uma OCO 24/7 com alvo líquido de +10% (LIMIT_MAKER) e stop líquido de -5% "
            "(STOP_LOSS_LIMIT com limite 0,5% abaixo do gatilho), já compensando as taxas de ida e volta."
        ),
        "example": "Comprou a US$ 100 -> TP em ~US$ 110,17 e gatilho SL em ~US$ 95,15 (limite ~US$ 94,67).",
    },
    {
        "term": "Order Book",
        "title": "Order Book (Livro de Ofertas)",
        "summary": (
            "Lista em tempo real das intenções de compra (bids) e venda (asks) na corretora. "
            "Mostra onde está o interesse real de capital e se existem barreiras de venda próximas."
        ),
        "how_clean_b_uses": (
            "Verificamos se a pressão compradora (bid / (bid + ask)) é >= 48% e garantimos que não exista "
            "uma parede vendedora gigante bloqueando o preço dentro de +2% do melhor ask."
        ),
        "example": "Pressão compradora de 58% sem parede em +2% confirma livro equilibrado para subida.",
    },
    {
        "term": "Spread",
        "title": "Spread (Diferença Compra/Venda)",
        "summary": (
            "Distância percentual entre o maior preço de compra (best bid) e o menor preço de venda (best ask). "
            "Spreads largos representam custo oculto imediato na hora de entrar e sair."
        ),
        "how_clean_b_uses": (
            "Aceitamos apenas pares com spread inferior a 0,15%, protegendo o investidor contra derrapagem "
            "(slippage) excessiva em ordens a mercado."
        ),
        "example": "Spread de 0,03% custa apenas US$ 0,03 em uma cesta de US$ 100.",
    },
    {
        "term": "RVOL",
        "title": "RVOL (Volume Relativo)",
        "summary": (
            "Compara o volume atual de negociação com a média histórica dos últimos 20 períodos. "
            "RVOL > 1,0 indica que há mais capital entrando no ativo do que o normal."
        ),
        "how_clean_b_uses": (
            "Exigimos RVOL >= 1,15 junto com liquidez 24h >= US$ 5 milhões para priorizar ativos com "
            "aceleração real de demanda."
        ),
        "example": "RVOL 1,80x significa 80% mais volume que a média recente daquele par.",
    },
    {
        "term": "ATR",
        "title": "ATR (Average True Range / Volatilidade)",
        "summary": (
            "Mede o tamanho médio da oscilação de preço por vela (em % do preço atual). "
            "Ativos parados demais não alcançam +10%; ativos caóticos demais acionam o stop de -5% por ruído."
        ),
        "how_clean_b_uses": (
            "Filtramos ATR(1h) entre 0,6% e 6,5%, buscando o equilíbrio ideal entre potencial de alvo e "
            "respeito ao stop."
        ),
        "example": "ATR(1h) de 2,2% permite buscar +10% em swing curto sem ruído extremo.",
    },
    {
        "term": "LOT_SIZE",
        "title": "LOT_SIZE e PRICE_FILTER (Precisão Binance)",
        "summary": (
            "Regras oficiais de casas decimais da Binance para cada par: stepSize define o incremento mínimo "
            "de quantidade e tickSize define o incremento mínimo de preço."
        ),
        "how_clean_b_uses": (
            "Todos os cálculos usam aritmética exata Decimal (nunca float), truncando quantidades para baixo "
            "(floor_to_step) e ajustando preços ao tickSize para evitar rejeições de ordem na corretora."
        ),
        "example": "Se você tem 12,3459 tokens e o stepSize é 0,01, a ordem OCO é enviada com exatos 12,34.",
    },
    {
        "term": "BNB nas Taxas",
        "title": "Desconto de 25% nas Taxas com BNB",
        "summary": (
            "Na Binance Spot, manter um pequeno saldo em BNB e ativar o pagamento de taxas com BNB reduz a "
            "corretagem de 0,10% para 0,075% por lado."
        ),
        "how_clean_b_uses": (
            "Nossa calculadora OCO ajusta automaticamente os alvos considerando 0,075% (com BNB) ou 0,10% "
            "(sem BNB), garantindo que seu lucro de +10% seja líquido de taxas."
        ),
        "example": "Em 20 giros de US$ 200, usar BNB economiza US$ 2,00 em taxas diretas.",
    },
    {
        "term": "Juros Compostos",
        "title": "Juros Compostos com Assimetria 2:1",
        "summary": (
            "Ao buscar +10% líquido no ganho e limitar perdas em -5% líquido (razão retorno/risco 2:1), "
            "basta acertar mais de 34% das operações para ter expectativa matemática positiva no longo prazo."
        ),
        "how_clean_b_uses": (
            "Dividimos o capital em cestas independentes (ex.: 6 cestas). Cada cesta encerrada com lucro "
            "reinveste o capital + ganho no próximo ciclo disciplinado."
        ),
        "example": "10 vitórias (+10%) e 10 stops (-5%) ainda geram crescimento líquido expressivo do patrimônio.",
    },
]


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _normalize_symbol(symbol: str) -> str:
    clean = symbol.strip().upper().replace("/", "").replace("-", "")
    if not clean or not clean.isalnum():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Símbolo inválido. Informe um par USDT válido (ex.: SOLUSDT ou SOL).",
        )
    if not clean.endswith("USDT"):
        clean = f"{clean}USDT"
    if clean == "USDT" or len(clean) <= 4:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Símbolo inválido. Informe um ativo base diferente de USDT.",
        )
    return clean


def _build_client_order_id(base_asset: str, proposal_id: str, suffix: str = "") -> str:
    """Build idempotent Binance clientOrderId <= 36 chars (e.g., cbi_sol_261221_a1b2c3d4)."""
    date_part = utcnow().strftime("%y%m%d")
    short_id = proposal_id.replace("-", "")[:8]
    base_clean = "".join(ch for ch in base_asset.lower() if ch.isalnum())[:10] or "asset"
    raw = f"cbi_{base_clean}_{date_part}_{short_id}{suffix}"
    return raw[:36]


def _get_binance_client_for_user(db: Session, user: User, mode: str) -> BinanceSpotClient:
    api_key = get_user_secret(db, user.id, "binance_api_key")
    api_secret = get_user_secret(db, user.id, "binance_api_secret")
    if not api_key or not api_secret:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Chaves da Binance (API Key e API Secret) não encontradas no cofre. "
                "Cadastre suas credenciais na etapa de configuração antes de operar em modo real/testnet."
            ),
        )
    return BinanceSpotClient(api_key=api_key, api_secret=api_secret, mode=mode)


def _extract_fill_summary(order_resp: dict[str, Any], fallback_price: Decimal) -> dict[str, Any]:
    """Parse Binance MARKET order response using exact Decimal math."""
    executed_qty = Decimal(str(order_resp.get("executedQty", "0")))
    quote_spent = Decimal(str(order_resp.get("cummulativeQuoteQty", "0")))
    order_id = str(order_resp.get("orderId", ""))

    fills = order_resp.get("fills") or []
    fee_asset = "BNB"
    fee_amount = Decimal("0")

    if fills:
        total_fill_qty = Decimal("0")
        total_fill_notional = Decimal("0")
        fee_totals: dict[str, Decimal] = {}
        for fill in fills:
            f_price = Decimal(str(fill.get("price", "0")))
            f_qty = Decimal(str(fill.get("qty", "0")))
            f_comm = Decimal(str(fill.get("commission", "0")))
            f_comm_asset = str(fill.get("commissionAsset", "BNB")).upper()
            total_fill_qty += f_qty
            total_fill_notional += f_price * f_qty
            fee_totals[f_comm_asset] = fee_totals.get(f_comm_asset, Decimal("0")) + f_comm

        if executed_qty <= 0 and total_fill_qty > 0:
            executed_qty = total_fill_qty
        if quote_spent <= 0 and total_fill_notional > 0:
            quote_spent = total_fill_notional
        if fee_totals:
            # Pick the primary commission asset
            fee_asset, fee_amount = max(fee_totals.items(), key=lambda item: item[1])

    if executed_qty > 0 and quote_spent > 0:
        avg_price = (quote_spent / executed_qty).quantize(Decimal("0.00000001"))
    else:
        avg_price = fallback_price

    return {
        "order_id": order_id,
        "executed_qty": executed_qty,
        "quote_spent": quote_spent,
        "avg_price": avg_price,
        "fee_asset": fee_asset,
        "fee_amount": fee_amount,
    }


def _serialize_position(pos: Position, mark_price: Decimal | None = None) -> dict[str, Any]:
    entry = Decimal(str(pos.entry_price))
    qty = Decimal(str(pos.quantity))
    spent = Decimal(str(pos.quote_spent_usdt))

    unrealized_pnl: str | None = None
    unrealized_pnl_pct: str | None = None
    if pos.status in ("open_oco", "open_unprotected") and mark_price is not None and entry > 0:
        current_val = qty * mark_price
        pnl = (current_val - spent).quantize(Decimal("0.00000001"))
        pnl_pct = (((mark_price - entry) / entry) * Decimal("100")).quantize(Decimal("0.01"))
        unrealized_pnl = format_decimal(pnl)
        unrealized_pnl_pct = format_decimal(pnl_pct)

    return {
        "id": pos.id,
        "proposal_id": pos.proposal_id,
        "trading_mode": pos.trading_mode,
        "symbol": pos.symbol,
        "base_asset": pos.base_asset,
        "client_order_id": pos.client_order_id,
        "binance_buy_order_id": pos.binance_buy_order_id,
        "binance_oco_order_list_id": pos.binance_oco_order_list_id,
        "entry_price": format_decimal(entry),
        "mark_price": format_decimal(mark_price) if mark_price is not None else None,
        "quantity": format_decimal(qty),
        "quote_spent_usdt": format_decimal(spent),
        "take_profit_price": format_decimal(Decimal(str(pos.take_profit_price))),
        "stop_trigger_price": format_decimal(Decimal(str(pos.stop_trigger_price))),
        "stop_limit_price": format_decimal(Decimal(str(pos.stop_limit_price))),
        "status": pos.status,
        "exit_price": format_decimal(Decimal(str(pos.exit_price))) if pos.exit_price is not None else None,
        "realized_pnl_usdt": (
            format_decimal(Decimal(str(pos.realized_pnl_usdt)))
            if pos.realized_pnl_usdt is not None
            else None
        ),
        "unrealized_pnl_usdt": unrealized_pnl,
        "unrealized_pnl_pct": unrealized_pnl_pct,
        "fee_asset": pos.fee_asset,
        "fee_amount": format_decimal(Decimal(str(pos.fee_amount))),
        "error_detail": pos.error_detail,
        "opened_at": _ensure_utc(pos.opened_at).isoformat(),
        "closed_at": _ensure_utc(pos.closed_at).isoformat() if pos.closed_at else None,
    }


def _get_or_create_paper_balance(db: Session, user_id: str, asset: str) -> PaperBalance:
    asset_up = asset.upper()
    bal = (
        db.query(PaperBalance)
        .filter(PaperBalance.user_id == user_id, PaperBalance.asset == asset_up)
        .first()
    )
    if not bal:
        bal = PaperBalance(user_id=user_id, asset=asset_up, free=Decimal("0"), locked=Decimal("0"))
        db.add(bal)
        db.flush()
    return bal


def create_trade_proposal(
    db: Session,
    user: User,
    symbol: str,
    quote_order_qty: Decimal,
    session_id: str | None = None,
    take_profit_pct: Decimal = Decimal("0.10"),
    stop_loss_pct: Decimal = Decimal("0.05"),
    stop_limit_offset_pct: Decimal = Decimal("0.005"),
    ip_address: str | None = None,
) -> dict[str, Any]:
    """Create a pending human-in-the-loop TradeProposal with a 5-minute approval token."""
    sym = _normalize_symbol(symbol)
    try:
        quote_qty = to_decimal(quote_order_qty)
        tp_pct = to_decimal(take_profit_pct)
        sl_pct = to_decimal(stop_loss_pct)
        offset_pct = to_decimal(stop_limit_offset_pct)
    except PrecisionError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    if quote_qty <= Decimal("0"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="O valor em USDT da cesta deve ser maior que zero.",
        )

    ref = get_symbol_reference(sym, use_live_public_api=False)
    est_price: Decimal = ref["price"]
    tick_size: Decimal = ref["tick_size"]
    step_size: Decimal = ref["step_size"]
    min_notional: Decimal = ref["min_notional"]

    try:
        est_qty = floor_to_step(quote_qty / est_price, step_size)
        validate_notional(est_qty, est_price, min_notional)
        oco_preview = calculate_oco_prices(
            entry_price=est_price,
            tick_size=tick_size,
            take_profit_pct=tp_pct,
            stop_loss_pct=sl_pct,
            stop_limit_offset_pct=offset_pct,
            bnb_fee_enabled=user.bnb_fee_enabled,
        )
    except PrecisionError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    # Attach scanner context if symbol is in scanner snapshot
    scan_data = scan_market_candidates(limit=12, use_live_public_api=False)
    matched = next(
        (c for c in scan_data["candidates"] + scan_data["rejected"] if c["symbol"] == sym),
        None,
    )
    scanner_snapshot = matched or {
        "symbol": sym,
        "price": format_decimal(est_price),
        "source": "reference_lookup",
    }

    approval_token = secrets.token_urlsafe(32)
    expires_at = utcnow() + timedelta(minutes=PROPOSAL_TTL_MINUTES)

    proposal = TradeProposal(
        user_id=user.id,
        session_id=session_id,
        symbol=sym,
        quote_order_qty=quote_qty,
        estimated_price=est_price,
        take_profit_pct=tp_pct,
        stop_loss_pct=sl_pct,
        stop_limit_offset_pct=offset_pct,
        scanner_snapshot_json=json.dumps(scanner_snapshot, ensure_ascii=False, default=str),
        approval_token=approval_token,
        status="pending",
        expires_at=expires_at,
    )
    db.add(proposal)
    db.commit()
    db.refresh(proposal)

    record_audit(
        db,
        action="trade.proposal_created",
        resource_type="trade_proposal",
        user_id=user.id,
        actor_role=user.role,
        resource_id=proposal.id,
        ip_address=ip_address,
        metadata={
            "symbol": sym,
            "quote_order_qty": format_decimal(quote_qty),
            "trading_mode": user.trading_mode,
        },
    )

    return {
        "proposal_id": proposal.id,
        "symbol": proposal.symbol,
        "base_asset": ref["base_asset"],
        "trading_mode": user.trading_mode,
        "quote_order_qty": format_decimal(quote_qty),
        "estimated_price": format_decimal(est_price),
        "estimated_quantity": format_decimal(est_qty),
        "take_profit_pct": format_decimal(tp_pct),
        "stop_loss_pct": format_decimal(sl_pct),
        "stop_limit_offset_pct": format_decimal(offset_pct),
        "bnb_fee_enabled": user.bnb_fee_enabled,
        "oco_preview": {
            "take_profit_price": format_decimal(oco_preview["take_profit_price"]),
            "stop_trigger_price": format_decimal(oco_preview["stop_trigger_price"]),
            "stop_limit_price": format_decimal(oco_preview["stop_limit_price"]),
            "fee_rate_each_side": format_decimal(oco_preview["fee_rate_each_side"]),
            "net_take_profit_pct": format_decimal(oco_preview["net_take_profit_pct"]),
            "net_stop_loss_pct": format_decimal(oco_preview["net_stop_loss_pct"]),
        },
        "scanner_snapshot": scanner_snapshot,
        "approval_token": proposal.approval_token,
        "status": proposal.status,
        "expires_at": _ensure_utc(proposal.expires_at).isoformat(),
        "created_at": _ensure_utc(proposal.created_at).isoformat(),
    }


def reject_trade_proposal(
    db: Session,
    user: User,
    proposal_id: str,
    ip_address: str | None = None,
) -> dict[str, Any]:
    """Reject a pending proposal owned by ``user``."""
    proposal = (
        db.query(TradeProposal)
        .filter(TradeProposal.id == proposal_id, TradeProposal.user_id == user.id)
        .first()
    )
    if not proposal:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Proposta não encontrada.")
    if proposal.status != "pending":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Proposta não pode ser rejeitada (status atual: {proposal.status}).",
        )

    proposal.status = "rejected"
    db.commit()

    record_audit(
        db,
        action="trade.proposal_rejected",
        resource_type="trade_proposal",
        user_id=user.id,
        actor_role=user.role,
        resource_id=proposal.id,
        ip_address=ip_address,
        metadata={"symbol": proposal.symbol},
    )

    return {"proposal_id": proposal.id, "symbol": proposal.symbol, "status": proposal.status}


def approve_and_execute_proposal(
    db: Session,
    user: User,
    proposal_id: str,
    approval_token: str,
    ip_address: str | None = None,
    binance_client_override: Any = None,
) -> dict[str, Any]:
    """Verify ownership, expiry, and constant-time approval token, then execute BUY + SELL OCO."""
    proposal = (
        db.query(TradeProposal)
        .filter(TradeProposal.id == proposal_id, TradeProposal.user_id == user.id)
        .first()
    )
    if not proposal:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Proposta não encontrada.")

    if proposal.status != "pending":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Esta proposta já foi processada (status: {proposal.status}).",
        )

    if _ensure_utc(proposal.expires_at) < utcnow():
        proposal.status = "expired"
        db.commit()
        record_audit(
            db,
            action="trade.proposal_expired",
            resource_type="trade_proposal",
            user_id=user.id,
            actor_role=user.role,
            resource_id=proposal.id,
            ip_address=ip_address,
            metadata={"symbol": proposal.symbol},
        )
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="Proposta expirada (validade de 5 minutos). Gere uma nova proposta antes de aprovar.",
        )

    if not approval_token or not hmac.compare_digest(proposal.approval_token, approval_token):
        record_audit(
            db,
            action="trade.approval_invalid_token",
            resource_type="trade_proposal",
            user_id=user.id,
            actor_role=user.role,
            resource_id=proposal.id,
            ip_address=ip_address,
            metadata={"symbol": proposal.symbol},
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Token de aprovação inválido. Execução bloqueada por segurança.",
        )

    base_asset = proposal.symbol.removesuffix("USDT")
    client_order_id = _build_client_order_id(base_asset, proposal.id)

    # Check if an idempotent position already exists for this client_order_id
    existing_pos = (
        db.query(Position)
        .filter(Position.client_order_id == client_order_id, Position.user_id == user.id)
        .first()
    )
    if existing_pos:
        return {
            "status": proposal.status,
            "proposal_id": proposal.id,
            "oco_protected": existing_pos.status == "open_oco",
            "warning": existing_pos.error_detail,
            "position": _serialize_position(existing_pos),
        }

    # --- PAPER TRADING MODE ---
    if user.trading_mode == "paper" and binance_client_override is None:
        return _execute_paper_proposal(db, user, proposal, base_asset, client_order_id, ip_address)

    # --- BINANCE TESTNET / LIVE MODE ---
    effective_mode = user.trading_mode if user.trading_mode in ("testnet", "live") else "testnet"
    client = binance_client_override or _get_binance_client_for_user(db, user, effective_mode)
    return _execute_binance_proposal(
        db=db,
        user=user,
        proposal=proposal,
        base_asset=base_asset,
        client_order_id=client_order_id,
        effective_mode=effective_mode,
        client=client,
        ip_address=ip_address,
    )


def _execute_paper_proposal(
    db: Session,
    user: User,
    proposal: TradeProposal,
    base_asset: str,
    client_order_id: str,
    ip_address: str | None,
) -> dict[str, Any]:
    # Ensure paper balances are seeded
    usdt_bal = (
        db.query(PaperBalance)
        .filter(PaperBalance.user_id == user.id, PaperBalance.asset == "USDT")
        .first()
    )
    if usdt_bal is None:
        init_paper_balances(db, user.id)
        usdt_bal = _get_or_create_paper_balance(db, user.id, "USDT")
    bnb_bal = _get_or_create_paper_balance(db, user.id, "BNB")

    ref = get_symbol_reference(proposal.symbol, use_live_public_api=False)
    entry_price = Decimal(str(proposal.estimated_price))
    quote_order_qty = Decimal(str(proposal.quote_order_qty))

    try:
        qty = floor_to_step(quote_order_qty / entry_price, ref["step_size"])
        validate_notional(qty, entry_price, ref["min_notional"])
    except PrecisionError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    quote_spent = (qty * entry_price).quantize(Decimal("0.00000001"))

    # Compute buy fee (BNB 0.075% discount if enabled & available, else USDT 0.10%)
    bnb_price = get_symbol_reference("BNBUSDT", use_live_public_api=False)["price"]
    use_bnb_discount = False
    if user.bnb_fee_enabled:
        est_bnb_fee = ((quote_spent * BNB_FEE_RATE) / bnb_price).quantize(Decimal("0.00000001"))
        if Decimal(str(bnb_bal.free)) >= est_bnb_fee:
            fee_asset = "BNB"
            fee_amount = est_bnb_fee
            use_bnb_discount = True
        else:
            fee_asset = "USDT"
            fee_amount = (quote_spent * STANDARD_FEE_RATE).quantize(Decimal("0.00000001"))
    else:
        fee_asset = "USDT"
        fee_amount = (quote_spent * STANDARD_FEE_RATE).quantize(Decimal("0.00000001"))

    usdt_required = quote_spent + (fee_amount if fee_asset == "USDT" else Decimal("0"))
    if Decimal(str(usdt_bal.free)) < usdt_required:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Saldo USDT insuficiente no simulador (disponível: {format_decimal(Decimal(str(usdt_bal.free)))} USDT, "
                f"necessário: {format_decimal(usdt_required)} USDT)."
            ),
        )

    oco_prices = calculate_oco_prices(
        entry_price=entry_price,
        tick_size=ref["tick_size"],
        take_profit_pct=Decimal(str(proposal.take_profit_pct)),
        stop_loss_pct=Decimal(str(proposal.stop_loss_pct)),
        stop_limit_offset_pct=Decimal(str(proposal.stop_limit_offset_pct)),
        bnb_fee_enabled=use_bnb_discount,
    )

    # Debit USDT & BNB fee, lock base asset for simulated OCO
    usdt_bal.free = (Decimal(str(usdt_bal.free)) - usdt_required).quantize(Decimal("0.00000001"))
    if fee_asset == "BNB":
        bnb_bal.free = (Decimal(str(bnb_bal.free)) - fee_amount).quantize(Decimal("0.00000001"))

    base_bal = _get_or_create_paper_balance(db, user.id, base_asset)
    base_bal.locked = (Decimal(str(base_bal.locked)) + qty).quantize(Decimal("0.00000001"))

    short_id = proposal.id.replace("-", "")[:10]
    position = Position(
        user_id=user.id,
        proposal_id=proposal.id,
        trading_mode="paper",
        symbol=proposal.symbol,
        base_asset=base_asset,
        client_order_id=client_order_id,
        binance_buy_order_id=f"paper_buy_{short_id}",
        binance_oco_order_list_id=f"paper_oco_{short_id}",
        entry_price=entry_price,
        quantity=qty,
        quote_spent_usdt=quote_spent,
        take_profit_price=oco_prices["take_profit_price"],
        stop_trigger_price=oco_prices["stop_trigger_price"],
        stop_limit_price=oco_prices["stop_limit_price"],
        status="open_oco",
        fee_asset=fee_asset,
        fee_amount=fee_amount,
    )
    db.add(position)
    proposal.status = "executed"
    db.commit()
    db.refresh(position)

    record_audit(
        db,
        action="trade.executed_paper",
        resource_type="position",
        user_id=user.id,
        actor_role=user.role,
        resource_id=position.id,
        ip_address=ip_address,
        metadata={
            "symbol": position.symbol,
            "proposal_id": proposal.id,
            "entry_price": format_decimal(entry_price),
            "quantity": format_decimal(qty),
            "quote_spent_usdt": format_decimal(quote_spent),
            "take_profit_price": format_decimal(oco_prices["take_profit_price"]),
            "stop_trigger_price": format_decimal(oco_prices["stop_trigger_price"]),
            "stop_limit_price": format_decimal(oco_prices["stop_limit_price"]),
            "fee_asset": fee_asset,
            "fee_amount": format_decimal(fee_amount),
        },
    )

    return {
        "status": "executed",
        "proposal_id": proposal.id,
        "trading_mode": "paper",
        "oco_protected": True,
        "warning": None,
        "position": _serialize_position(position, mark_price=entry_price),
    }


def _execute_binance_proposal(
    db: Session,
    user: User,
    proposal: TradeProposal,
    base_asset: str,
    client_order_id: str,
    effective_mode: str,
    client: Any,
    ip_address: str | None,
) -> dict[str, Any]:
    try:
        filters = client.get_exchange_filters(proposal.symbol)
    except BinanceAPIError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc

    quote_order_qty = Decimal(str(proposal.quote_order_qty))
    min_notional = Decimal(str(filters["min_notional"]))
    step_size = Decimal(str(filters["step_size"]))
    tick_size = Decimal(str(filters["tick_size"]))

    if quote_order_qty < min_notional:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Valor da ordem ({format_decimal(quote_order_qty)} USDT) abaixo do mínimo da Binance "
                f"({format_decimal(min_notional)} USDT)."
            ),
        )

    # Step 1: MARKET BUY
    try:
        buy_resp = client.place_market_buy(proposal.symbol, quote_order_qty, client_order_id)
    except BinanceAPIError as exc:
        record_audit(
            db,
            action="trade.buy_failed",
            resource_type="trade_proposal",
            user_id=user.id,
            actor_role=user.role,
            resource_id=proposal.id,
            ip_address=ip_address,
            metadata={"symbol": proposal.symbol, "error": str(exc)},
        )
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc

    fill = _extract_fill_summary(buy_resp, fallback_price=Decimal(str(proposal.estimated_price)))
    executed_qty: Decimal = fill["executed_qty"]
    entry_price: Decimal = fill["avg_price"]
    quote_spent: Decimal = fill["quote_spent"] or quote_order_qty
    buy_order_id: str = fill["order_id"]

    # Step 2: Check free balance of base_asset and floor to LOT_SIZE stepSize
    available_qty = executed_qty
    try:
        balances = client.get_account_balances()
        base_entry = next((b for b in balances if b["asset"].upper() == base_asset.upper()), None)
        if base_entry is not None:
            free_base = Decimal(str(base_entry["free"]))
            if free_base > Decimal("0"):
                available_qty = min(executed_qty, free_base)
    except Exception:
        # Keep executed_qty if balance query fails transiently; OCO step will reconcile
        pass

    oco_qty = floor_to_step(available_qty, step_size)
    oco_prices = calculate_oco_prices(
        entry_price=entry_price,
        tick_size=tick_size,
        take_profit_pct=Decimal(str(proposal.take_profit_pct)),
        stop_loss_pct=Decimal(str(proposal.stop_loss_pct)),
        stop_limit_offset_pct=Decimal(str(proposal.stop_limit_offset_pct)),
        bnb_fee_enabled=user.bnb_fee_enabled,
    )

    # Step 3: Place SELL OCO with automatic single retry on failure
    oco_resp: dict[str, Any] | None = None
    oco_error: Exception | None = None

    for attempt, suffix in ((1, "_oco"), (2, "_oc2")):
        list_client_order_id = _build_client_order_id(base_asset, proposal.id, suffix=suffix)
        try:
            validate_notional(oco_qty, oco_prices["stop_limit_price"], min_notional)
            oco_resp = client.place_sell_oco(
                symbol=proposal.symbol,
                quantity=oco_qty,
                above_price=oco_prices["take_profit_price"],
                below_stop_price=oco_prices["stop_trigger_price"],
                below_price=oco_prices["stop_limit_price"],
                list_client_order_id=list_client_order_id,
            )
            oco_error = None
            break
        except Exception as exc:
            oco_error = exc
            if attempt == 1:
                time.sleep(0.15)

    # CRITICAL RECONCILIATION: Buy succeeded, OCO failed even after retry
    if oco_error is not None or oco_resp is None:
        err_text = str(oco_error) if oco_error else "Erro desconhecido ao enviar ordem OCO."
        position = Position(
            user_id=user.id,
            proposal_id=proposal.id,
            trading_mode=effective_mode,
            symbol=proposal.symbol,
            base_asset=base_asset,
            client_order_id=client_order_id,
            binance_buy_order_id=buy_order_id,
            binance_oco_order_list_id=None,
            entry_price=entry_price,
            quantity=oco_qty if oco_qty > 0 else executed_qty,
            quote_spent_usdt=quote_spent,
            take_profit_price=oco_prices["take_profit_price"],
            stop_trigger_price=oco_prices["stop_trigger_price"],
            stop_limit_price=oco_prices["stop_limit_price"],
            status="open_unprotected",
            fee_asset=fill["fee_asset"],
            fee_amount=fill["fee_amount"],
            error_detail=err_text,
        )
        db.add(position)
        proposal.status = "partial_oco_failed"
        db.commit()
        db.refresh(position)

        record_audit(
            db,
            action="trade.partial_oco_failed",
            resource_type="position",
            user_id=user.id,
            actor_role=user.role,
            resource_id=position.id,
            ip_address=ip_address,
            metadata={
                "severity": "CRITICAL",
                "symbol": position.symbol,
                "proposal_id": proposal.id,
                "buy_order_id": buy_order_id,
                "error_detail": err_text,
            },
        )

        return {
            "status": "partial_oco_failed",
            "proposal_id": proposal.id,
            "trading_mode": effective_mode,
            "oco_protected": False,
            "action_required": "retry_oco",
            "warning": (
                "ATENÇÃO CRÍTICA: Sua compra foi executada na Binance, mas a trava OCO (+10% / -5%) "
                "falhou mesmo após reenvio automático. A posição foi salva como 'open_unprotected'. "
                "Clique imediatamente em 'Reenviar OCO' (retry-oco) ou venda a mercado."
            ),
            "position": _serialize_position(position, mark_price=entry_price),
        }

    # Both BUY and OCO succeeded
    oco_list_id = str(oco_resp.get("orderListId", ""))
    position = Position(
        user_id=user.id,
        proposal_id=proposal.id,
        trading_mode=effective_mode,
        symbol=proposal.symbol,
        base_asset=base_asset,
        client_order_id=client_order_id,
        binance_buy_order_id=buy_order_id,
        binance_oco_order_list_id=oco_list_id,
        entry_price=entry_price,
        quantity=oco_qty,
        quote_spent_usdt=quote_spent,
        take_profit_price=oco_prices["take_profit_price"],
        stop_trigger_price=oco_prices["stop_trigger_price"],
        stop_limit_price=oco_prices["stop_limit_price"],
        status="open_oco",
        fee_asset=fill["fee_asset"],
        fee_amount=fill["fee_amount"],
    )
    db.add(position)
    proposal.status = "executed"
    db.commit()
    db.refresh(position)

    record_audit(
        db,
        action=f"trade.executed_{effective_mode}",
        resource_type="position",
        user_id=user.id,
        actor_role=user.role,
        resource_id=position.id,
        ip_address=ip_address,
        metadata={
            "symbol": position.symbol,
            "proposal_id": proposal.id,
            "buy_order_id": buy_order_id,
            "oco_order_list_id": oco_list_id,
            "entry_price": format_decimal(entry_price),
            "quantity": format_decimal(oco_qty),
        },
    )

    return {
        "status": "executed",
        "proposal_id": proposal.id,
        "trading_mode": effective_mode,
        "oco_protected": True,
        "warning": None,
        "position": _serialize_position(position, mark_price=entry_price),
    }


def retry_position_oco(
    db: Session,
    user: User,
    position_id: str,
    ip_address: str | None = None,
    binance_client_override: Any = None,
) -> dict[str, Any]:
    """Re-submit protective SELL OCO order for an ``open_unprotected`` position."""
    position = (
        db.query(Position)
        .filter(Position.id == position_id, Position.user_id == user.id)
        .first()
    )
    if not position:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Posição não encontrada.")
    if position.status != "open_unprotected":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Posição não precisa de retry OCO (status atual: {position.status}).",
        )

    if position.trading_mode == "paper" and binance_client_override is None:
        position.status = "open_oco"
        position.binance_oco_order_list_id = f"paper_oco_retry_{position.id[:8]}"
        position.error_detail = None
        db.commit()
        db.refresh(position)
        record_audit(
            db,
            action="trade.oco_retry_succeeded",
            resource_type="position",
            user_id=user.id,
            actor_role=user.role,
            resource_id=position.id,
            ip_address=ip_address,
            metadata={"symbol": position.symbol, "mode": "paper"},
        )
        return {
            "status": "open_oco",
            "oco_protected": True,
            "position": _serialize_position(position),
        }

    client = binance_client_override or _get_binance_client_for_user(db, user, position.trading_mode)

    try:
        filters = client.get_exchange_filters(position.symbol)
        step_size = Decimal(str(filters["step_size"]))
        tick_size = Decimal(str(filters["tick_size"]))
        min_notional = Decimal(str(filters["min_notional"]))

        target_qty = Decimal(str(position.quantity))
        try:
            balances = client.get_account_balances()
            base_entry = next(
                (b for b in balances if b["asset"].upper() == position.base_asset.upper()),
                None,
            )
            if base_entry is not None:
                free_base = Decimal(str(base_entry["free"]))
                if free_base > Decimal("0"):
                    target_qty = min(target_qty, free_base)
        except Exception:
            pass

        oco_qty = floor_to_step(target_qty, step_size)
        oco_prices = calculate_oco_prices(
            entry_price=Decimal(str(position.entry_price)),
            tick_size=tick_size,
            bnb_fee_enabled=user.bnb_fee_enabled,
        )
        validate_notional(oco_qty, oco_prices["stop_limit_price"], min_notional)

        retry_suffix = f"_r{secrets.token_hex(2)}"
        list_client_order_id = f"{position.client_order_id[:30]}{retry_suffix}"[:36]

        oco_resp = client.place_sell_oco(
            symbol=position.symbol,
            quantity=oco_qty,
            above_price=oco_prices["take_profit_price"],
            below_stop_price=oco_prices["stop_trigger_price"],
            below_price=oco_prices["stop_limit_price"],
            list_client_order_id=list_client_order_id,
        )
    except (BinanceAPIError, PrecisionError, Exception) as exc:
        position.error_detail = str(exc)
        db.commit()
        record_audit(
            db,
            action="trade.oco_retry_failed",
            resource_type="position",
            user_id=user.id,
            actor_role=user.role,
            resource_id=position.id,
            ip_address=ip_address,
            metadata={"symbol": position.symbol, "error": str(exc)},
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Falha ao reenviar trava OCO: {exc}",
        ) from exc

    position.status = "open_oco"
    position.quantity = oco_qty
    position.take_profit_price = oco_prices["take_profit_price"]
    position.stop_trigger_price = oco_prices["stop_trigger_price"]
    position.stop_limit_price = oco_prices["stop_limit_price"]
    position.binance_oco_order_list_id = str(oco_resp.get("orderListId", ""))
    position.error_detail = None

    if position.proposal_id:
        prop = db.query(TradeProposal).filter(TradeProposal.id == position.proposal_id).first()
        if prop and prop.status == "partial_oco_failed":
            prop.status = "executed"

    db.commit()
    db.refresh(position)

    record_audit(
        db,
        action="trade.oco_retry_succeeded",
        resource_type="position",
        user_id=user.id,
        actor_role=user.role,
        resource_id=position.id,
        ip_address=ip_address,
        metadata={
            "symbol": position.symbol,
            "oco_order_list_id": position.binance_oco_order_list_id,
        },
    )

    return {
        "status": "open_oco",
        "oco_protected": True,
        "position": _serialize_position(position),
    }


def sell_position_market(
    db: Session,
    user: User,
    position_id: str,
    ip_address: str | None = None,
    binance_client_override: Any = None,
    exit_price_override: Decimal | None = None,
) -> dict[str, Any]:
    """Manually liquidate an open position at market price and realize PnL."""
    position = (
        db.query(Position)
        .filter(Position.id == position_id, Position.user_id == user.id)
        .first()
    )
    if not position:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Posição não encontrada.")
    if position.status not in ("open_oco", "open_unprotected"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Posição já está encerrada (status: {position.status}).",
        )

    qty = Decimal(str(position.quantity))
    quote_spent = Decimal(str(position.quote_spent_usdt))

    # --- PAPER TRADING LIQUIDATION ---
    if position.trading_mode == "paper" and binance_client_override is None:
        if exit_price_override is not None:
            exit_price = to_decimal(exit_price_override)
        else:
            ref = get_symbol_reference(position.symbol, use_live_public_api=False)
            exit_price = ref["price"]

        gross_proceeds = (qty * exit_price).quantize(Decimal("0.00000001"))

        usdt_bal = _get_or_create_paper_balance(db, user.id, "USDT")
        bnb_bal = _get_or_create_paper_balance(db, user.id, "BNB")
        base_bal = _get_or_create_paper_balance(db, user.id, position.base_asset)

        bnb_price = get_symbol_reference("BNBUSDT", use_live_public_api=False)["price"]
        sell_fee_usdt = (gross_proceeds * STANDARD_FEE_RATE).quantize(Decimal("0.00000001"))
        net_usdt_credit = gross_proceeds

        if user.bnb_fee_enabled:
            sell_fee_usdt_bnb = (gross_proceeds * BNB_FEE_RATE).quantize(Decimal("0.00000001"))
            sell_fee_bnb = (sell_fee_usdt_bnb / bnb_price).quantize(Decimal("0.00000001"))
            if Decimal(str(bnb_bal.free)) >= sell_fee_bnb:
                bnb_bal.free = (Decimal(str(bnb_bal.free)) - sell_fee_bnb).quantize(Decimal("0.00000001"))
                sell_fee_usdt = sell_fee_usdt_bnb
            else:
                net_usdt_credit = (gross_proceeds - sell_fee_usdt).quantize(Decimal("0.00000001"))
        else:
            net_usdt_credit = (gross_proceeds - sell_fee_usdt).quantize(Decimal("0.00000001"))

        # Buy fee in USDT equivalent for accurate realized PnL
        buy_fee_amount = Decimal(str(position.fee_amount))
        buy_fee_usdt = (
            (buy_fee_amount * bnb_price).quantize(Decimal("0.00000001"))
            if position.fee_asset == "BNB"
            else buy_fee_amount
        )

        realized_pnl = (gross_proceeds - quote_spent - buy_fee_usdt - sell_fee_usdt).quantize(
            Decimal("0.00000001")
        )

        # Unlock base balance and credit USDT
        new_locked = Decimal(str(base_bal.locked)) - qty
        base_bal.locked = max(Decimal("0"), new_locked).quantize(Decimal("0.00000001"))
        usdt_bal.free = (Decimal(str(usdt_bal.free)) + net_usdt_credit).quantize(Decimal("0.00000001"))

        position.status = "closed_manual"
        position.exit_price = exit_price
        position.realized_pnl_usdt = realized_pnl
        position.closed_at = utcnow()
        db.commit()
        db.refresh(position)

        record_audit(
            db,
            action="trade.position_closed_manual",
            resource_type="position",
            user_id=user.id,
            actor_role=user.role,
            resource_id=position.id,
            ip_address=ip_address,
            metadata={
                "symbol": position.symbol,
                "exit_price": format_decimal(exit_price),
                "realized_pnl_usdt": format_decimal(realized_pnl),
                "mode": "paper",
            },
        )

        return {
            "status": "closed_manual",
            "position": _serialize_position(position),
        }

    # --- BINANCE TESTNET / LIVE LIQUIDATION ---
    client = binance_client_override or _get_binance_client_for_user(db, user, position.trading_mode)

    # Cancel active OCO first so base_asset becomes free
    if position.status == "open_oco" and position.binance_oco_order_list_id:
        try:
            client.cancel_order_list(position.symbol, position.binance_oco_order_list_id)
        except Exception:
            # Proceed to check free balance in case OCO was already canceled externally
            pass

    try:
        filters = client.get_exchange_filters(position.symbol)
        step_size = Decimal(str(filters["step_size"]))
        sell_qty = floor_to_step(qty, step_size)
        sell_client_id = f"{position.client_order_id[:30]}_sell"[:36]
        sell_resp = client.place_market_sell(position.symbol, sell_qty, sell_client_id)
    except (BinanceAPIError, PrecisionError, Exception) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Falha ao vender posição a mercado na Binance: {exc}",
        ) from exc

    fill = _extract_fill_summary(sell_resp, fallback_price=Decimal(str(position.entry_price)))
    exit_price = fill["avg_price"]
    proceeds = fill["quote_spent"] or (sell_qty * exit_price)
    realized_pnl = (proceeds - quote_spent).quantize(Decimal("0.00000001"))

    position.status = "closed_manual"
    position.exit_price = exit_price
    position.realized_pnl_usdt = realized_pnl
    position.closed_at = utcnow()
    db.commit()
    db.refresh(position)

    record_audit(
        db,
        action="trade.position_closed_manual",
        resource_type="position",
        user_id=user.id,
        actor_role=user.role,
        resource_id=position.id,
        ip_address=ip_address,
        metadata={
            "symbol": position.symbol,
            "exit_price": format_decimal(exit_price),
            "realized_pnl_usdt": format_decimal(realized_pnl),
            "mode": position.trading_mode,
        },
    )

    return {
        "status": "closed_manual",
        "position": _serialize_position(position),
    }


def convert_dust_to_bnb(
    db: Session,
    user: User,
    assets: Sequence[str] | None = None,
    ip_address: str | None = None,
    binance_client_override: Any = None,
) -> dict[str, Any]:
    """Convert residual small balances (dust) into BNB to maintain discounted fees."""
    requested_assets = [a.strip().upper() for a in (assets or []) if a and a.strip()]

    # --- PAPER TRADING DUST CONVERSION ---
    if user.trading_mode == "paper" and binance_client_override is None:
        bnb_price = get_symbol_reference("BNBUSDT", use_live_public_api=False)["price"]
        rows = (
            db.query(PaperBalance)
            .filter(PaperBalance.user_id == user.id, PaperBalance.free > 0)
            .all()
        )

        converted_items: list[dict[str, str]] = []
        total_usdt_value = Decimal("0")

        for row in rows:
            asset = row.asset.upper()
            if asset in ("USDT", "BNB"):
                continue
            if requested_assets and asset not in requested_assets:
                continue

            free_qty = Decimal(str(row.free))
            ref = get_symbol_reference(f"{asset}USDT", use_live_public_api=False)
            est_usdt = (free_qty * ref["price"]).quantize(Decimal("0.00000001"))

            # Dust rule: small residual balances below DUST_MAX_USDT_VALUE
            if est_usdt <= Decimal("0") or est_usdt >= DUST_MAX_USDT_VALUE:
                continue

            total_usdt_value += est_usdt
            converted_items.append(
                {
                    "asset": asset,
                    "amount_converted": format_decimal(free_qty),
                    "estimated_usdt": format_decimal(est_usdt),
                }
            )
            row.free = Decimal("0")

        if not converted_items:
            return {
                "trading_mode": "paper",
                "converted_count": 0,
                "converted_assets": [],
                "total_bnb_received": "0",
                "fee_bnb": "0",
                "message": "Nenhuma poeira elegível (< 10 USDT) encontrada para conversão em BNB.",
            }

        gross_bnb = (total_usdt_value / bnb_price).quantize(Decimal("0.00000001"))
        fee_bnb = (gross_bnb * DUST_CONVERSION_FEE_RATE).quantize(Decimal("0.00000001"))
        net_bnb = (gross_bnb - fee_bnb).quantize(Decimal("0.00000001"))

        bnb_bal = _get_or_create_paper_balance(db, user.id, "BNB")
        bnb_bal.free = (Decimal(str(bnb_bal.free)) + net_bnb).quantize(Decimal("0.00000001"))
        db.commit()

        record_audit(
            db,
            action="trade.dust_to_bnb",
            resource_type="paper_balance",
            user_id=user.id,
            actor_role=user.role,
            ip_address=ip_address,
            metadata={
                "mode": "paper",
                "assets": [i["asset"] for i in converted_items],
                "net_bnb": format_decimal(net_bnb),
            },
        )

        return {
            "trading_mode": "paper",
            "converted_count": len(converted_items),
            "converted_assets": converted_items,
            "total_bnb_received": format_decimal(net_bnb),
            "fee_bnb": format_decimal(fee_bnb),
            "message": f"{len(converted_items)} saldo(s) de poeira convertidos em {format_decimal(net_bnb)} BNB.",
        }

    # --- BINANCE TESTNET / LIVE DUST CONVERSION ---
    client = binance_client_override or _get_binance_client_for_user(db, user, user.trading_mode)

    target_assets = requested_assets
    if not target_assets:
        balances = client.get_account_balances()
        for b in balances:
            asset = b["asset"].upper()
            free = Decimal(str(b["free"]))
            if asset in ("USDT", "BNB") or free <= 0:
                continue
            ref = get_symbol_reference(f"{asset}USDT", use_live_public_api=False)
            if free * ref["price"] < DUST_MAX_USDT_VALUE:
                target_assets.append(asset)

    if not target_assets:
        return {
            "trading_mode": user.trading_mode,
            "converted_count": 0,
            "converted_assets": [],
            "total_bnb_received": "0",
            "fee_bnb": "0",
            "message": "Nenhuma poeira elegível encontrada na conta Binance.",
        }

    try:
        resp = client.convert_dust_to_bnb(target_assets)
    except BinanceAPIError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc

    total_transferred = Decimal(str(resp.get("totalTransfered", "0")))
    total_fee = Decimal(str(resp.get("totalServiceCharge", "0")))

    record_audit(
        db,
        action="trade.dust_to_bnb",
        resource_type="binance_account",
        user_id=user.id,
        actor_role=user.role,
        ip_address=ip_address,
        metadata={
            "mode": user.trading_mode,
            "assets": target_assets,
            "total_bnb_received": format_decimal(total_transferred),
        },
    )

    return {
        "trading_mode": user.trading_mode,
        "converted_count": len(target_assets),
        "converted_assets": [{"asset": a} for a in target_assets],
        "total_bnb_received": format_decimal(total_transferred),
        "fee_bnb": format_decimal(total_fee),
        "raw": resp,
        "message": f"Poeira convertida em {format_decimal(total_transferred)} BNB via Binance.",
    }


def get_portfolio_snapshot(
    db: Session,
    user: User,
    binance_client_override: Any = None,
) -> dict[str, Any]:
    """Return unified portfolio snapshot: balances, open/closed positions, pending proposals, PnL."""
    balances_out: list[dict[str, str]] = []
    available_usdt = Decimal("0")
    bnb_balance = Decimal("0")
    total_equity_usdt = Decimal("0")
    connection_warning: str | None = None

    if user.trading_mode == "paper" and binance_client_override is None:
        paper_rows = (
            db.query(PaperBalance)
            .filter(PaperBalance.user_id == user.id)
            .order_by(PaperBalance.asset.asc())
            .all()
        )
        if not paper_rows:
            init_paper_balances(db, user.id)
            paper_rows = (
                db.query(PaperBalance)
                .filter(PaperBalance.user_id == user.id)
                .order_by(PaperBalance.asset.asc())
                .all()
            )
        raw_balances = [
            {"asset": r.asset.upper(), "free": Decimal(str(r.free)), "locked": Decimal(str(r.locked))}
            for r in paper_rows
            if Decimal(str(r.free)) > 0 or Decimal(str(r.locked)) > 0
        ]
    else:
        try:
            client = binance_client_override or _get_binance_client_for_user(db, user, user.trading_mode)
            raw_balances = client.get_account_balances()
        except (HTTPException, BinanceAPIError, Exception) as exc:
            raw_balances = []
            connection_warning = (
                exc.detail if isinstance(exc, HTTPException) else f"Não foi possível consultar a Binance: {exc}"
            )

    for b in raw_balances:
        asset = b["asset"].upper()
        free = Decimal(str(b["free"]))
        locked = Decimal(str(b["locked"]))
        total = free + locked
        if asset == "USDT":
            est_usdt = total
            available_usdt = free
        else:
            ref_price = get_symbol_reference(f"{asset}USDT", use_live_public_api=False)["price"]
            est_usdt = (total * ref_price).quantize(Decimal("0.01"))
            if asset == "BNB":
                bnb_balance = free
        total_equity_usdt += est_usdt
        balances_out.append(
            {
                "asset": asset,
                "free": format_decimal(free),
                "locked": format_decimal(locked),
                "total": format_decimal(total),
                "estimated_usdt": format_decimal(est_usdt.quantize(Decimal("0.01"))),
            }
        )

    all_positions = (
        db.query(Position)
        .filter(Position.user_id == user.id)
        .order_by(Position.opened_at.desc())
        .all()
    )

    open_positions_out: list[dict[str, Any]] = []
    closed_positions_out: list[dict[str, Any]] = []
    realized_pnl_total = Decimal("0")
    unrealized_pnl_total = Decimal("0")
    unprotected_count = 0

    for pos in all_positions:
        if pos.status in ("open_oco", "open_unprotected"):
            if pos.status == "open_unprotected":
                unprotected_count += 1
            ref_price = get_symbol_reference(pos.symbol, use_live_public_api=False)["price"]
            serialized = _serialize_position(pos, mark_price=ref_price)
            if serialized["unrealized_pnl_usdt"] is not None:
                unrealized_pnl_total += Decimal(serialized["unrealized_pnl_usdt"])
            open_positions_out.append(serialized)
        else:
            if pos.realized_pnl_usdt is not None:
                realized_pnl_total += Decimal(str(pos.realized_pnl_usdt))
            closed_positions_out.append(_serialize_position(pos))

    now = utcnow()
    pending_rows = (
        db.query(TradeProposal)
        .filter(TradeProposal.user_id == user.id, TradeProposal.status == "pending")
        .order_by(TradeProposal.created_at.desc())
        .all()
    )
    pending_proposals_out = [
        {
            "proposal_id": p.id,
            "symbol": p.symbol,
            "quote_order_qty": format_decimal(Decimal(str(p.quote_order_qty))),
            "estimated_price": format_decimal(Decimal(str(p.estimated_price))),
            "approval_token": p.approval_token,
            "status": p.status,
            "expires_at": _ensure_utc(p.expires_at).isoformat(),
        }
        for p in pending_rows
        if _ensure_utc(p.expires_at) >= now
    ]

    bnb_warning = (
        "Saldo de BNB baixo (< 0,01 BNB). Mantenha BNB na conta ou converta poeira para garantir 25% de desconto nas taxas."
        if user.bnb_fee_enabled and bnb_balance < Decimal("0.01")
        else None
    )

    return {
        "trading_mode": user.trading_mode,
        "bnb_fee_enabled": user.bnb_fee_enabled,
        "order_authorized": user.order_authorized,
        "basket_count": user.basket_count,
        "connection_warning": connection_warning,
        "bnb_fee_warning": bnb_warning,
        "balances": balances_out,
        "total_equity_usdt": format_decimal(total_equity_usdt.quantize(Decimal("0.01"))),
        "available_usdt": format_decimal(available_usdt.quantize(Decimal("0.01"))),
        "bnb_balance": format_decimal(bnb_balance),
        "open_positions": open_positions_out,
        "closed_positions": closed_positions_out[:20],
        "pending_proposals": pending_proposals_out,
        "summary": {
            "open_baskets_used": len(open_positions_out),
            "max_baskets": user.basket_count,
            "unprotected_count": unprotected_count,
            "realized_pnl_usdt": format_decimal(realized_pnl_total.quantize(Decimal("0.01"))),
            "unrealized_pnl_usdt": format_decimal(unrealized_pnl_total.quantize(Decimal("0.01"))),
        },
    }
