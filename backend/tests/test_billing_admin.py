"""Tests for Billing (Mercado Pago), Support, and Isolated Admin Console."""

from decimal import Decimal
import hashlib
import hmac
import json

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from app.admin.router import router as admin_router
from app.auth.router import router as auth_router
from app.billing.mercado_pago import detect_card_brand, luhn_check
from app.billing.router import router as billing_router
from app.config import get_settings
from app.database import get_db
from app.models import AuditLog, LlmCreditLedger, PaymentTransaction, Subscription


@pytest.fixture()
def api_client(db_session):
    app = FastAPI()
    app.include_router(auth_router)
    app.include_router(billing_router)
    app.include_router(admin_router)

    def _override_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = _override_db
    with TestClient(app) as test_client:
        yield test_client


def _register_client(api_client: TestClient, email: str, full_name: str = "Cliente Teste") -> tuple[str, str]:
    resp = api_client.post(
        "/api/auth/register",
        json={"email": email, "full_name": full_name, "password": "Password123!"},
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return data["user_id"], data["access_token"]


def _login_admin(api_client: TestClient) -> str:
    settings = get_settings()
    resp = api_client.post(
        "/api/auth/login",
        json={
            "email": settings.admin_bootstrap_email,
            "password": settings.admin_bootstrap_password,
        },
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["role"] == "admin"
    return data["access_token"]


def _sign_webhook(body_bytes: bytes) -> str:
    secret = get_settings().mercado_pago_webhook_secret
    return hmac.new(secret.encode("utf-8"), body_bytes, hashlib.sha256).hexdigest()


def test_public_plans_returns_three_plans_with_exact_50pct_llm_credit(api_client):
    resp = api_client.get("/api/billing/plans")
    assert resp.status_code == 200
    plans = resp.json()
    assert len(plans) == 3

    prices = [Decimal(str(p["price_brl"])) for p in plans]
    assert prices == sorted(prices)
    assert prices == [Decimal("79.00"), Decimal("149.00"), Decimal("299.00")]

    for plan in plans:
        price = Decimal(str(plan["price_brl"]))
        initial_credit = Decimal(str(plan["initial_llm_credit_brl"]))
        assert initial_credit == (price * Decimal("0.50")).quantize(Decimal("0.01"))
        assert isinstance(plan["features"], list)
        assert len(plan["features"]) > 0


def test_card_helpers_brand_and_luhn():
    assert luhn_check("4532015112830366") is True
    assert luhn_check("4111111111170000") is True
    assert luhn_check("4532015112830367") is False
    assert detect_card_brand("4532015112830366") == "Visa"
    assert detect_card_brand("5425233430109903") == "Mastercard"
    assert detect_card_brand("378282246310005") == "Amex"
    assert detect_card_brand("6363681234567890") == "Elo"
    assert detect_card_brand("6062821234567890") == "Hipercard"


def test_card_subscription_activates_plan_grants_50pct_bonus_and_never_stores_pan_or_cvv(
    api_client, db_session
):
    user_id, token = _register_client(api_client, "maria@example.com", "Maria Oliveira")
    headers = {"Authorization": f"Bearer {token}"}

    # Valid Visa card (Luhn passes)
    full_pan = "4532015112830366"
    cvv = "742"

    # Rejected sandbox card (ending in 0000) should return 402 and not grant bonus
    rej = api_client.post(
        "/api/billing/subscribe",
        headers=headers,
        json={
            "plan_slug": "clean_start",
            "card_number": "4111111111170000",
            "card_holder_name": "MARIA OLIVEIRA",
            "expiration_month": 12,
            "expiration_year": 2030,
            "security_code": "123",
        },
    )
    assert rej.status_code == 402

    # Valid subscription to clean_start (R$ 79.00 -> R$ 39.50 initial bonus, max_baskets=4)
    resp = api_client.post(
        "/api/billing/subscribe",
        headers=headers,
        json={
            "plan_slug": "clean_start",
            "card_number": full_pan,
            "card_holder_name": "MARIA OLIVEIRA",
            "expiration_month": 12,
            "expiration_year": 2030,
            "security_code": cvv,
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()

    assert body["subscription"]["plan_slug"] == "clean_start"
    assert body["subscription"]["status"] == "active"
    assert body["subscription"]["payment_status"] == "approved"
    assert body["subscription"]["card_brand"] == "Visa"
    assert body["subscription"]["card_last4"] == "0366"
    assert Decimal(str(body["llm_credit_granted_brl"])) == Decimal("39.50")
    assert Decimal(str(body["llm_credit_balance_brl"])) == Decimal("39.50")

    # Never leak PAN or CVV in response or database rows
    assert full_pan not in resp.text
    assert cvv not in resp.text

    txs = db_session.query(PaymentTransaction).filter(PaymentTransaction.user_id == user_id).all()
    subs = db_session.query(Subscription).filter(Subscription.user_id == user_id).all()
    audits = db_session.query(AuditLog).all()
    for tx in txs:
        assert full_pan not in (tx.metadata_json or "")
        assert cvv not in (tx.metadata_json or "")
        assert tx.card_last4 in ("0366", "0000")
    for sub in subs:
        assert sub.card_last4 == "0366"
    for audit in audits:
        assert full_pan not in (audit.metadata_json or "")
        assert cvv not in (audit.metadata_json or "")

    # Verify user basket_count clamped from default 6 to plan.max_baskets (4)
    me = api_client.get("/api/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["basket_count"] == 4
    assert Decimal(str(me.json()["llm_credit_balance_brl"])) == Decimal("39.50")


def test_resubscribe_and_duplicate_webhook_do_not_double_grant_initial_bonus(api_client, db_session):
    user_id, token = _register_client(api_client, "carlos@example.com", "Carlos Mendes")
    headers = {"Authorization": f"Bearer {token}"}

    # First subscription: Clean Pro (R$ 149.00 -> R$ 74.50 bonus)
    sub1 = api_client.post(
        "/api/billing/subscribe",
        headers=headers,
        json={
            "plan_slug": "clean_pro",
            "card_number": "4532015112830366",
            "card_holder_name": "CARLOS MENDES",
            "expiration_month": 10,
            "expiration_year": 2030,
            "security_code": "889",
        },
    )
    assert sub1.status_code == 200
    ext_id = sub1.json()["transaction"]["external_id"]
    assert Decimal(str(sub1.json()["llm_credit_granted_brl"])) == Decimal("74.50")
    assert Decimal(str(sub1.json()["llm_credit_balance_brl"])) == Decimal("74.50")

    # Re-subscribe to Clean Scale (R$ 299.00): MUST NOT grant a second initial 50% bonus!
    sub2 = api_client.post(
        "/api/billing/subscribe",
        headers=headers,
        json={
            "plan_slug": "clean_scale",
            "card_number": "4532015112830366",
            "card_holder_name": "CARLOS MENDES",
            "expiration_month": 10,
            "expiration_year": 2030,
            "security_code": "889",
        },
    )
    assert sub2.status_code == 200
    assert Decimal(str(sub2.json()["llm_credit_granted_brl"])) == Decimal("0.00")
    assert Decimal(str(sub2.json()["llm_credit_balance_brl"])) == Decimal("74.50")

    # Duplicate webhook with invalid signature must be rejected (401)
    webhook_payload = {"external_id": ext_id, "user_id": user_id, "status": "approved", "plan_slug": "clean_pro"}
    raw_bytes = json.dumps(webhook_payload).encode("utf-8")
    bad_wh = api_client.post(
        "/api/billing/webhooks/mercado-pago",
        content=raw_bytes,
        headers={"Content-Type": "application/json", "X-Webhook-Signature": "invalid-sig"},
    )
    assert bad_wh.status_code == 401

    # Duplicate webhook with valid HMAC-SHA256 signature must remain idempotent (no double bonus)
    good_sig = _sign_webhook(raw_bytes)
    wh1 = api_client.post(
        "/api/billing/webhooks/mercado-pago",
        content=raw_bytes,
        headers={"Content-Type": "application/json", "X-Webhook-Signature": good_sig},
    )
    assert wh1.status_code == 200, wh1.text
    assert wh1.json()["idempotent_replay"] is True
    assert Decimal(str(wh1.json()["llm_credit_granted_brl"])) == Decimal("0.00")
    assert Decimal(str(wh1.json()["llm_credit_balance_brl"])) == Decimal("74.50")

    # Verify only ONE initial_plan_bonus ledger entry exists for this user
    bonus_rows = (
        db_session.query(LlmCreditLedger)
        .filter(
            LlmCreditLedger.user_id == user_id,
            LlmCreditLedger.entry_type == "initial_plan_bonus",
        )
        .all()
    )
    assert len(bonus_rows) == 1

    # Also test a fresh user activated via webhook (twice for idempotency)
    user2_id, _ = _register_client(api_client, "julia@example.com", "Julia Costa")
    wh_new_payload = {
        "external_id": "mp_wh_new_9991",
        "user_id": user2_id,
        "status": "approved",
        "kind": "subscription",
        "plan_slug": "clean_start",
    }
    raw2 = json.dumps(wh_new_payload).encode("utf-8")
    sig2 = _sign_webhook(raw2)

    r_first = api_client.post(
        "/api/billing/webhooks/mercado-pago",
        content=raw2,
        headers={"Content-Type": "application/json", "X-Webhook-Signature": sig2},
    )
    assert r_first.status_code == 200
    assert Decimal(str(r_first.json()["llm_credit_granted_brl"])) == Decimal("39.50")
    assert Decimal(str(r_first.json()["llm_credit_balance_brl"])) == Decimal("39.50")

    r_second = api_client.post(
        "/api/billing/webhooks/mercado-pago",
        content=raw2,
        headers={"Content-Type": "application/json", "X-Webhook-Signature": sig2},
    )
    assert r_second.status_code == 200
    assert r_second.json()["idempotent_replay"] is True
    assert Decimal(str(r_second.json()["llm_credit_granted_brl"])) == Decimal("0.00")
    assert Decimal(str(r_second.json()["llm_credit_balance_brl"])) == Decimal("39.50")


def test_llm_topup_adds_credits_and_transactions_are_tenant_isolated(api_client):
    _, tok_a = _register_client(api_client, "ana@example.com", "Ana Beatriz")
    _, tok_b = _register_client(api_client, "bruno@example.com", "Bruno Lima")

    topup1 = api_client.post(
        "/api/billing/topup-llm",
        headers={"Authorization": f"Bearer {tok_a}"},
        json={
            "amount_brl": "50.00",
            "card_number": "4532015112830366",
            "card_holder_name": "ANA BEATRIZ",
            "expiration_month": 8,
            "expiration_year": 2031,
            "security_code": "512",
        },
    )
    assert topup1.status_code == 200, topup1.text
    assert topup1.json()["transaction"]["kind"] == "llm_topup"
    assert Decimal(str(topup1.json()["llm_credit_balance_brl"])) == Decimal("50.00")

    topup2 = api_client.post(
        "/api/billing/topup-llm",
        headers={"Authorization": f"Bearer {tok_a}"},
        json={
            "amount_brl": "25.50",
            "card_number": "4532015112830366",
            "card_holder_name": "ANA BEATRIZ",
            "expiration_month": 8,
            "expiration_year": 2031,
            "security_code": "512",
        },
    )
    assert topup2.status_code == 200
    assert Decimal(str(topup2.json()["llm_credit_balance_brl"])) == Decimal("75.50")

    # Tenant isolation on /api/billing/transactions
    tx_a = api_client.get("/api/billing/transactions", headers={"Authorization": f"Bearer {tok_a}"})
    tx_b = api_client.get("/api/billing/transactions", headers={"Authorization": f"Bearer {tok_b}"})
    assert tx_a.status_code == 200 and len(tx_a.json()) == 2
    assert tx_b.status_code == 200 and tx_b.json() == []


def test_non_admin_receives_403_on_admin_endpoints(api_client):
    _, client_token = _register_client(api_client, "normal@example.com", "Usuario Comum")
    headers = {"Authorization": f"Bearer {client_token}"}

    assert api_client.get("/api/admin/overview", headers=headers).status_code == 403
    assert api_client.get("/api/admin/clients", headers=headers).status_code == 403
    assert api_client.get("/api/admin/support/tickets", headers=headers).status_code == 403
    assert api_client.get("/api/admin/audit-logs", headers=headers).status_code == 403


def test_admin_console_workflow_clients_credit_adjustment_and_support_reply(api_client):
    client_id, client_token = _register_client(api_client, "diego@example.com", "Diego Ferreira")
    _, other_token = _register_client(api_client, "elena@example.com", "Elena Rocha")
    client_headers = {"Authorization": f"Bearer {client_token}"}
    other_headers = {"Authorization": f"Bearer {other_token}"}

    # Client saves a Binance API secret (must NEVER appear in plaintext in admin responses)
    secret_val = "BINANCE_SUPER_SECRET_KEY_VALUE_9876543210"
    api_client.post(
        "/api/vault/secrets",
        headers=client_headers,
        json={"secret_type": "binance_api_key", "secret_value": "BINANCE_PUBLIC_KEY_VALUE_1234567890"},
    )
    api_client.post(
        "/api/vault/secrets",
        headers=client_headers,
        json={"secret_type": "binance_api_secret", "secret_value": secret_val},
    )

    # Client subscribes to Clean Pro (R$ 149.00 -> R$ 74.50 bonus)
    sub_resp = api_client.post(
        "/api/billing/subscribe",
        headers=client_headers,
        json={
            "plan_slug": "clean_pro",
            "card_number": "4532015112830366",
            "card_holder_name": "DIEGO FERREIRA",
            "expiration_month": 11,
            "expiration_year": 2030,
            "security_code": "321",
        },
    )
    assert sub_resp.status_code == 200

    # Client opens a support ticket
    ticket_resp = api_client.post(
        "/api/support/tickets",
        headers=client_headers,
        json={
            "subject": "Dúvida sobre trava OCO na Binance",
            "message": "Como configuro o stop-loss de 5% no modo simulador?",
            "priority": "high",
        },
    )
    assert ticket_resp.status_code == 201
    ticket_id = ticket_resp.json()["id"]

    # Another client MUST NOT be able to post messages on Diego's ticket
    hijack = api_client.post(
        f"/api/support/tickets/{ticket_id}/messages",
        headers=other_headers,
        json={"body": "Tentativa de acesso indevido"},
    )
    assert hijack.status_code == 403

    # Admin logs in
    admin_token = _login_admin(api_client)
    admin_headers = {"Authorization": f"Bearer {admin_token}"}

    # Overview KPIs
    overview = api_client.get("/api/admin/overview", headers=admin_headers)
    assert overview.status_code == 200
    kpi = overview.json()
    assert kpi["total_clients"] == 2
    assert kpi["active_subscriptions"] == 1
    assert Decimal(str(kpi["mrr_brl"])) == Decimal("149.00")
    assert Decimal(str(kpi["total_llm_credits_granted_brl"])) == Decimal("74.50")
    assert kpi["open_support_tickets"] == 1

    # Admin lists clients with filters
    clients_resp = api_client.get(
        "/api/admin/clients?search=diego&payment_status=approved&plan_slug=clean_pro",
        headers=admin_headers,
    )
    assert clients_resp.status_code == 200
    assert secret_val not in clients_resp.text
    clients = clients_resp.json()
    assert len(clients) == 1
    c = clients[0]
    assert c["id"] == client_id
    assert c["plan_name"] == "Clean Pro"
    assert c["subscription_status"] == "active"
    assert c["payment_status"] == "approved"
    assert c["card_last4"] == "0366"
    assert c["binance_connected"] is True
    assert c["gemini_connected"] is False
    assert c["open_tickets_count"] == 1
    assert Decimal(str(c["llm_credit_balance_brl"])) == Decimal("74.50")

    # Admin inspects isolated client dossier (vault previews only, never raw secret)
    dossier = api_client.get(f"/api/admin/clients/{client_id}", headers=admin_headers)
    assert dossier.status_code == 200
    assert secret_val not in dossier.text
    assert "ciphertext_b64" not in dossier.text
    dossier_data = dossier.json()
    assert len(dossier_data["vault_secrets"]) == 2
    assert len(dossier_data["transactions"]) == 1
    assert len(dossier_data["llm_ledger"]) == 1

    # Admin adjusts client's LLM credit (+R$ 25.50 -> R$ 100.00 total)
    patch_resp = api_client.patch(
        f"/api/admin/clients/{client_id}",
        headers=admin_headers,
        json={
            "llm_credit_adjustment_brl": "25.50",
            "adjustment_reason": "Bônus de boas-vindas do suporte",
        },
    )
    assert patch_resp.status_code == 200, patch_resp.text
    assert Decimal(str(patch_resp.json()["client"]["llm_credit_balance_brl"])) == Decimal("100.00")

    # Admin lists support tickets and replies to Diego's ticket
    all_tickets = api_client.get("/api/admin/support/tickets?status=open", headers=admin_headers)
    assert all_tickets.status_code == 200
    assert len(all_tickets.json()) == 1
    assert all_tickets.json()[0]["client_email"] == "diego@example.com"

    reply_text = "Olá Diego! No modo simulador, toda proposta já aplica +10% TP e -5% SL automaticamente."
    reply_resp = api_client.post(
        f"/api/admin/support/tickets/{ticket_id}/reply",
        headers=admin_headers,
        json={"body": reply_text},
    )
    assert reply_resp.status_code == 201, reply_resp.text
    assert reply_resp.json()["status"] == "in_progress"
    assert len(reply_resp.json()["messages"]) == 2
    assert reply_resp.json()["messages"][1]["sender_role"] == "admin"

    # Client sees the admin's reply in /api/support/tickets
    client_tickets = api_client.get("/api/support/tickets", headers=client_headers)
    assert client_tickets.status_code == 200
    t_list = client_tickets.json()
    assert len(t_list) == 1
    assert t_list[0]["status"] == "in_progress"
    assert len(t_list[0]["messages"]) == 2
    assert t_list[0]["messages"][1]["sender_role"] == "admin"
    assert t_list[0]["messages"][1]["body"] == reply_text

    # Admin updates ticket status to resolved
    status_resp = api_client.patch(
        f"/api/admin/support/tickets/{ticket_id}/status",
        headers=admin_headers,
        json={"status": "resolved"},
    )
    assert status_resp.status_code == 200
    assert status_resp.json()["status"] == "resolved"

    # Audit logs recorded admin credit adjustment and support reply
    audit_resp = api_client.get("/api/admin/audit-logs?limit=50", headers=admin_headers)
    assert audit_resp.status_code == 200
    actions = {entry["action"] for entry in audit_resp.json()}
    assert "admin.client_updated" in actions
    assert "admin.support_ticket_replied" in actions
    assert "admin.support_ticket_status_updated" in actions


def test_billing_config_and_tokenized_card_brick_checkout(api_client, monkeypatch):
    cfg = api_client.get("/api/billing/config")
    assert cfg.status_code == 200
    cfg_data = cfg.json()
    assert cfg_data["pix_enabled"] is True
    assert "card_brick_enabled" in cfg_data
    assert "sandbox_mode" in cfg_data

    _, token = _register_client(api_client, "brick.user@example.com", "Brick User")
    headers = {"Authorization": f"Bearer {token}"}

    # Rejected token
    rej = api_client.post(
        "/api/billing/subscribe",
        headers=headers,
        json={
            "plan_slug": "clean_pro",
            "card_token": "tok_mp_reject_0000",
            "payment_method_id": "visa",
            "installments": 1,
        },
    )
    assert rej.status_code == 402

    # Approved tokenized Card Brick subscription (Clean Pro R$ 149 -> R$ 74.50 bonus)
    ok = api_client.post(
        "/api/billing/subscribe",
        headers=headers,
        json={
            "plan_slug": "clean_pro",
            "card_token": "tok_mp_valid_9876",
            "payment_method_id": "master",
            "installments": 1,
            "payer_doc_type": "CPF",
            "payer_doc_number": "12345678909",
        },
    )
    assert ok.status_code == 200, ok.text
    body = ok.json()
    assert body["subscription"]["status"] == "active"
    assert body["subscription"]["card_brand"] == "Mastercard"
    assert body["subscription"]["card_last4"] == "9876"
    assert Decimal(str(body["llm_credit_granted_brl"])) == Decimal("74.50")

    # Tokenized topup
    top = api_client.post(
        "/api/billing/topup-llm",
        headers=headers,
        json={
            "amount_brl": "40.00",
            "card_token": "tok_mp_topup_4242",
            "payment_method_id": "visa",
        },
    )
    assert top.status_code == 200, top.text
    assert Decimal(str(top.json()["llm_credit_balance_brl"])) == Decimal("114.50")

    # PCI guarantee: when MERCADO_PAGO_ACCESS_TOKEN is configured, raw card numbers MUST be rejected
    settings = get_settings()
    monkeypatch.setattr(settings, "mercado_pago_access_token", "TEST-fake-access-token")
    raw_blocked = api_client.post(
        "/api/billing/subscribe",
        headers=headers,
        json={
            "plan_slug": "clean_start",
            "card_number": "4532015112830366",
            "card_holder_name": "BRICK USER",
            "expiration_month": 12,
            "expiration_year": 2030,
            "security_code": "123",
        },
    )
    assert raw_blocked.status_code == 400
    assert "Card Payment Brick" in raw_blocked.json()["detail"]


def test_pix_checkout_and_official_mp_webhook_v1_reconciliation(api_client, db_session, monkeypatch):
    from app.billing import mercado_pago

    user_id, token = _register_client(api_client, "pix.user@example.com", "Pix Cliente")
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Create Pix subscription (pending until confirmed)
    pix_sub = api_client.post(
        "/api/billing/pix/subscribe",
        headers=headers,
        json={"plan_slug": "clean_start", "payer_doc_number": "12345678909"},
    )
    assert pix_sub.status_code == 201, pix_sub.text
    pix_data = pix_sub.json()
    assert pix_data["transaction"]["status"] == "pending"
    assert pix_data["transaction"]["card_brand"] == "Pix"
    assert pix_data["subscription"]["status"] == "pending"
    assert pix_data["pix"]["qr_code"].startswith("000201")
    tx_id = pix_data["transaction"]["id"]
    mp_payment_id = pix_data["transaction"]["external_id"]

    # Poll status -> still pending
    st1 = api_client.get(f"/api/billing/transactions/{tx_id}/status", headers=headers)
    assert st1.status_code == 200
    assert st1.json()["transaction"]["status"] == "pending"

    # 2. Official Mercado Pago Webhook v1 (x-signature + x-request-id + data.id)
    secret = get_settings().mercado_pago_webhook_secret
    ts = "1735000000"
    req_id = "req-mp-abc-123"
    manifest = f"id:{mp_payment_id.lower()};request-id:{req_id};ts:{ts};"
    valid_v1 = hmac.new(secret.encode("utf-8"), manifest.encode("utf-8"), hashlib.sha256).hexdigest()

    # Invalid official signature must return 401
    bad_wh = api_client.post(
        f"/api/billing/webhooks/mercado-pago?data.id={mp_payment_id}&type=payment",
        json={"type": "payment", "action": "payment.updated", "data": {"id": mp_payment_id}},
        headers={"x-signature": f"ts={ts},v1=deadbeef", "x-request-id": req_id},
    )
    assert bad_wh.status_code == 401

    # Non-payment topic is gracefully ignored with 200
    ign_wh = api_client.post(
        f"/api/billing/webhooks/mercado-pago?data.id={mp_payment_id}&type=merchant_order",
        json={"type": "merchant_order", "data": {"id": mp_payment_id}},
        headers={"x-signature": f"ts={ts},v1={valid_v1}", "x-request-id": req_id},
    )
    assert ign_wh.status_code == 200
    assert ign_wh.json()["ignored"] is True

    # Mock authoritative GET /v1/payments/{id} returning approved
    monkeypatch.setattr(
        mercado_pago,
        "fetch_payment",
        lambda pid: {
            "mp_payment_id": str(pid),
            "status": "approved",
            "status_detail": "accredited",
            "transaction_amount": Decimal("79.00"),
            "payment_method_id": "pix",
            "card_brand": "Pix",
            "card_last4": None,
            "external_reference": f"bclean:subscription:{user_id}:clean_start",
            "metadata": {},
        },
    )

    good_wh = api_client.post(
        f"/api/billing/webhooks/mercado-pago?data.id={mp_payment_id}&type=payment",
        json={"type": "payment", "action": "payment.updated", "data": {"id": mp_payment_id}},
        headers={"x-signature": f"ts={ts},v1={valid_v1}", "x-request-id": req_id},
    )
    assert good_wh.status_code == 200, good_wh.text
    assert good_wh.json()["status"] == "approved"
    assert Decimal(str(good_wh.json()["llm_credit_granted_brl"])) == Decimal("39.50")
    assert Decimal(str(good_wh.json()["llm_credit_balance_brl"])) == Decimal("39.50")

    # Replay of same official webhook must be idempotent (0 extra bonus)
    replay_wh = api_client.post(
        f"/api/billing/webhooks/mercado-pago?data.id={mp_payment_id}&type=payment",
        json={"type": "payment", "action": "payment.updated", "data": {"id": mp_payment_id}},
        headers={"x-signature": f"ts={ts},v1={valid_v1}", "x-request-id": req_id},
    )
    assert replay_wh.status_code == 200
    assert Decimal(str(replay_wh.json()["llm_credit_granted_brl"])) == Decimal("0.00")
    assert Decimal(str(replay_wh.json()["llm_credit_balance_brl"])) == Decimal("39.50")

    # 3. Pix LLM top-up + sandbox simulate approve
    pix_top = api_client.post(
        "/api/billing/pix/topup-llm",
        headers=headers,
        json={"amount_brl": "30.00"},
    )
    assert pix_top.status_code == 201, pix_top.text
    top_tx_id = pix_top.json()["transaction"]["id"]

    sim = api_client.post(
        f"/api/billing/transactions/{top_tx_id}/simulate-pix-approve",
        headers=headers,
    )
    assert sim.status_code == 200, sim.text
    assert sim.json()["transaction"]["status"] == "approved"
    assert Decimal(str(sim.json()["llm_credit_balance_brl"])) == Decimal("69.50")

