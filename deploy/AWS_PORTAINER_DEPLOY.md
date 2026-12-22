# Deploy Bclean Invest na AWS Ubuntu + Portainer CE

Guia preparado para servidores Ubuntu com Docker + Portainer CE que **já rodam outros containers**, garantindo **zero conflito de portas** e isolamento total.

## Arquitetura Isolada

| Container | Função | Porta no Host | Rede |
| :--- | :--- | :--- | :--- |
| `bclean-db` | PostgreSQL 16 Alpine (`bclean_pgdata`) | **Nenhuma** (100% interno) | `bclean_net` |
| `bclean-backend` | FastAPI + Cofre AES-256 + Engine Binance/OCO | **Nenhuma** (100% interno) | `bclean_net` |
| `bclean-frontend` | Next.js 16 + Proxy `/api/*` → `bclean-backend` | **`3100`** (configurável via `BCLEAN_PORT`) | `bclean_net` |

> Não ocupa as portas `80`, `443`, `3000`, `5432`, `8000` ou `9443`.

---

## Opção 1 (Mais rápida) — 1 Comando no Terminal SSH da AWS

Abra o terminal da sua AWS Ubuntu (`52.69.215.166`) e execute:

```bash
curl -fsSL https://raw.githubusercontent.com/emilioibia/invest-cpt/main/deploy/install-aws-ubuntu.sh | bash
```

O script faz tudo automaticamente:
1. Verifica se a porta `3100` está livre (ou permite escolher outra com `BCLEAN_PORT=3110`).
2. Clona/atualiza `/opt/bclean-invest`.
3. Gera chaves criptográficas aleatórias fortes (`SECRET_KEY`, `VAULT_MASTER_KEY`, `POSTGRES_PASSWORD`, senha do Admin) em `/opt/bclean-invest/.env.prod`.
4. Sobe a stack `bclean-invest` (que aparece automaticamente no seu **Portainer CE**).
5. Valida `/api/health`.

---

## Opção 2 — Subir Direto pela Interface do Portainer CE

1. Acesse seu Portainer (`https://52.69.215.166:9443`) → **local** → **Stacks** → **+ Add stack**.
2. **Name:** `bclean-invest`
3. **Build method:** selecione **Repository**.
4. **Repository URL:** `https://github.com/emilioibia/invest-cpt`
5. **Repository reference:** `refs/heads/main`
6. **Compose path:** `docker-compose.portainer.yml`
7. Em **Environment variables** (Advanced mode), cole e substitua os valores secretos:

```env
APP_ENV=production
BCLEAN_PORT=3100
POSTGRES_USER=bclean
POSTGRES_PASSWORD=TROQUE_POR_UMA_SENHA_FORTE
POSTGRES_DB=bclean_invest
SECRET_KEY=TROQUE_POR_64_CARACTERES_ALEATORIOS
VAULT_MASTER_KEY=TROQUE_POR_OUTROS_64_CARACTERES_ALEATORIOS
GEMINI_API_KEY=
GEMINI_MODEL=gemini-2.5-flash
MERCADO_PAGO_ACCESS_TOKEN=
MERCADO_PAGO_PUBLIC_KEY=
MERCADO_PAGO_WEBHOOK_SECRET=TROQUE_POR_SEGREDO_WEBHOOK
ALLOW_SANDBOX_PAYMENTS=true
ADMIN_BOOTSTRAP_EMAIL=admin@bcleaninvest.com
ADMIN_BOOTSTRAP_PASSWORD=TROQUE_SENHA_ADMIN_FORTE
FRONTEND_URL=http://52.69.215.166:3100
CORS_ORIGINS=http://52.69.215.166:3100
```

8. Clique em **Deploy the stack**.

---

## Liberação de Porta / Domínio com HTTPS

- **Acesso direto pelo IP (teste imediato):**
  - No console do **AWS Lightsail** → guia **Redes (Networking)** → adicione regra **TCP Personalizado `3100`** (ou na EC2 Security Group).
  - Acesse:
    - Site principal: `http://52.69.215.166:3100`
    - Painel Admin: `http://52.69.215.166:3100/admin`
    - Brand Book: `http://52.69.215.166:3100/brand`
- **Com domínio próprio + HTTPS (recomendado para produção):**
  - Se você já usa **Nginx Proxy Manager / Traefik / Caddy** no Portainer, aponte:
    - `bcleaninvest.com` → `http://172.17.0.1:3100` (ou `bclean-frontend:3000` na rede compartilhada)
    - `admin.bcleaninvest.com` → mesmo destino (o `proxy.ts` do Next.js redireciona `admin.*` automaticamente para o painel administrativo isolado).
  - Atualize `FRONTEND_URL=https://bcleaninvest.com` e `CORS_ORIGINS=https://bcleaninvest.com,https://admin.bcleaninvest.com`.
