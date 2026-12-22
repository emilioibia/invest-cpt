"use client";

import React, { useEffect, useState } from "react";
import {
  AlertTriangle,
  BookOpen,
  CheckCircle2,
  CreditCard,
  KeyRound,
  Lock,
  PieChart,
  Receipt,
  SearchCheck,
  ShieldCheck,
  XCircle,
} from "lucide-react";
import {
  ApiError,
  formatBRL,
  formatPct,
  formatPrice,
  formatUSDT,
  ScannerCandidate,
  toNumber,
  tradingApi,
  vaultApi,
} from "@/lib/api";

export interface InlineCardContext {
  onRefreshAll: () => Promise<void> | void;
  onSendPrompt: (prompt: string) => Promise<void> | void;
  onNavigateTab: (tab: "chat" | "baskets" | "vault" | "billing" | "support") => void;
  onProposalExecuted?: (receipt: Record<string, unknown>) => void;
}

/* ----------------------------------------------------------------------------
 * 1. VaultInlineCard (card_type === "vault_input")
 * -------------------------------------------------------------------------- */
export function VaultInlineCard({
  payload,
  ctx,
}: {
  payload: Record<string, unknown>;
  ctx: InlineCardContext;
}) {
  const requestedKind = String(payload.target || payload.provider || "binance").toLowerCase();
  const [mode, setMode] = useState<"binance" | "gemini">(
    requestedKind.includes("gemini") ? "gemini" : "binance"
  );
  const [binanceKey, setBinanceKey] = useState("");
  const [binanceSecret, setBinanceSecret] = useState("");
  const [geminiKey, setGeminiKey] = useState("");
  const [saving, setSaving] = useState(false);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  async function handleSave(e: React.FormEvent) {
    e.preventDefault();
    setErrorMsg(null);
    setStatusMsg(null);
    setSaving(true);
    try {
      if (mode === "binance") {
        if (!binanceKey.trim() || !binanceSecret.trim()) {
          setErrorMsg("Informe tanto a API Key quanto a API Secret da Binance.");
          setSaving(false);
          return;
        }
        await vaultApi.save({
          secret_type: "binance_api_key",
          secret_value: binanceKey.trim(),
        });
        await vaultApi.save({
          secret_type: "binance_api_secret",
          secret_value: binanceSecret.trim(),
        });
        setBinanceKey("");
        setBinanceSecret("");
        setStatusMsg("Chaves Binance criptografadas (AES-256-GCM) e salvas no seu cofre.");
      } else {
        if (!geminiKey.trim()) {
          setErrorMsg("Informe sua Gemini API Key.");
          setSaving(false);
          return;
        }
        await vaultApi.save({
          secret_type: "gemini_api_key",
          secret_value: geminiKey.trim(),
        });
        setGeminiKey("");
        setStatusMsg("Chave Gemini (BYOK) salva no seu cofre com segurança.");
      }
      await ctx.onRefreshAll();
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.detail : "Erro ao salvar no cofre.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="inline-card inline-card--emerald">
      <div className="inline-card__head">
        <h4 className="inline-card__title">
          <Lock size={16} color="#3FB950" />
          Cofre Criptografado AES-256-GCM
        </h4>
        <div className="inline-actions" style={{ gap: 6 }}>
          <button
            type="button"
            className={`btn btn--sm ${mode === "binance" ? "btn--dark" : "btn--secondary"}`}
            onClick={() => setMode("binance")}
          >
            Binance Spot
          </button>
          <button
            type="button"
            className={`btn btn--sm ${mode === "gemini" ? "btn--dark" : "btn--secondary"}`}
            onClick={() => setMode("gemini")}
          >
            Gemini BYOK
          </button>
        </div>
      </div>

      <p style={{ margin: "0 0 12px", fontSize: 13, color: "var(--ink-secondary)" }}>
        Suas credenciais são enviadas diretamente ao cofre criptografado e{" "}
        <strong>nunca entram no histórico do chat</strong>.
      </p>

      {errorMsg ? (
        <div className="alert alert--crimson" style={{ marginBottom: 12 }}>
          <span>{errorMsg}</span>
        </div>
      ) : null}
      {statusMsg ? (
        <div className="alert alert--emerald" style={{ marginBottom: 12 }}>
          <ShieldCheck size={16} />
          <span>{statusMsg}</span>
        </div>
      ) : null}

      <form onSubmit={handleSave} style={{ display: "flex", flexDirection: "column", gap: 10 }}>
        {mode === "binance" ? (
          <>
            <div className="field">
              <label className="field__label">Binance API Key</label>
              <input
                type="password"
                className="input mono"
                placeholder="Cole sua API Key (somente leitura + Spot, sem saque)"
                value={binanceKey}
                onChange={(e) => setBinanceKey(e.target.value)}
                autoComplete="off"
              />
            </div>
            <div className="field">
              <label className="field__label">Binance API Secret</label>
              <input
                type="password"
                className="input mono"
                placeholder="Cole sua API Secret"
                value={binanceSecret}
                onChange={(e) => setBinanceSecret(e.target.value)}
                autoComplete="off"
              />
            </div>
          </>
        ) : (
          <div className="field">
            <label className="field__label">Google Gemini API Key (BYOK)</label>
            <input
              type="password"
              className="input mono"
              placeholder="AIza..."
              value={geminiKey}
              onChange={(e) => setGeminiKey(e.target.value)}
              autoComplete="off"
            />
          </div>
        )}

        <div className="inline-actions" style={{ marginTop: 4 }}>
          <button type="submit" className="btn btn--primary btn--sm" disabled={saving}>
            <KeyRound size={14} />
            {saving ? "Criptografando..." : "Salvar no Cofre"}
          </button>
          <button
            type="button"
            className="btn btn--ghost btn--sm"
            onClick={() => ctx.onNavigateTab("vault")}
          >
            Abrir Cofre &amp; IA completo
          </button>
        </div>
      </form>
    </div>
  );
}

/* ----------------------------------------------------------------------------
 * 2. ScannerInlineCard (card_type === "scanner_results")
 * -------------------------------------------------------------------------- */
export function ScannerInlineCard({
  payload,
  ctx,
}: {
  payload: Record<string, unknown>;
  ctx: InlineCardContext;
}) {
  const rawList =
    (payload.candidates as ScannerCandidate[] | undefined) ||
    (payload.results as ScannerCandidate[] | undefined) ||
    (payload.items as ScannerCandidate[] | undefined) ||
    [];
  const [creatingSymbol, setCreatingSymbol] = useState<string | null>(null);

  async function handlePropose(symbol: string) {
    setCreatingSymbol(symbol);
    try {
      await ctx.onSendPrompt(
        `Montar proposta de entrada 2:1 (+10% / -5%) para ${symbol} usando 1 cesta.`
      );
    } finally {
      setCreatingSymbol(null);
    }
  }

  return (
    <div className="inline-card">
      <div className="inline-card__head">
        <h4 className="inline-card__title">
          <SearchCheck size={16} color="#3FB950" />
          Varredura Binance Spot — 5 Filtros Técnicos
        </h4>
        <span className="badge badge--slate mono">{rawList.length} ativos avaliados</span>
      </div>

      {rawList.length === 0 ? (
        <p style={{ margin: 0, fontSize: 13.5, color: "var(--ink-secondary)" }}>
          Nenhum ativo retornado nesta varredura. Peça uma nova varredura quando desejar.
        </p>
      ) : (
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Par</th>
                <th>Tendência 1h/15m</th>
                <th>RSI (1h)</th>
                <th>Spread</th>
                <th>RVOL</th>
                <th>Order Book</th>
                <th>Score</th>
                <th>Ação</th>
              </tr>
            </thead>
            <tbody>
              {rawList.map((rawItem) => {
                const item = rawItem as ScannerCandidate & {
                  metrics?: Record<string, string | number | null | undefined>;
                  filters?: Record<string, boolean | undefined>;
                };
                const m = item.metrics || {};
                const f = item.filters || {};
                const rsi = toNumber(m.rsi_1h ?? item.rsi_1h ?? item.rsi, 0);
                const spread = toNumber(m.spread_pct ?? item.spread_pct, 0);
                const rvol = toNumber(m.rvol ?? item.rvol, 0);
                const bidPressure = toNumber(m.bid_pressure, 0);
                const score = toNumber(item.score ?? item.passed_filters, 0);
                const isEligible = Boolean(item.eligible ?? item.passed ?? score >= 70);
                const trendOk = Boolean(f.trend_aligned_1h_15m ?? item.ema_trend_ok);
                const trendLabel =
                  item.trend_1h && item.trend_15m
                    ? `${item.trend_1h}/${item.trend_15m}`
                    : trendOk
                    ? "Alta 1h/15m"
                    : "Mista";
                const obHealthy = f.order_book_healthy ?? item.orderbook_ok;
                const obLabel =
                  item.orderbook_status ||
                  (bidPressure > 0
                    ? `${Math.round(bidPressure * 100)}% ${obHealthy === false ? "Resist." : "Compr."}`
                    : obHealthy === true
                    ? "Comprador"
                    : obHealthy === false
                    ? "Resistência"
                    : "Neutro");

                return (
                  <tr key={item.symbol}>
                    <td>
                      <strong className="mono">{item.symbol}</strong>
                      {item.price || item.last_price ? (
                        <div className="mono" style={{ fontSize: 11.5, color: "var(--ink-muted)" }}>
                          {formatPrice(item.price ?? item.last_price)}
                        </div>
                      ) : null}
                    </td>
                    <td>
                      <span
                        className={`badge ${
                          trendOk || trendLabel.toLowerCase().includes("alta")
                            ? "badge--emerald"
                            : "badge--slate"
                        }`}
                      >
                        {trendLabel}
                      </span>
                    </td>
                    <td className="mono" style={{ color: rsi >= 75 ? "var(--accent-crimson)" : "inherit" }}>
                      {rsi > 0 ? rsi.toFixed(1) : "—"}
                    </td>
                    <td className="mono">{spread > 0 ? `${spread.toFixed(3)}%` : "—"}</td>
                    <td className="mono">{rvol > 0 ? `${rvol.toFixed(2)}x` : "—"}</td>
                    <td className="mono" style={{ fontSize: 12.5 }}>{obLabel}</td>
                    <td className="mono">
                      <strong>{score > 0 ? score.toFixed(1) : "—"}</strong>
                    </td>
                    <td>
                      <button
                        type="button"
                        className={`btn btn--sm ${isEligible ? "btn--primary" : "btn--secondary"}`}
                        style={{ whiteSpace: "nowrap" }}
                        disabled={creatingSymbol === item.symbol}
                        onClick={() => handlePropose(item.symbol)}
                      >
                        {creatingSymbol === item.symbol ? "Montando..." : "Entrada 2:1"}
                      </button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

/* ----------------------------------------------------------------------------
 * 3. TradeProposalCard (card_type === "trade_proposal")
 * -------------------------------------------------------------------------- */
export function TradeProposalCard({
  payload,
  ctx,
}: {
  payload: Record<string, unknown>;
  ctx: InlineCardContext;
}) {
  const proposalId = String(payload.proposal_id || payload.id || "");
  const symbol = String(payload.symbol || "BTCUSDT");
  const quoteQty = toNumber(
    (payload.quote_order_qty ?? payload.quote_usdt) as number | string,
    100
  );
  const estPrice = toNumber(
    (payload.estimated_price ?? payload.price) as number | string,
    0
  );
  const tpPct = toNumber(payload.take_profit_pct as number | string, 0.1);
  const slPct = toNumber(payload.stop_loss_pct as number | string, 0.05);
  const slLimitOffset = toNumber(payload.stop_limit_offset_pct as number | string, 0.005);
  const ocoPreview = (payload.oco_preview as Record<string, unknown> | undefined) || {};

  const tpPrice = toNumber(
    (ocoPreview.take_profit_price ?? payload.take_profit_price) as number | string,
    estPrice > 0 ? estPrice * (1 + (tpPct > 1 ? tpPct / 100 : tpPct)) : 0
  );
  const slTrigger = toNumber(
    (ocoPreview.stop_trigger_price ?? payload.stop_trigger_price) as number | string,
    estPrice > 0 ? estPrice * (1 - (slPct > 1 ? slPct / 100 : slPct)) : 0
  );
  const slLimit = toNumber(
    (ocoPreview.stop_limit_price ?? payload.stop_limit_price) as number | string,
    estPrice > 0
      ? estPrice *
          (1 -
            (slPct > 1 ? slPct / 100 : slPct) -
            (slLimitOffset > 1 ? slLimitOffset / 100 : slLimitOffset))
      : 0
  );

  const approvalToken = payload.approval_token ? String(payload.approval_token) : "";
  const bnbEnabled = payload.bnb_fee_enabled !== false;
  const expiresAt = payload.expires_at ? String(payload.expires_at) : null;

  const [status, setStatus] = useState<string>(String(payload.status || "pending"));
  const [busy, setBusy] = useState<"approve" | "reject" | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [receipt, setReceipt] = useState<Record<string, unknown> | null>(null);
  const [secondsLeft, setSecondsLeft] = useState<number | null>(null);

  useEffect(() => {
    if (!expiresAt || status !== "pending") return;
    const calc = () => {
      const diff = Math.max(0, Math.floor((new Date(expiresAt).getTime() - Date.now()) / 1000));
      setSecondsLeft(diff);
    };
    calc();
    const timer = window.setInterval(calc, 1000);
    return () => window.clearInterval(timer);
  }, [expiresAt, status]);

  async function handleApprove() {
    if (!proposalId) return;
    setBusy("approve");
    setErrorMsg(null);
    try {
      const res = await tradingApi.approveProposal(proposalId, approvalToken);
      setStatus("executed");
      const posObj = (res.position as Record<string, unknown> | undefined) || res;
      setReceipt(posObj);
      ctx.onProposalExecuted?.(res);
      await ctx.onRefreshAll();
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.detail : "Não foi possível aprovar a ordem.");
    } finally {
      setBusy(null);
    }
  }

  async function handleReject() {
    if (!proposalId) return;
    setBusy("reject");
    setErrorMsg(null);
    try {
      await tradingApi.rejectProposal(proposalId);
      setStatus("rejected");
      await ctx.onRefreshAll();
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.detail : "Erro ao recusar proposta.");
    } finally {
      setBusy(null);
    }
  }

  const isPending = status === "pending" && (secondsLeft === null || secondsLeft > 0);

  return (
    <div className="inline-card inline-card--emerald">
      <div className="inline-card__head">
        <h4 className="inline-card__title">
          <ShieldCheck size={17} color="#3FB950" />
          Revisão de Ordem 2:1 — <span className="mono">{symbol}</span>
        </h4>
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          {secondsLeft !== null && status === "pending" ? (
            <span className="badge badge--amber mono">
              Expira em {Math.floor(secondsLeft / 60)}:
              {String(secondsLeft % 60).padStart(2, "0")}
            </span>
          ) : null}
          <span
            className={`badge ${
              status === "executed"
                ? "badge--emerald"
                : status === "rejected" || secondsLeft === 0
                ? "badge--crimson"
                : "badge--slate"
            }`}
          >
            {status === "executed"
              ? "Executada + OCO"
              : status === "rejected"
              ? "Recusada"
              : secondsLeft === 0
              ? "Expirada"
              : "Aguardando sua aprovação"}
          </span>
        </div>
      </div>

      <div className="inline-grid">
        <div className="metric-tile">
          <span className="metric-tile__label">Valor da Cesta</span>
          <span className="metric-tile__val mono">{formatUSDT(quoteQty)}</span>
        </div>
        <div className="metric-tile">
          <span className="metric-tile__label">Preço Estimado</span>
          <span className="metric-tile__val mono">{formatPrice(estPrice)}</span>
        </div>
        <div className="metric-tile">
          <span className="metric-tile__label">Take Profit (+10%)</span>
          <span className="metric-tile__val mono" style={{ color: "#3FB950" }}>
            {formatPrice(tpPrice)}
          </span>
        </div>
        <div className="metric-tile">
          <span className="metric-tile__label">Stop Trigger (-5%)</span>
          <span className="metric-tile__val mono" style={{ color: "var(--accent-crimson)" }}>
            {formatPrice(slTrigger)}
          </span>
        </div>
        <div className="metric-tile">
          <span className="metric-tile__label">Stop Limite (-5,5%)</span>
          <span className="metric-tile__val mono" style={{ color: "var(--accent-crimson)" }}>
            {formatPrice(slLimit)}
          </span>
        </div>
        <div className="metric-tile">
          <span className="metric-tile__label">Taxa BNB</span>
          <span className="metric-tile__val">
            {bnbEnabled ? "Ativa (zero poeira)" : "Desativada"}
          </span>
        </div>
      </div>

      {errorMsg ? (
        <div className="alert alert--crimson" style={{ marginBottom: 12 }}>
          <span>{errorMsg}</span>
        </div>
      ) : null}

      {receipt ? (
        <div className="alert alert--emerald" style={{ marginBottom: 8 }}>
          <CheckCircle2 size={17} style={{ flexShrink: 0, marginTop: 1 }} />
          <div>
            <strong>Ordem executada com sucesso!</strong>{" "}
            {receipt.binance_buy_order_id ? (
              <span className="mono">Compra #{String(receipt.binance_buy_order_id)}</span>
            ) : null}{" "}
            {receipt.binance_oco_order_list_id ? (
              <span className="mono">• OCO #{String(receipt.binance_oco_order_list_id)}</span>
            ) : null}
          </div>
        </div>
      ) : null}

      {isPending ? (
        <div className="inline-actions">
          <button
            type="button"
            id={`approve-proposal-${proposalId}`}
            className="btn btn--primary btn--sm"
            disabled={busy !== null}
            onClick={handleApprove}
          >
            <CheckCircle2 size={15} />
            {busy === "approve" ? "Executando ordem..." : "Aprovar Compra + Travar OCO"}
          </button>
          <button
            type="button"
            id={`reject-proposal-${proposalId}`}
            className="btn btn--secondary btn--sm"
            disabled={busy !== null}
            onClick={handleReject}
          >
            <XCircle size={15} />
            {busy === "reject" ? "Recusando..." : "Recusar"}
          </button>
        </div>
      ) : (
        <div className="inline-actions">
          <button
            type="button"
            className="btn btn--secondary btn--sm"
            onClick={() => ctx.onNavigateTab("baskets")}
          >
            Ver em Minhas Cestas
          </button>
        </div>
      )}
    </div>
  );
}

/* ----------------------------------------------------------------------------
 * 4. OrderReceiptCard (card_type === "order_receipt")
 * -------------------------------------------------------------------------- */
export function OrderReceiptCard({
  payload,
  ctx,
}: {
  payload: Record<string, unknown>;
  ctx: InlineCardContext;
}) {
  return (
    <div className="inline-card inline-card--emerald">
      <div className="inline-card__head">
        <h4 className="inline-card__title">
          <Receipt size={16} color="#3FB950" />
          Recibo de Execução — <span className="mono">{String(payload.symbol || "")}</span>
        </h4>
        <span className="badge badge--emerald">OCO 24/7 Ativa</span>
      </div>

      <div className="inline-grid">
        <div className="metric-tile">
          <span className="metric-tile__label">ID Ordem Compra</span>
          <span className="metric-tile__val mono">
            {String(payload.binance_buy_order_id || payload.buy_order_id || "—")}
          </span>
        </div>
        <div className="metric-tile">
          <span className="metric-tile__label">ID Trava OCO</span>
          <span className="metric-tile__val mono">
            {String(payload.binance_oco_order_list_id || payload.oco_order_list_id || "—")}
          </span>
        </div>
        <div className="metric-tile">
          <span className="metric-tile__label">Preço de Entrada</span>
          <span className="metric-tile__val mono">
            {formatPrice(payload.entry_price as number | string)}
          </span>
        </div>
        <div className="metric-tile">
          <span className="metric-tile__label">Take Profit (+10%)</span>
          <span className="metric-tile__val mono" style={{ color: "#3FB950" }}>
            {formatPrice(payload.take_profit_price as number | string)}
          </span>
        </div>
        <div className="metric-tile">
          <span className="metric-tile__label">Stop Loss (-5%)</span>
          <span className="metric-tile__val mono" style={{ color: "var(--accent-crimson)" }}>
            {formatPrice(payload.stop_trigger_price as number | string)}
          </span>
        </div>
      </div>

      <button
        type="button"
        className="btn btn--secondary btn--sm"
        onClick={() => ctx.onNavigateTab("baskets")}
      >
        Acompanhar em Minhas Cestas
      </button>
    </div>
  );
}

/* ----------------------------------------------------------------------------
 * 5. DidacticTipCard (card_type === "didactic_tip")
 * -------------------------------------------------------------------------- */
export function DidacticTipCard({ payload }: { payload: Record<string, unknown> }) {
  const title = String(payload.title || payload.term || "Conceito de Mercado");
  const summary = String(payload.summary || payload.explanation || payload.body || "");
  const example = payload.clean_b_rule
    ? String(payload.clean_b_rule)
    : payload.example
    ? String(payload.example)
    : null;

  return (
    <div className="inline-card" style={{ backgroundColor: "var(--bg-subtle)", borderColor: "var(--accent-blue-border)" }}>
      <div className="inline-card__head" style={{ marginBottom: 8 }}>
        <h4 className="inline-card__title">
          <BookOpen size={16} color="#3FB950" />
          Guia Didático: {title}
        </h4>
        <span className="badge badge--slate">Educação Cripto</span>
      </div>
      {summary ? (
        <p style={{ margin: 0, fontSize: 13.5, color: "var(--ink-secondary)", lineHeight: 1.6 }}>
          {summary}
        </p>
      ) : null}
      {example ? (
        <div
          style={{
            marginTop: 10,
            padding: "10px 12px",
            borderRadius: 8,
            backgroundColor: "var(--bg-surface)",
            border: "1px solid var(--border-hairline)",
            fontSize: 13,
            color: "var(--ink-primary)",
          }}
        >
          <strong>Na prática da Bclean:</strong> {example}
        </div>
      ) : null}
    </div>
  );
}

/* ----------------------------------------------------------------------------
 * 6. PortfolioSummaryCard (card_type === "portfolio_summary")
 * -------------------------------------------------------------------------- */
export function PortfolioSummaryCard({
  payload,
  ctx,
}: {
  payload: Record<string, unknown>;
  ctx: InlineCardContext;
}) {
  const summary = (payload.summary as Record<string, unknown> | undefined) || {};
  const openPositions = Array.isArray(payload.open_positions) ? payload.open_positions : [];
  const usdt = toNumber(
    (payload.available_usdt ?? payload.usdt_free) as number | string,
    0
  );
  const bnb = toNumber(
    (payload.bnb_balance ?? payload.bnb_free) as number | string,
    0
  );
  const openCount = toNumber(
    (summary.open_baskets_used ?? payload.open_positions_count ?? openPositions.length) as
      | number
      | string,
    0
  );
  const basketCount = toNumber(
    (summary.max_baskets ?? payload.basket_count) as number | string,
    6
  );
  const mode = String(payload.trading_mode || "paper");

  return (
    <div className="inline-card">
      <div className="inline-card__head">
        <h4 className="inline-card__title">
          <PieChart size={16} color="#3FB950" />
          Resumo da Carteira &amp; Cestas
        </h4>
        <span className={`badge ${mode === "live" ? "badge--emerald" : "badge--amber"}`}>
          {mode === "live" ? "Binance Real" : mode === "testnet" ? "Testnet" : "Paper Simulador"}
        </span>
      </div>

      <div className="inline-grid">
        <div className="metric-tile">
          <span className="metric-tile__label">USDT Livre</span>
          <span className="metric-tile__val mono">{formatUSDT(usdt)}</span>
        </div>
        <div className="metric-tile">
          <span className="metric-tile__label">Saldo BNB (Taxas)</span>
          <span className="metric-tile__val mono">{bnb.toFixed(4)} BNB</span>
        </div>
        <div className="metric-tile">
          <span className="metric-tile__label">Cestas Abertas</span>
          <span className="metric-tile__val mono">
            {openCount}/{basketCount}
          </span>
        </div>
      </div>

      <button
        type="button"
        className="btn btn--secondary btn--sm"
        onClick={() => ctx.onNavigateTab("baskets")}
      >
        Gerenciar Minhas Cestas
      </button>
    </div>
  );
}

/* ----------------------------------------------------------------------------
 * 7. LlmTopupCard (card_type === "llm_topup_needed")
 * -------------------------------------------------------------------------- */
export function LlmTopupCard({
  payload,
  ctx,
}: {
  payload: Record<string, unknown>;
  ctx: InlineCardContext;
}) {
  const balance = toNumber(
    (payload.balance_brl ?? payload.llm_credit_balance_brl) as number | string | null | undefined,
    0
  );
  return (
    <div className="inline-card inline-card--amber">
      <div className="inline-card__head">
        <h4 className="inline-card__title">
          <AlertTriangle size={16} color="#D29922" />
          Créditos de IA insuficientes
        </h4>
        <span className="badge badge--amber mono">Saldo: {formatBRL(balance)}</span>
      </div>
      <p style={{ margin: "0 0 14px", fontSize: 13.5, color: "var(--ink-secondary)" }}>
        Você pode recarregar seus créditos de IA via cartão ou conectar sua própria chave gratuita
        do Google Gemini (<strong>BYOK</strong>) sem custo adicional.
      </p>
      <div className="inline-actions">
        <button
          type="button"
          className="btn btn--primary btn--sm"
          onClick={() => ctx.onNavigateTab("billing")}
        >
          <CreditCard size={14} />
          Recarregar Créditos IA
        </button>
        <button
          type="button"
          className="btn btn--secondary btn--sm"
          onClick={() => ctx.onNavigateTab("vault")}
        >
          <KeyRound size={14} />
          Usar minha chave Gemini (BYOK)
        </button>
      </div>
    </div>
  );
}

/* ----------------------------------------------------------------------------
 * Dispatcher
 * -------------------------------------------------------------------------- */
export function ChatInlineCard({
  cardType,
  payload,
  ctx,
}: {
  cardType?: string | null;
  payload: Record<string, unknown> | null;
  ctx: InlineCardContext;
}) {
  if (!cardType) return null;
  const safePayload = payload || {};

  switch (cardType) {
    case "vault_input":
      return <VaultInlineCard payload={safePayload} ctx={ctx} />;
    case "scanner_results":
      return <ScannerInlineCard payload={safePayload} ctx={ctx} />;
    case "trade_proposal":
      return <TradeProposalCard payload={safePayload} ctx={ctx} />;
    case "order_receipt":
      return <OrderReceiptCard payload={safePayload} ctx={ctx} />;
    case "didactic_tip":
      return <DidacticTipCard payload={safePayload} />;
    case "portfolio_summary":
      return <PortfolioSummaryCard payload={safePayload} ctx={ctx} />;
    case "llm_topup_needed":
      return <LlmTopupCard payload={safePayload} ctx={ctx} />;
    default:
      if (Object.keys(safePayload).length === 0) return null;
      return (
        <div className="inline-card">
          <div className="inline-card__head">
            <h4 className="inline-card__title">{cardType}</h4>
            <span className="badge badge--slate mono">
              {formatPct(toNumber(safePayload.confidence as number, 0))}
            </span>
          </div>
          <pre
            className="mono"
            style={{ margin: 0, fontSize: 12, overflowX: "auto", color: "var(--ink-secondary)" }}
          >
            {JSON.stringify(safePayload, null, 2)}
          </pre>
        </div>
      );
  }
}
