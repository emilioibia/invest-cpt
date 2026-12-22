#!/usr/bin/env bash
set -euo pipefail

# Bclean Invest — Instalador 1-comando para AWS Ubuntu com Docker / Portainer
# - Não altera nenhum container, rede ou porta existente na máquina.
# - Expõe apenas UMA porta dedicada (padrão: 3100) para o frontend Next.js.
# - Backend FastAPI e PostgreSQL 16 ficam 100% internos na rede isolada `bclean_net`.

REPO_URL="${REPO_URL:-https://github.com/emilioibia/invest-cpt.git}"
INSTALL_DIR="${INSTALL_DIR:-/opt/bclean-invest}"
BCLEAN_PORT="${BCLEAN_PORT:-3100}"
PUBLIC_IP="${PUBLIC_IP:-$(curl -fsS --max-time 4 https://checkip.amazonaws.com 2>/dev/null || echo '52.69.215.166')}"

echo "================================================================"
echo "  Bclean Invest — Deploy Isolado em Docker (AWS Ubuntu)"
echo "================================================================"

if ! command -v docker >/dev/null 2>&1; then
  echo "[ERRO] Docker não encontrado. Instale o Docker antes de continuar."
  exit 1
fi

if ! docker compose version >/dev/null 2>&1; then
  echo "[ERRO] Plugin 'docker compose' não encontrado."
  exit 1
fi

# Verifica se a porta desejada já está ocupada por outro serviço/container
if ss -tuln 2>/dev/null | grep -q ":${BCLEAN_PORT} "; then
  if ! docker ps --format '{{.Names}}' | grep -q '^bclean-frontend$'; then
    echo "[ERRO] A porta ${BCLEAN_PORT} já está em uso por outro serviço!"
    echo "       Rode novamente escolhendo outra porta livre, ex.:"
    echo "       BCLEAN_PORT=3110 bash $0"
    exit 1
  fi
fi

# Clona ou atualiza o repositório
if [ -d "${INSTALL_DIR}/.git" ]; then
  echo "[1/4] Atualizando repositório em ${INSTALL_DIR}..."
  git -C "${INSTALL_DIR}" fetch origin main
  git -C "${INSTALL_DIR}" checkout main
  git -C "${INSTALL_DIR}" pull --ff-only origin main
else
  echo "[1/4] Clonando repositório em ${INSTALL_DIR}..."
  sudo mkdir -p "${INSTALL_DIR}"
  sudo chown -R "$(id -u):$(id -g)" "${INSTALL_DIR}"
  git clone --branch main "${REPO_URL}" "${INSTALL_DIR}"
fi

cd "${INSTALL_DIR}"

# Gera .env.prod com segredos criptográficos fortes apenas se não existir
if [ ! -f ".env.prod" ]; then
  echo "[2/4] Gerando segredos fortes em ${INSTALL_DIR}/.env.prod..."
  PG_PASS="$(openssl rand -hex 20)"
  JWT_SECRET="$(openssl rand -hex 32)"
  VAULT_KEY="$(openssl rand -hex 32)"
  MP_WEBHOOK="$(openssl rand -hex 24)"
  ADMIN_PASS="Bclean!$(openssl rand -hex 6)"

  cat > .env.prod <<EOF
APP_ENV=production
BCLEAN_PORT=${BCLEAN_PORT}

POSTGRES_USER=bclean
POSTGRES_PASSWORD=${PG_PASS}
POSTGRES_DB=bclean_invest

SECRET_KEY=${JWT_SECRET}
VAULT_MASTER_KEY=${VAULT_KEY}

GEMINI_API_KEY=
GEMINI_MODEL=gemini-2.5-flash

BINANCE_BASE_URL=https://api.binance.com
BINANCE_TESTNET_URL=https://testnet.binance.vision

MERCADO_PAGO_ACCESS_TOKEN=
MERCADO_PAGO_PUBLIC_KEY=
MERCADO_PAGO_WEBHOOK_SECRET=${MP_WEBHOOK}
ALLOW_SANDBOX_PAYMENTS=true

ADMIN_BOOTSTRAP_EMAIL=admin@bcleaninvest.com
ADMIN_BOOTSTRAP_PASSWORD=${ADMIN_PASS}

FRONTEND_URL=http://${PUBLIC_IP}:${BCLEAN_PORT}
CORS_ORIGINS=http://${PUBLIC_IP}:${BCLEAN_PORT},http://localhost:${BCLEAN_PORT}
NEXT_PUBLIC_API_URL=
EOF
  chmod 600 .env.prod
  echo "  -> Segredos criados com sucesso (permissão 600)."
  echo "  -> Senha inicial do Admin gerada: ${ADMIN_PASS}"
else
  echo "[2/4] Mantendo arquivo existente ${INSTALL_DIR}/.env.prod (chaves preservadas)."
fi

echo "[3/4] Construindo imagens e subindo containers isolados (bclean-db, bclean-backend, bclean-frontend)..."
docker compose -p bclean-invest -f docker-compose.portainer.yml --env-file .env.prod up -d --build

echo "[4/4] Validando saúde da aplicação..."
for i in $(seq 1 25); do
  if curl -fsS "http://127.0.0.1:${BCLEAN_PORT}/api/health" >/dev/null 2>&1; then
    echo ""
    echo "================================================================"
    echo "  Bclean Invest ONLINE com sucesso!"
    echo "================================================================"
    echo "  Site principal : http://${PUBLIC_IP}:${BCLEAN_PORT}"
    echo "  Painel Admin   : http://${PUBLIC_IP}:${BCLEAN_PORT}/admin"
    echo "  Brand Book     : http://${PUBLIC_IP}:${BCLEAN_PORT}/brand"
    echo "  API Health     : $(curl -fsS http://127.0.0.1:${BCLEAN_PORT}/api/health)"
    echo ""
    echo "  Lembrete AWS Lightsail/EC2:"
    echo "  - Libere a porta TCP ${BCLEAN_PORT} no firewall da AWS (ou aponte"
    echo "    seu Nginx Proxy Manager / Caddy para 127.0.0.1:${BCLEAN_PORT})."
    echo "  - Para adicionar GEMINI_API_KEY ou MERCADO_PAGO_ACCESS_TOKEN depois,"
    echo "    edite ${INSTALL_DIR}/.env.prod e rode:"
    echo "    docker compose -p bclean-invest -f docker-compose.portainer.yml --env-file .env.prod up -d"
    echo "================================================================"
    exit 0
  fi
  sleep 2
done

echo "[AVISO] Os containers subiram, mas o healthcheck ainda está inicializando."
echo "        Acompanhe os logs com: docker compose -p bclean-invest -f docker-compose.portainer.yml logs -f"
