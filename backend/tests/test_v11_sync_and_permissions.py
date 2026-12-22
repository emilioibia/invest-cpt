"""Tests for v1.1 enhancements: active Binance withdrawal block and OCO position sync."""

from decimal import Decimal
from unittest.mock import patch

from app.models import AuditLog, PaperBalance, Position, User, VaultSecret
from app.trading.sync import sync_user_oco_positions


def _register_and_auth(client, email: str) -> tuple[str, dict[str, str]]:
    res = client.post(
        "/api/auth/register",
        json={"email": email, "full_name": "Investidor Teste", "password": "Password123!"},
    )
    assert res.status_code == 201
    data = res.json()
    return data["user_id"], {"Authorization": f"Bearer {data['access_token']}"}


def test_vault_rejects_binance_key_with_withdrawals_enabled(client, db_session):
    user_id, headers = _register_and_auth(client, "withdraw.block@example.com")
    # Switch user to live mode so active Binance permission audit runs
    pref = client.patch("/api/auth/preferences", headers=headers, json={"trading_mode": "live"})
    assert pref.status_code == 200

    # Save API key first (secret not yet present, so saved cleanly)
    r1 = client.post(
        "/api/vault/secrets",
        headers=headers,
        json={"secret_type": "binance_api_key", "secret_value": "BINANCE_LIVE_KEY_1234567890ABCDEF"},
    )
    assert r1.status_code == 201

    # Now attempt to save API secret when Binance reports enableWithdrawals=True
    with patch(
        "app.trading.binance_client.BinanceSpotClient.check_api_permissions",
        return_value={
            "spot_trading_enabled": True,
            "enable_withdrawals": True,
            "withdrawals_danger_flagged": True,
            "ip_restrict": False,
            "is_safe_for_clean_b": False,
        },
    ):
        r2 = client.post(
            "/api/vault/secrets",
            headers=headers,
            json={"secret_type": "binance_api_secret", "secret_value": "BINANCE_LIVE_SECRET_1234567890ABCD"},
        )
    assert r2.status_code == 400
    assert "SAQUE" in r2.json()["detail"]

    # Secret MUST NOT have been stored in vault
    stored_secret = (
        db_session.query(VaultSecret)
        .filter(VaultSecret.user_id == user_id, VaultSecret.secret_type == "binance_api_secret")
        .first()
    )
    assert stored_secret is None

    # Security audit event must be recorded
    audit = (
        db_session.query(AuditLog)
        .filter(AuditLog.user_id == user_id, AuditLog.action == "vault.binance_withdrawals_blocked")
        .first()
    )
    assert audit is not None


def test_vault_accepts_safe_binance_key_and_marks_verified(client, db_session):
    _uid, headers = _register_and_auth(client, "safe.key@example.com")
    client.patch("/api/auth/preferences", headers=headers, json={"trading_mode": "live"})

    client.post(
        "/api/vault/secrets",
        headers=headers,
        json={"secret_type": "binance_api_key", "secret_value": "BINANCE_SAFE_KEY_1234567890ABCDEF"},
    )
    with patch(
        "app.trading.binance_client.BinanceSpotClient.check_api_permissions",
        return_value={
            "spot_trading_enabled": True,
            "enable_withdrawals": False,
            "withdrawals_danger_flagged": False,
            "ip_restrict": True,
            "is_safe_for_clean_b": True,
        },
    ):
        r2 = client.post(
            "/api/vault/secrets",
            headers=headers,
            json={"secret_type": "binance_api_secret", "secret_value": "BINANCE_SAFE_SECRET_1234567890ABCD"},
        )
    assert r2.status_code == 201
    perms = r2.json()["permissions"]
    assert perms["verified_live"] is True
    assert perms["withdraw_blocked"] is True
    assert perms["ip_restrict"] is True


def test_oco_sync_settles_tp_and_sl_and_compounds_paper_usdt(client, db_session):
    user_id, headers = _register_and_auth(client, "oco.sync@example.com")

    # Open two paper OCO positions (AEROUSDT -> will hit TP; RAYUSDT -> will hit SL)
    p1 = client.post("/api/trading/proposals", headers=headers, json={"symbol": "AEROUSDT", "quote_order_qty": "100.00"}).json()
    a1 = client.post(f"/api/trading/proposals/{p1['proposal_id']}/approve", headers=headers, json={"approval_token": p1["approval_token"]})
    assert a1.status_code == 200

    p2 = client.post("/api/trading/proposals", headers=headers, json={"symbol": "RAYUSDT", "quote_order_qty": "100.00"}).json()
    a2 = client.post(f"/api/trading/proposals/{p2['proposal_id']}/approve", headers=headers, json={"approval_token": p2["approval_token"]})
    assert a2.status_code == 200

    user = db_session.query(User).filter(User.id == user_id).first()
    pos_aero = db_session.query(Position).filter(Position.user_id == user_id, Position.symbol == "AEROUSDT").first()
    pos_ray = db_session.query(Position).filter(Position.user_id == user_id, Position.symbol == "RAYUSDT").first()

    # Simulate AERO hitting Take Profit (+10%) and RAY hitting Stop Loss (-5%)
    summary = sync_user_oco_positions(
        db_session,
        user,
        price_overrides={
            "AEROUSDT": pos_aero.take_profit_price + Decimal("0.01"),
            "RAYUSDT": pos_ray.stop_trigger_price - Decimal("0.01"),
        },
    )
    assert summary["checked"] == 2
    assert summary["closed_tp"] == 1
    assert summary["closed_sl"] == 1
    assert summary["still_open"] == 0

    db_session.refresh(pos_aero)
    db_session.refresh(pos_ray)
    assert pos_aero.status == "closed_tp"
    assert pos_aero.realized_pnl_usdt > Decimal("0")
    assert pos_ray.status == "closed_sl"
    assert pos_ray.realized_pnl_usdt < Decimal("0")

    # Net compound return: +10% on 100 - 5% on 100 => total free USDT > 1000!
    usdt_bal = db_session.query(PaperBalance).filter(PaperBalance.user_id == user_id, PaperBalance.asset == "USDT").first()
    assert usdt_bal.free > Decimal("1003.00")

    # On-demand HTTP endpoint also responds cleanly
    http_sync = client.post("/api/trading/positions/sync", headers=headers)
    assert http_sync.status_code == 200
    assert http_sync.json()["checked"] == 0
