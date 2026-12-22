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
