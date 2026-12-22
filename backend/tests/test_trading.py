"""Unit and integration tests for Clean B Invest quantitative trading & Binance Spot engine."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
import hashlib
import hmac
from urllib.parse import parse_qs, urlparse

from fastapi import FastAPI
from fastapi.testclient import TestClient
import httpx
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.auth.router import router as auth_router
from app.core.bootstrap import bootstrap_all
from app.database import Base, get_db
from app.models import AuditLog, PaperBalance, Position, TradeProposal, User, utcnow
from app.trading.binance_client import BinanceAPIError, BinanceSpotClient
from app.trading.precision import (
    BNB_FEE_RATE,
    STANDARD_FEE_RATE,
    PrecisionError,
    calculate_oco_prices,
    floor_to_step,
    format_decimal,
    round_to_tick,
    validate_notional,
)
from app.trading.router import router as trading_router
from app.trading.scanner import (
    compute_atr_pct,
    compute_ema,
    compute_rsi,
    compute_rvol,
    evaluate_candidate,
    evaluate_order_book,
    scan_market_candidates,
)
from app.trading.service import (
    approve_and_execute_proposal,
    convert_dust_to_bnb,
    create_trade_proposal,
    retry_position_oco,
    sell_position_market,
)


@pytest.fixture()
def trading_db():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)
    session = TestingSession()
    bootstrap_all(session)
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def trading_client(trading_db):
    app = FastAPI()
    app.include_router(auth_router)
    app.include_router(trading_router)

    def _override_db():
        yield trading_db

    app.dependency_overrides[get_db] = _override_db
    with TestClient(app) as tc:
        yield tc


def _register_and_auth(client: TestClient, email: str, name: str = "Investidor Teste") -> tuple[str, dict[str, str]]:
    resp = client.post(
        "/api/auth/register",
        json={
            "email": email,
            "full_name": name,
            "password": "StrongPassword123!",
            "accepted_risk_terms": True,
        },
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return data["user_id"], {"Authorization": f"Bearer {data['access_token']}"}


# ---------------------------------------------------------------------------
# 1. Exact Decimal Precision & Binance Spot Filter Tests
# ---------------------------------------------------------------------------


def test_decimal_floor_to_step_and_round_to_tick():
    assert floor_to_step(Decimal("12.34599"), Decimal("0.00100000")) == Decimal("12.345")
    assert floor_to_step(Decimal("9.999"), Decimal("1.00000000")) == Decimal("9")
    assert floor_to_step(Decimal("1.0009"), Decimal("0.0005")) == Decimal("1.0005")

    assert round_to_tick(Decimal("188.456"), Decimal("0.01")) == Decimal("188.46")
    assert round_to_tick(Decimal("188.454"), Decimal("0.01")) == Decimal("188.45")
    assert round_to_tick(Decimal("1.2348"), Decimal("0.0005")) == Decimal("1.2350")
    assert format_decimal(Decimal("0.00001000")) == "0.00001"

    # Floats must be explicitly rejected
    with pytest.raises(PrecisionError):
        floor_to_step(1.234, Decimal("0.01"))  # type: ignore[arg-type]
    with pytest.raises(PrecisionError):
        round_to_tick(100.5, Decimal("0.01"))  # type: ignore[arg-type]


def test_calculate_oco_prices_net_targets_with_and_without_bnb_fee():
    entry = Decimal("100.00")
    tick = Decimal("0.01")

    # With BNB discount (0.075% per side)
    oco_bnb = calculate_oco_prices(
        entry_price=entry,
        tick_size=tick,
        take_profit_pct=Decimal("0.10"),
        stop_loss_pct=Decimal("0.05"),
        stop_limit_offset_pct=Decimal("0.005"),
        bnb_fee_enabled=True,
    )
    assert oco_bnb["fee_rate_each_side"] == BNB_FEE_RATE

    # Verify exact net profit >= +10.00% after round-trip fees
    f = BNB_FEE_RATE
    net_tp = (oco_bnb["take_profit_price"] * (Decimal("1") - f)) / (entry * (Decimal("1") + f)) - Decimal("1")
    assert net_tp >= Decimal("0.10")
    assert net_tp < Decimal("0.1005")

    # Verify exact net stop loss at trigger is no worse than -5.00% after round-trip fees
    net_sl = (oco_bnb["stop_trigger_price"] * (Decimal("1") - f)) / (entry * (Decimal("1") + f)) - Decimal("1")
    assert net_sl >= Decimal("-0.05")
    assert net_sl <= Decimal("-0.0495")

    # Verify stop_limit_price is ~0.5% below stop_trigger_price and strictly below trigger
    assert oco_bnb["stop_limit_price"] < oco_bnb["stop_trigger_price"]
    expected_limit = round_to_tick(
        oco_bnb["stop_trigger_price"] * Decimal("0.995"), tick, rounding="ROUND_DOWN"
    )
    assert oco_bnb["stop_limit_price"] == expected_limit

    # Without BNB discount (0.10% per side) -> requires slightly higher gross TP/SL to achieve same net targets
    oco_std = calculate_oco_prices(entry_price=entry, tick_size=tick, bnb_fee_enabled=False)
    assert oco_std["fee_rate_each_side"] == STANDARD_FEE_RATE
    assert oco_std["take_profit_price"] > oco_bnb["take_profit_price"]
    assert oco_std["stop_trigger_price"] >= oco_bnb["stop_trigger_price"]


def test_validate_notional():
    validate_notional(Decimal("10"), Decimal("1.50"), Decimal("10"))
    with pytest.raises(PrecisionError):
        validate_notional(Decimal("2"), Decimal("1.50"), Decimal("5"))


# ---------------------------------------------------------------------------
# 2. 5-Filter Technical Market Scanner Tests
# ---------------------------------------------------------------------------


def test_pure_indicators_and_order_book_evaluation():
    closes = [100 + i * 0.6 for i in range(40)]
    highs = [c * 1.015 for c in closes]
    lows = [c * 0.988 for c in closes]
    vols = [1000.0] * 25 + [1800.0]

    ema9 = compute_ema(closes, 9)
    ema21 = compute_ema(closes, 21)
    assert ema9[-1] > ema21[-1]

    rsi = compute_rsi(closes, 14)
    assert 0 <= rsi <= 100

    atr_pct = compute_atr_pct(highs, lows, closes, 14)
    assert 0.5 < atr_pct < 5.0

    rvol = compute_rvol(vols, 20)
    assert rvol == pytest.approx(1.8, rel=1e-2)

    # Balanced order book without sell wall -> passes
    healthy_bids = [(100.00 - i * 0.05, 50.0) for i in range(6)]
    healthy_asks = [(100.03 + i * 0.05, 40.0) for i in range(6)]
    ob_ok = evaluate_order_book(healthy_bids, healthy_asks)
    assert ob_ok["passed"] is True
    assert ob_ok["spread_pct"] < 0.15
    assert ob_ok["bid_pressure"] >= 0.48
    assert ob_ok["has_giant_sell_wall"] is False

    # Giant sell wall within +2% of best ask -> rejected
    wall_asks = [(100.03 + i * 0.05, 10.0) for i in range(5)] + [(101.00, 300.0)]
    ob_wall = evaluate_order_book(healthy_bids, wall_asks)
    assert ob_wall["has_giant_sell_wall"] is True
    assert ob_wall["passed"] is False


def test_scanner_5_filters_accepts_valid_and_rejects_overbought_and_wide_spread():
    good_book = {
        "spread_pct": 0.04,
        "bid_pressure": 0.57,
        "has_giant_sell_wall": False,
    }
    valid = evaluate_candidate(
        symbol="SOLUSDT",
        price=188.45,
        ema9_1h=186.50,
        ema21_1h=184.00,
        ema9_15m=188.00,
        ema21_15m=187.10,
        rsi_1h=61.2,
        quote_volume_24h=120_000_000,
        rvol=1.65,
        atr_pct_1h=2.1,
        order_book=good_book,
    )
    assert valid["passed"] is True
    assert all(valid["filters"].values())
    assert "aprovado" in valid["rationale_pt"].lower()

    # Overbought RSI > 75 must be rejected
    overbought = evaluate_candidate(
        symbol="MEMEUSDT",
        price=0.022,
        ema9_1h=0.021,
        ema21_1h=0.019,
        ema9_15m=0.0218,
        ema21_15m=0.0210,
        rsi_1h=88.4,
        quote_volume_24h=80_000_000,
        rvol=2.5,
        atr_pct_1h=4.2,
        order_book=good_book,
    )
    assert overbought["passed"] is False
    assert overbought["filters"]["rsi_healthy"] is False
    assert any("sobrecompra" in r.lower() for r in overbought["failed_reasons"])

    # Wide spread > 0.15% must be rejected
    wide_spread_book = {
        "spread_pct": 0.32,
        "bid_pressure": 0.55,
        "has_giant_sell_wall": False,
    }
    wide = evaluate_candidate(
        symbol="THINUSDT",
        price=1.50,
        ema9_1h=1.48,
        ema21_1h=1.44,
        ema9_15m=1.49,
        ema21_15m=1.47,
        rsi_1h=58.0,
        quote_volume_24h=10_000_000,
        rvol=1.4,
        atr_pct_1h=2.0,
        order_book=wide_spread_book,
    )
    assert wide["passed"] is False
    assert wide["filters"]["liquidity_volume_spread"] is False
    assert any("spread" in r.lower() for r in wide["failed_reasons"])


def test_simulated_market_scanner_dataset_and_rejected_meme():
    result = scan_market_candidates(limit=8, use_live_public_api=False)
    assert result["source"] == "simulated_market_feed"
    approved_symbols = {c["symbol"] for c in result["candidates"]}
    assert {"AEROUSDT", "RAYUSDT", "EIGENUSDT", "ENAUSDT", "SOLUSDT"}.issubset(approved_symbols)

    rejected_symbols = {r["symbol"]: r for r in result["rejected"]}
    assert "MEMEUSDT" in rejected_symbols
    assert rejected_symbols["MEMEUSDT"]["metrics"]["rsi_1h"] == 88.4
    assert rejected_symbols["MEMEUSDT"]["passed"] is False
    assert rejected_symbols["MEMEUSDT"]["rationale_pt"]


# ---------------------------------------------------------------------------
# 3. BinanceSpotClient HMAC Signing, OCO Schema & API Permission Audit Tests
# ---------------------------------------------------------------------------


def test_binance_client_hmac_oco_params_and_withdrawal_flag():
    captured_requests: list[httpx.Request] = []
    api_key = "test_api_key_clean_b"
    api_secret = "test_api_secret_clean_b"

    def handler(request: httpx.Request) -> httpx.Response:
        captured_requests.append(request)
        path = request.url.path
        if path == "/api/v3/orderList/oco":
            return httpx.Response(200, json={"orderListId": 998877, "listOrderStatus": "EXECUTING"})
        if path == "/sapi/v1/account/apiRestrictions":
            return httpx.Response(
                200,
                json={
                    "ipRestrict": False,
                    "enableWithdrawals": True,
                    "enableSpotAndMarginTrading": True,
                },
            )
        return httpx.Response(404, json={"code": -1121, "msg": "Unknown endpoint"})

    mock_http = httpx.Client(transport=httpx.MockTransport(handler))
    client = BinanceSpotClient(
        api_key=api_key,
        api_secret=api_secret,
        mode="testnet",
        http_client=mock_http,
    )

    oco_res = client.place_sell_oco(
        symbol="SOLUSDT",
        quantity=Decimal("1.500"),
        above_price=Decimal("207.61"),
        below_stop_price=Decimal("179.30"),
        below_price=Decimal("178.40"),
        list_client_order_id="cbi_sol_261221_test_oco",
    )
    assert oco_res["orderListId"] == 998877

    # Verify exact Binance OCO query parameters & HMAC-SHA256 signature
    req = captured_requests[0]
    assert req.headers["X-MBX-APIKEY"] == api_key
    parsed_url = urlparse(str(req.url))
    qs = parse_qs(parsed_url.query)
    assert qs["side"] == ["SELL"]
    assert qs["aboveType"] == ["LIMIT_MAKER"]
    assert qs["abovePrice"] == ["207.61"]
    assert qs["belowType"] == ["STOP_LOSS_LIMIT"]
    assert qs["belowStopPrice"] == ["179.3"]
    assert qs["belowPrice"] == ["178.4"]
    assert qs["belowTimeInForce"] == ["GTC"]

    raw_query_no_sig, sig_val = parsed_url.query.rsplit("&signature=", 1)
    expected_sig = hmac.new(
        api_secret.encode("utf-8"), raw_query_no_sig.encode("utf-8"), hashlib.sha256
    ).hexdigest()
    assert sig_val == expected_sig

    # Verify check_api_permissions flags enableWithdrawals=True
    perms = client.check_api_permissions()
    assert perms["enable_withdrawals"] is True
    assert perms["withdrawals_danger_flagged"] is True
    assert perms["is_safe_for_clean_b"] is False
    assert perms["security_warning"] is not None


# ---------------------------------------------------------------------------
# 4. Full Paper Trading Lifecycle (Proposal -> Invalid Token -> Approve -> Sell)
# ---------------------------------------------------------------------------


def test_full_paper_trading_lifecycle_via_http(trading_client, trading_db):
    user_id, headers = _register_and_auth(trading_client, "paper_trader@cleanbinvest.com")

    # Glossary & Scanner endpoints
    gloss_resp = trading_client.get("/api/trading/glossary")
    assert gloss_resp.status_code == 200
    terms = {item["term"] for item in gloss_resp.json()["items"]}
    assert {"RSI", "OCO", "Order Book", "Spread", "RVOL", "ATR", "LOT_SIZE", "BNB nas Taxas", "Juros Compostos"}.issubset(terms)

    scan_resp = trading_client.get("/api/trading/scan?limit=6&use_live=false", headers=headers)
    assert scan_resp.status_code == 200
    assert scan_resp.json()["source"] == "simulated_market_feed"

    # Create trade proposal for SOLUSDT (150 USDT)
    prop_resp = trading_client.post(
        "/api/trading/proposals",
        headers=headers,
        json={"symbol": "SOLUSDT", "quote_order_qty": "150.00"},
    )
    assert prop_resp.status_code == 201, prop_resp.text
    prop = prop_resp.json()
    proposal_id = prop["proposal_id"]
    approval_token = prop["approval_token"]
    assert prop["status"] == "pending"
    assert Decimal(prop["oco_preview"]["take_profit_price"]) > Decimal(prop["estimated_price"])

    # Invalid token MUST be rejected with 403
    bad_approve = trading_client.post(
        f"/api/trading/proposals/{proposal_id}/approve",
        headers=headers,
        json={"approval_token": "wrong-token-value"},
    )
    assert bad_approve.status_code == 403

    # Valid approval executes in Paper Trading mode
    good_approve = trading_client.post(
        f"/api/trading/proposals/{proposal_id}/approve",
        headers=headers,
        json={"approval_token": approval_token},
    )
    assert good_approve.status_code == 200, good_approve.text
    exec_data = good_approve.json()
    assert exec_data["status"] == "executed"
    assert exec_data["oco_protected"] is True
    pos_data = exec_data["position"]
    assert pos_data["status"] == "open_oco"
    position_id = pos_data["id"]

    # Verify PaperBalance was debited (USDT + BNB fee) and SOL locked
    usdt_bal = (
        trading_db.query(PaperBalance)
        .filter(PaperBalance.user_id == user_id, PaperBalance.asset == "USDT")
        .first()
    )
    bnb_bal = (
        trading_db.query(PaperBalance)
        .filter(PaperBalance.user_id == user_id, PaperBalance.asset == "BNB")
        .first()
    )
    sol_bal = (
        trading_db.query(PaperBalance)
        .filter(PaperBalance.user_id == user_id, PaperBalance.asset == "SOL")
        .first()
    )
    assert Decimal(str(usdt_bal.free)) < Decimal("1000")
    assert Decimal(str(bnb_bal.free)) < Decimal("0.25")
    assert Decimal(str(sol_bal.locked)) == Decimal(pos_data["quantity"])

    # Verify both /api/trading/portfolio and /api/portfolio/real work identically
    port1 = trading_client.get("/api/trading/portfolio", headers=headers)
    port2 = trading_client.get("/api/portfolio/real", headers=headers)
    assert port1.status_code == 200
    assert port2.status_code == 200
    assert port1.json()["summary"]["open_baskets_used"] == 1
    assert port2.json()["summary"]["open_baskets_used"] == 1

    # Manual market sell closes position & realizes PnL
    sell_resp = trading_client.post(
        f"/api/trading/positions/{position_id}/sell-market",
        headers=headers,
    )
    assert sell_resp.status_code == 200, sell_resp.text
    closed = sell_resp.json()["position"]
    assert closed["status"] == "closed_manual"
    assert closed["realized_pnl_usdt"] is not None
    assert closed["closed_at"] is not None

    trading_db.refresh(sol_bal)
    assert Decimal(str(sol_bal.locked)) == Decimal("0")


# ---------------------------------------------------------------------------
# 5. Partial OCO Failure Reconciliation & Recovery Test
# ---------------------------------------------------------------------------


class _FlakyOcoBinanceClient:
    """Mock Binance client: MARKET BUY succeeds, SELL OCO fails until enabled."""

    def __init__(self, fail_oco: bool = True) -> None:
        self.fail_oco = fail_oco
        self.oco_attempts = 0
        self.buy_calls = 0

    def get_exchange_filters(self, symbol: str):
        return {
            "symbol": symbol,
            "base_asset": symbol.removesuffix("USDT"),
            "quote_asset": "USDT",
            "step_size": Decimal("0.01"),
            "tick_size": Decimal("0.01"),
            "min_notional": Decimal("5.00"),
        }

    def place_market_buy(self, symbol: str, quote_order_qty: Decimal, client_order_id: str):
        self.buy_calls += 1
        return {
            "orderId": 555001,
            "symbol": symbol,
            "executedQty": "5.00",
            "cummulativeQuoteQty": "100.00",
            "fills": [
                {"price": "20.00", "qty": "5.00", "commission": "0.00012", "commissionAsset": "BNB"}
            ],
        }

    def get_account_balances(self):
        return [
            {"asset": "USDT", "free": Decimal("500.00"), "locked": Decimal("0")},
            {"asset": "LINK", "free": Decimal("5.00"), "locked": Decimal("0")},
            {"asset": "BNB", "free": Decimal("0.20"), "locked": Decimal("0")},
        ]

    def place_sell_oco(
        self,
        symbol: str,
        quantity: Decimal,
        above_price: Decimal,
        below_stop_price: Decimal,
        below_price: Decimal,
        list_client_order_id: str,
    ):
        self.oco_attempts += 1
        if self.fail_oco:
            raise BinanceAPIError("Simulated transient -2010 insufficient balance on OCO", status_code=400, error_code=-2010)
        return {
            "orderListId": 777999,
            "symbol": symbol,
            "listClientOrderId": list_client_order_id,
        }


def test_partial_oco_failure_recovery_flow(trading_client, trading_db):
    user_id, _headers = _register_and_auth(trading_client, "live_recovery@cleanbinvest.com")
    user = trading_db.query(User).filter(User.id == user_id).first()
    user.trading_mode = "testnet"
    trading_db.commit()

    proposal_data = create_trade_proposal(
        db=trading_db,
        user=user,
        symbol="LINKUSDT",
        quote_order_qty=Decimal("100.00"),
    )

    mock_client = _FlakyOcoBinanceClient(fail_oco=True)
    result = approve_and_execute_proposal(
        db=trading_db,
        user=user,
        proposal_id=proposal_data["proposal_id"],
        approval_token=proposal_data["approval_token"],
        binance_client_override=mock_client,
    )

    # Buy ran once, OCO retried once (total 2 attempts), then reconciled safely
    assert mock_client.buy_calls == 1
    assert mock_client.oco_attempts == 2
    assert result["status"] == "partial_oco_failed"
    assert result["oco_protected"] is False
    assert result["action_required"] == "retry_oco"
    assert result["warning"] is not None

    pos_id = result["position"]["id"]
    pos = trading_db.query(Position).filter(Position.id == pos_id).first()
    prop = trading_db.query(TradeProposal).filter(TradeProposal.id == proposal_data["proposal_id"]).first()
    assert pos.status == "open_unprotected"
    assert pos.error_detail is not None
    assert prop.status == "partial_oco_failed"

    # Critical audit log must exist
    critical_audit = (
        trading_db.query(AuditLog)
        .filter(AuditLog.user_id == user.id, AuditLog.action == "trade.partial_oco_failed")
        .first()
    )
    assert critical_audit is not None

    # Now Binance recovers and user clicks retry-oco
    mock_client.fail_oco = False
    retry_res = retry_position_oco(
        db=trading_db,
        user=user,
        position_id=pos_id,
        binance_client_override=mock_client,
    )
    assert retry_res["status"] == "open_oco"
    assert retry_res["oco_protected"] is True

    trading_db.refresh(pos)
    trading_db.refresh(prop)
    assert pos.status == "open_oco"
    assert pos.binance_oco_order_list_id == "777999"
    assert pos.error_detail is None
    assert prop.status == "executed"


# ---------------------------------------------------------------------------
# 6. Dust-to-BNB Conversion Test
# ---------------------------------------------------------------------------


def test_dust_to_bnb_conversion_paper_mode(trading_client, trading_db):
    user_id, headers = _register_and_auth(trading_client, "dust_user@cleanbinvest.com")

    # Seed small dust balances (< 10 USDT each)
    trading_db.add(PaperBalance(user_id=user_id, asset="ENA", free=Decimal("3.0"), locked=Decimal("0")))
    trading_db.add(PaperBalance(user_id=user_id, asset="NEAR", free=Decimal("0.5"), locked=Decimal("0")))
    trading_db.commit()

    bnb_before = Decimal(
        str(
            trading_db.query(PaperBalance)
            .filter(PaperBalance.user_id == user_id, PaperBalance.asset == "BNB")
            .first()
            .free
        )
    )

    resp = trading_client.post("/api/trading/dust-to-bnb", headers=headers, json={})
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["converted_count"] == 2
    assert Decimal(data["total_bnb_received"]) > Decimal("0")

    bnb_after = Decimal(
        str(
            trading_db.query(PaperBalance)
            .filter(PaperBalance.user_id == user_id, PaperBalance.asset == "BNB")
            .first()
            .free
        )
    )
    assert bnb_after > bnb_before

    ena_row = (
        trading_db.query(PaperBalance)
        .filter(PaperBalance.user_id == user_id, PaperBalance.asset == "ENA")
        .first()
    )
    assert Decimal(str(ena_row.free)) == Decimal("0")


# ---------------------------------------------------------------------------
# 7. Cross-Tenant Isolation Test (User B cannot touch User A's trades)
# ---------------------------------------------------------------------------


def test_cross_tenant_isolation_for_proposals_and_positions(trading_client, trading_db):
    _user_a_id, headers_a = _register_and_auth(trading_client, "alice_tenant@cleanbinvest.com", "Alice")
    _user_b_id, headers_b = _register_and_auth(trading_client, "bob_tenant@cleanbinvest.com", "Bob")

    # Alice creates a proposal
    prop_resp = trading_client.post(
        "/api/trading/proposals",
        headers=headers_a,
        json={"symbol": "RAYUSDT", "quote_order_qty": "100.00"},
    )
    assert prop_resp.status_code == 201
    prop = prop_resp.json()
    proposal_id = prop["proposal_id"]
    token = prop["approval_token"]

    # Bob tries to approve Alice's proposal even WITH the valid approval_token -> MUST fail (404)
    bob_approve = trading_client.post(
        f"/api/trading/proposals/{proposal_id}/approve",
        headers=headers_b,
        json={"approval_token": token},
    )
    assert bob_approve.status_code == 404

    # Bob tries to reject Alice's proposal -> MUST fail (404)
    bob_reject = trading_client.post(
        f"/api/trading/proposals/{proposal_id}/reject",
        headers=headers_b,
    )
    assert bob_reject.status_code == 404

    # Alice approves her own proposal -> succeeds
    alice_approve = trading_client.post(
        f"/api/trading/proposals/{proposal_id}/approve",
        headers=headers_a,
        json={"approval_token": token},
    )
    assert alice_approve.status_code == 200
    position_id = alice_approve.json()["position"]["id"]

    # Bob tries to market-sell Alice's position -> MUST fail (404)
    bob_sell = trading_client.post(
        f"/api/trading/positions/{position_id}/sell-market",
        headers=headers_b,
    )
    assert bob_sell.status_code == 404

    # Bob tries to retry-oco on Alice's position -> MUST fail (404)
    bob_retry = trading_client.post(
        f"/api/trading/positions/{position_id}/retry-oco",
        headers=headers_b,
    )
    assert bob_retry.status_code == 404

    # Alice's position must remain untouched (still open_oco)
    pos = trading_db.query(Position).filter(Position.id == position_id).first()
    assert pos.status == "open_oco"


def test_expired_proposal_cannot_be_approved(trading_client, trading_db):
    _user_id, headers = _register_and_auth(trading_client, "expiry_user@cleanbinvest.com")

    prop_resp = trading_client.post(
        "/api/trading/proposals",
        headers=headers,
        json={"symbol": "AEROUSDT", "quote_order_qty": "100.00"},
    )
    assert prop_resp.status_code == 201
    prop_data = prop_resp.json()

    # Force expiry into the past
    prop_row = trading_db.query(TradeProposal).filter(TradeProposal.id == prop_data["proposal_id"]).first()
    prop_row.expires_at = utcnow() - timedelta(minutes=1)
    trading_db.commit()

    resp = trading_client.post(
        f"/api/trading/proposals/{prop_data['proposal_id']}/approve",
        headers=headers,
        json={"approval_token": prop_data["approval_token"]},
    )
    assert resp.status_code == 410
    trading_db.refresh(prop_row)
    assert prop_row.status == "expired"
