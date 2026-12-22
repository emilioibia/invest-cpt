"""FastAPI routes for the Clean B Invest quantitative trading & Binance Spot engine."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.database import get_db
from app.models import User
from app.trading.scanner import scan_market_candidates
from app.trading.service import (
    GLOSSARY_ITEMS,
    approve_and_execute_proposal,
    convert_dust_to_bnb,
    create_trade_proposal,
    get_portfolio_snapshot,
    reject_trade_proposal,
    retry_position_oco,
    sell_position_market,
)

router = APIRouter(tags=["trading"])


class TradeProposalCreateRequest(BaseModel):
    symbol: str = Field(min_length=2, max_length=32, examples=["SOLUSDT"])
    quote_order_qty: Decimal = Field(gt=Decimal("0"), le=Decimal("1000000"), examples=["150.00"])
    session_id: str | None = None
    take_profit_pct: Decimal = Field(default=Decimal("0.10"), gt=Decimal("0"), le=Decimal("2.0"))
    stop_loss_pct: Decimal = Field(default=Decimal("0.05"), gt=Decimal("0"), lt=Decimal("0.95"))
    stop_limit_offset_pct: Decimal = Field(default=Decimal("0.005"), gt=Decimal("0"), lt=Decimal("0.10"))


class TradeProposalApproveRequest(BaseModel):
    approval_token: str = Field(min_length=1, max_length=256)


class DustConvertRequest(BaseModel):
    assets: list[str] | None = None


def _client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


@router.get("/api/trading/scan")
def scan_market(
    limit: int = Query(default=8, ge=1, le=25),
    use_live: bool = Query(default=True),
    _current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return scan_market_candidates(limit=limit, use_live_public_api=use_live)


@router.get("/api/trading/portfolio")
@router.get("/api/portfolio/real")
def get_portfolio(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return get_portfolio_snapshot(db=db, user=current_user)


@router.post("/api/trading/proposals", status_code=status.HTTP_201_CREATED)
def create_proposal(
    payload: TradeProposalCreateRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return create_trade_proposal(
        db=db,
        user=current_user,
        symbol=payload.symbol,
        quote_order_qty=payload.quote_order_qty,
        session_id=payload.session_id,
        take_profit_pct=payload.take_profit_pct,
        stop_loss_pct=payload.stop_loss_pct,
        stop_limit_offset_pct=payload.stop_limit_offset_pct,
        ip_address=_client_ip(request),
    )


@router.post("/api/trading/proposals/{proposal_id}/approve")
def approve_proposal(
    proposal_id: str,
    payload: TradeProposalApproveRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return approve_and_execute_proposal(
        db=db,
        user=current_user,
        proposal_id=proposal_id,
        approval_token=payload.approval_token,
        ip_address=_client_ip(request),
    )


@router.post("/api/trading/proposals/{proposal_id}/reject")
def reject_proposal(
    proposal_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return reject_trade_proposal(
        db=db,
        user=current_user,
        proposal_id=proposal_id,
        ip_address=_client_ip(request),
    )


@router.post("/api/trading/positions/{position_id}/sell-market")
def sell_market(
    position_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return sell_position_market(
        db=db,
        user=current_user,
        position_id=position_id,
        ip_address=_client_ip(request),
    )


@router.post("/api/trading/positions/{position_id}/retry-oco")
def retry_oco(
    position_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return retry_position_oco(
        db=db,
        user=current_user,
        position_id=position_id,
        ip_address=_client_ip(request),
    )


@router.post("/api/trading/dust-to-bnb")
def dust_to_bnb(
    request: Request,
    payload: DustConvertRequest | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return convert_dust_to_bnb(
        db=db,
        user=current_user,
        assets=payload.assets if payload else None,
        ip_address=_client_ip(request),
    )


@router.post("/api/trading/positions/sync")
def sync_positions(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from app.trading.sync import sync_user_oco_positions

    return sync_user_oco_positions(db=db, user=current_user)


@router.get("/api/trading/glossary")
def get_glossary() -> dict[str, Any]:
    return {
        "count": len(GLOSSARY_ITEMS),
        "items": GLOSSARY_ITEMS,
    }
