"""5-Filter Quantitative Technical Market Scanner for Binance Spot USDT pairs.

Filters evaluated deterministically on every candidate:
  1. Aligned trend on 1h AND 15m (EMA9 > EMA21 and price > EMA21 on both).
  2. Healthy RSI(1h): 40.0 <= RSI < 75.0 (avoids dead knives and overbought 85-96 traps).
  3. Order Book equilibrium & pressure: bid_vol / (bid_vol + ask_vol) >= 0.48
     and no giant sell wall blocking within +2% of best ask.
  4. Liquidity & flow: 24h quoteVolume >= 5,000,000 USDT, RVOL >= 1.15, spread < 0.15%.
  5. Compatible volatility: 0.6% <= ATR%(1h) <= 6.5%.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Sequence

import httpx

from app.config import get_settings

MIN_QUOTE_VOLUME_24H = 5_000_000.0
MIN_RVOL = 1.15
MAX_SPREAD_PCT = 0.15  # 0.15%
MIN_RSI = 40.0
MAX_RSI = 75.0
MIN_BID_PRESSURE = 0.48
MIN_ATR_PCT = 0.6
MAX_ATR_PCT = 6.5

EXCLUDED_BASES = {
    "USDC",
    "FDUSD",
    "TUSD",
    "USDP",
    "DAI",
    "BUSD",
    "EUR",
    "AEUR",
    "EURI",
    "USTC",
    "USDE",
    "USD1",
    "BFUSD",
    "PAXG",
}

# Realistic Binance Spot filter metadata & reference prices for fallback/paper mode
CURATED_SYMBOL_SPECS: dict[str, dict[str, str]] = {
    "AEROUSDT": {"price": "1.3420", "tick_size": "0.0001", "step_size": "0.1", "min_notional": "5"},
    "RAYUSDT": {"price": "4.8250", "tick_size": "0.001", "step_size": "0.1", "min_notional": "5"},
    "EIGENUSDT": {"price": "3.1850", "tick_size": "0.001", "step_size": "0.01", "min_notional": "5"},
    "ENAUSDT": {"price": "0.8640", "tick_size": "0.0001", "step_size": "1", "min_notional": "5"},
    "AVNTUSDT": {"price": "0.6180", "tick_size": "0.0001", "step_size": "1", "min_notional": "5"},
    "SOLUSDT": {"price": "188.4500", "tick_size": "0.01", "step_size": "0.001", "min_notional": "5"},
    "LINKUSDT": {"price": "21.6400", "tick_size": "0.01", "step_size": "0.01", "min_notional": "5"},
    "NEARUSDT": {"price": "5.4120", "tick_size": "0.001", "step_size": "0.1", "min_notional": "5"},
    "MEMEUSDT": {"price": "0.0218", "tick_size": "0.00001", "step_size": "1", "min_notional": "5"},
    "BTCUSDT": {"price": "96500.00", "tick_size": "0.01", "step_size": "0.00001", "min_notional": "5"},
    "ETHUSDT": {"price": "3420.00", "tick_size": "0.01", "step_size": "0.0001", "min_notional": "5"},
    "BNBUSDT": {"price": "620.00", "tick_size": "0.01", "step_size": "0.001", "min_notional": "5"},
}


def compute_ema(values: Sequence[float | Decimal], period: int) -> list[float]:
    """Compute Exponential Moving Average series of ``values``."""
    if period <= 0:
        raise ValueError("period deve ser maior que zero.")
    nums = [float(v) for v in values]
    if not nums:
        return []
    if len(nums) < period:
        # Progressive EMA fallback when fewer points than period exist
        k = 2.0 / (period + 1)
        ema_vals = [nums[0]]
        for price in nums[1:]:
            ema_vals.append(price * k + ema_vals[-1] * (1.0 - k))
        return ema_vals

    k = 2.0 / (period + 1)
    seed = sum(nums[:period]) / period
    ema_vals = [seed] * period
    for price in nums[period:]:
        ema_vals.append(price * k + ema_vals[-1] * (1.0 - k))
    return ema_vals


def compute_rsi(closes: Sequence[float | Decimal], period: int = 14) -> float:
    """Compute Wilder's Relative Strength Index (RSI) on closing prices."""
    if period <= 0:
        raise ValueError("period deve ser maior que zero.")
    nums = [float(c) for c in closes]
    if len(nums) < period + 1:
        raise ValueError(f"São necessários pelo menos {period + 1} fechamentos para calcular RSI({period}).")

    deltas = [nums[i] - nums[i - 1] for i in range(1, len(nums))]
    gains = [max(d, 0.0) for d in deltas]
    losses = [max(-d, 0.0) for d in deltas]

    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period

    for i in range(period, len(deltas)):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period

    if avg_loss == 0.0:
        return 100.0 if avg_gain > 0.0 else 50.0
    rs = avg_gain / avg_loss
    rsi = 100.0 - (100.0 / (1.0 + rs))
    return round(rsi, 2)


def compute_atr_pct(
    highs: Sequence[float | Decimal],
    lows: Sequence[float | Decimal],
    closes: Sequence[float | Decimal],
    period: int = 14,
) -> float:
    """Compute Wilder's ATR as a percentage of the latest close (e.g., 2.4 = 2.4%)."""
    if period <= 0:
        raise ValueError("period deve ser maior que zero.")
    h = [float(x) for x in highs]
    l = [float(x) for x in lows]
    c = [float(x) for x in closes]
    if not (len(h) == len(l) == len(c)) or len(c) < period + 1:
        raise ValueError(f"Séries OHLC insuficientes para calcular ATR({period}).")

    true_ranges: list[float] = []
    for i in range(1, len(c)):
        tr = max(
            h[i] - l[i],
            abs(h[i] - c[i - 1]),
            abs(l[i] - c[i - 1]),
        )
        true_ranges.append(tr)

    atr = sum(true_ranges[:period]) / period
    for tr in true_ranges[period:]:
        atr = (atr * (period - 1) + tr) / period

    last_close = c[-1]
    if last_close <= 0:
        return 0.0
    return round((atr / last_close) * 100.0, 4)


def compute_rvol(volumes: Sequence[float | Decimal], lookback: int = 20) -> float:
    """Compute Relative Volume (RVOL) comparing latest volume vs prior average."""
    vols = [float(v) for v in volumes]
    if len(vols) < 2:
        return 0.0
    recent = vols[-1]
    history = vols[-(lookback + 1) : -1]
    avg_vol = sum(history) / len(history) if history else 0.0
    if avg_vol <= 0:
        return 0.0
    return round(recent / avg_vol, 3)


def evaluate_order_book(
    bids: Sequence[tuple[float | Decimal, float | Decimal]],
    asks: Sequence[tuple[float | Decimal, float | Decimal]],
) -> dict[str, Any]:
    """Evaluate order book bid/ask pressure, spread %, and sell walls within +2% of best ask."""
    parsed_bids = [(float(p), float(q)) for p, q in bids if float(p) > 0 and float(q) > 0]
    parsed_asks = [(float(p), float(q)) for p, q in asks if float(p) > 0 and float(q) > 0]

    if not parsed_bids or not parsed_asks:
        return {
            "best_bid": 0.0,
            "best_ask": 0.0,
            "spread_pct": 99.0,
            "bid_vol_usdt": 0.0,
            "ask_vol_usdt": 0.0,
            "bid_pressure": 0.0,
            "has_giant_sell_wall": True,
            "max_ask_wall_ratio": 1.0,
            "passed": False,
        }

    # Ensure sorted: bids descending, asks ascending
    parsed_bids.sort(key=lambda x: x[0], reverse=True)
    parsed_asks.sort(key=lambda x: x[0])

    best_bid = parsed_bids[0][0]
    best_ask = parsed_asks[0][0]
    spread_pct = ((best_ask - best_bid) / best_ask) * 100.0 if best_ask > 0 else 99.0

    # Evaluate depth within +/-2% band
    min_bid_price = best_bid * 0.98
    max_ask_price = best_ask * 1.02

    bids_in_band = [(p, q, p * q) for p, q in parsed_bids if p >= min_bid_price]
    asks_in_band = [(p, q, p * q) for p, q in parsed_asks if p <= max_ask_price]

    if not bids_in_band:
        bids_in_band = [(p, q, p * q) for p, q in parsed_bids[:20]]
    if not asks_in_band:
        asks_in_band = [(p, q, p * q) for p, q in parsed_asks[:20]]

    bid_vol = sum(notional for _, _, notional in bids_in_band)
    ask_vol = sum(notional for _, _, notional in asks_in_band)
    total_vol = bid_vol + ask_vol
    bid_pressure = (bid_vol / total_vol) if total_vol > 0 else 0.0

    # Detect giant sell wall within +2% of best ask:
    # A single ask level holding >= 45% of all ask liquidity in the +2% zone
    # AND >= 3x the average size of the remaining ask levels (when >= 3 levels exist).
    ask_notionals = [notional for _, _, notional in asks_in_band]
    max_ask_notional = max(ask_notionals) if ask_notionals else 0.0
    max_ask_wall_ratio = (max_ask_notional / ask_vol) if ask_vol > 0 else 0.0

    has_giant_sell_wall = False
    if len(ask_notionals) >= 3 and ask_vol > 0:
        other_sum = ask_vol - max_ask_notional
        other_avg = other_sum / (len(ask_notionals) - 1) if len(ask_notionals) > 1 else 0.0
        if max_ask_wall_ratio >= 0.45 and (other_avg == 0.0 or max_ask_notional >= 3.0 * other_avg):
            has_giant_sell_wall = True
    elif len(ask_notionals) in (1, 2) and bid_vol > 0 and max_ask_notional >= 2.5 * bid_vol:
        has_giant_sell_wall = True

    passed = (bid_pressure >= MIN_BID_PRESSURE) and (not has_giant_sell_wall)

    return {
        "best_bid": round(best_bid, 8),
        "best_ask": round(best_ask, 8),
        "spread_pct": round(spread_pct, 4),
        "bid_vol_usdt": round(bid_vol, 2),
        "ask_vol_usdt": round(ask_vol, 2),
        "bid_pressure": round(bid_pressure, 4),
        "has_giant_sell_wall": has_giant_sell_wall,
        "max_ask_wall_ratio": round(max_ask_wall_ratio, 4),
        "passed": passed,
    }


def evaluate_candidate(
    symbol: str,
    price: float | Decimal,
    ema9_1h: float | Decimal,
    ema21_1h: float | Decimal,
    ema9_15m: float | Decimal,
    ema21_15m: float | Decimal,
    rsi_1h: float | Decimal,
    quote_volume_24h: float | Decimal,
    rvol: float | Decimal,
    atr_pct_1h: float | Decimal,
    order_book: dict[str, Any],
    price_change_24h_pct: float | Decimal = 0.0,
) -> dict[str, Any]:
    """Run all 5 Clean B Invest quantitative filters deterministically on a single pair."""
    p = float(price)
    e9_1h = float(ema9_1h)
    e21_1h = float(ema21_1h)
    e9_15m = float(ema9_15m)
    e21_15m = float(ema21_15m)
    rsi = float(rsi_1h)
    qvol = float(quote_volume_24h)
    rv = float(rvol)
    atr = float(atr_pct_1h)
    chg24 = float(price_change_24h_pct)

    spread_pct = float(order_book.get("spread_pct", 99.0))
    bid_pressure = float(order_book.get("bid_pressure", 0.0))
    has_sell_wall = bool(order_book.get("has_giant_sell_wall", True))

    # 1) Aligned trend on 1h AND 15m
    trend_1h_ok = (e9_1h > e21_1h) and (p > e21_1h)
    trend_15m_ok = (e9_15m > e21_15m) and (p > e21_15m)
    f1_trend = trend_1h_ok and trend_15m_ok

    # 2) Healthy RSI(1h): 40 <= RSI < 75
    f2_rsi = MIN_RSI <= rsi < MAX_RSI

    # 3) Order Book pressure >= 0.48 and no giant sell wall within +2%
    f3_book = (bid_pressure >= MIN_BID_PRESSURE) and (not has_sell_wall)

    # 4) Liquidity >= 5M USDT, RVOL >= 1.15, spread < 0.15%
    f4_liq_ok = qvol >= MIN_QUOTE_VOLUME_24H
    f4_rvol_ok = rv >= MIN_RVOL
    f4_spread_ok = spread_pct < MAX_SPREAD_PCT
    f4_liquidity = f4_liq_ok and f4_rvol_ok and f4_spread_ok

    # 5) Compatible volatility: 0.6% <= ATR%(1h) <= 6.5%
    f5_volatility = MIN_ATR_PCT <= atr <= MAX_ATR_PCT

    passed = f1_trend and f2_rsi and f3_book and f4_liquidity and f5_volatility

    failed_reasons: list[str] = []
    if not f1_trend:
        failed_reasons.append(
            "Tendência desalinhada (EMA9/EMA21 não confirmam alta simultânea em 1h e 15m)."
        )
    if not f2_rsi:
        if rsi >= MAX_RSI:
            failed_reasons.append(
                f"RSI(1h) em {rsi:.1f} indica sobrecompra extrema (>= {MAX_RSI:.0f}); risco alto de correção."
            )
        else:
            failed_reasons.append(
                f"RSI(1h) em {rsi:.1f} está fraco (< {MIN_RSI:.0f}); evita entrada em faca caindo."
            )
    if not f3_book:
        if bid_pressure < MIN_BID_PRESSURE:
            failed_reasons.append(
                f"Pressão compradora no Order Book baixa ({bid_pressure * 100:.1f}% < 48%)."
            )
        if has_sell_wall:
            failed_reasons.append(
                "Parede vendedora concentrada dentro de +2% do melhor preço de venda."
            )
    if not f4_liquidity:
        if not f4_liq_ok:
            failed_reasons.append(
                f"Liquidez 24h de US$ {qvol:,.0f} abaixo do mínimo de US$ 5.000.000."
            )
        if not f4_rvol_ok:
            failed_reasons.append(
                f"Volume relativo (RVOL {rv:.2f}x) sem aceleração mínima (>= 1.15x)."
            )
        if not f4_spread_ok:
            failed_reasons.append(
                f"Spread de {spread_pct:.3f}% muito aberto (limite < 0.15%)."
            )
    if not f5_volatility:
        failed_reasons.append(
            f"Volatilidade ATR(1h) de {atr:.2f}% fora da faixa saudável (0.6% a 6.5%)."
        )

    # Quantitative score (0-100)
    score = 0.0
    if f1_trend:
        score += 25.0
    if f2_rsi:
        # Sweet spot around RSI 55-64
        distance = abs(rsi - 60.0)
        score += max(10.0, 20.0 - distance * 0.4)
    if f3_book:
        score += min(20.0, 12.0 + (bid_pressure - 0.48) * 40.0)
    if f4_liquidity:
        rvol_bonus = min(10.0, (rv - 1.15) * 6.0)
        spread_bonus = max(0.0, (MAX_SPREAD_PCT - spread_pct) * 40.0)
        score += min(20.0, 10.0 + rvol_bonus + spread_bonus)
    if f5_volatility:
        score += 15.0

    score = round(min(100.0, max(0.0, score)), 1)

    if passed:
        rationale_pt = (
            f"{symbol} aprovado nos 5 filtros: tendência alinhada em 1h e 15m (EMA9 > EMA21), "
            f"RSI(1h) saudável em {rsi:.1f} sem sobrecompra, pressão compradora de "
            f"{bid_pressure * 100:.1f}% no Order Book sem parede vendedora em +2%, "
            f"liquidez 24h de US$ {qvol / 1_000_000:.1f}M com RVOL {rv:.2f}x, spread apertado de "
            f"{spread_pct:.3f}% e ATR(1h) de {atr:.2f}% compatível com alvo OCO +10% / -5%."
        )
    else:
        rationale_pt = f"{symbol} descartado pelo filtro técnico: " + " ".join(failed_reasons)

    return {
        "symbol": symbol.upper(),
        "base_asset": symbol.upper().removesuffix("USDT"),
        "price": str(Decimal(str(p))),
        "price_change_24h_pct": round(chg24, 2),
        "passed": passed,
        "score": score,
        "metrics": {
            "ema9_1h": round(e9_1h, 8),
            "ema21_1h": round(e21_1h, 8),
            "ema9_15m": round(e9_15m, 8),
            "ema21_15m": round(e21_15m, 8),
            "rsi_1h": round(rsi, 2),
            "quote_volume_24h_usdt": round(qvol, 2),
            "rvol": round(rv, 3),
            "spread_pct": round(spread_pct, 4),
            "bid_pressure": round(bid_pressure, 4),
            "has_giant_sell_wall": has_sell_wall,
            "atr_pct_1h": round(atr, 3),
        },
        "filters": {
            "trend_aligned_1h_15m": f1_trend,
            "rsi_healthy": f2_rsi,
            "order_book_healthy": f3_book,
            "liquidity_volume_spread": f4_liquidity,
            "volatility_compatible": f5_volatility,
        },
        "failed_reasons": failed_reasons,
        "rationale_pt": rationale_pt,
    }


def _build_simulated_dataset() -> list[dict[str, Any]]:
    """Curated, realistic dataset used gracefully if Binance public API is unavailable."""
    raw_entries = [
        {
            "symbol": "AEROUSDT",
            "price": 1.3420,
            "ema9_1h": 1.3260,
            "ema21_1h": 1.3040,
            "ema9_15m": 1.3375,
            "ema21_15m": 1.3290,
            "rsi_1h": 61.4,
            "quote_volume_24h": 42_800_000.0,
            "rvol": 1.82,
            "atr_pct_1h": 2.45,
            "spread_pct": 0.042,
            "bid_pressure": 0.59,
            "has_giant_sell_wall": False,
            "price_change_24h_pct": 6.84,
        },
        {
            "symbol": "RAYUSDT",
            "price": 4.8250,
            "ema9_1h": 4.7600,
            "ema21_1h": 4.6850,
            "ema9_15m": 4.8050,
            "ema21_15m": 4.7780,
            "rsi_1h": 58.9,
            "quote_volume_24h": 68_400_000.0,
            "rvol": 1.64,
            "atr_pct_1h": 2.18,
            "spread_pct": 0.031,
            "bid_pressure": 0.56,
            "has_giant_sell_wall": False,
            "price_change_24h_pct": 5.12,
        },
        {
            "symbol": "EIGENUSDT",
            "price": 3.1850,
            "ema9_1h": 3.1420,
            "ema21_1h": 3.0950,
            "ema9_15m": 3.1710,
            "ema21_15m": 3.1540,
            "rsi_1h": 63.2,
            "quote_volume_24h": 54_100_000.0,
            "rvol": 1.55,
            "atr_pct_1h": 2.62,
            "spread_pct": 0.038,
            "bid_pressure": 0.55,
            "has_giant_sell_wall": False,
            "price_change_24h_pct": 4.95,
        },
        {
            "symbol": "ENAUSDT",
            "price": 0.8640,
            "ema9_1h": 0.8510,
            "ema21_1h": 0.8360,
            "ema9_15m": 0.8605,
            "ema21_15m": 0.8545,
            "rsi_1h": 64.7,
            "quote_volume_24h": 118_500_000.0,
            "rvol": 1.91,
            "atr_pct_1h": 2.84,
            "spread_pct": 0.025,
            "bid_pressure": 0.58,
            "has_giant_sell_wall": False,
            "price_change_24h_pct": 7.42,
        },
        {
            "symbol": "AVNTUSDT",
            "price": 0.6180,
            "ema9_1h": 0.6095,
            "ema21_1h": 0.5980,
            "ema9_15m": 0.6152,
            "ema21_15m": 0.6110,
            "rsi_1h": 57.3,
            "quote_volume_24h": 19_600_000.0,
            "rvol": 1.48,
            "atr_pct_1h": 3.12,
            "spread_pct": 0.064,
            "bid_pressure": 0.54,
            "has_giant_sell_wall": False,
            "price_change_24h_pct": 4.18,
        },
        {
            "symbol": "SOLUSDT",
            "price": 188.4500,
            "ema9_1h": 186.9000,
            "ema21_1h": 184.5000,
            "ema9_15m": 187.9500,
            "ema21_15m": 187.2000,
            "rsi_1h": 60.5,
            "quote_volume_24h": 645_000_000.0,
            "rvol": 1.42,
            "atr_pct_1h": 1.54,
            "spread_pct": 0.011,
            "bid_pressure": 0.53,
            "has_giant_sell_wall": False,
            "price_change_24h_pct": 3.85,
        },
        {
            "symbol": "LINKUSDT",
            "price": 21.6400,
            "ema9_1h": 21.4200,
            "ema21_1h": 21.1100,
            "ema9_15m": 21.5800,
            "ema21_15m": 21.4900,
            "rsi_1h": 56.8,
            "quote_volume_24h": 142_000_000.0,
            "rvol": 1.36,
            "atr_pct_1h": 1.72,
            "spread_pct": 0.018,
            "bid_pressure": 0.52,
            "has_giant_sell_wall": False,
            "price_change_24h_pct": 3.21,
        },
        {
            "symbol": "NEARUSDT",
            "price": 5.4120,
            "ema9_1h": 5.3600,
            "ema21_1h": 5.2900,
            "ema9_15m": 5.3980,
            "ema21_15m": 5.3740,
            "rsi_1h": 59.1,
            "quote_volume_24h": 89_300_000.0,
            "rvol": 1.39,
            "atr_pct_1h": 1.96,
            "spread_pct": 0.022,
            "bid_pressure": 0.53,
            "has_giant_sell_wall": False,
            "price_change_24h_pct": 4.05,
        },
        # Intentionally rejected overbought pair to demonstrate filter protection!
        {
            "symbol": "MEMEUSDT",
            "price": 0.0218,
            "ema9_1h": 0.0209,
            "ema21_1h": 0.0195,
            "ema9_15m": 0.0215,
            "ema21_15m": 0.0210,
            "rsi_1h": 88.4,
            "quote_volume_24h": 76_200_000.0,
            "rvol": 2.95,
            "atr_pct_1h": 5.40,
            "spread_pct": 0.048,
            "bid_pressure": 0.51,
            "has_giant_sell_wall": False,
            "price_change_24h_pct": 29.40,
        },
    ]

    evaluated: list[dict[str, Any]] = []
    for item in raw_entries:
        ob = {
            "best_bid": round(item["price"] * (1.0 - item["spread_pct"] / 100.0), 8),
            "best_ask": item["price"],
            "spread_pct": item["spread_pct"],
            "bid_pressure": item["bid_pressure"],
            "has_giant_sell_wall": item["has_giant_sell_wall"],
        }
        evaluated.append(
            evaluate_candidate(
                symbol=item["symbol"],
                price=item["price"],
                ema9_1h=item["ema9_1h"],
                ema21_1h=item["ema21_1h"],
                ema9_15m=item["ema9_15m"],
                ema21_15m=item["ema21_15m"],
                rsi_1h=item["rsi_1h"],
                quote_volume_24h=item["quote_volume_24h"],
                rvol=item["rvol"],
                atr_pct_1h=item["atr_pct_1h"],
                order_book=ob,
                price_change_24h_pct=item["price_change_24h_pct"],
            )
        )
    return evaluated


def _scan_live_binance(limit: int, timeout: float = 3.0) -> list[dict[str, Any]]:
    """Query Binance public Spot endpoints with strict short timeout."""
    settings = get_settings()
    base_url = settings.binance_base_url.rstrip("/")

    with httpx.Client(base_url=base_url, timeout=timeout) as client:
        tickers_resp = client.get("/api/v3/ticker/24hr")
        tickers_resp.raise_for_status()
        tickers = tickers_resp.json()
        if not isinstance(tickers, list):
            return []

        # Pre-filter liquid USDT Spot pairs (excluding stablecoins & leveraged tokens)
        liquid_pairs: list[dict[str, Any]] = []
        for t in tickers:
            sym = str(t.get("symbol", ""))
            if not sym.endswith("USDT"):
                continue
            base = sym.removesuffix("USDT")
            if base in EXCLUDED_BASES or base.endswith(("UP", "DOWN", "BULL", "BEAR")):
                continue
            try:
                qvol = float(t.get("quoteVolume", 0))
                last_price = float(t.get("lastPrice", 0))
                chg_pct = float(t.get("priceChangePercent", 0))
            except (TypeError, ValueError):
                continue
            if qvol >= MIN_QUOTE_VOLUME_24H and last_price > 0:
                liquid_pairs.append(
                    {
                        "symbol": sym,
                        "quote_volume": qvol,
                        "last_price": last_price,
                        "price_change_pct": chg_pct,
                    }
                )

        # Inspect top liquid active movers (capped to keep latency low)
        liquid_pairs.sort(key=lambda x: x["quote_volume"], reverse=True)
        pool = liquid_pairs[: max(limit * 3, 18)]

        evaluated: list[dict[str, Any]] = []
        for item in pool:
            sym = item["symbol"]
            try:
                k1h_resp = client.get(
                    "/api/v3/klines", params={"symbol": sym, "interval": "1h", "limit": 50}
                )
                k15m_resp = client.get(
                    "/api/v3/klines", params={"symbol": sym, "interval": "15m", "limit": 40}
                )
                depth_resp = client.get("/api/v3/depth", params={"symbol": sym, "limit": 20})
                if k1h_resp.status_code != 200 or k15m_resp.status_code != 200 or depth_resp.status_code != 200:
                    continue
                k1h = k1h_resp.json()
                k15m = k15m_resp.json()
                depth = depth_resp.json()
                if len(k1h) < 25 or len(k15m) < 25:
                    continue

                highs_1h = [float(k[2]) for k in k1h]
                lows_1h = [float(k[3]) for k in k1h]
                closes_1h = [float(k[4]) for k in k1h]
                vols_1h = [float(k[5]) for k in k1h]

                closes_15m = [float(k[4]) for k in k15m]

                ema9_1h = compute_ema(closes_1h, 9)[-1]
                ema21_1h = compute_ema(closes_1h, 21)[-1]
                ema9_15m = compute_ema(closes_15m, 9)[-1]
                ema21_15m = compute_ema(closes_15m, 21)[-1]
                rsi_1h = compute_rsi(closes_1h, 14)
                atr_pct = compute_atr_pct(highs_1h, lows_1h, closes_1h, 14)
                rvol = compute_rvol(vols_1h, 20)

                bids = [(float(p), float(q)) for p, q in depth.get("bids", [])]
                asks = [(float(p), float(q)) for p, q in depth.get("asks", [])]
                ob = evaluate_order_book(bids, asks)

                evaluated.append(
                    evaluate_candidate(
                        symbol=sym,
                        price=closes_1h[-1],
                        ema9_1h=ema9_1h,
                        ema21_1h=ema21_1h,
                        ema9_15m=ema9_15m,
                        ema21_15m=ema21_15m,
                        rsi_1h=rsi_1h,
                        quote_volume_24h=item["quote_volume"],
                        rvol=rvol,
                        atr_pct_1h=atr_pct,
                        order_book=ob,
                        price_change_24h_pct=item["price_change_pct"],
                    )
                )
            except Exception:
                continue

        return evaluated


def scan_market_candidates(limit: int = 8, use_live_public_api: bool = True) -> dict[str, Any]:
    """Scan Binance Spot USDT pairs using the 5-filter quantitative framework.

    Attempts live Binance public API first (with 3s timeout); gracefully falls back
    to the curated simulated market feed if network/geo-restriction fails or returns empty.
    """
    source = "binance_public_api"
    evaluated: list[dict[str, Any]] = []

    if use_live_public_api:
        try:
            evaluated = _scan_live_binance(limit=limit, timeout=3.0)
        except Exception:
            evaluated = []

    if not evaluated:
        source = "simulated_market_feed"
        evaluated = _build_simulated_dataset()

    approved = sorted(
        [c for c in evaluated if c["passed"]],
        key=lambda x: x["score"],
        reverse=True,
    )
    rejected = sorted(
        [c for c in evaluated if not c["passed"]],
        key=lambda x: x["score"],
        reverse=True,
    )

    return {
        "source": source,
        "scanned_at": datetime.now(timezone.utc).isoformat(),
        "total_analyzed": len(evaluated),
        "approved_count": len(approved),
        "rejected_count": len(rejected),
        "candidates": approved[: max(1, limit)],
        "rejected": rejected[: max(1, limit)],
        "filters_config": {
            "trend": "EMA9 > EMA21 e preço > EMA21 em 1h e 15m",
            "rsi_1h_range": f"{MIN_RSI:.0f} <= RSI < {MAX_RSI:.0f}",
            "order_book_min_bid_pressure": MIN_BID_PRESSURE,
            "min_quote_volume_24h_usdt": MIN_QUOTE_VOLUME_24H,
            "min_rvol": MIN_RVOL,
            "max_spread_pct": MAX_SPREAD_PCT,
            "atr_1h_pct_range": [MIN_ATR_PCT, MAX_ATR_PCT],
        },
    }


def get_symbol_reference(
    symbol: str,
    use_live_public_api: bool = False,
) -> dict[str, Any]:
    """Return reference price and exchange filters for a symbol (live optional, fallback curated)."""
    sym = symbol.upper().strip()
    if not sym.endswith("USDT"):
        sym = f"{sym}USDT"

    spec = CURATED_SYMBOL_SPECS.get(
        sym,
        {"price": "10.0000", "tick_size": "0.001", "step_size": "0.01", "min_notional": "5"},
    )
    price = Decimal(spec["price"])

    if use_live_public_api:
        try:
            settings = get_settings()
            with httpx.Client(base_url=settings.binance_base_url.rstrip("/"), timeout=2.5) as client:
                resp = client.get("/api/v3/ticker/price", params={"symbol": sym})
                if resp.status_code == 200:
                    live_price = resp.json().get("price")
                    if live_price:
                        price = Decimal(str(live_price))
        except Exception:
            pass

    return {
        "symbol": sym,
        "base_asset": sym.removesuffix("USDT"),
        "quote_asset": "USDT",
        "price": price,
        "tick_size": Decimal(spec["tick_size"]),
        "step_size": Decimal(spec["step_size"]),
        "min_notional": Decimal(spec["min_notional"]),
    }
