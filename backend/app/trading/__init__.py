"""Clean B Invest quantitative trading & Binance Spot execution package."""

from app.trading.binance_client import BinanceAPIError, BinanceSpotClient
from app.trading.precision import (
    BNB_FEE_RATE,
    STANDARD_FEE_RATE,
    PrecisionError,
    calculate_oco_prices,
    floor_to_step,
    format_decimal,
    round_to_tick,
    to_decimal,
    validate_notional,
)
from app.trading.router import router
from app.trading.scanner import (
    compute_atr_pct,
    compute_ema,
    compute_rsi,
    compute_rvol,
    evaluate_candidate,
    evaluate_order_book,
    get_symbol_reference,
    scan_market_candidates,
)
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

__all__ = [
    "BNB_FEE_RATE",
    "STANDARD_FEE_RATE",
    "BinanceAPIError",
    "BinanceSpotClient",
    "GLOSSARY_ITEMS",
    "PrecisionError",
    "approve_and_execute_proposal",
    "calculate_oco_prices",
    "compute_atr_pct",
    "compute_ema",
    "compute_rsi",
    "compute_rvol",
    "convert_dust_to_bnb",
    "create_trade_proposal",
    "evaluate_candidate",
    "evaluate_order_book",
    "floor_to_step",
    "format_decimal",
    "get_portfolio_snapshot",
    "get_symbol_reference",
    "reject_trade_proposal",
    "retry_position_oco",
    "round_to_tick",
    "router",
    "scan_market_candidates",
    "sell_position_market",
    "to_decimal",
    "validate_notional",
]
