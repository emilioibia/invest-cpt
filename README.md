# B Clean Invest

Plataforma SaaS conversacional (estilo ChatGPT, texto e voz) para análise técnica em criptomoedas, educação financeira didática e execução assistida de ordens Spot na Binance com relação risco/retorno **2:1 (+10% / -5%)** travada 24/7 via OCO nativa.

## Arquitetura

- **Backend (`backend/`)**: FastAPI (Python 3.12) + SQLAlchemy 2.0 (SQLite local / PostgreSQL em produção)
  - **Segurança & Cofre (`app/core/`)**: isolamento multi-tenant, criptografia autenticada `HKDF-SHA256 + AES-256-GCM` vinculada ao par `(user_id, secret_type)`, filtro DLP automático antes do banco e do LLM, e trilha de auditoria imutável (`audit_logs`).
  - **Motor Quantitativo & Binance Spot (`app/trading/`)**:
    - Scanner técnico com 5 filtros: tendência alinhada (`1h` e `15m`), `RSI(1h) < 75`, pressão/equilíbrio no Order Book (sem paredão de venda), liquidez + `RVOL` acelerando + `spread < 0,15%`, e volatilidade `ATR`.
    - Precisão estrita em `Decimal` (`LOT_SIZE`, `PRICE_FILTER`, `MIN_NOTIONAL`), `BUY MARKET` idempotente (`newClientOrderId`) seguido imediatamente de `POST /api/v3/orderList/oco` (`LIMIT_MAKER` +10% líquidos e `STOP_LOSS_LIMIT` -5% líquidos, limite -0,5%, `GTC`).
    - Reconciliação de falha parcial de OCO (`open_unprotected` + `retry-oco`), conversão de poeira para BNB (`POST /sapi/v1/asset/dust`), venda rápida para USDT e **Modo Simulador (Paper Trading)** completo.
    - Motor autônomo permanentemente em `IDLE` (`order_authorized: false`) — toda ordem exige aprovação explícita do cliente via token de uso único.
  - **Orquestrador Gemini & FinOps (`app/ai/`)**: integração Google Gemini (`google-genai`), suporte híbrido a **Créditos da Plataforma** (bônus inicial de 50% do plano contratado, debitado por uso no `LlmCreditLedger`) ou **BYOK** (chave Gemini própria), onboarding conversacional e tutor didático integrado.
  - **Pagamentos (Mercado Pago) & Suporte (`app/billing/`)**: assinatura via cartão de crédito, recarga de créditos LLM, webhooks idempotentes com verificação HMAC-SHA256 e central de tickets.
  - **Painel Administrativo Isolado (`app/admin/`)**: endpoints sob `require_admin` para gestão de clientes, planos, status de pagamento, consumo de IA, suporte bidirecional e auditoria.
- **Frontend (`frontend/`)**: Next.js 16 (App Router, TypeScript, CSS Design System próprio)
  - `/` — Página principal institucional, estratégia 2:1, planos dinâmicos e suporte.
  - `/auth` — Autocadastro (com ciência de risco) e login.
  - `/app` — Workspace conversacional estilo ChatGPT com entrada/saída por voz (`Web Speech API pt-BR`), cards interativos inline (Cofre Seguro, Scanner 5 Filtros, Aprovação OCO 2:1, Dicas Didáticas), visão de cestas, cofre/preferências, planos/créditos e suporte.
  - `/admin` (ou subdomínio `admin.*` via `middleware.ts`) — Painel administrativo isolado.

## Executando localmente

### 1. Backend
```bash
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn app.main:app --reload --port 8000
```

### 2. Frontend
```bash
cd frontend
npm install
NEXT_PUBLIC_API_URL=http://localhost:8000 npm run dev
```

### 3. Docker Compose (PostgreSQL + Backend + Frontend)
```bash
cp .env.example .env
docker compose up --build
```

## Credenciais de Desenvolvimento (Bootstrap)
- **Painel Admin (`/admin`)**: `admin@cleanbinvest.com` / `CleanAdmin!2026` (configurável via `.env`).
- **Checkout Mercado Pago Sandbox**: deixe `MERCADO_PAGO_ACCESS_TOKEN` vazio com `ALLOW_SANDBOX_PAYMENTS=true`. Qualquer cartão válido (Luhn) é aprovado; cartões terminados em `0000` simulam recusa.

## Testes Automatizados
```bash
backend/.venv/bin/pytest backend/tests -v
```
