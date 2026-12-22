"""Exact Decimal precision & Binance Spot filter calculations.

CRITICAL: Never use binary floats for prices, quantities, notional checks, or
OCO targets. All arithmetic uses Python's ``decimal.Decimal``.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_CEILING, ROUND_DOWN, ROUND_HALF_UP

BNB_FEE_RATE = Decimal("0.00075")  # 0.075% per side with BNB discount
STANDARD_FEE_RATE = Decimal("0.001")  # 0.10% per side without BNB discount


class PrecisionError(ValueError):
    """Raised when a price, quantity, or notional violates Binance Spot filters."""


def to_decimal(value: Decimal | int | str) -> Decimal:
    """Convert Decimal, int, or numeric string to Decimal; reject floats explicitly."""
    if isinstance(value, bool):
        raise PrecisionError("Valores booleanos não são aceitos como Decimal.")
    if isinstance(value, float):
        raise PrecisionError(
            "Float não é permitido em cálculos financeiros. Passe Decimal, int ou string numérica."
        )
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise PrecisionError("Valor Decimal precisa ser finito.")
        return value
    try:
        dec = Decimal(str(value).strip())
    except (InvalidOperation, AttributeError) as exc:
        raise PrecisionError(f"Valor numérico inválido: {value!r}") from exc
    if not dec.is_finite():
        raise PrecisionError("Valor Decimal precisa ser finito.")
    return dec


def format_decimal(value: Decimal) -> str:
    """Format a Decimal in fixed-point notation (never scientific) for Binance APIs."""
    dec = to_decimal(value)
    normalized = dec.normalize()
    if normalized == 0:
        return "0"
    exp = normalized.as_tuple().exponent
    if isinstance(exp, int) and exp >= 0:
        return format(normalized.quantize(Decimal("1")), "f")
    return format(normalized, "f")


def _quantize_to_increment(value: Decimal, increment: Decimal) -> Decimal:
    """Align Decimal exponent to match the normalized increment (no scientific notation)."""
    norm_inc = increment.normalize()
    exp = norm_inc.as_tuple().exponent
    if not isinstance(exp, int) or exp >= 0:
        return value.quantize(Decimal("1"))
    quantum = Decimal(1).scaleb(exp)
    return value.quantize(quantum)


def floor_to_step(value: Decimal, step_size: Decimal) -> Decimal:
    """Floor a quantity down to the exact Binance LOT_SIZE ``stepSize``."""
    val = to_decimal(value)
    step = to_decimal(step_size)
    if step <= Decimal("0"):
        raise PrecisionError("step_size deve ser maior que zero.")
    if val < Decimal("0"):
        raise PrecisionError("Quantidade não pode ser negativa.")

    units = (val / step).to_integral_value(rounding=ROUND_DOWN)
    floored = units * step
    return _quantize_to_increment(floored, step)


def round_to_tick(
    value: Decimal,
    tick_size: Decimal,
    rounding: str = ROUND_HALF_UP,
) -> Decimal:
    """Round a price to the exact Binance PRICE_FILTER ``tickSize``."""
    val = to_decimal(value)
    tick = to_decimal(tick_size)
    if tick <= Decimal("0"):
        raise PrecisionError("tick_size deve ser maior que zero.")
    if val < Decimal("0"):
        raise PrecisionError("Preço não pode ser negativo.")

    ticks = (val / tick).to_integral_value(rounding=rounding)
    rounded = ticks * tick
    return _quantize_to_increment(rounded, tick)


def validate_notional(qty: Decimal, price: Decimal, min_notional: Decimal) -> None:
    """Validate that ``qty * price >= min_notional`` for Binance NOTIONAL filter."""
    q = to_decimal(qty)
    p = to_decimal(price)
    min_not = to_decimal(min_notional)

    if q <= Decimal("0"):
        raise PrecisionError("Quantidade deve ser maior que zero após arredondamento LOT_SIZE.")
    if p <= Decimal("0"):
        raise PrecisionError("Preço deve ser maior que zero.")
    if min_not < Decimal("0"):
        raise PrecisionError("min_notional não pode ser negativo.")

    notional = q * p
    if notional < min_not:
        raise PrecisionError(
            f"Valor nocional ({format_decimal(notional)} USDT) abaixo do mínimo exigido "
            f"pela Binance ({format_decimal(min_not)} USDT)."
        )


def calculate_oco_prices(
    entry_price: Decimal,
    tick_size: Decimal,
    take_profit_pct: Decimal = Decimal("0.10"),
    stop_loss_pct: Decimal = Decimal("0.05"),
    stop_limit_offset_pct: Decimal = Decimal("0.005"),
    bnb_fee_enabled: bool = True,
) -> dict[str, Decimal]:
    """Calculate exact Binance SELL OCO prices yielding net TP and net SL after round-trip fees.

    With round-trip fees ``f`` on each side:
      - Total cost per unit  = entry_price * (1 + f)
      - Net proceeds on exit = exit_price  * (1 - f)
      - Net return           = (exit_price * (1 - f)) / (entry_price * (1 + f)) - 1

    Therefore:
      - Target TP price = entry_price * (1 + take_profit_pct) * (1 + f) / (1 - f)
        Rounded UP (ROUND_CEILING) to tick_size so realized net profit is >= +take_profit_pct.
      - Target SL trigger = entry_price * (1 - stop_loss_pct) * (1 + f) / (1 - f)
        Rounded UP (ROUND_CEILING) to tick_size so realized net loss at trigger is <= stop_loss_pct.
      - Stop limit price = stop_trigger_price * (1 - stop_limit_offset_pct)
        Rounded DOWN (ROUND_DOWN) to tick_size (guaranteed strictly below stop_trigger_price)
        to absorb fast market slippage while staying ~0.5% below the trigger.
    """
    entry = to_decimal(entry_price)
    tick = to_decimal(tick_size)
    tp_pct = to_decimal(take_profit_pct)
    sl_pct = to_decimal(stop_loss_pct)
    offset_pct = to_decimal(stop_limit_offset_pct)

    if entry <= Decimal("0"):
        raise PrecisionError("entry_price deve ser maior que zero.")
    if tick <= Decimal("0"):
        raise PrecisionError("tick_size deve ser maior que zero.")
    if tp_pct <= Decimal("0"):
        raise PrecisionError("take_profit_pct deve ser maior que zero.")
    if not (Decimal("0") < sl_pct < Decimal("1")):
        raise PrecisionError("stop_loss_pct deve estar entre 0 e 1.")
    if not (Decimal("0") < offset_pct < Decimal("1")):
        raise PrecisionError("stop_limit_offset_pct deve estar entre 0 e 1.")

    fee_rate = BNB_FEE_RATE if bnb_fee_enabled else STANDARD_FEE_RATE
    one = Decimal("1")
    round_trip_factor = (one + fee_rate) / (one - fee_rate)

    raw_tp = entry * (one + tp_pct) * round_trip_factor
    raw_sl_trigger = entry * (one - sl_pct) * round_trip_factor

    take_profit_price = round_to_tick(raw_tp, tick, rounding=ROUND_CEILING)
    stop_trigger_price = round_to_tick(raw_sl_trigger, tick, rounding=ROUND_CEILING)

    # Ensure stop_trigger_price stays strictly below entry_price (Binance SELL OCO rule)
    if stop_trigger_price >= entry:
        stop_trigger_price = round_to_tick(entry - tick, tick, rounding=ROUND_DOWN)

    # Stop limit is strictly stop_limit_offset_pct below stop_trigger_price
    raw_sl_limit = stop_trigger_price * (one - offset_pct)
    stop_limit_price = round_to_tick(raw_sl_limit, tick, rounding=ROUND_DOWN)

    if stop_limit_price >= stop_trigger_price:
        stop_limit_price = _quantize_to_increment(stop_trigger_price - tick, tick)

    if stop_limit_price <= Decimal("0"):
        raise PrecisionError("stop_limit_price resultou em valor <= 0.")

    net_tp_pct = ((take_profit_price * (one - fee_rate)) / (entry * (one + fee_rate)) - one).quantize(
        Decimal("0.000001")
    )
    net_sl_pct = ((stop_trigger_price * (one - fee_rate)) / (entry * (one + fee_rate)) - one).quantize(
        Decimal("0.000001")
    )

    return {
        "take_profit_price": take_profit_price,
        "stop_trigger_price": stop_trigger_price,
        "stop_limit_price": stop_limit_price,
        "fee_rate_each_side": fee_rate,
        "net_take_profit_pct": net_tp_pct,
        "net_stop_loss_pct": net_sl_pct,
    }
