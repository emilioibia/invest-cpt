"use client";

import React, { useEffect, useState } from "react";
import {
  AlertCircle,
  CheckCircle2,
  CreditCard,
  Receipt,
  Sparkles,
  Wallet,
} from "lucide-react";
import {
  ApiError,
  billingApi,
  chatApi,
  FALLBACK_PLANS,
  formatBRL,
  formatDateTime,
  LlmLedgerEntry,
  PaymentTransaction,
  Plan,
  toNumber,
  UserProfile,
} from "@/lib/api";

interface BillingViewProps {
  profile: UserProfile;
  initialPlanSlug?: string;
  onRefresh: () => Promise<void>;
}

const ENTRY_TYPE_LABELS: Record<string, string> = {
  initial_plan_bonus: "Bônus Inicial (50%)",
  topup: "Recarga de IA",
  usage_debit: "Uso do Assistente",
  admin_adjustment: "Ajuste Administrativo",
};

export function BillingView({ profile, initialPlanSlug, onRefresh }: BillingViewProps) {
  const [plans, setPlans] = useState<Plan[]>(FALLBACK_PLANS);
  const [ledger, setLedger] = useState<LlmLedgerEntry[]>([]);
  const [transactions, setTransactions] = useState<PaymentTransaction[]>([]);

  const [checkoutTab, setCheckoutTab] = useState<"plan" | "topup">("plan");
  const [selectedPlan, setSelectedPlan] = useState(
    initialPlanSlug || profile.subscription?.plan_slug || "clean_pro"
  );
  const [topupAmount, setTopupAmount] = useState("50");

  const [cardNumber, setCardNumber] = useState("");
  const [cardHolder, setCardHolder] = useState(profile.full_name || "");
  const [expMonth, setExpMonth] = useState("12");
  const [expYear, setExpYear] = useState("2029");
  const [cvv, setCvv] = useState("");
  const [cpf, setCpf] = useState("");

  const [submitting, setSubmitting] = useState(false);
  const [notice, setNotice] = useState<{ kind: "emerald" | "crimson"; text: string } | null>(null);

  useEffect(() => {
    if (initialPlanSlug) {
      setSelectedPlan(initialPlanSlug);
      setCheckoutTab("plan");
    }
  }, [initialPlanSlug]);

  async function loadBillingData() {
    const [plansRes, ledgerRes, txRes] = await Promise.allSettled([
      billingApi.plans(),
      chatApi.ledger(),
      billingApi.transactions(),
    ]);
    if (plansRes.status === "fulfilled" && Array.isArray(plansRes.value) && plansRes.value.length) {
      setPlans(plansRes.value);
    }
    if (ledgerRes.status === "fulfilled" && Array.isArray(ledgerRes.value)) {
      setLedger(ledgerRes.value);
    }
    if (txRes.status === "fulfilled" && Array.isArray(txRes.value)) {
      setTransactions(txRes.value);
    }
  }

  useEffect(() => {
    loadBillingData();
  }, []);

  async function handleCheckoutSubmit(e: React.FormEvent) {
    e.preventDefault();
    setNotice(null);
    const cleanedCard = cardNumber.replace(/\D/g, "");
    if (cleanedCard.length < 13 || cleanedCard.length > 19) {
      setNotice({ kind: "crimson", text: "Informe um número de cartão válido (13 a 19 dígitos)." });
      return;
    }

    setSubmitting(true);
    try {
      if (checkoutTab === "plan") {
        await billingApi.subscribe({
          plan_slug: selectedPlan,
          card_number: cleanedCard,
          card_holder_name: cardHolder.trim(),
          expiration_month: Number(expMonth),
          expiration_year: Number(expYear),
          security_code: cvv.trim(),
          payer_doc_number: cpf.replace(/\D/g, "") || undefined,
        });
        setNotice({
          kind: "emerald",
          text: "Assinatura confirmada! Seu plano está ativo e o bônus de 50% em créditos de IA (1º cadastro) foi aplicado.",
        });
      } else {
        await billingApi.topupLlm({
          amount_brl: Number(topupAmount),
          card_number: cleanedCard,
          card_holder_name: cardHolder.trim(),
          expiration_month: Number(expMonth),
          expiration_year: Number(expYear),
          security_code: cvv.trim(),
        });
        setNotice({
          kind: "emerald",
          text: `Recarga de ${formatBRL(Number(topupAmount))} em créditos de IA aprovada com sucesso.`,
        });
      }
      setCardNumber("");
      setCvv("");
      await Promise.all([onRefresh(), loadBillingData()]);
    } catch (err) {
      setNotice({
        kind: "crimson",
        text: err instanceof ApiError ? err.detail : "Não foi possível processar o pagamento.",
      });
    } finally {
      setSubmitting(false);
    }
  }

  const activePlanObj = plans.find((p) => p.slug === selectedPlan) || plans[1] || plans[0];

  return (
    <div className="subview-scroll">
      <div className="subview-container">
        <div>
          <h1 className="subview-title">Planos, Assinatura &amp; Créditos de IA</h1>
          <p className="subview-sub">
            Gerencie sua assinatura mensal via Mercado Pago, acompanhe seu bônus de 50% em IA e
            consulte o extrato transparente de consumo.
          </p>
        </div>

        {notice ? (
          <div className={`alert alert--${notice.kind}`}>
            {notice.kind === "emerald" ? <CheckCircle2 size={17} /> : <AlertCircle size={17} />}
            <span>{notice.text}</span>
          </div>
        ) : null}

        {/* Active Plan & Credits Overview */}
        <div className="two-col">
          <div className="panel">
            <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
              <h2 className="panel__title" style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <CreditCard size={17} color="#3FB950" />
                Assinatura Atual
              </h2>
              <span
                className={`badge ${
                  profile.subscription?.status === "active" ? "badge--emerald" : "badge--amber"
                }`}
              >
                {profile.subscription?.status === "active"
                  ? "Ativa"
                  : profile.subscription
                  ? profile.subscription.status
                  : "Sem plano ativo"}
              </span>
            </div>

            {profile.subscription ? (
              <div style={{ marginTop: 12, display: "flex", flexDirection: "column", gap: 8 }}>
                <div style={{ fontSize: 20, fontWeight: 700 }}>
                  {profile.subscription.plan_name}{" "}
                  <span className="mono" style={{ fontSize: 15, color: "var(--ink-secondary)" }}>
                    ({formatBRL(profile.subscription.price_brl)}/mês)
                  </span>
                </div>
                <div style={{ fontSize: 13.5, color: "var(--ink-secondary)" }}>
                  Pagamento: <strong>{profile.subscription.payment_status}</strong>
                  {profile.subscription.card_last4 ? (
                    <span className="mono">
                      {" "}
                      • {profile.subscription.card_brand || "Cartão"} ••••
                      {profile.subscription.card_last4}
                    </span>
                  ) : null}
                </div>
                {profile.subscription.current_period_end ? (
                  <div style={{ fontSize: 12.5, color: "var(--ink-muted)" }}>
                    Próxima renovação: {formatDateTime(profile.subscription.current_period_end)}
                  </div>
                ) : null}
              </div>
            ) : (
              <p className="panel__desc" style={{ marginTop: 10, marginBottom: 0 }}>
                Você ainda não possui assinatura ativa. Escolha um plano abaixo para liberar mais
                cestas e receber <strong>50% do valor em créditos de IA no 1º cadastro</strong>.
              </p>
            )}
          </div>

          <div className="panel">
            <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
              <h2 className="panel__title" style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <Wallet size={17} color="#3FB950" />
                Saldo de Créditos de IA
              </h2>
              <span className="badge badge--slate">
                {profile.llm_mode === "byok_gemini" ? "BYOK Gemini Ativo" : "Créditos Plataforma"}
              </span>
            </div>
            <div
              className="mono"
              style={{ fontSize: 30, fontWeight: 700, margin: "12px 0 6px", color: "var(--ink-primary)" }}
            >
              {formatBRL(profile.llm_credit_balance_brl)}
            </div>
            <p style={{ margin: 0, fontSize: 13, color: "var(--ink-secondary)" }}>
              Cada resposta do assistente com créditos da plataforma é registrada no extrato abaixo.
              No modo <strong>BYOK Gemini</strong>, seu saldo não é debitado.
            </p>
          </div>
        </div>

        {/* Checkout Card (Mercado Pago) */}
        <section className="panel">
          <div
            style={{
              display: "flex",
              flexWrap: "wrap",
              alignItems: "center",
              justifyContent: "space-between",
              gap: 12,
              marginBottom: 18,
            }}
          >
            <div>
              <h2 className="panel__title">Checkout Seguro (Cartão de Crédito • Mercado Pago)</h2>
              <p className="panel__desc" style={{ marginBottom: 0 }}>
                Assine ou altere seu plano, ou faça uma recarga avulsa de créditos de IA.
              </p>
            </div>
            <div className="inline-actions">
              <button
                type="button"
                id="billing-tab-plan"
                className={`btn btn--sm ${checkoutTab === "plan" ? "btn--dark" : "btn--secondary"}`}
                onClick={() => setCheckoutTab("plan")}
              >
                Assinar Plano (50% Bônus IA)
              </button>
              <button
                type="button"
                id="billing-tab-topup"
                className={`btn btn--sm ${checkoutTab === "topup" ? "btn--dark" : "btn--secondary"}`}
                onClick={() => setCheckoutTab("topup")}
              >
                Recarga de Créditos IA
              </button>
            </div>
          </div>

          <form onSubmit={handleCheckoutSubmit} style={{ display: "flex", flexDirection: "column", gap: 16 }}>
            {checkoutTab === "plan" ? (
              <div className="lp-plans-grid">
                {plans.map((plan) => {
                  const active = selectedPlan === plan.slug;
                  return (
                    <button
                      key={plan.slug}
                      type="button"
                      onClick={() => setSelectedPlan(plan.slug)}
                      style={{
                        textAlign: "left",
                        padding: 16,
                        borderRadius: 12,
                        border: active
                          ? "2px solid var(--accent-emerald)"
                          : "1px solid var(--border-hairline)",
                        backgroundColor: active ? "var(--accent-emerald-tint)" : "var(--bg-canvas)",
                      }}
                    >
                      <div style={{ display: "flex", justifyContent: "space-between", gap: 8 }}>
                        <strong style={{ fontSize: 15 }}>{plan.name}</strong>
                        <span className="mono" style={{ fontWeight: 700 }}>
                          {formatBRL(plan.price_brl)}/mês
                        </span>
                      </div>
                      <div
                        style={{
                          marginTop: 6,
                          fontSize: 12.5,
                          color: "#3FB950",
                          display: "flex",
                          alignItems: "center",
                          gap: 5,
                          fontWeight: 600,
                        }}
                      >
                        <Sparkles size={13} />+{formatBRL(plan.initial_llm_credit_brl)} bônus IA
                        (50%)
                      </div>
                      <div style={{ marginTop: 4, fontSize: 12, color: "var(--ink-muted)" }}>
                        Até {plan.max_baskets} cestas simultâneas
                      </div>
                    </button>
                  );
                })}
              </div>
            ) : (
              <div className="field" style={{ maxWidth: 320 }}>
                <label className="field__label" htmlFor="topup-amount">
                  Valor da Recarga de Créditos de IA (R$)
                </label>
                <div className="inline-actions" style={{ marginBottom: 8 }}>
                  {["25", "50", "100", "200"].map((val) => (
                    <button
                      key={val}
                      type="button"
                      className={`btn btn--sm ${topupAmount === val ? "btn--primary" : "btn--secondary"}`}
                      onClick={() => setTopupAmount(val)}
                    >
                      R$ {val}
                    </button>
                  ))}
                </div>
                <input
                  id="topup-amount"
                  type="number"
                  min={10}
                  max={5000}
                  step="0.01"
                  className="input mono"
                  value={topupAmount}
                  onChange={(e) => setTopupAmount(e.target.value)}
                  required
                />
              </div>
            )}

            <div className="two-col">
              <div className="field">
                <label className="field__label" htmlFor="card-number">
                  Número do Cartão
                </label>
                <input
                  id="card-number"
                  className="input mono"
                  type="text"
                  inputMode="numeric"
                  required
                  placeholder="4111 1111 1111 1111"
                  value={cardNumber}
                  onChange={(e) => setCardNumber(e.target.value)}
                />
              </div>

              <div className="field">
                <label className="field__label" htmlFor="card-holder">
                  Nome impresso no cartão
                </label>
                <input
                  id="card-holder"
                  className="input"
                  type="text"
                  required
                  placeholder="MARIANA SOUZA"
                  value={cardHolder}
                  onChange={(e) => setCardHolder(e.target.value)}
                />
              </div>
            </div>

            <div
              style={{
                display: "grid",
                gridTemplateColumns: "repeat(auto-fit, minmax(130px, 1fr))",
                gap: 12,
              }}
            >
              <div className="field">
                <label className="field__label" htmlFor="card-exp-month">
                  Mês (MM)
                </label>
                <input
                  id="card-exp-month"
                  className="input mono"
                  type="number"
                  min={1}
                  max={12}
                  required
                  value={expMonth}
                  onChange={(e) => setExpMonth(e.target.value)}
                />
              </div>

              <div className="field">
                <label className="field__label" htmlFor="card-exp-year">
                  Ano (AAAA)
                </label>
                <input
                  id="card-exp-year"
                  className="input mono"
                  type="number"
                  min={2025}
                  max={2045}
                  required
                  value={expYear}
                  onChange={(e) => setExpYear(e.target.value)}
                />
              </div>

              <div className="field">
                <label className="field__label" htmlFor="card-cvv">
                  CVV
                </label>
                <input
                  id="card-cvv"
                  className="input mono"
                  type="password"
                  minLength={3}
                  maxLength={4}
                  required
                  placeholder="123"
                  value={cvv}
                  onChange={(e) => setCvv(e.target.value)}
                />
              </div>

              {checkoutTab === "plan" ? (
                <div className="field">
                  <label className="field__label" htmlFor="card-cpf">
                    CPF (opcional)
                  </label>
                  <input
                    id="card-cpf"
                    className="input mono"
                    type="text"
                    placeholder="000.000.000-00"
                    value={cpf}
                    onChange={(e) => setCpf(e.target.value)}
                  />
                </div>
              ) : null}
            </div>

            <div className="inline-actions" style={{ justifyContent: "space-between" }}>
              <span style={{ fontSize: 12.5, color: "var(--ink-muted)" }}>
                {checkoutTab === "plan" && activePlanObj
                  ? `Total: ${formatBRL(activePlanObj.price_brl)}/mês • Bônus inicial de ${formatBRL(
                      activePlanObj.initial_llm_credit_brl
                    )} em IA.`
                  : `Total da recarga avulsa: ${formatBRL(Number(topupAmount) || 0)}`}
              </span>
              <button
                type="submit"
                id="billing-submit-btn"
                className="btn btn--primary"
                disabled={submitting}
              >
                {submitting
                  ? "Processando pagamento..."
                  : checkoutTab === "plan"
                  ? "Confirmar Assinatura"
                  : "Confirmar Recarga"}
              </button>
            </div>
          </form>
        </section>

        {/* Ledger Table */}
        <section className="panel">
          <h2 className="panel__title" style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <Sparkles size={17} color="#3FB950" />
            Extrato de Créditos de IA (Ledger)
          </h2>
          <p className="panel__desc">
            Cada bônus, recarga e resposta do assistente fica auditada com transparência total.
          </p>

          {ledger.length === 0 ? (
            <p style={{ margin: 0, fontSize: 13.5, color: "var(--ink-muted)" }}>
              Nenhuma movimentação de créditos de IA registrada até o momento.
            </p>
          ) : (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Tipo</th>
                    <th>Descrição</th>
                    <th>Tokens (In/Out)</th>
                    <th>Valor</th>
                    <th>Saldo Após</th>
                    <th>Data</th>
                  </tr>
                </thead>
                <tbody>
                  {ledger.map((row) => {
                    const amount = toNumber(row.amount_brl, 0);
                    return (
                      <tr key={row.id}>
                        <td>
                          <span
                            className={`badge ${
                              amount >= 0 ? "badge--emerald" : "badge--slate"
                            }`}
                          >
                            {ENTRY_TYPE_LABELS[row.entry_type] || row.entry_type}
                          </span>
                        </td>
                        <td>{row.description}</td>
                        <td className="mono" style={{ color: "var(--ink-muted)" }}>
                          {row.tokens_input || row.tokens_output
                            ? `${row.tokens_input}/${row.tokens_output}`
                            : "—"}
                        </td>
                        <td
                          className="mono"
                          style={{
                            fontWeight: 600,
                            color: amount >= 0 ? "var(--accent-emerald)" : "var(--ink-primary)",
                          }}
                        >
                          {amount >= 0 ? "+" : ""}
                          {formatBRL(amount)}
                        </td>
                        <td className="mono">{formatBRL(row.balance_after_brl)}</td>
                        <td className="mono" style={{ color: "var(--ink-muted)" }}>
                          {formatDateTime(row.created_at)}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </section>

        {/* Transactions Table */}
        <section className="panel">
          <h2 className="panel__title" style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <Receipt size={17} color="#3FB950" />
            Histórico de Pagamentos
          </h2>

          {transactions.length === 0 ? (
            <p style={{ margin: 0, fontSize: 13.5, color: "var(--ink-muted)" }}>
              Nenhum pagamento registrado até o momento.
            </p>
          ) : (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Finalidade</th>
                    <th>Valor</th>
                    <th>Status</th>
                    <th>Cartão</th>
                    <th>Data</th>
                  </tr>
                </thead>
                <tbody>
                  {transactions.map((tx) => (
                    <tr key={tx.id}>
                      <td>
                        <strong>
                          {tx.kind === "subscription" ? "Assinatura Mensal" : "Recarga de IA"}
                        </strong>
                      </td>
                      <td className="mono">{formatBRL(tx.amount_brl)}</td>
                      <td>
                        <span
                          className={`badge ${
                            tx.status === "approved"
                              ? "badge--emerald"
                              : tx.status === "rejected"
                              ? "badge--crimson"
                              : "badge--amber"
                          }`}
                        >
                          {tx.status}
                        </span>
                      </td>
                      <td className="mono">
                        {tx.card_last4 ? `${tx.card_brand || "Cartão"} ••••${tx.card_last4}` : "—"}
                      </td>
                      <td className="mono" style={{ color: "var(--ink-muted)" }}>
                        {formatDateTime(tx.created_at)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
