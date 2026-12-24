import pytest
from cryptography.exceptions import InvalidTag

from app.core.dlp import sanitize_chat_message
from app.core.vault import decrypt_secret, encrypt_secret, get_user_secret, store_user_secret
from app.models import VaultSecret


def test_vault_cross_tenant_isolation_cryptographic():
    ct, nonce = encrypt_secret("user-alpha", "binance_api_secret", "super-secret-binance-value-12345")
    assert decrypt_secret("user-alpha", "binance_api_secret", ct, nonce) == "super-secret-binance-value-12345"

    # Transplanting ciphertext to another user or secret type MUST fail cryptographically
    with pytest.raises(InvalidTag):
        decrypt_secret("user-beta", "binance_api_secret", ct, nonce)

    with pytest.raises(InvalidTag):
        decrypt_secret("user-alpha", "gemini_api_key", ct, nonce)


def test_dlp_redacts_gemini_binance_and_credit_card():
    fake_gemini = "AIzaSyD4x9QwErTyUiOpAsDfGhJkLzXcVbNm12345"
    fake_binance_key = "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8S9t0U1v2W3x4Y5z6A7b8C9d0E1f2"
    fake_binance_sec = "Z9y8X7w6V5u4T3s2R1q0P9o8N7m6L5k4J3i2H1g0F9e8D7c6B5a4Z3y2X1w0V9u8"
    msg = (
        f"Minha chave gemini é {fake_gemini}, "
        f"api key: {fake_binance_key} e api secret: {fake_binance_sec}. "
        "Cartão 4532 0151 1283 0366."
    )
    result = sanitize_chat_message(msg)
    assert fake_gemini not in result.sanitized_text
    assert fake_binance_key not in result.sanitized_text
    assert fake_binance_sec not in result.sanitized_text
    assert "4532 0151 1283 0366" not in result.sanitized_text
    assert result.redacted_count == 4
    types = {s.secret_type for s in result.extracted_secrets}
    assert types == {"gemini_api_key", "binance_api_key", "binance_api_secret", "payment_card"}


def test_auth_register_login_and_vault_tenant_isolation(client, db_session):
    r1 = client.post(
        "/api/auth/register",
        json={"email": "alice@example.com", "full_name": "Alice Silva", "password": "Password123!"},
    )
    assert r1.status_code == 201
    tok_alice = r1.json()["access_token"]

    r2 = client.post(
        "/api/auth/register",
        json={"email": "bob@example.com", "full_name": "Bob Souza", "password": "Password123!"},
    )
    assert r2.status_code == 201
    tok_bob = r2.json()["access_token"]

    # Alice stores a secret in her vault
    save = client.post(
        "/api/vault/secrets",
        headers={"Authorization": f"Bearer {tok_alice}"},
        json={"secret_type": "binance_api_key", "secret_value": "BINANCEKEY_ALICE_1234567890ABCDEF"},
    )
    assert save.status_code == 201
    assert "BINANCEKEY_ALICE" not in save.text
    assert save.json()["masked_preview"] == "BINA••••CDEF"

    # Bob sees ZERO secrets
    bob_list = client.get("/api/vault/secrets", headers={"Authorization": f"Bearer {tok_bob}"})
    assert bob_list.status_code == 200
    assert bob_list.json() == []

    # Verify DB stores ciphertext, never plaintext
    row = db_session.query(VaultSecret).first()
    assert row is not None
    assert "BINANCEKEY_ALICE" not in row.ciphertext_b64
    assert get_user_secret(db_session, r1.json()["user_id"], "binance_api_key") == "BINANCEKEY_ALICE_1234567890ABCDEF"
    assert get_user_secret(db_session, r2.json()["user_id"], "binance_api_key") is None

    # Default autonomous order lock is strictly False
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {tok_alice}"})
    assert me.status_code == 200
    assert me.json()["order_authorized"] is False
    assert me.json()["trading_mode"] == "paper"


def test_password_recovery_email_flow_single_use_and_anti_enumeration(client, db_session, monkeypatch):
    from datetime import timedelta
    from urllib.parse import parse_qs, urlparse
    from app.core import mailer
    from app.models import PasswordResetToken, utcnow

    sent_emails: list[dict] = []

    def _fake_send(to_email: str, full_name: str, reset_url: str, ttl_minutes: int) -> bool:
        sent_emails.append({"to": to_email, "name": full_name, "url": reset_url, "ttl": ttl_minutes})
        return True

    monkeypatch.setattr(mailer, "send_password_reset_email", _fake_send)

    # Register user
    reg = client.post(
        "/api/auth/register",
        json={"email": "recover@example.com", "full_name": "Clara Mendes", "password": "OldPassword!123"},
    )
    assert reg.status_code == 201

    # Unknown email still returns generic 200 (anti-enumeration) and sends NO email
    unknown = client.post("/api/auth/forgot-password", json={"email": "doesnotexist@example.com"})
    assert unknown.status_code == 200
    assert len(sent_emails) == 0

    # Valid email triggers reset email
    req = client.post("/api/auth/forgot-password", json={"email": "recover@example.com"})
    assert req.status_code == 200
    assert len(sent_emails) == 1
    assert sent_emails[0]["to"] == "recover@example.com"

    # Extract raw token from reset URL
    parsed = urlparse(sent_emails[0]["url"])
    qs = parse_qs(parsed.query)
    assert qs.get("mode") == ["reset"]
    raw_token = qs["token"][0]
    assert len(raw_token) >= 32

    # Token is stored ONLY as SHA-256 hash in DB (never plaintext)
    row = db_session.query(PasswordResetToken).first()
    assert row is not None
    assert row.token_hash != raw_token
    assert len(row.token_hash) == 64

    # Invalid token fails with 400
    bad = client.post(
        "/api/auth/reset-password",
        json={"token": "invalid-token-1234567890", "new_password": "NewPassword!456"},
    )
    assert bad.status_code == 400

    # Valid reset updates password
    ok = client.post(
        "/api/auth/reset-password",
        json={"token": raw_token, "new_password": "NewPassword!456"},
    )
    assert ok.status_code == 200, ok.text

    # Reusing the same token must fail (single-use)
    replay = client.post(
        "/api/auth/reset-password",
        json={"token": raw_token, "new_password": "AnotherPassword!789"},
    )
    assert replay.status_code == 400

    # Old password no longer works; new password works
    old_login = client.post(
        "/api/auth/login",
        json={"email": "recover@example.com", "password": "OldPassword!123"},
    )
    assert old_login.status_code == 401

    new_login = client.post(
        "/api/auth/login",
        json={"email": "recover@example.com", "password": "NewPassword!456"},
    )
    assert new_login.status_code == 200

    # Expired token fails with 400
    req2 = client.post("/api/auth/forgot-password", json={"email": "recover@example.com"})
    assert req2.status_code == 200
    assert len(sent_emails) == 2
    raw_token2 = parse_qs(urlparse(sent_emails[1]["url"]).query)["token"][0]
    latest_row = db_session.query(PasswordResetToken).order_by(PasswordResetToken.created_at.desc()).first()
    latest_row.expires_at = utcnow() - timedelta(minutes=1)
    db_session.commit()

    exp = client.post(
        "/api/auth/reset-password",
        json={"token": raw_token2, "new_password": "ExpiredTry!999"},
    )
    assert exp.status_code == 400

