"""Mercado Pago credit card processing and webhook signature verification.

Security guarantees:
- Full credit card numbers (PAN) and security codes (CVV) are NEVER persisted,
  logged, or returned in responses.
- Only card brand and last 4 digits are returned for display and reconciliation.
- When `mercado_pago_access_token` is unset and `allow_sandbox_payments` is True,
  a deterministic sandbox simulator handles charges locally.
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import hmac
import re
from typing import Any
import uuid

import httpx

from app.config import get_settings

MP_API_BASE = "https://api.mercadopago.com"
_NON_DIGIT_RE = re.compile(r"\D+")

_ELO_PREFIXES_6 = {
    "401178",
    "401179",
    "431274",
    "438935",
    "451416",
    "457393",
    "457631",
    "457632",
    "504175",
    "627780",
    "636297",
    "636368",
}

_ELO_RANGES_6 = [
    (506699, 506778),
    (509000, 509999),
    (650031, 650033),
    (650035, 650051),
    (650405, 650439),
    (650485, 650538),
    (650541, 650598),
    (650700, 650718),
    (650720, 650727),
    (650901, 650978),
    (651652, 651679),
    (655000, 655019),
    (655021, 655058),
]

_HIPERCARD_PREFIXES_6 = {
    "384100",
    "384140",
    "384160",
    "606282",
    "637095",
    "637568",
    "637599",
    "637609",
    "637612",
}

_MP_PAYMENT_METHOD_MAP = {
    "Visa": "visa",
    "Mastercard": "master",
    "Amex": "amex",
    "Elo": "elo",
    "Hipercard": "hipercard",
}

_MP_METHOD_TO_BRAND = {
    "visa": "Visa",
    "master": "Mastercard",
    "amex": "Amex",
    "elo": "Elo",
    "hipercard": "Hipercard",
    "pix": "Pix",
    "debvisa": "Visa",
    "debmaster": "Mastercard",
}


class PaymentError(Exception):
    """Raised when card validation or payment gateway communication fails."""

    def __init__(self, detail: str, status_code: int = 400):
        super().__init__(detail)
        self.detail = detail
        self.status_code = status_code


def _digits_only(value: str) -> str:
    return _NON_DIGIT_RE.sub("", value or "")


def normalize_mp_status(raw_status: str | None) -> str:
    """Normalize Mercado Pago payment status into Bclean canonical states."""
    val = (raw_status or "pending").strip().lower()
    if val == "approved":
        return "approved"
    if val in {"rejected", "cancelled", "canceled"}:
        return "rejected"
    if val in {"refunded", "charged_back"}:
        return "refunded"
    return "pending"


def brand_from_payment_method_id(payment_method_id: str | None) -> str:
    pm = (payment_method_id or "").strip().lower()
    if not pm:
        return "Cartão"
    return _MP_METHOD_TO_BRAND.get(pm, pm.capitalize())


def public_webhook_url() -> str | None:
    """Return public HTTPS webhook URL for Mercado Pago notification_url, or None if local."""
    settings = get_settings()
    base = (settings.frontend_url or "").strip().rstrip("/")
    if not base.startswith("https://"):
        return None
    lower = base.lower()
    if "localhost" in lower or "127.0.0.1" in lower:
        return None
    return f"{base}/api/billing/webhooks/mercado-pago"


def detect_card_brand(card_number: str) -> str:
    """Detect credit card brand from BIN/IIN prefix."""
    digits = _digits_only(card_number)
    if len(digits) < 6:
        return "Other"

    prefix6 = digits[:6]
    prefix6_int = int(prefix6)

    if prefix6 in _ELO_PREFIXES_6 or any(lo <= prefix6_int <= hi for lo, hi in _ELO_RANGES_6):
        return "Elo"

    if prefix6 in _HIPERCARD_PREFIXES_6:
        return "Hipercard"

    if digits.startswith(("34", "37")):
        return "Amex"

    prefix2 = int(digits[:2])
    prefix4 = int(digits[:4])
    if 51 <= prefix2 <= 55 or 2221 <= prefix4 <= 2720:
        return "Mastercard"

    if digits.startswith("4"):
        return "Visa"

    return "Other"


def luhn_check(card_number: str) -> bool:
    """Validate card number using the Luhn checksum algorithm."""
    digits = _digits_only(card_number)
    if not (13 <= len(digits) <= 19):
        return False
    if not digits.isdigit():
        return False

    total = 0
    reverse_digits = digits[::-1]
    for idx, ch in enumerate(reverse_digits):
        n = int(ch)
        if idx % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


def _validate_card_inputs(
    amount_brl: Decimal,
    card_number: str,
    card_holder_name: str,
    exp_month: int,
    exp_year: int,
    security_code: str,
) -> tuple[str, str, str]:
    """Validate card fields and return (sanitized_digits, card_brand, card_last4)."""
    if amount_brl <= Decimal("0"):
        raise PaymentError("O valor da cobrança deve ser maior que zero.", status_code=400)

    digits = _digits_only(card_number)
    if not luhn_check(digits):
        raise PaymentError("Número de cartão inválido (falha na verificação Luhn).", status_code=400)

    cvv = _digits_only(security_code)
    if len(cvv) not in (3, 4):
        raise PaymentError("Código de segurança (CVV) inválido.", status_code=400)

    if not card_holder_name or len(card_holder_name.strip()) < 2:
        raise PaymentError("Nome do titular do cartão inválido.", status_code=400)

    if not (1 <= exp_month <= 12):
        raise PaymentError("Mês de validade do cartão inválido.", status_code=400)

    now = datetime.now(timezone.utc)
    if (exp_year, exp_month) < (now.year, now.month):
        raise PaymentError("Cartão expirado. Utilize um cartão válido.", status_code=400)

    card_brand = detect_card_brand(digits)
    card_last4 = digits[-4:]
    return digits, card_brand, card_last4


def charge_tokenized_card(
    amount_brl: Decimal,
    card_token: str,
    payer_email: str,
    description: str,
    payment_method_id: str | None = None,
    issuer_id: str | None = None,
    installments: int = 1,
    payer_doc_type: str | None = None,
    payer_doc_number: str | None = None,
    external_reference: str | None = None,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    """Charge a credit card tokenized client-side by Mercado Pago Card Payment Brick.

    Raw PAN and CVV never touch the Bclean backend (PCI-SAQ-A compliant).
    """
    if amount_brl <= Decimal("0"):
        raise PaymentError("O valor da cobrança deve ser maior que zero.", status_code=400)

    token_clean = (card_token or "").strip()
    if len(token_clean) < 8:
        raise PaymentError("Token de cartão Mercado Pago inválido.", status_code=400)

    settings = get_settings()
    if settings.mercado_pago_access_token:
        return _post_mp_tokenized_payment(
            access_token=settings.mercado_pago_access_token,
            amount_brl=amount_brl,
            card_token=token_clean,
            payer_email=payer_email.strip().lower(),
            description=description,
            payment_method_id=payment_method_id,
            issuer_id=issuer_id,
            installments=max(1, min(int(installments or 1), 12)),
            payer_doc_type=payer_doc_type,
            payer_doc_number=payer_doc_number,
            external_reference=external_reference,
            idempotency_key=idempotency_key,
        )

    if not settings.allow_sandbox_payments:
        raise PaymentError(
            "Gateway Mercado Pago não configurado e modo sandbox desabilitado.",
            status_code=503,
        )

    mp_payment_id = f"mp_sandbox_tok_{uuid.uuid4().hex[:14]}"
    brand = brand_from_payment_method_id(payment_method_id) if payment_method_id else "Visa"
    lower_tok = token_clean.lower()
    if "reject" in lower_tok or lower_tok.endswith("0000"):
        return {
            "mp_payment_id": mp_payment_id,
            "status": "rejected",
            "status_detail": "cc_rejected_other_reason",
            "card_brand": brand,
            "card_last4": "0000",
            "payment_method": "credit_card",
            "sandbox": True,
        }

    return {
        "mp_payment_id": mp_payment_id,
        "status": "approved",
        "status_detail": "accredited",
        "card_brand": brand,
        "card_last4": token_clean[-4:] if token_clean[-4:].isdigit() else "4242",
        "payment_method": "credit_card",
        "sandbox": True,
    }


def _post_mp_tokenized_payment(
    access_token: str,
    amount_brl: Decimal,
    card_token: str,
    payer_email: str,
    description: str,
    payment_method_id: str | None = None,
    issuer_id: str | None = None,
    installments: int = 1,
    payer_doc_type: str | None = None,
    payer_doc_number: str | None = None,
    external_reference: str | None = None,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    """Create a card payment in Mercado Pago /v1/payments using a client-side Brick token."""
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
        "X-Idempotency-Key": idempotency_key or str(uuid.uuid4()),
    }
    doc_digits = _digits_only(payer_doc_number or "")
    payer_payload: dict[str, Any] = {"email": payer_email}
    if doc_digits:
        inferred_type = (payer_doc_type or ("CNPJ" if len(doc_digits) > 11 else "CPF")).upper()
        payer_payload["identification"] = {"type": inferred_type, "number": doc_digits}

    payment_payload: dict[str, Any] = {
        "transaction_amount": float(amount_brl),
        "token": card_token,
        "description": description[:250],
        "installments": installments,
        "payer": payer_payload,
    }
    if payment_method_id:
        payment_payload["payment_method_id"] = payment_method_id.strip().lower()
    if issuer_id:
        try:
            payment_payload["issuer_id"] = int(issuer_id)
        except (TypeError, ValueError):
            payment_payload["issuer_id"] = str(issuer_id)
    if external_reference:
        payment_payload["external_reference"] = external_reference[:256]
    notif_url = public_webhook_url()
    if notif_url:
        payment_payload["notification_url"] = notif_url

    try:
        with httpx.Client(timeout=15.0) as client:
            pay_resp = client.post(
                f"{MP_API_BASE}/v1/payments",
                headers=headers,
                json=payment_payload,
            )
            if pay_resp.status_code >= 400:
                detail = _extract_mp_error(pay_resp, "Erro ao processar pagamento no Mercado Pago.")
                raise PaymentError(detail, status_code=402 if pay_resp.status_code < 500 else 502)
            data = pay_resp.json()
    except PaymentError:
        raise
    except httpx.TimeoutException as exc:
        raise PaymentError("Tempo esgotado ao comunicar com o Mercado Pago. Tente novamente.", status_code=504) from exc
    except httpx.HTTPError as exc:
        raise PaymentError("Falha de comunicação com o gateway Mercado Pago.", status_code=502) from exc

    card_info = data.get("card") or {}
    pm_id = data.get("payment_method_id") or payment_method_id
    return {
        "mp_payment_id": str(data.get("id", f"mp_{uuid.uuid4().hex[:16]}")),
        "status": normalize_mp_status(data.get("status")),
        "status_detail": str(data.get("status_detail", "")),
        "card_brand": brand_from_payment_method_id(pm_id),
        "card_last4": str(card_info.get("last_four_digits") or "")[:4] or None,
        "payment_method": "credit_card",
        "sandbox": False,
    }


def create_pix_payment(
    amount_brl: Decimal,
    payer_email: str,
    payer_name: str,
    description: str,
    payer_doc_number: str | None = None,
    payer_doc_type: str | None = None,
    external_reference: str | None = None,
    idempotency_key: str | None = None,
    expiration_minutes: int = 30,
) -> dict[str, Any]:
    """Create a Pix payment via Mercado Pago API or deterministic sandbox simulator."""
    if amount_brl <= Decimal("0"):
        raise PaymentError("O valor do pagamento Pix deve ser maior que zero.", status_code=400)

    settings = get_settings()
    expires_dt = datetime.now(timezone.utc) + timedelta(minutes=expiration_minutes)
    expires_iso = expires_dt.strftime("%Y-%m-%dT%H:%M:%S.000Z")

    if settings.mercado_pago_access_token:
        return _post_mp_pix_payment(
            access_token=settings.mercado_pago_access_token,
            amount_brl=amount_brl,
            payer_email=payer_email.strip().lower(),
            payer_name=payer_name.strip(),
            description=description,
            payer_doc_number=payer_doc_number,
            payer_doc_type=payer_doc_type,
            external_reference=external_reference,
            idempotency_key=idempotency_key,
            expires_iso=expires_iso,
        )

    if not settings.allow_sandbox_payments:
        raise PaymentError(
            "Gateway Mercado Pago não configurado e modo sandbox desabilitado.",
            status_code=503,
        )

    mp_payment_id = f"mp_sandbox_pix_{uuid.uuid4().hex[:14]}"
    amount_str = f"{amount_brl:.2f}"
    # Deterministic sandbox EMV-style Copia e Cola string for local testing
    qr_code = (
        f"00020126580014BR.GOV.BCB.PIX0136bclean-sandbox-{mp_payment_id[-12:]}"
        f"52040000530398654{len(amount_str):02d}{amount_str}5802BR"
        f"5913BCLEAN INVEST6009SAO PAULO62070503***6304ABCD"
    )
    return {
        "mp_payment_id": mp_payment_id,
        "status": "pending",
        "status_detail": "pending_waiting_transfer",
        "card_brand": "Pix",
        "card_last4": None,
        "payment_method": "pix",
        "qr_code": qr_code,
        "qr_code_base64": None,
        "ticket_url": None,
        "expires_at": expires_iso,
        "sandbox": True,
    }


def _post_mp_pix_payment(
    access_token: str,
    amount_brl: Decimal,
    payer_email: str,
    payer_name: str,
    description: str,
    payer_doc_number: str | None,
    payer_doc_type: str | None,
    external_reference: str | None,
    idempotency_key: str | None,
    expires_iso: str,
) -> dict[str, Any]:
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
        "X-Idempotency-Key": idempotency_key or str(uuid.uuid4()),
    }
    name_parts = [p for p in (payer_name or "Cliente Bclean").split() if p]
    first_name = name_parts[0] if name_parts else "Cliente"
    last_name = " ".join(name_parts[1:]) if len(name_parts) > 1 else "Bclean"

    doc_digits = _digits_only(payer_doc_number or "")
    payer_payload: dict[str, Any] = {
        "email": payer_email,
        "first_name": first_name[:60],
        "last_name": last_name[:60],
    }
    if doc_digits:
        inferred_type = (payer_doc_type or ("CNPJ" if len(doc_digits) > 11 else "CPF")).upper()
        payer_payload["identification"] = {"type": inferred_type, "number": doc_digits}

    payment_payload: dict[str, Any] = {
        "transaction_amount": float(amount_brl),
        "payment_method_id": "pix",
        "description": description[:250],
        "date_of_expiration": expires_iso,
        "payer": payer_payload,
    }
    if external_reference:
        payment_payload["external_reference"] = external_reference[:256]
    notif_url = public_webhook_url()
    if notif_url:
        payment_payload["notification_url"] = notif_url

    try:
        with httpx.Client(timeout=15.0) as client:
            resp = client.post(
                f"{MP_API_BASE}/v1/payments",
                headers=headers,
                json=payment_payload,
            )
            if resp.status_code >= 400:
                detail = _extract_mp_error(resp, "Não foi possível gerar o pagamento Pix no Mercado Pago.")
                raise PaymentError(detail, status_code=400 if resp.status_code < 500 else 502)
            data = resp.json()
    except PaymentError:
        raise
    except httpx.TimeoutException as exc:
        raise PaymentError("Tempo esgotado ao gerar Pix no Mercado Pago. Tente novamente.", status_code=504) from exc
    except httpx.HTTPError as exc:
        raise PaymentError("Falha de comunicação com o Mercado Pago ao gerar Pix.", status_code=502) from exc

    poi = data.get("point_of_interaction") or {}
    tx_data = poi.get("transaction_data") or {}
    return {
        "mp_payment_id": str(data.get("id", f"mp_pix_{uuid.uuid4().hex[:14]}")),
        "status": normalize_mp_status(data.get("status")),
        "status_detail": str(data.get("status_detail", "")),
        "card_brand": "Pix",
        "card_last4": None,
        "payment_method": "pix",
        "qr_code": tx_data.get("qr_code"),
        "qr_code_base64": tx_data.get("qr_code_base64"),
        "ticket_url": tx_data.get("ticket_url"),
        "expires_at": data.get("date_of_expiration") or expires_iso,
        "sandbox": False,
    }


def fetch_payment(payment_id: str) -> dict[str, Any]:
    """Fetch authoritative payment status from Mercado Pago GET /v1/payments/{id}."""
    settings = get_settings()
    if not settings.mercado_pago_access_token:
        raise PaymentError("MERCADO_PAGO_ACCESS_TOKEN não configurado.", status_code=503)

    clean_id = str(payment_id or "").strip()
    if not clean_id:
        raise PaymentError("ID do pagamento Mercado Pago inválido.", status_code=400)

    headers = {"Authorization": f"Bearer {settings.mercado_pago_access_token}"}
    try:
        with httpx.Client(timeout=15.0) as client:
            resp = client.get(f"{MP_API_BASE}/v1/payments/{clean_id}", headers=headers)
            if resp.status_code >= 400:
                detail = _extract_mp_error(resp, "Não foi possível consultar o pagamento no Mercado Pago.")
                raise PaymentError(detail, status_code=502)
            data = resp.json()
    except PaymentError:
        raise
    except httpx.TimeoutException as exc:
        raise PaymentError("Tempo esgotado ao consultar pagamento no Mercado Pago.", status_code=504) from exc
    except httpx.HTTPError as exc:
        raise PaymentError("Falha de comunicação ao consultar pagamento no Mercado Pago.", status_code=502) from exc

    card_info = data.get("card") or {}
    pm_id = data.get("payment_method_id")
    return {
        "mp_payment_id": str(data.get("id", clean_id)),
        "status": normalize_mp_status(data.get("status")),
        "status_detail": str(data.get("status_detail", "")),
        "transaction_amount": Decimal(str(data.get("transaction_amount", "0"))).quantize(Decimal("0.01")),
        "payment_method_id": pm_id,
        "card_brand": brand_from_payment_method_id(pm_id),
        "card_last4": str(card_info.get("last_four_digits") or "")[:4] or None,
        "external_reference": data.get("external_reference"),
        "metadata": data.get("metadata") or {},
    }


def charge_credit_card(
    amount_brl: Decimal,
    card_number: str,
    card_holder_name: str,
    exp_month: int,
    exp_year: int,
    security_code: str,
    payer_email: str,
    description: str,
    payer_doc_number: str | None = None,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    """Process a credit card charge via deterministic sandbox simulator ONLY.

    In production (when `mercado_pago_access_token` is configured or sandbox is disabled),
    raw card numbers are rejected to maintain PCI-SAQ-A compliance — callers must use
    `charge_tokenized_card` with a token generated by Mercado Pago Card Payment Brick.
    """
    settings = get_settings()
    if settings.mercado_pago_access_token or not settings.allow_sandbox_payments:
        raise PaymentError(
            "Dados brutos de cartão não são aceitos com Mercado Pago ativo. "
            "Utilize o checkout seguro oficial (Card Payment Brick).",
            status_code=400,
        )

    _digits, card_brand, card_last4 = _validate_card_inputs(
        amount_brl=amount_brl,
        card_number=card_number,
        card_holder_name=card_holder_name,
        exp_month=exp_month,
        exp_year=exp_year,
        security_code=security_code,
    )

    # Deterministic Sandbox Mercado Pago simulator:
    # Cards ending in 0000 simulate rejection; all other valid cards approve.
    mp_payment_id = f"mp_sandbox_{uuid.uuid4().hex[:16]}"
    if card_last4 == "0000":
        return {
            "mp_payment_id": mp_payment_id,
            "status": "rejected",
            "status_detail": "cc_rejected_other_reason",
            "card_brand": card_brand,
            "card_last4": card_last4,
            "payment_method": "credit_card",
            "sandbox": True,
        }

    return {
        "mp_payment_id": mp_payment_id,
        "status": "approved",
        "status_detail": "accredited",
        "card_brand": card_brand,
        "card_last4": card_last4,
        "payment_method": "credit_card",
        "sandbox": True,
    }


def _extract_mp_error(response: httpx.Response, fallback: str) -> str:
    try:
        body = response.json()
        if isinstance(body, dict):
            msg = body.get("message") or body.get("error")
            if msg:
                return f"{fallback} ({msg})"
    except Exception:
        pass
    return fallback


def verify_official_webhook_signature(
    x_signature: str | None,
    x_request_id: str | None,
    data_id: str | None,
) -> bool:
    """Verify official Mercado Pago v1 webhook HMAC-SHA256 signature.

    Per Mercado Pago docs, `x-signature` has format `ts=<ts>,v1=<hex>` and the signed
    manifest is `id:<data.id>;request-id:<x-request-id>;ts:<ts>;` (omitting empty fields).
    """
    if not x_signature:
        return False

    settings = get_settings()
    secret = settings.mercado_pago_webhook_secret
    if not secret:
        return False

    ts_val = ""
    v1_val = ""
    for part in x_signature.split(","):
        key, sep, val = part.strip().partition("=")
        if not sep:
            continue
        k = key.strip().lower()
        v = val.strip()
        if k == "ts":
            ts_val = v
        elif k == "v1":
            v1_val = v

    if not ts_val or not v1_val:
        return False

    manifest_parts: list[str] = []
    if data_id:
        manifest_parts.append(f"id:{str(data_id).strip().lower()};")
    if x_request_id:
        manifest_parts.append(f"request-id:{x_request_id.strip()};")
    manifest_parts.append(f"ts:{ts_val};")
    manifest = "".join(manifest_parts)

    expected_hex = hmac.new(
        secret.encode("utf-8"),
        manifest.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(v1_val.lower(), expected_hex.lower())


def verify_webhook_signature(raw_body: bytes, signature_header: str | None) -> bool:
    """Verify legacy/sandbox webhook HMAC-SHA256 signature against raw request body."""
    if not signature_header:
        return False

    settings = get_settings()
    secret = settings.mercado_pago_webhook_secret
    if not secret:
        return False

    header = signature_header.strip()
    if not header:
        return False

    expected_hex = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()

    candidates: list[str] = [header]
    if header.lower().startswith("sha256="):
        candidates.append(header.split("=", 1)[1].strip())
    if "v1=" in header:
        for part in header.split(","):
            key, sep, val = part.strip().partition("=")
            if sep and key.strip().lower() == "v1":
                candidates.append(val.strip())

    for candidate in candidates:
        if hmac.compare_digest(candidate.lower(), expected_hex.lower()):
            return True

    if settings.allow_sandbox_payments and hmac.compare_digest(header, secret):
        return True

    return False

