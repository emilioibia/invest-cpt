"""Mercado Pago credit card processing and webhook signature verification.

Security guarantees:
- Full credit card numbers (PAN) and security codes (CVV) are NEVER persisted,
  logged, or returned in responses.
- Only card brand and last 4 digits are returned for display and reconciliation.
- When `mercado_pago_access_token` is unset and `allow_sandbox_payments` is True,
  a deterministic sandbox simulator handles charges locally.
"""

from datetime import datetime, timezone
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


class PaymentError(Exception):
    """Raised when card validation or payment gateway communication fails."""

    def __init__(self, detail: str, status_code: int = 400):
        super().__init__(detail)
        self.detail = detail
        self.status_code = status_code


def _digits_only(value: str) -> str:
    return _NON_DIGIT_RE.sub("", value or "")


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
    """Process a credit card charge via Mercado Pago API or deterministic sandbox."""
    digits, card_brand, card_last4 = _validate_card_inputs(
        amount_brl=amount_brl,
        card_number=card_number,
        card_holder_name=card_holder_name,
        exp_month=exp_month,
        exp_year=exp_year,
        security_code=security_code,
    )
    cvv = _digits_only(security_code)
    settings = get_settings()

    if settings.mercado_pago_access_token:
        return _charge_via_mercado_pago_api(
            access_token=settings.mercado_pago_access_token,
            public_key=settings.mercado_pago_public_key,
            amount_brl=amount_brl,
            card_digits=digits,
            card_holder_name=card_holder_name.strip(),
            exp_month=exp_month,
            exp_year=exp_year,
            security_code=cvv,
            payer_email=payer_email.strip().lower(),
            description=description,
            card_brand=card_brand,
            card_last4=card_last4,
            payer_doc_number=payer_doc_number,
            idempotency_key=idempotency_key,
        )

    if not settings.allow_sandbox_payments:
        raise PaymentError(
            "Gateway Mercado Pago não configurado e modo sandbox desabilitado.",
            status_code=503,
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
            "sandbox": True,
        }

    return {
        "mp_payment_id": mp_payment_id,
        "status": "approved",
        "status_detail": "accredited",
        "card_brand": card_brand,
        "card_last4": card_last4,
        "sandbox": True,
    }


def _charge_via_mercado_pago_api(
    access_token: str,
    public_key: str,
    amount_brl: Decimal,
    card_digits: str,
    card_holder_name: str,
    exp_month: int,
    exp_year: int,
    security_code: str,
    payer_email: str,
    description: str,
    card_brand: str,
    card_last4: str,
    payer_doc_number: str | None = None,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    """Tokenize card and create payment via Mercado Pago REST API."""
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
    }
    doc_digits = _digits_only(payer_doc_number or "")
    cardholder_payload: dict[str, Any] = {"name": card_holder_name}
    if doc_digits:
        cardholder_payload["identification"] = {
            "type": "CNPJ" if len(doc_digits) > 11 else "CPF",
            "number": doc_digits,
        }

    token_payload = {
        "card_number": card_digits,
        "security_code": security_code,
        "expiration_month": exp_month,
        "expiration_year": exp_year,
        "cardholder": cardholder_payload,
    }

    token_params = {"public_key": public_key} if public_key else None
    idem_key = idempotency_key or str(uuid.uuid4())

    try:
        with httpx.Client(timeout=15.0) as client:
            tok_resp = client.post(
                f"{MP_API_BASE}/v1/card_tokens",
                headers=headers,
                params=token_params,
                json=token_payload,
            )
            if tok_resp.status_code >= 400:
                detail = _extract_mp_error(tok_resp, "Não foi possível tokenizar o cartão no Mercado Pago.")
                raise PaymentError(detail, status_code=400)

            card_token = tok_resp.json().get("id")
            if not card_token:
                raise PaymentError("Resposta inválida ao tokenizar cartão no Mercado Pago.", status_code=502)

            payer_payload: dict[str, Any] = {"email": payer_email}
            if doc_digits:
                payer_payload["identification"] = {
                    "type": "CNPJ" if len(doc_digits) > 11 else "CPF",
                    "number": doc_digits,
                }

            payment_payload: dict[str, Any] = {
                "transaction_amount": float(amount_brl),
                "token": card_token,
                "description": description,
                "installments": 1,
                "payer": payer_payload,
            }
            pm_id = _MP_PAYMENT_METHOD_MAP.get(card_brand)
            if pm_id:
                payment_payload["payment_method_id"] = pm_id

            pay_resp = client.post(
                f"{MP_API_BASE}/v1/payments",
                headers={**headers, "X-Idempotency-Key": idem_key},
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

    raw_status = str(data.get("status", "pending")).lower()
    normalized_status = raw_status if raw_status in {"approved", "pending", "rejected", "refunded"} else "pending"
    return {
        "mp_payment_id": str(data.get("id", f"mp_{uuid.uuid4().hex[:16]}")),
        "status": normalized_status,
        "status_detail": str(data.get("status_detail", "")),
        "card_brand": card_brand,
        "card_last4": card_last4,
        "sandbox": False,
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


def verify_webhook_signature(raw_body: bytes, signature_header: str | None) -> bool:
    """Verify Mercado Pago webhook HMAC-SHA256 signature against configured secret."""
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

    # Accept bare hex digest, "sha256=<hex>", or Mercado Pago "ts=...,v1=<hex>"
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

    # Sandbox convenience: only accept if sandbox mode is explicitly enabled AND
    # the exact configured sandbox webhook secret was supplied.
    if settings.allow_sandbox_payments and hmac.compare_digest(header, secret):
        return True

    return False
