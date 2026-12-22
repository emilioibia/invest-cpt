"""Data Loss Prevention (DLP) secret detector and redactor for chat messages.

Runs BEFORE persisting chat messages to the database and BEFORE sending text to Gemini.
Automatically extracts Binance and Gemini credentials so they can be vaulted safely,
while replacing every sensitive token in the message with an opaque placeholder.
"""

from dataclasses import dataclass, field
import re


@dataclass
class ExtractedSecret:
    secret_type: str  # gemini_api_key | binance_api_key | binance_api_secret | payment_card
    value: str
    vaultable: bool


@dataclass
class DlpResult:
    sanitized_text: str
    extracted_secrets: list[ExtractedSecret] = field(default_factory=list)

    @property
    def redacted_count(self) -> int:
        return len(self.extracted_secrets)


# Google AI Studio / Gemini API keys always begin with AIza
GEMINI_KEY_RE = re.compile(r"\bAIza[0-9A-Za-z\-_]{30,45}\b")

# Labeled Binance API Secret
LABELED_BINANCE_SECRET_RE = re.compile(
    r"(?i)(?:api[\s_\-]?secret|secret[\s_\-]?key|chave[\s_\-]?secreta|binance[\s_\-]?secret)\s*[:=]\s*([A-Za-z0-9]{32,128})"
)

# Labeled Binance API Key
LABELED_BINANCE_KEY_RE = re.compile(
    r"(?i)(?:api[\s_\-]?key|chave[\s_\-]?api|binance[\s_\-]?key|chave[\s_\-]?binance)\s*[:=]\s*([A-Za-z0-9]{32,128})"
)

# Standalone 64-char alphanumeric string (typical Binance API key / secret)
STANDALONE_64_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9\-_])([A-Za-z0-9]{64})(?![A-Za-z0-9\-_])")

# Credit card candidate (13-19 digits with optional spaces/dashes)
CARD_CANDIDATE_RE = re.compile(r"(?<!\d)((?:\d[ \-]?){13,19})(?!\d)")


def _luhn_valid(digits: str) -> bool:
    if not (13 <= len(digits) <= 19) or not digits.isdigit():
        return False
    total = 0
    reverse = digits[::-1]
    for idx, ch in enumerate(reverse):
        n = int(ch)
        if idx % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


def sanitize_chat_message(text: str, onboarding_hint: str | None = None) -> DlpResult:
    sanitized = text
    extracted: list[ExtractedSecret] = []

    # 1. Gemini API Key
    def _replace_gemini(match: re.Match) -> str:
        val = match.group(0)
        extracted.append(ExtractedSecret(secret_type="gemini_api_key", value=val, vaultable=True))
        return "[CREDENCIAL OCULTADA E GUARDADA NO COFRE: GEMINI_API_KEY]"

    sanitized = GEMINI_KEY_RE.sub(_replace_gemini, sanitized)

    # 2. Labeled Binance API Secret
    def _replace_binance_secret(match: re.Match) -> str:
        val = match.group(1)
        extracted.append(ExtractedSecret(secret_type="binance_api_secret", value=val, vaultable=True))
        full = match.group(0)
        return full.replace(val, "[CREDENCIAL OCULTADA E GUARDADA NO COFRE: BINANCE_API_SECRET]")

    sanitized = LABELED_BINANCE_SECRET_RE.sub(_replace_binance_secret, sanitized)

    # 3. Labeled Binance API Key
    def _replace_binance_key(match: re.Match) -> str:
        val = match.group(1)
        extracted.append(ExtractedSecret(secret_type="binance_api_key", value=val, vaultable=True))
        full = match.group(0)
        return full.replace(val, "[CREDENCIAL OCULTADA E GUARDADA NO COFRE: BINANCE_API_KEY]")

    sanitized = LABELED_BINANCE_KEY_RE.sub(_replace_binance_key, sanitized)

    # 4. Standalone 64-char high-entropy Binance tokens (containing both letters & digits)
    standalone_index = 0

    def _replace_standalone(match: re.Match) -> str:
        nonlocal standalone_index
        val = match.group(1)
        has_alpha = any(c.isalpha() for c in val)
        has_digit = any(c.isdigit() for c in val)
        if not (has_alpha and has_digit):
            return val
        already_has_key = any(s.secret_type == "binance_api_key" for s in extracted)
        if already_has_key or standalone_index >= 1 or onboarding_hint == "expect_binance_secret":
            stype = "binance_api_secret"
            label = "BINANCE_API_SECRET"
        else:
            stype = "binance_api_key"
            label = "BINANCE_API_KEY"
        standalone_index += 1
        extracted.append(ExtractedSecret(secret_type=stype, value=val, vaultable=True))
        return f"[CREDENCIAL OCULTADA E GUARDADA NO COFRE: {label}]"

    sanitized = STANDALONE_64_TOKEN_RE.sub(_replace_standalone, sanitized)

    # 5. Credit cards (never store in chat history or vault via chat)
    def _replace_card(match: re.Match) -> str:
        raw = match.group(1)
        digits = re.sub(r"[\s\-]", "", raw)
        if _luhn_valid(digits):
            extracted.append(ExtractedSecret(secret_type="payment_card", value=digits[-4:], vaultable=False))
            return f"[CARTAO OCULTADO ••••{digits[-4:]}]"
        return raw

    sanitized = CARD_CANDIDATE_RE.sub(_replace_card, sanitized)

    return DlpResult(sanitized_text=sanitized, extracted_secrets=extracted)
