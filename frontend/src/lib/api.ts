export const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || "";

export const CLIENT_TOKEN_KEY = "cleanb_token";
export const ADMIN_TOKEN_KEY = "cleanb_admin_token";

export class ApiError extends Error {
  status: number;
  detail: string;

  constructor(status: number, detail: string) {
    super(detail);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

export function getClientToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(CLIENT_TOKEN_KEY);
}

export function setClientToken(token: string | null): void {
  if (typeof window === "undefined") return;
  if (token) {
    window.localStorage.setItem(CLIENT_TOKEN_KEY, token);
  } else {
    window.localStorage.removeItem(CLIENT_TOKEN_KEY);
  }
}

export function getAdminToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(ADMIN_TOKEN_KEY);
}

export function setAdminToken(token: string | null): void {
  if (typeof window === "undefined") return;
  if (token) {
    window.localStorage.setItem(ADMIN_TOKEN_KEY, token);
  } else {
    window.localStorage.removeItem(ADMIN_TOKEN_KEY);
  }
}

export interface ApiFetchOptions extends RequestInit {
  authMode?: "client" | "admin" | "none";
  tokenOverride?: string;
}

export async function apiFetch<T = unknown>(
  path: string,
  options: ApiFetchOptions = {}
): Promise<T> {
  const { authMode = "client", tokenOverride, headers, body, ...rest } = options;

  const mergedHeaders: Record<string, string> = {
    Accept: "application/json",
    ...(headers as Record<string, string> | undefined),
  };

  if (body && typeof body === "string" && !mergedHeaders["Content-Type"]) {
    mergedHeaders["Content-Type"] = "application/json";
  }

  let token: string | null = tokenOverride ?? null;
  if (!token) {
    if (authMode === "client") token = getClientToken();
    if (authMode === "admin") token = getAdminToken();
  }
  if (token) {
    mergedHeaders["Authorization"] = `Bearer ${token}`;
  }

  const url = path.startsWith("http") ? path : `${API_BASE_URL}${path}`;
  let response: Response;
  try {
    response = await fetch(url, {
      ...rest,
      headers: mergedHeaders,
      body,
    });
  } catch {
    throw new ApiError(
      0,
      "Não foi possível conectar ao servidor Bclean Invest. Verifique se a API está ativa."
    );
  }

  const contentType = response.headers.get("content-type") || "";
  const isJson = contentType.includes("application/json");
  const data = isJson ? await response.json().catch(() => null) : await response.text().catch(() => "");

  if (!response.ok) {
    let detail = `Erro ${response.status}`;
    if (data && typeof data === "object") {
      const obj = data as Record<string, unknown>;
      if (typeof obj.detail === "string") {
        detail = obj.detail;
      } else if (Array.isArray(obj.detail)) {
        detail = obj.detail
          .map((item) => {
            if (typeof item === "string") return item;
            if (item && typeof item === "object" && "msg" in item) {
              return String((item as { msg: unknown }).msg);
            }
            return JSON.stringify(item);
          })
          .join(" • ");
      } else if (typeof obj.message === "string") {
        detail = obj.message;
      }
    } else if (typeof data === "string" && data.trim()) {
      detail = data;
    }
    throw new ApiError(response.status, detail);
  }

  return data as T;
}

/* ============================================================================
 * Domain Types
 * ========================================================================== */

export interface TokenResponse {
  access_token: string;
  token_type: string;
  role: string;
  user_id: string;
}

export interface VaultSecret {
  secret_type: "binance_api_key" | "binance_api_secret" | "gemini_api_key" | string;
  masked_preview: string;
  is_valid: boolean;
  permissions: Record<string, unknown>;
  updated_at: string;
}

export interface SubscriptionSummary {
  id: string;
  plan_slug: string;
  plan_name: string;
  price_brl: number | string;
  status: string;
  payment_status: string;
  card_brand?: string | null;
  card_last4?: string | null;
  current_period_end?: string | null;
}

export interface UserProfile {
  id: string;
  email: string;
  full_name: string;
  role: string;
  is_active: boolean;
  phone?: string | null;
  onboarding_step: string;
  llm_mode: "platform_credits" | "byok_gemini" | string;
  trading_mode: "paper" | "testnet" | "live" | string;
  order_authorized: boolean;
  bnb_fee_enabled: boolean;
  basket_count: number;
  llm_credit_balance_brl: number | string;
  vault_secrets: VaultSecret[];
  subscription?: SubscriptionSummary | null;
  created_at: string;
}

export interface Plan {
  id: string;
  slug: string;
  name: string;
  description: string;
  price_brl: number | string;
  initial_llm_credit_brl: number | string;
  max_baskets: number;
  features: string[];
  is_active: boolean;
}

export interface ChatSession {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
  welcome_message?: ChatMessage;
}

export interface ChatMessage {
  id: string;
  session_id: string;
  role: "user" | "assistant" | "system" | string;
  content: string;
  redacted_secrets_count?: number;
  card_type?: string | null;
  card_payload?: Record<string, unknown> | null;
  card_payload_json?: string | null;
  tokens_used?: number;
  cost_brl?: number | string;
  created_at: string;
}

export interface SendMessageResponse {
  user_message: ChatMessage;
  assistant_message: ChatMessage;
  redacted_secrets_count?: number;
  saved_vault_types?: string[];
  llm_credit_balance_brl?: number | string;
  onboarding_step?: string;
}

export interface LlmLedgerEntry {
  id: string;
  entry_type: string;
  amount_brl: number | string;
  balance_after_brl: number | string;
  tokens_input: number;
  tokens_output: number;
  model_name?: string | null;
  description: string;
  reference_id?: string | null;
  created_at: string;
}

export interface ScannerCandidate {
  symbol: string;
  base_asset?: string;
  price?: number | string;
  last_price?: number | string;
  trend_1h?: string;
  trend_15m?: string;
  ema_trend_ok?: boolean;
  rsi_1h?: number | string;
  rsi?: number | string;
  spread_pct?: number | string;
  rvol?: number | string;
  orderbook_ok?: boolean;
  orderbook_ratio?: number | string;
  orderbook_bid_pressure_pct?: number | string;
  orderbook_status?: string;
  atr_pct?: number | string;
  score?: number;
  passed_filters?: number;
  total_filters?: number;
  passed?: boolean;
  eligible?: boolean;
  reason?: string;
  notes?: string;
}

export interface ScanResponse {
  scanned_at?: string;
  trading_mode?: string;
  candidates?: ScannerCandidate[];
  rejected?: ScannerCandidate[];
  results?: ScannerCandidate[];
  approved_count?: number;
  summary?: string;
}

export interface TradeProposal {
  id?: string;
  proposal_id?: string;
  symbol: string;
  quote_order_qty: number | string;
  estimated_price: number | string;
  take_profit_pct: number | string;
  stop_loss_pct: number | string;
  stop_limit_offset_pct?: number | string;
  take_profit_price?: number | string;
  stop_trigger_price?: number | string;
  stop_limit_price?: number | string;
  oco_preview?: {
    take_profit_price?: number | string;
    stop_trigger_price?: number | string;
    stop_limit_price?: number | string;
  };
  approval_token?: string;
  status: string;
  expires_at?: string;
  bnb_fee_enabled?: boolean;
  scanner_snapshot?: Record<string, unknown>;
  created_at?: string;
}

export interface Position {
  id: string;
  trading_mode: string;
  symbol: string;
  base_asset: string;
  client_order_id?: string;
  binance_buy_order_id?: string | null;
  binance_oco_order_list_id?: string | null;
  entry_price: number | string;
  mark_price?: number | string | null;
  current_price?: number | string | null;
  quantity: number | string;
  quote_spent_usdt: number | string;
  take_profit_price: number | string;
  stop_trigger_price: number | string;
  stop_limit_price: number | string;
  status: string;
  exit_price?: number | string | null;
  realized_pnl_usdt?: number | string | null;
  unrealized_pnl_usdt?: number | string | null;
  unrealized_pnl_pct?: number | string | null;
  fee_asset?: string;
  fee_amount?: number | string;
  error_detail?: string | null;
  opened_at: string;
  closed_at?: string | null;
}

export interface PortfolioResponse {
  trading_mode: string;
  order_authorized: boolean;
  bnb_fee_enabled: boolean;
  basket_count: number;
  available_usdt?: number | string;
  usdt_free?: number | string;
  total_equity_usdt?: number | string;
  bnb_balance?: number | string;
  bnb_free?: number | string;
  connection_warning?: string | null;
  bnb_fee_warning?: string | null;
  open_positions_count?: number;
  open_positions?: Position[];
  closed_positions?: Position[];
  positions?: Position[];
  pending_proposals?: TradeProposal[];
  balances?: Array<{ asset: string; free: number | string; locked: number | string }>;
  summary?: {
    open_baskets_used?: number;
    max_baskets?: number;
    unprotected_count?: number;
    realized_pnl_usdt?: number | string;
    unrealized_pnl_usdt?: number | string;
  };
}

export interface PaymentTransaction {
  id: string;
  kind: string;
  amount_brl: number | string;
  status: string;
  provider?: string;
  external_id?: string;
  card_brand?: string | null;
  card_last4?: string | null;
  created_at: string;
}

export interface SupportMessage {
  id: string;
  ticket_id: string;
  sender_id?: string;
  sender_role: "client" | "admin" | string;
  sender_name?: string;
  body: string;
  created_at: string;
}

export interface SupportTicket {
  id: string;
  user_id?: string;
  user_email?: string;
  user_name?: string;
  client_email?: string;
  client_name?: string;
  subject: string;
  status: "open" | "in_progress" | "resolved" | "closed" | string;
  priority: "normal" | "high" | "urgent" | string;
  created_at: string;
  updated_at: string;
  messages?: SupportMessage[];
  last_message?: string;
}

export interface AdminOverview {
  total_clients: number;
  active_clients?: number;
  active_subscriptions: number;
  pending_payments?: number;
  mrr_brl: number | string;
  total_llm_credits_granted_brl?: number | string;
  total_llm_credits_consumed_brl?: number | string;
  llm_credits_granted_brl?: number | string;
  llm_credits_consumed_brl?: number | string;
  open_support_tickets: number;
  active_oco_positions: number;
  total_transactions_brl?: number | string;
}

export interface AdminClientRow {
  id: string;
  email: string;
  full_name: string;
  phone?: string | null;
  is_active: boolean;
  llm_mode: string;
  trading_mode: string;
  basket_count: number;
  llm_credit_balance_brl: number | string;
  plan_name?: string | null;
  plan_slug?: string | null;
  subscription_status?: string | null;
  payment_status?: string | null;
  card_brand?: string | null;
  card_last4?: string | null;
  binance_connected?: boolean;
  gemini_connected?: boolean;
  has_binance_vault?: boolean;
  has_gemini_vault?: boolean;
  vault_types?: string[];
  active_positions_count?: number;
  open_positions_count?: number;
  created_at: string;
}

export interface AdminClientDetail extends AdminClientRow {
  onboarding_step?: string;
  order_authorized?: boolean;
  bnb_fee_enabled?: boolean;
  subscription?: SubscriptionSummary | null;
  vault_secrets?: VaultSecret[];
  transactions?: PaymentTransaction[];
  llm_ledger?: LlmLedgerEntry[];
  positions?: Position[];
  support_tickets?: SupportTicket[];
}

export interface AuditLogRow {
  id: string;
  user_id?: string | null;
  user_email?: string | null;
  actor_role: string;
  action: string;
  resource_type: string;
  resource_id?: string | null;
  ip_address?: string | null;
  metadata?: Record<string, unknown>;
  metadata_json?: string;
  created_at: string;
}

/* ============================================================================
 * Static Fallback Plans (matches backend/app/core/bootstrap.py)
 * ========================================================================== */

export const FALLBACK_PLANS: Plan[] = [
  {
    id: "fallback-start",
    slug: "clean_start",
    name: "Clean Start",
    description:
      "Ideal para começar com disciplina 2:1, educação guiada por IA e até 4 cestas simultâneas.",
    price_brl: 79,
    initial_llm_credit_brl: 39.5,
    max_baskets: 4,
    features: [
      "R$ 39,50 em créditos de IA inclusos no 1º cadastro (50%)",
      "Scanner técnico com 5 filtros em tempo real na Binance Spot",
      "Até 4 cestas independentes com trava OCO (+10% / -5%)",
      "Modo Simulador (Paper Trading) ilimitado",
      "Opção BYOK (usar sua própria API Key Gemini sem custo extra)",
      "Suporte integrado na plataforma",
    ],
    is_active: true,
  },
  {
    id: "fallback-pro",
    slug: "clean_pro",
    name: "Clean Pro",
    description:
      "Para investidores ativos que querem diversificar em até 8 cestas com giro composto e voz.",
    price_brl: 149,
    initial_llm_credit_brl: 74.5,
    max_baskets: 8,
    features: [
      "R$ 74,50 em créditos de IA inclusos no 1º cadastro (50%)",
      "Até 8 cestas independentes com OCO 24/7 na Binance",
      "Conversão assistida de poeira para BNB (taxa reduzida)",
      "Interação completa por texto e voz + tutor didático",
      "Opção BYOK (Gemini próprio) ou recarga sob demanda",
      "Suporte prioritário",
    ],
    is_active: true,
  },
  {
    id: "fallback-scale",
    slug: "clean_scale",
    name: "Clean Scale",
    description:
      "Máxima diversificação em até 15 cestas, auditoria completa e atendimento dedicado.",
    price_brl: 299,
    initial_llm_credit_brl: 149.5,
    max_baskets: 15,
    features: [
      "R$ 149,50 em créditos de IA inclusos no 1º cadastro (50%)",
      "Até 15 cestas independentes com juros compostos",
      "Auditoria detalhada de ordens e relatórios de performance",
      "Gestão completa de taxas BNB + venda rápida para USDT",
      "Opção BYOK (Gemini próprio) ou recarga sob demanda",
      "Suporte dedicado com SLA prioritário",
    ],
    is_active: true,
  },
];

/* ============================================================================
 * Formatting & Client-side DLP Helpers
 * ========================================================================== */

export function toNumber(val: number | string | null | undefined, fallback = 0): number {
  if (val === null || val === undefined || val === "") return fallback;
  const n = typeof val === "number" ? val : Number(val);
  return Number.isFinite(n) ? n : fallback;
}

export function formatBRL(val: number | string | null | undefined): string {
  const n = toNumber(val, 0);
  return n.toLocaleString("pt-BR", {
    style: "currency",
    currency: "BRL",
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
}

export function formatUSDT(val: number | string | null | undefined, digits = 2): string {
  const n = toNumber(val, 0);
  return `${n.toLocaleString("pt-BR", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  })} USDT`;
}

export function formatPrice(val: number | string | null | undefined): string {
  const n = toNumber(val, 0);
  if (n === 0) return "$0.00";
  const maxDigits = n < 0.01 ? 6 : n < 1 ? 4 : 2;
  return `$${n.toLocaleString("en-US", {
    minimumFractionDigits: Math.min(2, maxDigits),
    maximumFractionDigits: maxDigits,
  })}`;
}

export function formatPct(val: number | string | null | undefined, signed = false): string {
  const n = toNumber(val, 0);
  const prefix = signed && n > 0 ? "+" : "";
  return `${prefix}${n.toLocaleString("pt-BR", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}%`;
}

export function formatDateTime(iso?: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString("pt-BR", {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function parseCardPayload(msg: ChatMessage): Record<string, unknown> | null {
  if (msg.card_payload && typeof msg.card_payload === "object") {
    return msg.card_payload;
  }
  if (msg.card_payload_json) {
    try {
      const parsed = JSON.parse(msg.card_payload_json);
      return parsed && typeof parsed === "object" ? (parsed as Record<string, unknown>) : null;
    } catch {
      return null;
    }
  }
  return null;
}

/**
 * Client-side warning detector mirroring backend/app/core/dlp.py
 * Alerts the user immediately before sending if they paste an API Key, Secret, or Card.
 */
export function detectPotentialSecret(text: string): {
  detected: boolean;
  label: string | null;
} {
  if (!text) return { detected: false, label: null };
  if (/\bAIza[0-9A-Za-z\-_]{30,45}\b/.test(text)) {
    return { detected: true, label: "Chave Gemini" };
  }
  if (/(?:api[\s_-]?secret|secret[\s_-]?key|chave[\s_-]?secreta|binance[\s_-]?secret)\s*[:=]\s*[A-Za-z0-9]{20,}/i.test(text)) {
    return { detected: true, label: "API Secret da Binance" };
  }
  if (/(?:api[\s_-]?key|chave[\s_-]?api|binance[\s_-]?key|chave[\s_-]?binance)\s*[:=]\s*[A-Za-z0-9]{20,}/i.test(text)) {
    return { detected: true, label: "API Key da Binance" };
  }
  const standalone64 = text.match(/(?<![A-Za-z0-9\-_])([A-Za-z0-9]{64})(?![A-Za-z0-9\-_])/);
  if (standalone64 && /[A-Za-z]/.test(standalone64[1]) && /\d/.test(standalone64[1])) {
    return { detected: true, label: "Chave API (64 caracteres)" };
  }
  return { detected: false, label: null };
}

/* ============================================================================
 * Typed API Methods
 * ========================================================================== */

export const authApi = {
  register(payload: {
    email: string;
    full_name: string;
    password: string;
    phone?: string;
    accepted_risk_terms: boolean;
  }) {
    return apiFetch<TokenResponse>("/api/auth/register", {
      method: "POST",
      authMode: "none",
      body: JSON.stringify(payload),
    });
  },
  login(payload: { email: string; password: string }) {
    return apiFetch<TokenResponse>("/api/auth/login", {
      method: "POST",
      authMode: "none",
      body: JSON.stringify(payload),
    });
  },
  forgotPassword(payload: { email: string }) {
    return apiFetch<{ message: string }>("/api/auth/forgot-password", {
      method: "POST",
      authMode: "none",
      body: JSON.stringify(payload),
    });
  },
  resetPassword(payload: { token: string; new_password: string }) {
    return apiFetch<{ message: string }>("/api/auth/reset-password", {
      method: "POST",
      authMode: "none",
      body: JSON.stringify(payload),
    });
  },
  me(authMode: "client" | "admin" = "client") {
    return apiFetch<UserProfile>("/api/auth/me", { authMode });
  },
  updatePreferences(payload: {
    llm_mode?: "platform_credits" | "byok_gemini";
    trading_mode?: "paper" | "testnet" | "live";
    bnb_fee_enabled?: boolean;
    basket_count?: number;
    onboarding_step?: string;
  }) {
    return apiFetch<UserProfile>("/api/auth/preferences", {
      method: "PATCH",
      body: JSON.stringify(payload),
    });
  },
};

export const vaultApi = {
  list() {
    return apiFetch<VaultSecret[]>("/api/vault/secrets");
  },
  save(payload: {
    secret_type: "binance_api_key" | "binance_api_secret" | "gemini_api_key";
    secret_value: string;
  }) {
    return apiFetch<VaultSecret>("/api/vault/secrets", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },
  remove(secretType: string) {
    return apiFetch<{ deleted: boolean; secret_type: string }>(
      `/api/vault/secrets/${encodeURIComponent(secretType)}`,
      { method: "DELETE" }
    );
  },
};

export const chatApi = {
  listSessions() {
    return apiFetch<ChatSession[]>("/api/chat/sessions");
  },
  createSession(title?: string) {
    return apiFetch<ChatSession>("/api/chat/sessions", {
      method: "POST",
      body: JSON.stringify(title ? { title } : {}),
    });
  },
  listMessages(sessionId: string) {
    return apiFetch<ChatMessage[]>(`/api/chat/sessions/${sessionId}/messages`);
  },
  sendMessage(sessionId: string, content: string) {
    return apiFetch<SendMessageResponse>(`/api/chat/sessions/${sessionId}/messages`, {
      method: "POST",
      body: JSON.stringify({ content }),
    });
  },
  async ledger(): Promise<LlmLedgerEntry[]> {
    const res = await apiFetch<LlmLedgerEntry[] | { entries?: LlmLedgerEntry[] }>(
      "/api/ai/credits/ledger"
    );
    if (Array.isArray(res)) return res;
    return Array.isArray(res?.entries) ? res.entries : [];
  },
};

export const tradingApi = {
  scan(limit = 8) {
    return apiFetch<ScanResponse>(`/api/trading/scan?limit=${limit}`);
  },
  portfolio() {
    return apiFetch<PortfolioResponse>("/api/trading/portfolio");
  },
  createProposal(payload: {
    symbol: string;
    quote_order_qty: number;
    session_id?: string;
  }) {
    return apiFetch<TradeProposal>("/api/trading/proposals", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },
  approveProposal(proposalId: string, approvalToken: string) {
    return apiFetch<Record<string, unknown>>(
      `/api/trading/proposals/${proposalId}/approve`,
      {
        method: "POST",
        body: JSON.stringify({ approval_token: approvalToken }),
      }
    );
  },
  rejectProposal(proposalId: string) {
    return apiFetch<Record<string, unknown>>(
      `/api/trading/proposals/${proposalId}/reject`,
      { method: "POST" }
    );
  },
  sellMarket(positionId: string) {
    return apiFetch<Record<string, unknown>>(
      `/api/trading/positions/${positionId}/sell-market`,
      { method: "POST" }
    );
  },
  retryOco(positionId: string) {
    return apiFetch<Record<string, unknown>>(
      `/api/trading/positions/${positionId}/retry-oco`,
      { method: "POST" }
    );
  },
  dustToBnb() {
    return apiFetch<Record<string, unknown>>("/api/trading/dust-to-bnb", {
      method: "POST",
    });
  },
  syncPositions() {
    return apiFetch<{
      checked: number;
      closed_tp: number;
      closed_sl: number;
      still_open: number;
      updates: Array<Record<string, unknown>>;
    }>("/api/trading/positions/sync", { method: "POST" });
  },
  glossary() {
    return apiFetch<Record<string, unknown>>("/api/trading/glossary");
  },
};

export interface BillingConfig {
  mercado_pago_public_key: string | null;
  mercado_pago_configured: boolean;
  card_brick_enabled: boolean;
  sandbox_mode: boolean;
  pix_enabled: boolean;
  webhook_url: string | null;
}

export interface PixPaymentData {
  qr_code: string | null;
  qr_code_base64: string | null;
  ticket_url: string | null;
  expires_at: string | null;
  sandbox: boolean;
}

export interface PixChargeResponse {
  subscription?: Record<string, unknown>;
  transaction: PaymentTransaction;
  pix: PixPaymentData;
}

export interface CardCheckoutPayload {
  card_token?: string;
  payment_method_id?: string;
  issuer_id?: string | number;
  installments?: number;
  payer_email?: string;
  payer_doc_type?: string;
  payer_doc_number?: string;
  // Legacy sandbox-only fields
  card_number?: string;
  card_holder_name?: string;
  expiration_month?: number;
  expiration_year?: number;
  security_code?: string;
}

export const billingApi = {
  config() {
    return apiFetch<BillingConfig>("/api/billing/config", { authMode: "none" });
  },
  plans() {
    return apiFetch<Plan[]>("/api/billing/plans", { authMode: "none" });
  },
  subscribe(payload: { plan_slug: string } & CardCheckoutPayload) {
    return apiFetch<Record<string, unknown>>("/api/billing/subscribe", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },
  topupLlm(payload: { amount_brl: number } & CardCheckoutPayload) {
    return apiFetch<Record<string, unknown>>("/api/billing/topup-llm", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },
  pixSubscribe(payload: {
    plan_slug: string;
    payer_doc_type?: string;
    payer_doc_number?: string;
  }) {
    return apiFetch<PixChargeResponse>("/api/billing/pix/subscribe", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },
  pixTopupLlm(payload: {
    amount_brl: number;
    payer_doc_type?: string;
    payer_doc_number?: string;
  }) {
    return apiFetch<PixChargeResponse>("/api/billing/pix/topup-llm", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },
  transactionStatus(txId: string) {
    return apiFetch<{
      transaction: PaymentTransaction;
      llm_credit_balance_brl: string;
    }>(`/api/billing/transactions/${encodeURIComponent(txId)}/status`);
  },
  simulatePixApprove(txId: string) {
    return apiFetch<{
      transaction: PaymentTransaction;
      llm_credit_granted_brl: string;
      llm_credit_balance_brl: string;
    }>(`/api/billing/transactions/${encodeURIComponent(txId)}/simulate-pix-approve`, {
      method: "POST",
    });
  },
  transactions() {
    return apiFetch<PaymentTransaction[]>("/api/billing/transactions");
  },
};

export const supportApi = {
  listTickets() {
    return apiFetch<SupportTicket[]>("/api/support/tickets");
  },
  createTicket(payload: {
    subject: string;
    message: string;
    priority: "normal" | "high" | "urgent";
  }) {
    return apiFetch<SupportTicket>("/api/support/tickets", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },
  sendMessage(ticketId: string, body: string) {
    return apiFetch<{ message: SupportMessage; ticket: SupportTicket }>(
      `/api/support/tickets/${ticketId}/messages`,
      {
        method: "POST",
        body: JSON.stringify({ body }),
      }
    );
  },
};

export const adminApi = {
  overview() {
    return apiFetch<AdminOverview>("/api/admin/overview", { authMode: "admin" });
  },
  listClients(params?: { search?: string; payment_status?: string }) {
    const query = new URLSearchParams();
    if (params?.search) query.set("search", params.search);
    if (params?.payment_status && params.payment_status !== "all") {
      query.set("payment_status", params.payment_status);
    }
    const qs = query.toString() ? `?${query.toString()}` : "";
    return apiFetch<AdminClientRow[]>(`/api/admin/clients${qs}`, { authMode: "admin" });
  },
  async getClient(clientId: string): Promise<AdminClientDetail> {
    const raw = await apiFetch<Record<string, unknown>>(`/api/admin/clients/${clientId}`, {
      authMode: "admin",
    });
    if (raw && typeof raw === "object" && "profile" in raw && raw.profile && typeof raw.profile === "object") {
      const profile = raw.profile as Record<string, unknown>;
      return {
        ...(profile as unknown as AdminClientRow),
        subscription: (raw.subscription as SubscriptionSummary | null) ?? null,
        vault_secrets: (raw.vault_secrets as VaultSecret[]) ?? [],
        transactions: (raw.transactions as PaymentTransaction[]) ?? [],
        llm_ledger: (raw.llm_ledger as LlmLedgerEntry[]) ?? [],
        positions: (raw.positions as Position[]) ?? [],
        support_tickets: (raw.support_tickets as SupportTicket[]) ?? [],
      };
    }
    return raw as unknown as AdminClientDetail;
  },
  async updateClient(
    clientId: string,
    payload: {
      is_active?: boolean;
      llm_credit_adjustment_brl?: number;
      adjustment_reason?: string;
    }
  ): Promise<AdminClientDetail> {
    await apiFetch<Record<string, unknown>>(`/api/admin/clients/${clientId}`, {
      method: "PATCH",
      authMode: "admin",
      body: JSON.stringify(payload),
    });
    return adminApi.getClient(clientId);
  },
  listTickets(status?: string) {
    const qs = status && status !== "all" ? `?status=${encodeURIComponent(status)}` : "";
    return apiFetch<SupportTicket[]>(`/api/admin/support/tickets${qs}`, {
      authMode: "admin",
    });
  },
  replyTicket(ticketId: string, body: string) {
    return apiFetch<SupportTicket>(`/api/admin/support/tickets/${ticketId}/reply`, {
      method: "POST",
      authMode: "admin",
      body: JSON.stringify({ body }),
    });
  },
  updateTicketStatus(
    ticketId: string,
    status: "open" | "in_progress" | "resolved" | "closed"
  ) {
    return apiFetch<SupportTicket>(`/api/admin/support/tickets/${ticketId}/status`, {
      method: "PATCH",
      authMode: "admin",
      body: JSON.stringify({ status }),
    });
  },
  auditLogs(limit = 100) {
    return apiFetch<AuditLogRow[]>(`/api/admin/audit-logs?limit=${limit}`, {
      authMode: "admin",
    });
  },
};
