"""Tests for Clean B Invest AI Conversational Orchestrator, DLP Vaulting, Didactic Tutor, and FinOps Ledger."""

from decimal import Decimal

from fastapi.testclient import TestClient
import pytest

from app.ai.credits import (
    add_llm_credit,
    calculate_usage_cost_brl,
    debit_llm_usage,
    get_credit_balance,
    grant_initial_plan_credit,
    list_ledger_entries,
)
from app.ai.router import router as ai_router
from app.core.vault import get_user_secret, store_user_secret
from app.database import get_db
from app.main import create_app
from app.models import AuditLog, ChatMessage, LlmCreditLedger, User, VaultSecret


@pytest.fixture()
def ai_client(db_session):
    """TestClient with ai_router guaranteed to be mounted (safe before and after main.py wiring)."""
    app = create_app()
    existing_paths = {getattr(route, "path", "") for route in app.routes}
    if "/api/chat/sessions" not in existing_paths:
        app.include_router(ai_router)

    def _override_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = _override_db
    with TestClient(app) as test_client:
        yield test_client


def _register_user(client: TestClient, email: str, full_name: str = "Investidor Teste") -> tuple[str, str]:
    resp = client.post(
        "/api/auth/register",
        json={"email": email, "full_name": full_name, "password": "StrongPassword123!"},
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return data["user_id"], data["access_token"]


def _auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_initial_plan_credit_50_percent_and_idempotency(ai_client, db_session):
    user_id, token = _register_user(ai_client, "bonus50@example.com", "Carla Bonus")

    # Initial balance is zero
    assert get_credit_balance(db_session, user_id) == Decimal("0.0000")

    # First subscription (R$ 79.00) -> exact 50% = R$ 39.50
    first_entry = grant_initial_plan_credit(
        db=db_session,
        user_id=user_id,
        plan_price_brl=Decimal("79.00"),
        reference_id="sub-clean-start-001",
    )
    assert first_entry.entry_type == "initial_plan_bonus"
    assert first_entry.amount_brl == Decimal("39.50")
    assert get_credit_balance(db_session, user_id) == Decimal("39.50")

    # Second call MUST be idempotent (cannot grant bonus twice for the same user)
    second_entry = grant_initial_plan_credit(
        db=db_session,
        user_id=user_id,
        plan_price_brl=Decimal("299.00"),
        reference_id="sub-clean-scale-002",
    )
    assert second_entry.id == first_entry.id
    assert get_credit_balance(db_session, user_id) == Decimal("39.50")

    bonus_rows = (
        db_session.query(LlmCreditLedger)
        .filter(
            LlmCreditLedger.user_id == user_id,
            LlmCreditLedger.entry_type == "initial_plan_bonus",
        )
        .all()
    )
    assert len(bonus_rows) == 1

    # Verify ledger endpoint reflects exact balance and entry
    ledger_resp = ai_client.get("/api/ai/credits/ledger", headers=_auth_headers(token))
    assert ledger_resp.status_code == 200
    body = ledger_resp.json()
    assert Decimal(body["balance_brl"]) == Decimal("39.50")
    assert body["llm_mode"] == "platform_credits"
    assert len(body["entries"]) == 1
    assert body["entries"][0]["entry_type"] == "initial_plan_bonus"

    # Also verify exact 50% math for R$ 149.00 and R$ 299.00 on separate users
    u2_id, _ = _register_user(ai_client, "pro@example.com", "Pro User")
    grant_initial_plan_credit(db_session, u2_id, Decimal("149.00"), "sub-pro")
    assert get_credit_balance(db_session, u2_id) == Decimal("74.50")

    u3_id, _ = _register_user(ai_client, "scale@example.com", "Scale User")
    grant_initial_plan_credit(db_session, u3_id, Decimal("299.00"), "sub-scale")
    assert get_credit_balance(db_session, u3_id) == Decimal("149.50")


def test_credit_usage_debit_and_exhaustion_triggers_topup_card(ai_client, db_session):
    # Verify pricing math (min R$ 0.01 and scaled large turn)
    assert calculate_usage_cost_brl(100, 150) == Decimal("0.01")
    assert calculate_usage_cost_brl(10_000, 5_000) == Decimal("0.12")

    user_id, token = _register_user(ai_client, "finops@example.com", "Bruno FinOps")

    # Add exactly R$ 0.02 so two turns exhaust credits predictably
    add_llm_credit(
        db=db_session,
        user_id=user_id,
        amount_brl=Decimal("0.02"),
        entry_type="topup",
        description="Recarga de teste",
        reference_id="topup-001",
    )
    assert get_credit_balance(db_session, user_id) == Decimal("0.02")

    sess_resp = ai_client.post("/api/chat/sessions", headers=_auth_headers(token))
    assert sess_resp.status_code == 201
    session_id = sess_resp.json()["id"]

    # Turn 1 -> debits R$ 0.01, balance becomes R$ 0.01
    r1 = ai_client.post(
        f"/api/chat/sessions/{session_id}/messages",
        headers=_auth_headers(token),
        json={"content": "O que é RSI?"},
    )
    assert r1.status_code == 200
    assert Decimal(r1.json()["assistant_message"]["cost_brl"]) == Decimal("0.01")
    assert Decimal(r1.json()["llm_credit_balance_brl"]) == Decimal("0.01")

    # Turn 2 -> debits R$ 0.01, balance hits R$ 0.00
    r2 = ai_client.post(
        f"/api/chat/sessions/{session_id}/messages",
        headers=_auth_headers(token),
        json={"content": "O que é spread?"},
    )
    assert r2.status_code == 200
    assert Decimal(r2.json()["assistant_message"]["cost_brl"]) == Decimal("0.01")
    assert Decimal(r2.json()["llm_credit_balance_brl"]) == Decimal("0.00")

    # Turn 3 -> balance exhausted -> triggers llm_topup_needed card at 0 cost
    r3 = ai_client.post(
        f"/api/chat/sessions/{session_id}/messages",
        headers=_auth_headers(token),
        json={"content": "Me explica o que é ATR"},
    )
    assert r3.status_code == 200
    data3 = r3.json()
    assert data3["assistant_message"]["card_type"] == "llm_topup_needed"
    assert Decimal(data3["assistant_message"]["cost_brl"]) == Decimal("0.00")
    assert data3["assistant_message"]["card_payload"]["can_switch_byok"] is True

    # Direct debit_llm_usage on 0 balance returns 0 debit and never goes negative
    cost, bal = debit_llm_usage(db_session, user_id, 500, 500, "test-model", "Should not go negative")
    assert cost == Decimal("0.00")
    assert bal == Decimal("0.00")
    assert len(list_ledger_entries(db_session, user_id)) == 3  # 1 topup + 2 usage_debits


def test_dlp_redacts_and_vaults_binance_and_gemini_keys_from_chat(ai_client, db_session):
    user_id, token = _register_user(ai_client, "dlp@example.com", "Marina Segura")

    sess_resp = ai_client.post("/api/chat/sessions", headers=_auth_headers(token))
    assert sess_resp.status_code == 201
    session_id = sess_resp.json()["id"]
    # Welcome message should include vault_input card since Binance isn't connected yet
    assert sess_resp.json()["welcome_message"]["card_type"] == "vault_input"

    fake_b_key = "B1n2A3n4C5e6K7e8Y9a0B1c2D3e4F5g6H7i8J9k0L1m2N3o4P5q6R7s8T9u0V1w2"
    fake_b_sec = "S9e8C7r6E5t4B3i2N1a0N9c8E7k6E5y4V3a2L1u0E9x8Y7z6A5b4C3d2E1f0G9h8"
    fake_gemini = "AIzaSyCleanBTestKey9876543210AbCdEfGhIjKl"

    # 1. Paste Binance API Key + API Secret directly in chat
    resp_binance = ai_client.post(
        f"/api/chat/sessions/{session_id}/messages",
        headers=_auth_headers(token),
        json={"content": f"Aqui estão minhas chaves: api key: {fake_b_key} e api secret: {fake_b_sec}"},
    )
    assert resp_binance.status_code == 200
    body_b = resp_binance.json()
    assert body_b["redacted_secrets_count"] == 2
    assert body_b["onboarding_step"] == "llm_choice"
    assert fake_b_key not in body_b["user_message"]["content"]
    assert fake_b_sec not in body_b["user_message"]["content"]

    # 2. Paste Gemini API Key directly in chat
    resp_gemini = ai_client.post(
        f"/api/chat/sessions/{session_id}/messages",
        headers=_auth_headers(token),
        json={"content": f"Minha chave do Gemini é {fake_gemini}"},
    )
    assert resp_gemini.status_code == 200
    body_g = resp_gemini.json()
    assert body_g["redacted_secrets_count"] == 1
    assert body_g["onboarding_step"] == "ready"
    assert fake_gemini not in body_g["user_message"]["content"]

    # 3. Verify ZERO plaintext secrets in chat_messages DB table
    all_messages = db_session.query(ChatMessage).filter(ChatMessage.user_id == user_id).all()
    for msg in all_messages:
        assert fake_b_key not in msg.content
        assert fake_b_sec not in msg.content
        assert fake_gemini not in msg.content

    # 4. Verify all three secrets are encrypted in vault_secrets and decrypt accurately
    vault_rows = db_session.query(VaultSecret).filter(VaultSecret.user_id == user_id).all()
    assert {r.secret_type for r in vault_rows} == {
        "binance_api_key",
        "binance_api_secret",
        "gemini_api_key",
    }
    for row in vault_rows:
        assert fake_b_key not in row.ciphertext_b64
        assert fake_b_sec not in row.ciphertext_b64
        assert fake_gemini not in row.ciphertext_b64

    assert get_user_secret(db_session, user_id, "binance_api_key") == fake_b_key
    assert get_user_secret(db_session, user_id, "binance_api_secret") == fake_b_sec
    assert get_user_secret(db_session, user_id, "gemini_api_key") == fake_gemini

    # 5. Verify audit trail recorded secret captures from chat
    audits = (
        db_session.query(AuditLog)
        .filter(
            AuditLog.user_id == user_id,
            AuditLog.action == "vault.secret_captured_from_chat",
        )
        .all()
    )
    assert len(audits) == 3


def test_didactic_question_returns_didactic_tip_card(ai_client):
    _, token = _register_user(ai_client, "aluno@example.com", "Lucas Didatico")

    sess_resp = ai_client.post("/api/chat/sessions", headers=_auth_headers(token))
    session_id = sess_resp.json()["id"]

    resp = ai_client.post(
        f"/api/chat/sessions/{session_id}/messages",
        headers=_auth_headers(token),
        json={"content": "O que é ordem OCO?"},
    )
    assert resp.status_code == 200
    assistant = resp.json()["assistant_message"]
    assert assistant["card_type"] == "didactic_tip"
    assert assistant["card_payload"]["topic"] == "oco"
    assert "+10%" in assistant["content"]
    assert "-5%" in assistant["content"]


def test_cross_tenant_chat_session_isolation(ai_client):
    _, token_a = _register_user(ai_client, "alice.chat@example.com", "Alice")
    _, token_b = _register_user(ai_client, "bob.chat@example.com", "Bob")

    # Alice creates a session and sends a message
    sess_a = ai_client.post("/api/chat/sessions", headers=_auth_headers(token_a))
    assert sess_a.status_code == 201
    session_a_id = sess_a.json()["id"]

    msg_a = ai_client.post(
        f"/api/chat/sessions/{session_a_id}/messages",
        headers=_auth_headers(token_a),
        json={"content": "O que é RVOL?"},
    )
    assert msg_a.status_code == 200

    # Bob CANNOT list, read, post to, or delete Alice's session (strict 404)
    bob_sessions = ai_client.get("/api/chat/sessions", headers=_auth_headers(token_b))
    assert bob_sessions.status_code == 200
    assert bob_sessions.json() == []

    bob_read = ai_client.get(
        f"/api/chat/sessions/{session_a_id}/messages",
        headers=_auth_headers(token_b),
    )
    assert bob_read.status_code == 404

    bob_post = ai_client.post(
        f"/api/chat/sessions/{session_a_id}/messages",
        headers=_auth_headers(token_b),
        json={"content": "Tentando invadir"},
    )
    assert bob_post.status_code == 404

    bob_delete = ai_client.delete(
        f"/api/chat/sessions/{session_a_id}",
        headers=_auth_headers(token_b),
    )
    assert bob_delete.status_code == 404

    # Alice can still read and delete her own session
    alice_read = ai_client.get(
        f"/api/chat/sessions/{session_a_id}/messages",
        headers=_auth_headers(token_a),
    )
    assert alice_read.status_code == 200
    assert len(alice_read.json()) >= 3  # welcome + user + assistant

    alice_del = ai_client.delete(
        f"/api/chat/sessions/{session_a_id}",
        headers=_auth_headers(token_a),
    )
    assert alice_del.status_code == 200
    assert alice_del.json()["deleted"] is True


def test_byok_mode_uses_vaulted_gemini_key_without_debiting_platform_credits(
    ai_client, db_session, monkeypatch
):
    user_id, token = _register_user(ai_client, "byok@example.com", "Paula BYOK")

    # Give the user platform credits AND switch them to BYOK mode
    add_llm_credit(db_session, user_id, Decimal("50.00"), "topup", "Saldo plataforma")
    user = db_session.query(User).filter(User.id == user_id).first()
    user.llm_mode = "byok_gemini"
    db_session.commit()

    sess_resp = ai_client.post("/api/chat/sessions", headers=_auth_headers(token))
    session_id = sess_resp.json()["id"]

    # 1. Without a vaulted Gemini key -> returns vault_input card at 0 cost
    missing_resp = ai_client.post(
        f"/api/chat/sessions/{session_id}/messages",
        headers=_auth_headers(token),
        json={"content": "Qual sua visão sobre disciplina em cripto?"},
    )
    assert missing_resp.status_code == 200
    assert missing_resp.json()["assistant_message"]["card_type"] == "vault_input"
    assert missing_resp.json()["assistant_message"]["card_payload"]["target"] == "gemini_api_key"
    assert get_credit_balance(db_session, user_id) == Decimal("50.00")

    # 2. Store user's Gemini key in vault and verify BYOK passes it to Gemini with 0 platform debit
    byok_key = "AIzaSyUserOwnByokGeminiKey1234567890ABCD"
    store_user_secret(db_session, user_id, "gemini_api_key", byok_key)

    captured_calls: list[dict] = []

    def _fake_call_gemini(api_key: str, model_name: str, history, user_message: str):
        captured_calls.append(
            {"api_key": api_key, "model_name": model_name, "user_message": user_message}
        )
        return "Disciplina 2:1 protege seu capital em mercados voláteis!", 120, 45

    monkeypatch.setattr("app.ai.orchestrator._call_gemini", _fake_call_gemini)

    ok_resp = ai_client.post(
        f"/api/chat/sessions/{session_id}/messages",
        headers=_auth_headers(token),
        json={"content": "Como manter a disciplina emocional no mercado cripto?"},
    )
    assert ok_resp.status_code == 200
    body = ok_resp.json()
    assert len(captured_calls) == 1
    assert captured_calls[0]["api_key"] == byok_key
    assert "Disciplina 2:1" in body["assistant_message"]["content"]
    assert Decimal(body["assistant_message"]["cost_brl"]) == Decimal("0.00")
    assert Decimal(body["llm_credit_balance_brl"]) == Decimal("50.00")

    # Confirm zero usage_debit rows were created for BYOK user
    debits = (
        db_session.query(LlmCreditLedger)
        .filter(
            LlmCreditLedger.user_id == user_id,
            LlmCreditLedger.entry_type == "usage_debit",
        )
        .all()
    )
    assert debits == []


def test_scanner_and_trade_proposal_intent_routing(ai_client, db_session):
    from app.models import Position, TradeProposal

    user_id, token = _register_user(ai_client, "trader@example.com", "Diego Trader")
    sess_resp = ai_client.post("/api/chat/sessions", headers=_auth_headers(token))
    session_id = sess_resp.json()["id"]

    # 1. Scanner intent routes to real app.trading.scanner.scan_market_candidates
    scan_resp = ai_client.post(
        f"/api/chat/sessions/{session_id}/messages",
        headers=_auth_headers(token),
        json={"content": "Pode varrer mercado e me mostrar as melhores oportunidades?"},
    )
    assert scan_resp.status_code == 200
    scan_msg = scan_resp.json()["assistant_message"]
    assert scan_msg["card_type"] == "scanner_results"
    assert isinstance(scan_msg["card_payload"]["candidates"], list)
    assert len(scan_msg["card_payload"]["candidates"]) > 0

    # 2. Buy intent NEVER executes autonomously — creates pending TradeProposal + card
    buy_resp = ai_client.post(
        f"/api/chat/sessions/{session_id}/messages",
        headers=_auth_headers(token),
        json={"content": "Quero comprar 50 usdt de SOL"},
    )
    assert buy_resp.status_code == 200
    buy_msg = buy_resp.json()["assistant_message"]
    assert buy_msg["card_type"] == "trade_proposal"
    payload = buy_msg["card_payload"]
    assert payload["proposal_id"]
    assert payload["approval_token"]
    assert payload["symbol"] == "SOLUSDT"
    assert Decimal(payload["quote_order_qty"]) == Decimal("50")
    assert Decimal(payload["take_profit_price"]) > Decimal(payload["estimated_price"])
    assert Decimal(payload["stop_trigger_price"]) < Decimal(payload["estimated_price"])
    assert Decimal(payload["stop_limit_price"]) <= Decimal(payload["stop_trigger_price"])

    # Confirm proposal is pending and ZERO positions were opened autonomously
    proposals = db_session.query(TradeProposal).filter(TradeProposal.user_id == user_id).all()
    assert len(proposals) == 1
    assert proposals[0].status == "pending"
    positions = db_session.query(Position).filter(Position.user_id == user_id).all()
    assert positions == []

    # 3. Portfolio intent routes to real app.trading.service.get_portfolio_snapshot
    port_resp = ai_client.post(
        f"/api/chat/sessions/{session_id}/messages",
        headers=_auth_headers(token),
        json={"content": "Quero ver meu saldo e minhas cestas"},
    )
    assert port_resp.status_code == 200
    port_msg = port_resp.json()["assistant_message"]
    assert port_msg["card_type"] == "portfolio_summary"
    assert Decimal(port_msg["card_payload"]["available_usdt"]) == Decimal("1000")
