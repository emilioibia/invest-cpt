"use client";

import React, { useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Coins,
  RefreshCw,
  Search,
  ShieldAlert,
  ShieldCheck,
  TrendingUp,
} from "lucide-react";
import {
  ApiError,
  formatDateTime,
  formatPct,
  formatPrice,
  formatUSDT,
  PortfolioResponse,
  Position,
  toNumber,
  tradingApi,
  UserProfile,
} from "@/lib/api";

interface BasketsViewProps {
  profile: UserProfile;
  portfolio: PortfolioResponse | null;
  onRefresh: () => Promise<void>;
  onTriggerChatScan: () => void;
}

function getOcoProgressPct(pos: Position): number {
  const entry = toNumber(pos.entry_price, 0);
  const current = toNumber(
    pos.mark_price ?? pos.current_price ?? pos.exit_price ?? pos.entry_price,
    entry
  );
  const sl = toNumber(pos.stop_trigger_price, entry * 0.95);
  const tp = toNumber(pos.take_profit_price, entry * 1.1);
  if (tp <= sl) return 33.3;
  const ratio = ((current - sl) / (tp - sl)) * 100;
  return Math.max(2, Math.min(98, ratio));
}

function statusBadge(status: string) {
  switch (status) {
    case "open_oco":
      return <span className="badge badge--emerald">OCO 24/7 Travada</span>;
    case "open_unprotected":
      return <span className="badge badge--crimson">Sem OCO — Ação necessária</span>;
    case "closed_tp":
      return <span className="badge badge--emerald">Encerrada no Lucro (+10%)</span>;
    case "closed_sl":
      return <span className="badge badge--crimson">Protegida no Stop (-5%)</span>;
    case "closed_manual":
      return <span className="badge badge--slate">Venda Manual (USDT)</span>;
    default:
      return <span className="badge badge--slate">{status}</span>;
  }
}

export function BasketsView({
  profile,
  portfolio,
  onRefresh,
  onTriggerChatScan,
}: BasketsViewProps) {
  const [busyId, setBusyId] = useState<string | null>(null);
  const [dustBusy, setDustBusy] = useState(false);
  const [syncBusy, setSyncBusy] = useState(false);
  const [notice, setNotice] = useState<{ kind: "emerald" | "crimson"; text: string } | null>(null);

  const allPositions: Position[] = portfolio?.positions || [
    ...(portfolio?.open_positions || []),
    ...(portfolio?.closed_positions || []),
  ];
  const openPositions = allPositions.filter(
    (p) => p.status === "open_oco" || p.status === "open_unprotected"
  );
  const closedPositions = allPositions.filter(
    (p) => p.status !== "open_oco" && p.status !== "open_unprotected"
  );

  const usdtFree = toNumber(portfolio?.available_usdt ?? portfolio?.usdt_free, 0);
  const bnbFree = toNumber(portfolio?.bnb_balance ?? portfolio?.bnb_free, 0);
  const basketCount = portfolio?.basket_count ?? profile.basket_count ?? 6;

  async function handleDustToBnb() {
    setDustBusy(true);
    setNotice(null);
    try {
      const res = await tradingApi.dustToBnb();
      const msg =
        (res.message as string) ||
        (res.detail as string) ||
        "Conversão de poeira para BNB concluída com sucesso.";
      setNotice({ kind: "emerald", text: msg });
      await onRefresh();
    } catch (err) {
      setNotice({
        kind: "crimson",
        text: err instanceof ApiError ? err.detail : "Não foi possível converter poeira para BNB.",
      });
    } finally {
      setDustBusy(false);
    }
  }

  async function handleSellMarket(pos: Position) {
    setBusyId(`sell-${pos.id}`);
    setNotice(null);
    try {
      await tradingApi.sellMarket(pos.id);
      setNotice({
        kind: "emerald",
        text: `Posição ${pos.symbol} vendida a mercado para USDT com sucesso.`,
      });
      await onRefresh();
    } catch (err) {
      setNotice({
        kind: "crimson",
        text: err instanceof ApiError ? err.detail : `Erro ao vender ${pos.symbol}.`,
      });
    } finally {
      setBusyId(null);
    }
  }

  async function handleRetryOco(pos: Position) {
    setBusyId(`oco-${pos.id}`);
    setNotice(null);
    try {
      await tradingApi.retryOco(pos.id);
      setNotice({
        kind: "emerald",
        text: `Trava OCO (+10% / -5%) reativada com sucesso para ${pos.symbol}.`,
      });
      await onRefresh();
    } catch (err) {
      setNotice({
        kind: "crimson",
        text: err instanceof ApiError ? err.detail : `Não foi possível travar OCO em ${pos.symbol}.`,
      });
    } finally {
      setBusyId(null);
    }
  }

  async function handleSyncOcos() {
    setSyncBusy(true);
    setNotice(null);
    try {
      const res = await tradingApi.syncPositions();
      const closed = res.closed_tp + res.closed_sl;
      setNotice({
        kind: "emerald",
        text:
          closed > 0
            ? `Sincronização concluída: ${res.closed_tp} alvo(s) de lucro e ${res.closed_sl} proteção(ões) encerradas.`
            : `Sincronização concluída: ${res.checked} posição(ões) OCO verificada(s) e ativa(s).`,
      });
      await onRefresh();
    } catch (err) {
      setNotice({
        kind: "crimson",
        text: err instanceof ApiError ? err.detail : "Não foi possível sincronizar as posições OCO.",
      });
    } finally {
      setSyncBusy(false);
    }
  }

  return (
    <div className="subview-scroll">
      <div className="subview-container">
        <div className="subview-top">
          <div>
            <h1 className="subview-title">Minhas Cestas &amp; Posições OCO</h1>
            <p className="subview-sub">
              Acompanhe seus saldos em USDT/BNB e cada cesta independente com alvo +10% e proteção -5%.
            </p>
          </div>
          <div className="inline-actions">
            <button
              type="button"
              id="baskets-sync-btn"
              className="btn btn--secondary btn--sm"
              disabled={syncBusy}
              onClick={handleSyncOcos}
            >
              <RefreshCw size={15} />
              {syncBusy ? "Sincronizando..." : "Sincronizar OCOs"}
            </button>
            <button
              type="button"
              id="baskets-dust-btn"
              className="btn btn--secondary btn--sm"
              disabled={dustBusy}
              onClick={handleDustToBnb}
            >
              <Coins size={15} />
              {dustBusy ? "Convertendo..." : "Converter poeira para BNB"}
            </button>
            <button
              type="button"
              id="baskets-scan-btn"
              className="btn btn--primary btn--sm"
              onClick={onTriggerChatScan}
            >
              <Search size={15} />
              Varrer mercado
            </button>
          </div>
        </div>

        {/* Safety Lock Indicator */}
        <div className="alert alert--emerald">
          <ShieldCheck size={18} style={{ flexShrink: 0, marginTop: 1 }} />
          <div>
            <strong>Motor automático: IDLE — somente sob sua aprovação.</strong> Nenhuma compra é
            aberta automaticamente. Apenas suas travas OCO aprovadas ficam monitorando saída na
            Binance 24/7.
          </div>
        </div>

        {notice ? (
          <div className={`alert alert--${notice.kind}`}>
            {notice.kind === "emerald" ? <CheckCircle2 size={17} /> : <AlertTriangle size={17} />}
            <span>{notice.text}</span>
          </div>
        ) : null}

        {/* KPI Cards */}
        <div className="stats-grid">
          <div className="stat-card">
            <div className="stat-card__label">Saldo Livre USDT</div>
            <div className="stat-card__value mono">{formatUSDT(usdtFree)}</div>
            <div className="stat-card__foot">
              ~{formatUSDT(basketCount > 0 ? usdtFree / Math.max(1, basketCount - openPositions.length) : 0)} por cesta livre
            </div>
          </div>

          <div className="stat-card">
            <div className="stat-card__label">Saldo BNB (Taxas)</div>
            <div className="stat-card__value mono">{bnbFree.toFixed(4)} BNB</div>
            <div className="stat-card__foot">
              {profile.bnb_fee_enabled ? "Desconto BNB ativo (zero poeira)" : "Taxa padrão"}
            </div>
          </div>

          <div className="stat-card">
            <div className="stat-card__label">Cestas Abertas</div>
            <div className="stat-card__value mono">
              {openPositions.length} / {basketCount}
            </div>
            <div className="stat-card__foot">Estratégia assimétrica 2:1</div>
          </div>

          <div className="stat-card">
            <div className="stat-card__label">Modo de Execução</div>
            <div className="stat-card__value" style={{ fontSize: 18 }}>
              {profile.trading_mode === "live"
                ? "Binance Real"
                : profile.trading_mode === "testnet"
                ? "Binance Testnet"
                : "Paper Simulador"}
            </div>
            <div className="stat-card__foot">
              <button
                type="button"
                className="btn btn--ghost btn--sm"
                style={{ padding: "2px 0", height: "auto" }}
                onClick={() => onRefresh()}
              >
                <RefreshCw size={12} /> Atualizar saldos
              </button>
            </div>
          </div>
        </div>

        {/* Open Positions */}
        <section style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          <h2 style={{ margin: 0, fontSize: 16, fontWeight: 700 }}>
            Posições Abertas ({openPositions.length})
          </h2>

          {openPositions.length === 0 ? (
            <div className="panel" style={{ textAlign: "center", padding: "36px 20px" }}>
              <TrendingUp size={26} color="#64748B" style={{ marginBottom: 10 }} />
              <div style={{ fontWeight: 600, marginBottom: 6 }}>
                Nenhuma cesta aberta no momento
              </div>
              <p style={{ margin: "0 0 16px", fontSize: 13.5, color: "var(--ink-secondary)" }}>
                Peça uma varredura dos 5 filtros técnicos no chat para avaliar oportunidades 2:1.
              </p>
              <button
                type="button"
                className="btn btn--primary btn--sm"
                onClick={onTriggerChatScan}
              >
                Varrer mercado agora
              </button>
            </div>
          ) : (
            openPositions.map((pos) => {
              const entry = toNumber(pos.entry_price, 0);
              const current = toNumber(pos.current_price ?? pos.entry_price, entry);
              const pnlPct =
                pos.unrealized_pnl_pct !== undefined && pos.unrealized_pnl_pct !== null
                  ? toNumber(pos.unrealized_pnl_pct, 0)
                  : entry > 0
                  ? ((current - entry) / entry) * 100
                  : 0;
              const markerLeft = getOcoProgressPct(pos);

              return (
                <article key={pos.id} className="position-card">
                  <div className="position-head">
                    <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
                      <strong className="mono" style={{ fontSize: 17 }}>
                        {pos.symbol}
                      </strong>
                      {statusBadge(pos.status)}
                      <span className="mono" style={{ fontSize: 12.5, color: "var(--ink-muted)" }}>
                        Qtd: {toNumber(pos.quantity).toFixed(5)} {pos.base_asset} •{" "}
                        {formatUSDT(pos.quote_spent_usdt)}
                      </span>
                    </div>

                    <div className="inline-actions">
                      {pos.status === "open_unprotected" ? (
                        <button
                          type="button"
                          className="btn btn--amber-soft btn--sm"
                          disabled={busyId === `oco-${pos.id}`}
                          onClick={() => handleRetryOco(pos)}
                        >
                          <ShieldAlert size={14} />
                          {busyId === `oco-${pos.id}` ? "Travando OCO..." : "Tentar Travar OCO"}
                        </button>
                      ) : null}
                      <button
                        type="button"
                        className="btn btn--danger-soft btn--sm"
                        disabled={busyId === `sell-${pos.id}`}
                        onClick={() => handleSellMarket(pos)}
                      >
                        {busyId === `sell-${pos.id}` ? "Vendendo..." : "Vender a Mercado (USDT)"}
                      </button>
                    </div>
                  </div>

                  {/* Visual OCO Progress Bar (-5% SL -> 0% Entry -> +10% TP) */}
                  <div className="oco-bar">
                    <div className="oco-bar__track">
                      <div className="oco-bar__entry-mark" title="Preço de Entrada (0%)" />
                      <div
                        className="oco-bar__marker"
                        style={{ left: `${markerLeft}%` }}
                        title={`Preço atual: ${formatPrice(current)}`}
                      />
                    </div>
                    <div className="oco-bar__labels mono">
                      <span style={{ color: "var(--accent-crimson)" }}>
                        Stop -5%: {formatPrice(pos.stop_trigger_price)}
                      </span>
                      <span style={{ color: "var(--ink-primary)", fontWeight: 600 }}>
                        Entrada: {formatPrice(entry)} ({formatPct(pnlPct, true)})
                      </span>
                      <span style={{ color: "var(--accent-emerald)" }}>
                        Alvo +10%: {formatPrice(pos.take_profit_price)}
                      </span>
                    </div>
                  </div>

                  {pos.error_detail ? (
                    <div className="alert alert--amber" style={{ padding: "8px 12px", fontSize: 12.5 }}>
                      <AlertTriangle size={15} />
                      <span>{pos.error_detail}</span>
                    </div>
                  ) : null}

                  <div
                    className="mono"
                    style={{
                      display: "flex",
                      flexWrap: "wrap",
                      gap: 16,
                      fontSize: 12,
                      color: "var(--ink-muted)",
                    }}
                  >
                    <span>Abertura: {formatDateTime(pos.opened_at)}</span>
                    {pos.binance_buy_order_id ? <span>Buy #{pos.binance_buy_order_id}</span> : null}
                    {pos.binance_oco_order_list_id ? (
                      <span>OCO #{pos.binance_oco_order_list_id}</span>
                    ) : null}
                  </div>
                </article>
              );
            })
          )}
        </section>

        {/* Closed Positions History */}
        <section style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          <h2 style={{ margin: 0, fontSize: 16, fontWeight: 700 }}>
            Histórico de Cestas Encerradas ({closedPositions.length})
          </h2>

          {closedPositions.length === 0 ? (
            <div className="panel" style={{ fontSize: 13.5, color: "var(--ink-muted)" }}>
              Suas operações encerradas por Take Profit, Stop Loss ou venda manual aparecerão aqui.
            </div>
          ) : (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Par</th>
                    <th>Status</th>
                    <th>Entrada</th>
                    <th>Saída</th>
                    <th>Resultado (USDT)</th>
                    <th>Encerrada em</th>
                  </tr>
                </thead>
                <tbody>
                  {closedPositions.map((pos) => {
                    const pnl = toNumber(pos.realized_pnl_usdt, 0);
                    return (
                      <tr key={pos.id}>
                        <td className="mono">
                          <strong>{pos.symbol}</strong>
                        </td>
                        <td>{statusBadge(pos.status)}</td>
                        <td className="mono">{formatPrice(pos.entry_price)}</td>
                        <td className="mono">{formatPrice(pos.exit_price)}</td>
                        <td
                          className="mono"
                          style={{
                            fontWeight: 600,
                            color:
                              pnl > 0
                                ? "var(--accent-emerald)"
                                : pnl < 0
                                ? "var(--accent-crimson)"
                                : "var(--ink-secondary)",
                          }}
                        >
                          {pnl > 0 ? "+" : ""}
                          {formatUSDT(pnl)}
                        </td>
                        <td className="mono" style={{ color: "var(--ink-muted)" }}>
                          {formatDateTime(pos.closed_at || pos.opened_at)}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
