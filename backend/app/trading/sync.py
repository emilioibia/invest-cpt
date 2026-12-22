"""Periodic & on-demand OCO position synchronizer for Clean B Invest.

Detects Take Profit (+10%) and Stop Loss (-5%) fills on Binance Spot (live/testnet)
and in Paper Trading mode, records realized PnL, and returns USDT proceeds to the
user's available balance for compound basket rotation.
"""

from __future__ import annotations

import asyncio
from decimal import Decimal, ROUND_HALF_UP
import logging
from typing import Any

from sqlalchemy.orm import Session

from app.core.audit import record_audit
from app.core.vault import get_user_secret
from app.database import SessionLocal
from app.models import PaperBalance, Position, User, utcnow
from app.trading.binance_client import BinanceAPIError, BinanceSpotClient
from app.trading.scanner import get_symbol_reference

logger = logging.getLogger(__name__)


def _quantize_8(val: Decimal) -> Decimal:
    return val.quantize(Decimal("0.00000001"), rounding=ROUND_HALF_UP)


def _settle_paper_position(
    db: Session,
    user: User,
    pos: Position,
    new_status: str,
    exit_price: Decimal,
) -> dict[str, Any]:
    gross_usdt = _quantize_8(pos.quantity * exit_price)
    fee_rate = Decimal("0.00075") if user.bnb_fee_enabled else Decimal("0.001")
    net_usdt = _quantize_8(gross_usdt * (Decimal("1") - fee_rate)) if not user.bnb_fee_enabled else gross_usdt
    realized_pnl = _quantize_8(net_usdt - pos.quote_spent_usdt)

    # Release locked base asset in PaperBalance
    base_bal = (
        db.query(PaperBalance)
        .filter(PaperBalance.user_id == user.id, PaperBalance.asset == pos.base_asset)
        .first()
    )
    if base_bal:
        base_bal.locked = max(Decimal("0"), _quantize_8(base_bal.locked - pos.quantity))

    # Return USDT proceeds to free cash for compound rotation
    usdt_bal = (
        db.query(PaperBalance)
        .filter(PaperBalance.user_id == user.id, PaperBalance.asset == "USDT")
        .first()
    )
    if usdt_bal:
        usdt_bal.free = _quantize_8(usdt_bal.free + net_usdt)
    else:
        db.add(PaperBalance(user_id=user.id, asset="USDT", free=net_usdt, locked=Decimal("0")))

    pos.status = new_status
    pos.exit_price = exit_price
    pos.realized_pnl_usdt = realized_pnl
    pos.closed_at = utcnow()
    db.commit()
    db.refresh(pos)

    action = "trade.oco_filled_tp" if new_status == "closed_tp" else "trade.oco_filled_sl"
    record_audit(
        db,
        action=action,
        resource_type="position",
        user_id=user.id,
        actor_role="system",
        resource_id=pos.id,
        metadata={
            "symbol": pos.symbol,
            "trading_mode": pos.trading_mode,
            "exit_price": str(exit_price),
            "realized_pnl_usdt": str(realized_pnl),
        },
    )
    return {
        "position_id": pos.id,
        "symbol": pos.symbol,
        "status": new_status,
        "exit_price": str(exit_price),
        "realized_pnl_usdt": str(realized_pnl),
    }


def _sync_live_position(
    db: Session,
    user: User,
    pos: Position,
    client: BinanceSpotClient,
) -> dict[str, Any] | None:
    if not pos.binance_oco_order_list_id:
        return None
    try:
        order_list = client.get_order_list(pos.binance_oco_order_list_id)
    except BinanceAPIError as exc:
        logger.warning("OCO sync error for position %s: %s", pos.id, exc.message)
        return None

    list_status = str(order_list.get("listOrderStatus", "")).upper()
    if list_status != "ALL_DONE":
        return None

    # Inspect individual orders in the OCO list to see which leg filled
    filled_leg_type: str | None = None
    exit_price: Decimal | None = None

    for report in order_list.get("orderReports") or order_list.get("orders") or []:
        order_id = report.get("orderId")
        leg_status = str(report.get("status", "")).upper()
        leg_type = str(report.get("type", "")).upper()

        if not leg_status and order_id is not None:
            try:
                detail = client.get_order(pos.symbol, order_id)
                leg_status = str(detail.get("status", "")).upper()
                leg_type = str(detail.get("type", "")).upper()
                report = detail
            except BinanceAPIError:
                continue

        if leg_status == "FILLED":
            filled_leg_type = leg_type
            exec_qty = Decimal(str(report.get("executedQty", "0") or "0"))
            cum_quote = Decimal(str(report.get("cummulativeQuoteQty", "0") or "0"))
            if exec_qty > 0 and cum_quote > 0:
                exit_price = _quantize_8(cum_quote / exec_qty)
            elif report.get("price"):
                exit_price = _quantize_8(Decimal(str(report["price"])))
            break

    if not filled_leg_type:
        return None

    is_tp = filled_leg_type in ("LIMIT_MAKER", "LIMIT")
    new_status = "closed_tp" if is_tp else "closed_sl"
    final_exit = exit_price or (pos.take_profit_price if is_tp else pos.stop_trigger_price)
    proceeds_usdt = _quantize_8(pos.quantity * final_exit)
    realized_pnl = _quantize_8(proceeds_usdt - pos.quote_spent_usdt)

    pos.status = new_status
    pos.exit_price = final_exit
    pos.realized_pnl_usdt = realized_pnl
    pos.closed_at = utcnow()
    db.commit()
    db.refresh(pos)

    record_audit(
        db,
        action="trade.oco_filled_tp" if is_tp else "trade.oco_filled_sl",
        resource_type="position",
        user_id=user.id,
        actor_role="system",
        resource_id=pos.id,
        metadata={
            "symbol": pos.symbol,
            "trading_mode": pos.trading_mode,
            "order_list_id": pos.binance_oco_order_list_id,
            "exit_price": str(final_exit),
            "realized_pnl_usdt": str(realized_pnl),
        },
    )
    return {
        "position_id": pos.id,
        "symbol": pos.symbol,
        "status": new_status,
        "exit_price": str(final_exit),
        "realized_pnl_usdt": str(realized_pnl),
    }


def sync_user_oco_positions(
    db: Session,
    user: User,
    price_overrides: dict[str, Decimal] | None = None,
    binance_client_override: BinanceSpotClient | None = None,
) -> dict[str, Any]:
    """Synchronize all open OCO positions for a single user."""
    open_positions = (
        db.query(Position)
        .filter(Position.user_id == user.id, Position.status == "open_oco")
        .order_by(Position.opened_at.asc())
        .all()
    )

    updates: list[dict[str, Any]] = []
    closed_tp = 0
    closed_sl = 0

    live_client: BinanceSpotClient | None = binance_client_override
    if live_client is None and any(p.trading_mode in ("live", "testnet") for p in open_positions):
        api_key = get_user_secret(db, user.id, "binance_api_key")
        api_secret = get_user_secret(db, user.id, "binance_api_secret")
        if api_key and api_secret:
            mode = user.trading_mode if user.trading_mode in ("live", "testnet") else "testnet"
            live_client = BinanceSpotClient(api_key=api_key, api_secret=api_secret, mode=mode)

    for pos in open_positions:
        result: dict[str, Any] | None = None
        if pos.trading_mode == "paper":
            if price_overrides and pos.symbol in price_overrides:
                current_price = Decimal(str(price_overrides[pos.symbol]))
            else:
                ref = get_symbol_reference(pos.symbol)
                current_price = Decimal(str(ref["price"]))

            if current_price >= pos.take_profit_price:
                result = _settle_paper_position(db, user, pos, "closed_tp", pos.take_profit_price)
            elif current_price <= pos.stop_trigger_price:
                result = _settle_paper_position(db, user, pos, "closed_sl", pos.stop_trigger_price)
        elif live_client is not None:
            result = _sync_live_position(db, user, pos, live_client)

        if result:
            updates.append(result)
            if result["status"] == "closed_tp":
                closed_tp += 1
            elif result["status"] == "closed_sl":
                closed_sl += 1

    return {
        "checked": len(open_positions),
        "closed_tp": closed_tp,
        "closed_sl": closed_sl,
        "still_open": len(open_positions) - len(updates),
        "updates": updates,
    }


def sync_all_open_oco_positions(db: Session) -> dict[str, Any]:
    """Batch sync across all users with open OCO positions."""
    user_ids = [
        row[0]
        for row in db.query(Position.user_id).filter(Position.status == "open_oco").distinct().all()
    ]
    total_checked = 0
    total_tp = 0
    total_sl = 0
    for uid in user_ids:
        user = db.query(User).filter(User.id == uid, User.is_active.is_(True)).first()
        if not user:
            continue
        summary = sync_user_oco_positions(db, user)
        total_checked += summary["checked"]
        total_tp += summary["closed_tp"]
        total_sl += summary["closed_sl"]
    return {"users_checked": len(user_ids), "checked": total_checked, "closed_tp": total_tp, "closed_sl": total_sl}


async def oco_background_worker(interval_seconds: int = 60) -> None:
    """Periodic background task that checks open OCO positions and records realized PnL."""
    while True:
        try:
            await asyncio.sleep(interval_seconds)
            db = SessionLocal()
            try:
                summary = sync_all_open_oco_positions(db)
                if summary["closed_tp"] or summary["closed_sl"]:
                    logger.info("OCO worker settled positions: %s", summary)
            finally:
                db.close()
        except asyncio.CancelledError:
            break
        except Exception:
            logger.exception("OCO background worker tick failed")
