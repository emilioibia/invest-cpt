"""Conversational AI Orchestrator for Clean B Invest.

Enforces strict security and FinOps guarantees on every turn:
1. DLP runs FIRST before any database persistence or LLM call.
2. Vaultable credentials pasted in chat are immediately encrypted in VaultSecret and audited.
3. Plaintext secrets NEVER touch chat_messages or Gemini.
4. LLM access & credit gating enforces platform credit balance and BYOK Gemini key isolation.
5. Deterministic intent & tool routing never executes trades autonomously — only creates
   explicit trade proposals requiring human approval.
"""

from dataclasses import asdict, is_dataclass
from decimal import Decimal, InvalidOperation
import inspect
import json
import logging
import re
from typing import Any
import unicodedata

from sqlalchemy.orm import Session

from app.ai.credits import debit_llm_usage, get_credit_balance
from app.ai.prompts import SYSTEM_PROMPT, match_didactic_topic
from app.config import get_settings
from app.core.audit import record_audit
from app.core.dlp import sanitize_chat_message
from app.core.vault import get_user_secret, list_user_secrets_metadata, store_user_secret
from app.models import ChatMessage, ChatSession, LlmCreditLedger, Subscription, User, utcnow

logger = logging.getLogger(__name__)

# Stopwords excluded when parsing crypto ticker symbols from Portuguese buy requests
_SYMBOL_STOPWORDS = {
    "COMPRAR",
    "COMPRA",
    "ENTRAR",
    "ENTRADA",
    "MONTAR",
    "ABRIR",
    "PROPOSTA",
    "ORDEM",
    "POSICAO",
    "CESTA",
    "MOEDA",
    "ATIVO",
    "CRIPTO",
    "USDT",
    "USD",
    "BRL",
    "REAIS",
    "REAL",
    "DOLARES",
    "DOLAR",
    "DE",
    "EM",
    "COM",
    "PARA",
    "PRA",
    "POR",
    "NO",
    "NA",
    "OS",
    "AS",
    "UM",
    "UMA",
    "QUERO",
    "GOSTARIA",
    "PODE",
    "FAVOR",
    "OCO",
    "SPOT",
    "BINANCE",
}


def serialize_chat_message(msg: ChatMessage) -> dict[str, Any]:
    """Serialize a ChatMessage ORM instance into a clean API dictionary."""
    card_payload = None
    if msg.card_payload_json:
        try:
            card_payload = json.loads(msg.card_payload_json)
        except json.JSONDecodeError:
            card_payload = None
    return {
        "id": msg.id,
        "session_id": msg.session_id,
        "role": msg.role,
        "content": msg.content,
        "redacted_secrets_count": msg.redacted_secrets_count,
        "card_type": msg.card_type,
        "card_payload": card_payload,
        "tokens_used": msg.tokens_used,
        "cost_brl": str(msg.cost_brl),
        "created_at": msg.created_at.isoformat() if msg.created_at else None,
    }


def _normalize(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text.lower())
    no_accents = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", no_accents).strip()


def _to_jsonable(obj: Any) -> Any:
    """Convert ORM models, Pydantic models, dataclasses, and Decimals to plain dicts/primitives."""
    if obj is None or isinstance(obj, (str, int, float, bool)):
        return obj
    if isinstance(obj, Decimal):
        return str(obj)
    if isinstance(obj, dict):
        return {str(k): _to_jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_to_jsonable(item) for item in obj]
    if hasattr(obj, "model_dump"):
        return _to_jsonable(obj.model_dump())
    if is_dataclass(obj) and not isinstance(obj, type):
        return _to_jsonable(asdict(obj))
    if hasattr(obj, "isoformat"):
        return obj.isoformat()
    if hasattr(obj, "__dict__"):
        return {
            k: _to_jsonable(v)
            for k, v in vars(obj).items()
            if not k.startswith("_")
        }
    return str(obj)


def _estimate_tokens(text: str) -> int:
    return max(12, len(text) // 4 + 1)


def _call_gemini(
    api_key: str,
    model_name: str,
    history: list[ChatMessage],
    user_message: str,
) -> tuple[str, int, int]:
    """Call Google Gemini via google-genai SDK using ONLY sanitized history and prompt."""
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=api_key)

    contents: list[types.Content] = []
    for item in history[-10:]:
        role = "model" if item.role == "assistant" else "user"
        contents.append(
            types.Content(
                role=role,
                parts=[types.Part.from_text(text=item.content)],
            )
        )
    contents.append(
        types.Content(
            role="user",
            parts=[types.Part.from_text(text=user_message)],
        )
    )

    response = client.models.generate_content(
        model=model_name,
        contents=contents,
        config=types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            temperature=0.4,
            max_output_tokens=900,
        ),
    )

    reply_text = (getattr(response, "text", None) or "").strip()
    if not reply_text:
        raise ValueError("Empty response from Gemini.")

    usage = getattr(response, "usage_metadata", None)
    tokens_in = int(getattr(usage, "prompt_token_count", 0) or 0)
    tokens_out = int(getattr(usage, "candidates_token_count", 0) or 0)
    if tokens_in <= 0:
        tokens_in = _estimate_tokens(SYSTEM_PROMPT) + _estimate_tokens(user_message)
    if tokens_out <= 0:
        tokens_out = _estimate_tokens(reply_text)

    return reply_text, tokens_in, tokens_out


def _parse_buy_intent(raw_sanitized: str) -> tuple[str, Decimal] | None:
    """Detect explicit buy/entry intent and extract (symbol, quote_order_qty_usdt)."""
    norm = _normalize(raw_sanitized)
    buy_triggers = (
        "comprar",
        "compra de",
        "entrar em",
        "montar entrada",
        "abrir posicao",
        "abrir cesta",
        "proposta de compra",
        "quero comprar",
    )
    if not any(trigger in norm for trigger in buy_triggers):
        return None
    # Avoid triggering on didactic questions like "o que e comprar..."
    if norm.startswith(("o que e", "como funciona")):
        return None

    # Extract USDT amount if provided (e.g. "50 usdt", "com 25", "100,50", "de 75")
    amount = Decimal("50.00")
    amount_match = re.search(
        r"(?:com|de|por|valor)?\s*(\d+(?:[.,]\d{1,2})?)\s*(?:usdt|usd|dolares|dolar|reais)?",
        norm,
    )
    if amount_match:
        try:
            candidate_amt = Decimal(amount_match.group(1).replace(",", "."))
            if candidate_amt >= Decimal("5"):
                amount = candidate_amt.quantize(Decimal("0.01"))
        except InvalidOperation:
            pass

    # Look for ticker token in original sanitized text (preserve uppercase cues if any)
    tokens = re.findall(r"\b[A-Za-z]{2,12}\b", raw_sanitized)
    chosen_symbol: str | None = None

    # Prefer explicit *USDT pair first
    for tok in tokens:
        up = tok.upper()
        if up.endswith("USDT") and len(up) > 4:
            chosen_symbol = up
            break

    # Next prefer uppercase ticker tokens that are not stopwords (e.g. AERO, RAY, SOL, BTC)
    if not chosen_symbol:
        for tok in tokens:
            up = tok.upper()
            if tok.isupper() and up not in _SYMBOL_STOPWORDS and 2 <= len(up) <= 10:
                chosen_symbol = f"{up}USDT"
                break

    # Fallback: token right after "de" or "em" (e.g. "entrar em sol", "comprar 50 usdt de aero")
    if not chosen_symbol:
        after_prep = re.findall(r"\b(?:de|em|na|no)\s+([a-zA-Z]{2,10})\b", norm)
        for cand in reversed(after_prep):
            up = cand.upper()
            if up not in _SYMBOL_STOPWORDS:
                chosen_symbol = up if up.endswith("USDT") else f"{up}USDT"
                break

    if not chosen_symbol:
        return None

    return chosen_symbol, amount


def _is_scanner_intent(norm: str) -> bool:
    scanner_phrases = (
        "varrer mercado",
        "varrer o mercado",
        "varredura",
        "oportunidades",
        "analisar moedas",
        "analise o mercado",
        "analisar mercado",
        "top moedas",
        "melhores moedas",
        "scanner",
        "escanear",
        "buscar moedas",
        "quais moedas",
    )
    return any(p in norm for p in scanner_phrases)


def _is_portfolio_intent(norm: str) -> bool:
    if any(p in norm for p in ("o que e", "o que sao", "como funciona", "como funcionam", "me explica")):
        return False
    portfolio_phrases = (
        "meu saldo",
        "ver saldo",
        "saldo",
        "minhas cestas",
        "minhas posicoes",
        "posicoes abertas",
        "posicoes",
        "minha carteira",
        "carteira",
        "portfolio",
        "meus ativos",
        "minhas ordens",
    )
    return any(p in norm for p in portfolio_phrases)


def _detect_vault_config_intent(norm: str) -> str | None:
    """Return 'binance' or 'gemini_api_key' if user asks how/where to configure API keys."""
    if any(
        p in norm
        for p in (
            "configurar gemini",
            "conectar gemini",
            "chave gemini",
            "api gemini",
            "api key gemini",
            "usar byok",
            "ativar byok",
            "modo byok",
            "google ai studio",
            "minha propria chave",
        )
    ):
        return "gemini_api_key"
    if any(
        p in norm
        for p in (
            "configurar binance",
            "conectar binance",
            "conectar na binance",
            "configurar api",
            "conectar api",
            "chave da binance",
            "chave binance",
            "api da binance",
            "api key binance",
            "como criar api",
            "cofre seguro",
        )
    ):
        return "binance"
    return None


def _invoke_scanner(limit: int = 5) -> list[dict[str, Any]]:
    """Lazily call app.trading.scanner.scan_market_candidates and normalize output."""
    try:
        from app.trading.scanner import scan_market_candidates
    except ImportError:
        logger.warning("app.trading.scanner is not available yet.")
        return []

    sig = inspect.signature(scan_market_candidates)
    kwargs: dict[str, Any] = {}
    if "limit" in sig.parameters:
        kwargs["limit"] = limit
    elif "top_n" in sig.parameters:
        kwargs["top_n"] = limit

    raw = scan_market_candidates(**kwargs)
    if isinstance(raw, dict) and "candidates" in raw:
        raw = raw["candidates"]
    normalized = _to_jsonable(raw)
    if isinstance(normalized, list):
        return normalized[:limit]
    return []


def _invoke_create_trade_proposal(
    db: Session,
    user: User,
    symbol: str,
    quote_order_qty: Decimal,
    session_id: str,
) -> dict[str, Any] | None:
    """Lazily call app.trading.service.create_trade_proposal and build trade_proposal card payload."""
    try:
        from app.trading.service import create_trade_proposal
    except ImportError:
        logger.warning("app.trading.service is not available yet.")
        return None

    sig = inspect.signature(create_trade_proposal)
    kwargs: dict[str, Any] = {}
    for pname in sig.parameters:
        if pname == "db":
            kwargs["db"] = db
        elif pname == "user":
            kwargs["user"] = user
        elif pname == "user_id":
            kwargs["user_id"] = user.id
        elif pname == "symbol":
            kwargs["symbol"] = symbol
        elif pname in ("quote_order_qty", "quote_qty", "amount_usdt"):
            kwargs[pname] = quote_order_qty
        elif pname == "session_id":
            kwargs["session_id"] = session_id

    result = create_trade_proposal(**kwargs)
    data = _to_jsonable(result)
    if not isinstance(data, dict):
        return None

    # Normalize required OCO fields cleanly whether returned inside oco_preview, top-level, or derived
    oco_preview = data.get("oco_preview") if isinstance(data.get("oco_preview"), dict) else {}
    est_price = Decimal(str(data.get("estimated_price") or "0"))
    tp_pct = Decimal(str(data.get("take_profit_pct") or "0.10"))
    sl_pct = Decimal(str(data.get("stop_loss_pct") or "0.05"))
    sl_offset_pct = Decimal(str(data.get("stop_limit_offset_pct") or "0.005"))

    take_profit_price = oco_preview.get("take_profit_price") or data.get("take_profit_price")
    if take_profit_price is None and est_price > 0:
        take_profit_price = str((est_price * (Decimal("1") + tp_pct)).quantize(Decimal("0.000001")))

    stop_trigger_price = oco_preview.get("stop_trigger_price") or data.get("stop_trigger_price")
    if stop_trigger_price is None and est_price > 0:
        stop_trigger_price = str((est_price * (Decimal("1") - sl_pct)).quantize(Decimal("0.000001")))

    stop_limit_price = oco_preview.get("stop_limit_price") or data.get("stop_limit_price")
    if stop_limit_price is None and stop_trigger_price is not None:
        st_dec = Decimal(str(stop_trigger_price))
        stop_limit_price = str((st_dec * (Decimal("1") - sl_offset_pct)).quantize(Decimal("0.000001")))

    return {
        "proposal_id": data.get("proposal_id") or data.get("id"),
        "approval_token": data.get("approval_token"),
        "symbol": data.get("symbol") or symbol,
        "quote_order_qty": str(data.get("quote_order_qty") or quote_order_qty),
        "estimated_price": str(est_price),
        "estimated_quantity": str(data.get("estimated_quantity")) if data.get("estimated_quantity") is not None else None,
        "take_profit_price": str(take_profit_price) if take_profit_price is not None else None,
        "stop_trigger_price": str(stop_trigger_price) if stop_trigger_price is not None else None,
        "stop_limit_price": str(stop_limit_price) if stop_limit_price is not None else None,
        "take_profit_pct": str(tp_pct),
        "stop_loss_pct": str(sl_pct),
        "trading_mode": data.get("trading_mode") or user.trading_mode,
        "expires_at": data.get("expires_at"),
    }


def _invoke_portfolio_snapshot(db: Session, user: User) -> dict[str, Any] | None:
    """Lazily call app.trading.service.get_portfolio_snapshot and normalize output."""
    try:
        from app.trading.service import get_portfolio_snapshot
    except ImportError:
        logger.warning("app.trading.service is not available yet.")
        return None

    sig = inspect.signature(get_portfolio_snapshot)
    kwargs: dict[str, Any] = {}
    if "db" in sig.parameters:
        kwargs["db"] = db
    if "user" in sig.parameters:
        kwargs["user"] = user
    elif "user_id" in sig.parameters:
        kwargs["user_id"] = user.id

    raw = get_portfolio_snapshot(**kwargs)
    normalized = _to_jsonable(raw)
    return normalized if isinstance(normalized, dict) else {"snapshot": normalized}


def _advance_onboarding_step(db: Session, user: User, captured_types: list[str]) -> None:
    """Advance user's onboarding_step automatically when credentials are captured."""
    stored_types = {item["secret_type"] for item in list_user_secrets_metadata(db, user.id)}
    has_binance_key = "binance_api_key" in stored_types
    has_binance_secret = "binance_api_secret" in stored_types
    has_gemini = "gemini_api_key" in stored_types

    new_step = user.onboarding_step
    if has_binance_key and not has_binance_secret:
        if user.onboarding_step in ("welcome", "binance_account"):
            new_step = "binance_api"
    elif has_binance_key and has_binance_secret:
        if has_gemini:
            new_step = "ready"
        elif user.onboarding_step in ("welcome", "binance_account", "binance_api"):
            new_step = "llm_choice"

    if "gemini_api_key" in captured_types:
        if has_binance_key and has_binance_secret:
            new_step = "ready"
        elif user.onboarding_step in ("llm_choice", "binance_api"):
            new_step = "ready"

    if new_step != user.onboarding_step:
        user.onboarding_step = new_step
        db.commit()
        db.refresh(user)


def _build_secret_capture_response(
    db: Session,
    user: User,
    captured_vault_types: list[str],
    detected_card: bool,
) -> tuple[str, str | None, dict[str, Any] | None]:
    """Build immediate Portuguese security confirmation after DLP interception."""
    stored_types = {item["secret_type"] for item in list_user_secrets_metadata(db, user.id)}
    lines: list[str] = []
    card_type: str | None = None
    card_payload: dict[str, Any] | None = None

    if detected_card:
        lines.append(
            "🛡️ **Proteção de Dados (DLP) acionada:** detectei um número de cartão de crédito na sua mensagem e o **ocultei imediatamente do histórico**. "
            "Por segurança, **nunca** coletamos dados de cartão pelo chat — use sempre a tela segura de **Planos e Créditos** para assinar ou recarregar."
        )

    if captured_vault_types:
        labels = {
            "binance_api_key": "API Key da Binance",
            "binance_api_secret": "API Secret da Binance",
            "gemini_api_key": "API Key do Google Gemini",
        }
        names = ", ".join(labels.get(t, t) for t in dict.fromkeys(captured_vault_types))
        lines.append(
            f"🔐 **Credencial protegida automaticamente!** Sua **{names}** foi ocultada do histórico do chat pelo filtro DLP "
            "e salva com criptografia **AES-256-GCM** exclusiva da sua conta no **Cofre Seguro**."
        )

        has_b_key = "binance_api_key" in stored_types
        has_b_sec = "binance_api_secret" in stored_types
        has_gemini = "gemini_api_key" in stored_types

        if has_b_key and not has_b_sec:
            lines.append(
                "\n**Próximo passo:** falta apenas salvar sua **API Secret da Binance** (lembre-se: permissão apenas Spot, **sem saque**). "
                "Use o cartão seguro abaixo ou cole aqui que o DLP protege automaticamente."
            )
            card_type = "vault_input"
            card_payload = {
                "target": "binance_api_secret",
                "title": "Conectar API Secret da Binance",
                "description": "Cole sua API Secret Spot (sem permissão de saque) para finalizar a conexão com a Binance.",
                "fields": ["binance_api_secret"],
            }
        elif has_b_sec and not has_b_key:
            lines.append(
                "\n**Próximo passo:** falta apenas salvar sua **API Key da Binance** para completar o par de credenciais."
            )
            card_type = "vault_input"
            card_payload = {
                "target": "binance_api_key",
                "title": "Conectar API Key da Binance",
                "description": "Informe sua API Key Spot da Binance para concluir a integração.",
                "fields": ["binance_api_key"],
            }
        elif has_b_key and has_b_sec and not has_gemini:
            lines.append(
                "\n✅ **Conexão Binance completa no Cofre!** Agora você pode escolher como prefere usar a IA:\n"
                "1. **Créditos da Plataforma:** no seu 1º plano, **50% do valor volta em créditos de IA**.\n"
                "2. **BYOK Gemini:** conectar sua própria chave do Google AI Studio sem gastar créditos da plataforma.\n\n"
                "Você também já pode me pedir para **varrer o mercado** e testar no Simulador (Paper Trading)!"
            )
        elif has_gemini and not (has_b_key and has_b_sec):
            lines.append(
                "\n✨ Sua chave do **Google Gemini** está segura no Cofre e pronta para o modo **BYOK**! "
                "Se quiser operar na Binance Spot depois, basta conectar sua API Key Spot (sem saque) — ou comece agora mesmo testando no Simulador dizendo **\"varrer mercado\"**."
            )
        else:
            lines.append(
                "\n🚀 **Tudo pronto!** Suas credenciais estão protegidas no Cofre. "
                "Diga **\"varrer mercado\"** para encontrarmos oportunidades com os 5 filtros técnicos ou pergunte qualquer conceito como **\"O que é ordem OCO?\"**."
            )

    return "\n".join(lines), card_type, card_payload


def _build_fallback_assistant_reply(
    user: User,
    stored_types: set[str],
    sanitized_text: str,
) -> str:
    """Smart, context-aware Brazilian Portuguese fallback when Gemini is offline/unconfigured."""
    norm = _normalize(sanitized_text)
    has_binance = {"binance_api_key", "binance_api_secret"}.issubset(stored_types)

    if any(w in norm for w in ("oi", "ola", "bom dia", "boa tarde", "boa noite", "tudo bem", "ajuda", "comecar")):
        mode_label = {
            "paper": "Simulador (Paper Trading)",
            "testnet": "Binance Testnet",
            "live": "Binance Spot Real",
        }.get(user.trading_mode, user.trading_mode)

        status_line = (
            "✅ Sua API Spot da Binance já está protegida no Cofre Seguro."
            if has_binance
            else "🔐 Você ainda pode conectar sua API Spot da Binance (sem saque) quando quiser — ou testar tudo agora no Simulador com 1.000 USDT virtuais!"
        )
        return (
            f"Olá, **{user.full_name.split()[0]}**! Sou o assistente da **Clean B Invest**.\n\n"
            f"Seu modo atual é **{mode_label}** e **nenhuma ordem é executada sem a sua aprovação explícita**.\n"
            f"{status_line}\n\n"
            "Veja o que posso fazer por você agora:\n"
            "• **\"Varrer mercado\"** — aplicar nossos 5 filtros técnicos (liquidez, spread, RSI, RVOL e ATR).\n"
            "• **\"Montar entrada em SOL com 50 USDT\"** — preparar uma proposta com trava OCO 2:1 (+10% / -5%) para você revisar.\n"
            "• **\"Ver minhas cestas\"** — acompanhar seu saldo e posições abertas.\n"
            "• **\"O que é ordem OCO?\"** (ou RSI, Spread, RVOL, ATR, BNB) — explicações didáticas sem jargão."
        )

    return (
        "Entendi sua mensagem! Aqui na **Clean B Invest**, posso te ajudar de forma prática e transparente:\n\n"
        "• Digite **\"varrer mercado\"** para buscar as melhores oportunidades filtradas agora.\n"
        "• Digite **\"comprar 50 USDT de SOL\"** (ou outro ativo) para montar uma **proposta de entrada com trava OCO (+10% / -5%)** — nada é executado sem seu clique de aprovação.\n"
        "• Digite **\"ver saldo\"** para conferir suas cestas e posições.\n"
        "• Pergunte qualquer termo técnico (ex.: **\"O que é RSI?\"**, **\"Como funciona OCO?\"**, **\"Para que serve BNB?\"**) para uma explicação passo a passo.\n"
        "• Se quiser configurar suas credenciais, digite **\"configurar Binance\"** ou **\"configurar Gemini\"**."
    )


def build_welcome_message_for_user(db: Session, user: User) -> tuple[str, str | None, dict[str, Any] | None]:
    """Generate a tailored welcome message and onboarding card for a new chat session."""
    stored_types = {item["secret_type"] for item in list_user_secrets_metadata(db, user.id)}
    has_binance = {"binance_api_key", "binance_api_secret"}.issubset(stored_types)
    first_name = user.full_name.split()[0] if user.full_name else "investidor"

    if not has_binance:
        content = (
            f"Bem-vindo(a) à **Clean B Invest**, {first_name}! 👋\n\n"
            "Vou te guiar passo a passo com total transparência e segurança:\n"
            "1. **Conta na Binance** com 2FA ativo.\n"
            "2. **API Key Spot (sem permissão de saque)** salva no nosso **Cofre Seguro** (AES-256-GCM).\n"
            "3. **Motor de IA à sua escolha:** Créditos da Plataforma (**50% do 1º plano vira bônus de IA**) ou **BYOK Gemini**.\n"
            "4. **Operações assistidas 2:1 (OCO +10% / -5%):** você sempre revisa e aprova cada ordem antes de executar.\n\n"
            "Você já tem **1.000 USDT virtuais no Simulador (Paper Trading)** para testar sem risco, ou pode conectar sua API Spot da Binance agora no cartão abaixo:"
        )
        card_payload = {
            "target": "binance",
            "title": "Conectar API Spot da Binance (sem saque)",
            "description": "Crie na Binance habilitando apenas Leitura + Spot Trading. Nunca habilite saques.",
            "fields": ["binance_api_key", "binance_api_secret"],
        }
        return content, "vault_input", card_payload

    if user.onboarding_step == "llm_choice":
        content = (
            f"Olá, {first_name}! Sua API Spot da Binance já está protegida no Cofre Seguro. 🔐\n\n"
            "Agora escolha como prefere usar a IA:\n"
            "• **Créditos da Plataforma:** ao assinar seu 1º plano, **50% do valor** é creditado imediatamente para conversar comigo.\n"
            "• **BYOK (Google Gemini próprio):** conecte sua chave do Google AI Studio no Cofre para usar sem consumir créditos da plataforma.\n\n"
            "Se quiser testar agora, peça **\"varrer mercado\"** ou pergunte **\"O que é ordem OCO?\"**!"
        )
        return content, None, None

    content = (
        f"Olá de volta, {first_name}! Tudo pronto por aqui (modo atual: **{user.trading_mode.upper()}**). 🚀\n\n"
        "Como posso ajudar hoje? Você pode pedir para **\"varrer mercado\"**, conferir **\"minhas cestas\"**, "
        "**\"montar entrada em SOL com 50 USDT\"** ou tirar dúvidas didáticas sobre RSI, OCO, Spread, RVOL, ATR e BNB."
    )
    return content, None, None


def handle_chat_turn(
    db: Session,
    user: User,
    session: ChatSession,
    raw_content: str,
    ip_address: str | None = None,
) -> dict[str, Any]:
    """Execute one full conversational AI turn with DLP, Vaulting, FinOps gating, and tool routing."""
    settings = get_settings()

    # 1. DLP FIRST — before any DB write or LLM invocation
    existing_types = {item["secret_type"] for item in list_user_secrets_metadata(db, user.id)}
    onboarding_hint = (
        "expect_binance_secret"
        if ("binance_api_key" in existing_types and "binance_api_secret" not in existing_types)
        else None
    )
    dlp_result = sanitize_chat_message(raw_content, onboarding_hint=onboarding_hint)

    # 2. Immediately vault any vaultable secrets and record audit events
    captured_vault_types: list[str] = []
    detected_card = False
    for extracted in dlp_result.extracted_secrets:
        if extracted.vaultable:
            perms: dict[str, Any] = {}
            if extracted.secret_type in ("binance_api_key", "binance_api_secret"):
                perms = {"spot_trading": True, "withdraw_blocked": True}
            elif extracted.secret_type == "gemini_api_key":
                perms = {"provider": "google_ai_studio"}

            record = store_user_secret(
                db=db,
                user_id=user.id,
                secret_type=extracted.secret_type,
                plaintext=extracted.value,
                permissions=perms,
                is_valid=True,
            )
            record_audit(
                db=db,
                action="vault.secret_captured_from_chat",
                resource_type="vault_secret",
                user_id=user.id,
                actor_role=user.role,
                resource_id=extracted.secret_type,
                ip_address=ip_address,
                metadata={
                    "secret_type": extracted.secret_type,
                    "masked_preview": record.masked_preview,
                    "session_id": session.id,
                },
            )
            captured_vault_types.append(extracted.secret_type)
        elif extracted.secret_type == "payment_card":
            detected_card = True
            record_audit(
                db=db,
                action="dlp.payment_card_redacted",
                resource_type="chat_message",
                user_id=user.id,
                actor_role=user.role,
                resource_id=session.id,
                ip_address=ip_address,
                metadata={"last4": extracted.value},
            )

    if captured_vault_types:
        _advance_onboarding_step(db, user, captured_vault_types)

    # 3. Persist ONLY sanitized_text in chat_messages (plaintext secrets NEVER touch DB or Gemini)
    user_msg = ChatMessage(
        session_id=session.id,
        user_id=user.id,
        role="user",
        content=dlp_result.sanitized_text,
        redacted_secrets_count=dlp_result.redacted_count,
    )
    db.add(user_msg)
    session.updated_at = utcnow()
    if session.title == "Nova conversa" and not captured_vault_types and not detected_card:
        clean_title = dlp_result.sanitized_text.strip().replace("\n", " ")[:60]
        if clean_title:
            session.title = clean_title
    db.commit()
    db.refresh(user_msg)

    def _finish_turn(
        reply_text: str,
        card_type: str | None = None,
        card_payload: dict[str, Any] | None = None,
        tokens_input: int = 0,
        tokens_output: int = 0,
        billable: bool = False,
        model_name: str = "cleanb-orchestrator",
        intent_label: str = "chat",
    ) -> dict[str, Any]:
        if billable and user.llm_mode == "platform_credits":
            cost_brl, balance_after = debit_llm_usage(
                db=db,
                user_id=user.id,
                tokens_input=tokens_input,
                tokens_output=tokens_output,
                model_name=model_name,
                description=f"Chat IA ({intent_label})",
            )
        else:
            cost_brl = Decimal("0.00")
            balance_after = get_credit_balance(db, user.id)

        assistant_msg = ChatMessage(
            session_id=session.id,
            user_id=user.id,
            role="assistant",
            content=reply_text,
            redacted_secrets_count=0,
            card_type=card_type,
            card_payload_json=(
                json.dumps(card_payload, ensure_ascii=False, default=str)
                if card_payload is not None
                else None
            ),
            tokens_used=max(0, tokens_input + tokens_output),
            cost_brl=cost_brl,
        )
        db.add(assistant_msg)
        session.updated_at = utcnow()
        db.commit()
        db.refresh(assistant_msg)

        return {
            "user_message": serialize_chat_message(user_msg),
            "assistant_message": serialize_chat_message(assistant_msg),
            "llm_credit_balance_brl": str(balance_after),
            "redacted_secrets_count": dlp_result.redacted_count,
            "onboarding_step": user.onboarding_step,
        }

    # Immediate zero-cost response if secrets or card were intercepted by DLP
    if captured_vault_types or detected_card:
        reply_text, card_type, card_payload = _build_secret_capture_response(
            db=db,
            user=user,
            captured_vault_types=captured_vault_types,
            detected_card=detected_card,
        )
        return _finish_turn(
            reply_text=reply_text,
            card_type=card_type,
            card_payload=card_payload,
            tokens_input=0,
            tokens_output=0,
            billable=False,
            intent_label="dlp_vault_capture",
        )

    # 4. LLM Access & Credits Gate
    active_gemini_key: str | None = None
    bill_platform_credits = False

    if user.llm_mode == "byok_gemini":
        user_gemini_key = get_user_secret(db, user.id, "gemini_api_key")
        if not user_gemini_key:
            return _finish_turn(
                reply_text=(
                    "🔑 Seu modo de IA está configurado como **BYOK (Google Gemini próprio)**, "
                    "mas ainda não encontrei sua API Key do Gemini no Cofre Seguro.\n\n"
                    "Gere uma chave no **Google AI Studio** (`aistudio.google.com`) e salve no cartão abaixo "
                    "(ou troque para **Créditos da Plataforma** nas suas Preferências)."
                ),
                card_type="vault_input",
                card_payload={
                    "target": "gemini_api_key",
                    "title": "Conectar sua API Key do Google Gemini",
                    "description": "Salve sua chave do Google AI Studio no Cofre Seguro para conversar sem gastar créditos da plataforma.",
                    "fields": ["gemini_api_key"],
                },
                tokens_input=0,
                tokens_output=0,
                billable=False,
                intent_label="byok_missing_key",
            )
        active_gemini_key = user_gemini_key
        bill_platform_credits = False
    else:
        # platform_credits mode
        balance = get_credit_balance(db, user.id)
        has_subscription = (
            db.query(Subscription).filter(Subscription.user_id == user.id).first() is not None
        )
        has_ledger_history = (
            db.query(LlmCreditLedger).filter(LlmCreditLedger.user_id == user.id).first() is not None
        )

        if balance <= Decimal("0") and (has_subscription or has_ledger_history):
            return _finish_turn(
                reply_text=(
                    "💳 Seus **créditos de IA da plataforma** chegaram a **R$ 0,00**.\n\n"
                    "Para continuar conversando sem interrupções, você tem duas opções:\n"
                    "1. **Fazer uma recarga de créditos de IA** (a partir de R$ 10,00) com transparência total no extrato.\n"
                    "2. **Alternar para BYOK Gemini** nas Preferências e usar sua própria API Key do Google AI Studio sem custo de créditos aqui."
                ),
                card_type="llm_topup_needed",
                card_payload={
                    "balance_brl": str(balance),
                    "suggested_topup_brl": ["20.00", "50.00", "100.00"],
                    "can_switch_byok": True,
                },
                tokens_input=0,
                tokens_output=0,
                billable=False,
                intent_label="credits_exhausted",
            )

        bill_platform_credits = balance > Decimal("0")
        active_gemini_key = settings.gemini_api_key or None

    # 5. Deterministic Intent & Tool Routing (strictly using sanitized text)
    sanitized_text = dlp_result.sanitized_text
    norm = _normalize(sanitized_text)
    stored_types = {item["secret_type"] for item in list_user_secrets_metadata(db, user.id)}

    # 5a. Buy / Trade Proposal Intent (NEVER executes autonomously)
    buy_intent = _parse_buy_intent(sanitized_text)
    if buy_intent is not None:
        symbol, quote_qty = buy_intent
        try:
            proposal_payload = _invoke_create_trade_proposal(
                db=db,
                user=user,
                symbol=symbol,
                quote_order_qty=quote_qty,
                session_id=session.id,
            )
        except Exception as exc:
            logger.exception("Error creating trade proposal for %s", symbol)
            reply = (
                f"⚠️ Não consegui montar a proposta de entrada para **{symbol}** agora ({exc}). "
                "Verifique se o par está disponível na Binance Spot ou tente outro símbolo como SOLUSDT, BTCUSDT ou AEROUSDT."
            )
            return _finish_turn(
                reply_text=reply,
                tokens_input=_estimate_tokens(sanitized_text),
                tokens_output=_estimate_tokens(reply),
                billable=bill_platform_credits,
                model_name="cleanb-trading-proposal",
                intent_label="trade_proposal_error",
            )

        if proposal_payload:
            reply = (
                f"📋 **Proposta de Entrada preparada para {proposal_payload['symbol']}** (ainda **NÃO executada**!)\n\n"
                f"Montei a operação seguindo a disciplina **2:1 com Ordem OCO** no modo **{proposal_payload['trading_mode'].upper()}**:\n"
                f"• **Valor da Cesta:** {proposal_payload['quote_order_qty']} USDT\n"
                f"• **Preço Estimado:** {proposal_payload['estimated_price']} USDT\n"
                f"• **Alvo de Lucro (Take Profit +10%):** {proposal_payload['take_profit_price']} USDT\n"
                f"• **Proteção (Stop Trigger -5%):** {proposal_payload['stop_trigger_price']} USDT "
                f"(Stop Limit: {proposal_payload['stop_limit_price']} USDT)\n\n"
                "Revise os números no cartão abaixo. A ordem **só será enviada** se você clicar explicitamente em **Aprovar Entrada**."
            )
            return _finish_turn(
                reply_text=reply,
                card_type="trade_proposal",
                card_payload=proposal_payload,
                tokens_input=_estimate_tokens(sanitized_text) + 120,
                tokens_output=_estimate_tokens(reply),
                billable=bill_platform_credits,
                model_name="cleanb-trading-proposal",
                intent_label="trade_proposal",
            )

    # 5b. Market Scanner Intent
    if _is_scanner_intent(norm):
        candidates: list[dict[str, Any]] = []
        try:
            candidates = _invoke_scanner(limit=5)
        except Exception:
            logger.exception("Scanner invocation failed")
            candidates = []

        if candidates:
            bullets = []
            for idx, item in enumerate(candidates, start=1):
                metrics = item.get("metrics") if isinstance(item.get("metrics"), dict) else {}
                sym = item.get("symbol", "N/A")
                price = item.get("price") or item.get("last_price") or "—"
                score = item.get("score", "—")
                rsi = metrics.get("rsi_1h") or item.get("rsi") or item.get("rsi_14") or "—"
                rvol = metrics.get("rvol") or item.get("rvol") or "—"
                bullets.append(
                    f"{idx}. **{sym}** — Preço: `{price}` | Score: `{score}` | RSI(1h): `{rsi}` | RVOL: `{rvol}x`"
                )
            summary_list = "\n".join(bullets)
            reply = (
                "🔎 **Varredura de Mercado concluída (5 Filtros Clean B):**\n"
                "Analisei liquidez do Order Book, spread, RSI saudável, Volume Relativo (RVOL) e volatilidade (ATR). "
                "Estes são os destaques do momento:\n\n"
                f"{summary_list}\n\n"
                "Se quiser simular ou preparar uma entrada protegida com **OCO (+10% / -5%)**, basta clicar em uma moeda no cartão abaixo "
                "ou me dizer, por exemplo: **\"Montar entrada em SOL com 50 USDT\"**."
            )
        else:
            reply = (
                "🔎 Executei a varredura com os **5 filtros técnicos** (volume, spread, RSI, RVOL e ATR), "
                "mas não houve candidatos retornados neste instante. Tente novamente em alguns segundos ou escolha um par específico para analisar."
            )

        return _finish_turn(
            reply_text=reply,
            card_type="scanner_results",
            card_payload={"candidates": candidates, "trading_mode": user.trading_mode},
            tokens_input=_estimate_tokens(sanitized_text) + 140,
            tokens_output=_estimate_tokens(reply),
            billable=bill_platform_credits,
            model_name="cleanb-market-scanner",
            intent_label="scanner",
        )

    # 5c. Portfolio / Positions / Balances Intent
    if _is_portfolio_intent(norm):
        snapshot: dict[str, Any] | None = None
        try:
            snapshot = _invoke_portfolio_snapshot(db=db, user=user)
        except Exception:
            logger.exception("Portfolio snapshot failed")
            snapshot = None

        if snapshot is not None:
            positions = snapshot.get("open_positions") or snapshot.get("positions") or []
            available_usdt = snapshot.get("available_usdt")
            total_equity_usdt = snapshot.get("total_equity_usdt")
            bnb_balance = snapshot.get("bnb_balance")
            balance_lines = []
            if available_usdt is not None:
                balance_lines.append(f"• **Saldo livre em USDT:** `{available_usdt} USDT`")
            if total_equity_usdt is not None:
                balance_lines.append(f"• **Patrimônio estimado:** `{total_equity_usdt} USDT`")
            if bnb_balance is not None:
                balance_lines.append(f"• **Saldo BNB (taxas):** `{bnb_balance} BNB`")
            extra_balances = ("\n" + "\n".join(balance_lines)) if balance_lines else ""
            reply = (
                f"💼 **Resumo da sua Carteira ({user.trading_mode.upper()}):**{extra_balances}\n"
                f"• **Cestas abertas:** {len(positions)} / {user.basket_count} | **Taxa BNB:** {'Ativa' if user.bnb_fee_enabled else 'Desativada'}\n\n"
                "Confira abaixo os saldos detalhados e o status das travas OCO em cada posição."
            )
            return _finish_turn(
                reply_text=reply,
                card_type="portfolio_summary",
                card_payload=snapshot,
                tokens_input=_estimate_tokens(sanitized_text) + 100,
                tokens_output=_estimate_tokens(reply),
                billable=bill_platform_credits,
                model_name="cleanb-portfolio",
                intent_label="portfolio",
            )

    # 5d. Configure Binance / Gemini Vault Intent
    vault_target = _detect_vault_config_intent(norm)
    if vault_target == "binance":
        reply = (
            "🔐 **Como conectar sua conta Binance com segurança máxima:**\n\n"
            "1. Acesse **Binance -> Perfil -> Gerenciamento de API** e clique em **Criar API**.\n"
            "2. Marque **APENAS** *Habilitar Leitura* e *Habilitar Negociação Spot*.\n"
            "3. Deixe **Habilitar Saques (Enable Withdrawals) DESMARCADO** — nunca pedimos permissão de saque.\n"
            "4. Cole sua **API Key** e **API Secret** no cartão abaixo para criptografarmos no **Cofre Seguro (AES-256-GCM)**."
        )
        return _finish_turn(
            reply_text=reply,
            card_type="vault_input",
            card_payload={
                "target": "binance",
                "title": "Conectar API Spot da Binance (sem saque)",
                "description": "Suas chaves são criptografadas com chave derivada exclusiva da sua conta.",
                "fields": ["binance_api_key", "binance_api_secret"],
            },
            tokens_input=_estimate_tokens(sanitized_text) + 80,
            tokens_output=_estimate_tokens(reply),
            billable=bill_platform_credits,
            model_name="cleanb-onboarding",
            intent_label="vault_setup_binance",
        )
    if vault_target == "gemini_api_key":
        reply = (
            "✨ **Como conectar sua própria chave do Google Gemini (BYOK):**\n\n"
            "1. Acesse **aistudio.google.com** e clique em **Get API Key**.\n"
            "2. Copie a chave (ela começa com `AIza...`).\n"
            "3. Salve no cartão do **Cofre Seguro** abaixo e ative o modo **BYOK Gemini** nas Preferências.\n\n"
            "No modo BYOK, suas conversas usam diretamente sua cota no Google AI Studio sem consumir créditos da plataforma."
        )
        return _finish_turn(
            reply_text=reply,
            card_type="vault_input",
            card_payload={
                "target": "gemini_api_key",
                "title": "Conectar sua API Key do Google Gemini",
                "description": "Chave criptografada no Cofre Seguro (AES-256-GCM) para uso no modo BYOK.",
                "fields": ["gemini_api_key"],
            },
            tokens_input=_estimate_tokens(sanitized_text) + 80,
            tokens_output=_estimate_tokens(reply),
            billable=bill_platform_credits,
            model_name="cleanb-onboarding",
            intent_label="vault_setup_gemini",
        )

    # 5e. Didactic Finance/Crypto Tutor Intent
    topic = match_didactic_topic(sanitized_text)
    if topic is not None:
        reply = f"📘 **{topic['title']}**\n\n{topic['explanation']}\n\n💡 **Na prática da Clean B Invest:** {topic['clean_b_rule']}"
        return _finish_turn(
            reply_text=reply,
            card_type="didactic_tip",
            card_payload={
                "topic": topic["slug"],
                "title": topic["title"],
                "summary": topic["summary"],
                "clean_b_rule": topic["clean_b_rule"],
            },
            tokens_input=_estimate_tokens(sanitized_text) + 90,
            tokens_output=_estimate_tokens(reply),
            billable=bill_platform_credits,
            model_name="cleanb-didactic-tutor",
            intent_label=f"didactic:{topic['slug']}",
        )

    # 5f. General Conversational Turn (Gemini when configured, graceful local fallback otherwise)
    prior_history = (
        db.query(ChatMessage)
        .filter(ChatMessage.session_id == session.id, ChatMessage.id != user_msg.id)
        .order_by(ChatMessage.created_at.asc())
        .all()
    )

    used_model = settings.gemini_model
    if active_gemini_key:
        try:
            reply_text, tokens_in, tokens_out = _call_gemini(
                api_key=active_gemini_key,
                model_name=settings.gemini_model,
                history=prior_history,
                user_message=sanitized_text,
            )
            return _finish_turn(
                reply_text=reply_text,
                tokens_input=tokens_in,
                tokens_output=tokens_out,
                billable=bill_platform_credits,
                model_name=used_model,
                intent_label="gemini_chat",
            )
        except Exception as exc:
            logger.warning("Gemini API call failed, using deterministic fallback: %s", exc)

    fallback_reply = _build_fallback_assistant_reply(user, stored_types, sanitized_text)
    return _finish_turn(
        reply_text=fallback_reply,
        tokens_input=_estimate_tokens(sanitized_text) + 120,
        tokens_output=_estimate_tokens(fallback_reply),
        billable=bill_platform_credits,
        model_name="cleanb-local-assistant",
        intent_label="assistant_chat",
    )
