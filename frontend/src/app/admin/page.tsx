"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  Activity,
  AlertCircle,
  CheckCircle2,
  ClipboardList,
  LayoutDashboard,
  LifeBuoy,
  Lock,
  LogOut,
  RefreshCw,
  Search,
  Send,
  Shield,
  Users,
  X,
} from "lucide-react";
import { BrandMark } from "@/components/BrandMark";
import {
  adminApi,
  AdminClientDetail,
  AdminClientRow,
  AdminOverview,
  ApiError,
  AuditLogRow,
  authApi,
  formatBRL,
  formatDateTime,
  formatPrice,
  formatUSDT,
  getAdminToken,
  setAdminToken,
  SupportMessage,
  SupportTicket,
  toNumber,
  UserProfile,
} from "@/lib/api";

type AdminTab = "overview" | "clients" | "support" | "audit";

const TICKET_STATUS_LABELS: Record<string, { label: string; cls: string }> = {
  open: { label: "Aberto", cls: "badge--amber" },
  in_progress: { label: "Em atendimento", cls: "badge--emerald" },
  resolved: { label: "Resolvido", cls: "badge--slate" },
  closed: { label: "Encerrado", cls: "badge--slate" },
};

export default function AdminPage() {
  const [checkingAuth, setCheckingAuth] = useState(true);
  const [adminUser, setAdminUser] = useState<UserProfile | null>(null);

  // Admin Login Form
  const [loginEmail, setLoginEmail] = useState("");
  const [loginPassword, setLoginPassword] = useState("");
  const [loginError, setLoginError] = useState<string | null>(null);
  const [loginBusy, setLoginBusy] = useState(false);

  // Admin Workspace State
  const [tab, setTab] = useState<AdminTab>("overview");
  const [overview, setOverview] = useState<AdminOverview | null>(null);
  const [clients, setClients] = useState<AdminClientRow[]>([]);
  const [clientSearch, setClientSearch] = useState("");
  const [paymentFilter, setPaymentFilter] = useState("all");

  // Client Dossier Drawer
  const [selectedClient, setSelectedClient] = useState<AdminClientDetail | null>(null);
  const [dossierLoading, setDossierLoading] = useState(false);
  const [creditDelta, setCreditDelta] = useState("");
  const [creditReason, setCreditReason] = useState("Ajuste manual administrativo");
  const [dossierNotice, setDossierNotice] = useState<{
    kind: "emerald" | "crimson";
    text: string;
  } | null>(null);

  // Support Queue
  const [tickets, setTickets] = useState<SupportTicket[]>([]);
  const [ticketFilter, setTicketFilter] = useState("all");
  const [activeTicketId, setActiveTicketId] = useState<string | null>(null);
  const [replyText, setReplyText] = useState("");
  const [replyBusy, setReplyBusy] = useState(false);

  // Audit Logs
  const [auditLogs, setAuditLogs] = useState<AuditLogRow[]>([]);
  const [globalError, setGlobalError] = useState<string | null>(null);

  const loadAdminData = useCallback(async () => {
    setGlobalError(null);
    const [ovRes, cliRes, tkRes, audRes] = await Promise.allSettled([
      adminApi.overview(),
      adminApi.listClients({ search: clientSearch.trim() || undefined, payment_status: paymentFilter }),
      adminApi.listTickets(ticketFilter),
      adminApi.auditLogs(100),
    ]);

    if (ovRes.status === "fulfilled") setOverview(ovRes.value);
    if (cliRes.status === "fulfilled" && Array.isArray(cliRes.value)) setClients(cliRes.value);
    if (tkRes.status === "fulfilled" && Array.isArray(tkRes.value)) {
      setTickets(tkRes.value);
      if (tkRes.value.length > 0 && !activeTicketId) {
        setActiveTicketId(tkRes.value[0].id);
      }
    }
    if (audRes.status === "fulfilled" && Array.isArray(audRes.value)) setAuditLogs(audRes.value);
  }, [clientSearch, paymentFilter, ticketFilter, activeTicketId]);

  useEffect(() => {
    const token = getAdminToken();
    if (!token) {
      setCheckingAuth(false);
      return;
    }

    authApi
      .me("admin")
      .then((me) => {
        if (me.role !== "admin") {
          setAdminToken(null);
          setAdminUser(null);
          setLoginError("Esta conta não possui privilégios de Administrador.");
        } else {
          setAdminUser(me);
        }
      })
      .catch(() => {
        setAdminToken(null);
        setAdminUser(null);
      })
      .finally(() => setCheckingAuth(false));
  }, []);

  useEffect(() => {
    if (adminUser) {
      loadAdminData();
    }
  }, [adminUser, loadAdminData]);

  async function handleAdminLogin(e: React.FormEvent) {
    e.preventDefault();
    setLoginError(null);
    setLoginBusy(true);
    try {
      const res = await authApi.login({
        email: loginEmail.trim(),
        password: loginPassword,
      });
      if (res.role !== "admin") {
        setLoginError(
          "Acesso negado: esta conta pertence a um cliente. Use o acesso /auth para a área do investidor."
        );
        setLoginBusy(false);
        return;
      }
      setAdminToken(res.access_token);
      const me = await authApi.me("admin");
      setAdminUser(me);
      setLoginPassword("");
    } catch (err) {
      setLoginError(err instanceof ApiError ? err.detail : "Credenciais administrativas inválidas.");
    } finally {
      setLoginBusy(false);
    }
  }

  function handleAdminLogout() {
    setAdminToken(null);
    setAdminUser(null);
    setSelectedClient(null);
  }

  async function openClientDossier(clientId: string) {
    setDossierLoading(true);
    setDossierNotice(null);
    setCreditDelta("");
    try {
      const detail = await adminApi.getClient(clientId);
      setSelectedClient(detail);
    } catch (err) {
      setGlobalError(
        err instanceof ApiError ? err.detail : "Não foi possível carregar o dossiê do cliente."
      );
    } finally {
      setDossierLoading(false);
    }
  }

  async function handleToggleClientActive() {
    if (!selectedClient) return;
    setDossierNotice(null);
    try {
      const updated = await adminApi.updateClient(selectedClient.id, {
        is_active: !selectedClient.is_active,
      });
      setSelectedClient(updated);
      setDossierNotice({
        kind: "emerald",
        text: updated.is_active ? "Conta reativada com sucesso." : "Conta suspensa com sucesso.",
      });
      await loadAdminData();
    } catch (err) {
      setDossierNotice({
        kind: "crimson",
        text: err instanceof ApiError ? err.detail : "Erro ao atualizar status da conta.",
      });
    }
  }

  async function handleAdjustCredits(e: React.FormEvent) {
    e.preventDefault();
    if (!selectedClient) return;
    const delta = Number(creditDelta);
    if (!Number.isFinite(delta) || delta === 0) {
      setDossierNotice({ kind: "crimson", text: "Informe um valor diferente de zero (ex.: 25 ou -10)." });
      return;
    }
    setDossierNotice(null);
    try {
      const updated = await adminApi.updateClient(selectedClient.id, {
        llm_credit_adjustment_brl: delta,
        adjustment_reason: creditReason.trim() || "Ajuste manual administrativo",
      });
      setSelectedClient(updated);
      setCreditDelta("");
      setDossierNotice({
        kind: "emerald",
        text: `Ajuste de ${formatBRL(delta)} registrado no ledger do cliente.`,
      });
      await loadAdminData();
    } catch (err) {
      setDossierNotice({
        kind: "crimson",
        text: err instanceof ApiError ? err.detail : "Erro ao ajustar créditos de IA.",
      });
    }
  }

  async function handleReplyTicket(e: React.FormEvent) {
    e.preventDefault();
    if (!activeTicketId || !replyText.trim()) return;
    setReplyBusy(true);
    try {
      const updatedTicket = await adminApi.replyTicket(activeTicketId, replyText.trim());
      setReplyText("");
      if (updatedTicket?.id) {
        setTickets((prev) =>
          prev.map((t) => (t.id === updatedTicket.id ? updatedTicket : t))
        );
      }
      await loadAdminData();
    } catch (err) {
      setGlobalError(err instanceof ApiError ? err.detail : "Erro ao enviar resposta.");
    } finally {
      setReplyBusy(false);
    }
  }

  async function handleUpdateTicketStatus(
    ticketId: string,
    status: "open" | "in_progress" | "resolved" | "closed"
  ) {
    try {
      await adminApi.updateTicketStatus(ticketId, status);
      await loadAdminData();
    } catch (err) {
      setGlobalError(err instanceof ApiError ? err.detail : "Erro ao atualizar status do chamado.");
    }
  }

  if (checkingAuth) {
    return (
      <div className="admin-shell" style={{ alignItems: "center", justifyContent: "center" }}>
        <span style={{ color: "var(--ink-muted)", fontSize: 14 }}>
          Verificando sessão administrativa...
        </span>
      </div>
    );
  }

  /* Isolated Admin Login Gate */
  if (!adminUser) {
    return (
      <div className="admin-shell">
        <header className="admin-topbar">
          <BrandMark variant="dark" subtitle="Painel Administrativo Isolado" />
          <Link href="/" style={{ fontSize: 13, color: "var(--ink-secondary)" }}>
            Voltar ao site principal
          </Link>
        </header>

        <main className="auth-main">
          <div className="auth-card">
            <span className="badge badge--blue" style={{ marginBottom: 12 }}>
              <Lock size={12} />
              Console Isolado
            </span>
            <div style={{ display: "flex", alignItems: "center", gap: 10, marginBottom: 14 }}>
              <Shield size={20} color="#58A6FF" />
              <h1 style={{ margin: 0, fontSize: 20, fontWeight: 700 }}>Bclean Admin</h1>
            </div>
            <p style={{ margin: "0 0 20px", fontSize: 13.5, color: "var(--ink-secondary)" }}>
              Autenticação exclusiva para operadores. Sessão completamente separada das contas de
              clientes.
            </p>

            {loginError ? (
              <div className="alert alert--crimson" role="alert" style={{ marginBottom: 16 }}>
                <AlertCircle size={17} style={{ flexShrink: 0, marginTop: 1 }} />
                <span>{loginError}</span>
              </div>
            ) : null}

            <form className="auth-form" onSubmit={handleAdminLogin}>
              <div className="field">
                <label className="field__label" htmlFor="admin-email">
                  E-mail administrativo
                </label>
                <input
                  id="admin-email"
                  className="input"
                  type="email"
                  required
                  placeholder="admin@cleanbinvest.com"
                  value={loginEmail}
                  onChange={(e) => setLoginEmail(e.target.value)}
                />
              </div>

              <div className="field">
                <label className="field__label" htmlFor="admin-password">
                  Senha
                </label>
                <input
                  id="admin-password"
                  className="input"
                  type="password"
                  required
                  placeholder="••••••••••••"
                  value={loginPassword}
                  onChange={(e) => setLoginPassword(e.target.value)}
                />
              </div>

              <button
                type="submit"
                id="admin-login-btn"
                className="btn btn--dark btn--full btn--lg"
                disabled={loginBusy}
              >
                <Lock size={15} />
                {loginBusy ? "Validando acesso..." : "Entrar no Painel Admin"}
              </button>
            </form>

            <p style={{ margin: "18px 0 0", fontSize: 12, color: "var(--ink-muted)" }}>
              Ambiente local de desenvolvimento: conta bootstrap padrão{" "}
              <span className="mono">admin@cleanbinvest.com</span>.
            </p>
          </div>
        </main>
      </div>
    );
  }

  const activeTicket = tickets.find((t) => t.id === activeTicketId) || null;
  const ticketMessages: SupportMessage[] = activeTicket?.messages || [];

  return (
    <div className="admin-shell">
      {/* Dark Slate Topbar — unmistakably separated from Client Chat */}
      <header className="admin-topbar">
        <div style={{ display: "flex", alignItems: "center", gap: 22, flexWrap: "wrap" }}>
          <BrandMark size={26} variant="dark" subtitle="Console Administrativo" />

          <nav className="admin-tabs" aria-label="Abas administrativas">
            <button
              type="button"
              id="admin-tab-overview"
              className={`admin-tab ${tab === "overview" ? "admin-tab--active" : ""}`}
              onClick={() => setTab("overview")}
            >
              <LayoutDashboard size={15} />
              Visão Geral
            </button>
            <button
              type="button"
              id="admin-tab-clients"
              className={`admin-tab ${tab === "clients" ? "admin-tab--active" : ""}`}
              onClick={() => setTab("clients")}
            >
              <Users size={15} />
              Clientes &amp; Pagamentos
            </button>
            <button
              type="button"
              id="admin-tab-support"
              className={`admin-tab ${tab === "support" ? "admin-tab--active" : ""}`}
              onClick={() => setTab("support")}
            >
              <LifeBuoy size={15} />
              Central de Suporte
              {overview && overview.open_support_tickets > 0 ? (
                <span className="badge badge--amber" style={{ padding: "1px 7px", fontSize: 11 }}>
                  {overview.open_support_tickets}
                </span>
              ) : null}
            </button>
            <button
              type="button"
              id="admin-tab-audit"
              className={`admin-tab ${tab === "audit" ? "admin-tab--active" : ""}`}
              onClick={() => setTab("audit")}
            >
              <ClipboardList size={15} />
              Auditoria
            </button>
          </nav>
        </div>

        <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
          <button
            type="button"
            className="admin-tab"
            onClick={() => loadAdminData()}
            title="Atualizar dados"
          >
            <RefreshCw size={15} />
          </button>
          <span style={{ fontSize: 12.5, color: "var(--ink-secondary)" }}>{adminUser.email}</span>
          <button
            type="button"
            id="admin-logout-btn"
            className="admin-tab"
            onClick={handleAdminLogout}
          >
            <LogOut size={15} />
            Sair
          </button>
        </div>
      </header>

      <main className="admin-body">
        {globalError ? (
          <div className="alert alert--crimson" role="alert">
            <AlertCircle size={17} />
            <span>{globalError}</span>
          </div>
        ) : null}

        {/* TAB 1: VISÃO GERAL */}
        {tab === "overview" ? (
          <>
            <div>
              <h1 className="subview-title">Visão Geral Operacional</h1>
              <p className="subview-sub">
                Indicadores consolidados de clientes, receita recorrente (MRR), consumo de IA,
                suporte e travas OCO ativas.
              </p>
            </div>

            <div className="admin-kpi-grid">
              <div className="stat-card">
                <div className="stat-card__label">Total de Clientes</div>
                <div className="stat-card__value mono">{overview?.total_clients ?? clients.length}</div>
                <div className="stat-card__foot">Contas cadastradas na plataforma</div>
              </div>

              <div className="stat-card">
                <div className="stat-card__label">Assinaturas Ativas</div>
                <div className="stat-card__value mono">{overview?.active_subscriptions ?? 0}</div>
                <div className="stat-card__foot">Planos Clean Start, Pro e Scale</div>
              </div>

              <div className="stat-card">
                <div className="stat-card__label">MRR Estimado (R$)</div>
                <div className="stat-card__value mono" style={{ color: "var(--accent-emerald-text)" }}>
                  {formatBRL(overview?.mrr_brl ?? 0)}
                </div>
                <div className="stat-card__foot">Receita mensal recorrente ativa</div>
              </div>

              <div className="stat-card">
                <div className="stat-card__label">Créditos IA Concedidos vs Consumidos</div>
                <div className="stat-card__value mono" style={{ fontSize: 18 }}>
                  {formatBRL(
                    overview?.total_llm_credits_granted_brl ??
                      overview?.llm_credits_granted_brl ??
                      0
                  )}{" "}
                  <span style={{ color: "var(--ink-muted)", fontWeight: 500 }}>/</span>{" "}
                  {formatBRL(
                    overview?.total_llm_credits_consumed_brl ??
                      overview?.llm_credits_consumed_brl ??
                      0
                  )}
                </div>
                <div className="stat-card__foot">Bônus + recargas vs débitos reais</div>
              </div>

              <div className="stat-card">
                <div className="stat-card__label">Tickets de Suporte Abertos</div>
                <div className="stat-card__value mono" style={{ color: "var(--accent-amber)" }}>
                  {overview?.open_support_tickets ?? 0}
                </div>
                <div className="stat-card__foot">Aguardando resposta ou em atendimento</div>
              </div>

              <div className="stat-card">
                <div className="stat-card__label">Posições OCO 24/7 Ativas</div>
                <div className="stat-card__value mono">{overview?.active_oco_positions ?? 0}</div>
                <div className="stat-card__foot">Operações monitoradas com trava 2:1</div>
              </div>
            </div>
          </>
        ) : null}

        {/* TAB 2: CLIENTES & PAGAMENTOS */}
        {tab === "clients" ? (
          <>
            <div className="subview-top">
              <div>
                <h1 className="subview-title">Clientes &amp; Pagamentos</h1>
                <p className="subview-sub">
                  Clique em qualquer cliente para abrir o Dossiê Completo, ajustar créditos IA ou
                  alterar o status da conta.
                </p>
              </div>
            </div>

            <div className="panel" style={{ padding: 14 }}>
              <div className="admin-filters">
                <div style={{ position: "relative", flex: "1 1 260px" }}>
                  <Search
                    size={15}
                    color="var(--ink-muted)"
                    style={{ position: "absolute", left: 12, top: "50%", transform: "translateY(-50%)" }}
                  />
                  <input
                    id="admin-client-search"
                    className="input"
                    style={{ paddingLeft: 34 }}
                    placeholder="Buscar por nome ou e-mail do cliente..."
                    value={clientSearch}
                    onChange={(e) => setClientSearch(e.target.value)}
                  />
                </div>

                <select
                  id="admin-payment-filter"
                  className="select"
                  style={{ width: 220 }}
                  value={paymentFilter}
                  onChange={(e) => setPaymentFilter(e.target.value)}
                >
                  <option value="all">Todos os pagamentos</option>
                  <option value="approved">Pagamento aprovado</option>
                  <option value="pending">Pagamento pendente</option>
                  <option value="rejected">Pagamento recusado</option>
                </select>
              </div>
            </div>

            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Cliente</th>
                    <th>Plano</th>
                    <th>Status Plano</th>
                    <th>Pagamento</th>
                    <th>Cartão</th>
                    <th>Créditos IA</th>
                    <th>Modo LLM / Trade</th>
                    <th>Cofre</th>
                    <th>Conta</th>
                  </tr>
                </thead>
                <tbody>
                  {clients.length === 0 ? (
                    <tr>
                      <td colSpan={9} style={{ textAlign: "center", padding: 28, color: "var(--ink-muted)" }}>
                        Nenhum cliente encontrado com os filtros atuais.
                      </td>
                    </tr>
                  ) : (
                    clients.map((c) => {
                      const hasBinance =
                        c.binance_connected ||
                        c.has_binance_vault ||
                        c.vault_types?.includes("binance_api_key");
                      const hasGemini =
                        c.gemini_connected ||
                        c.has_gemini_vault ||
                        c.vault_types?.includes("gemini_api_key");
                      return (
                        <tr
                          key={c.id}
                          className="clickable-row"
                          onClick={() => openClientDossier(c.id)}
                        >
                          <td>
                            <div style={{ fontWeight: 600 }}>{c.full_name}</div>
                            <div style={{ fontSize: 12, color: "var(--ink-muted)" }}>{c.email}</div>
                          </td>
                          <td>{c.plan_name || "Sem plano"}</td>
                          <td>
                            <span
                              className={`badge ${
                                c.subscription_status === "active"
                                  ? "badge--emerald"
                                  : "badge--slate"
                              }`}
                            >
                              {c.subscription_status || "—"}
                            </span>
                          </td>
                          <td>
                            <span
                              className={`badge ${
                                c.payment_status === "approved"
                                  ? "badge--emerald"
                                  : c.payment_status === "rejected"
                                  ? "badge--crimson"
                                  : "badge--amber"
                              }`}
                            >
                              {c.payment_status || "—"}
                            </span>
                          </td>
                          <td className="mono">
                            {c.card_last4 ? `••••${c.card_last4}` : "—"}
                          </td>
                          <td className="mono">{formatBRL(c.llm_credit_balance_brl)}</td>
                          <td style={{ fontSize: 12 }}>
                            <div>{c.llm_mode === "byok_gemini" ? "BYOK Gemini" : "Créditos"}</div>
                            <div style={{ color: "var(--ink-muted)" }}>{c.trading_mode}</div>
                          </td>
                          <td>
                            <div style={{ display: "flex", gap: 4, flexWrap: "wrap" }}>
                              {hasBinance ? (
                                <span className="badge badge--emerald">Binance</span>
                              ) : null}
                              {hasGemini ? (
                                <span className="badge badge--slate">Gemini</span>
                              ) : null}
                              {!hasBinance && !hasGemini ? (
                                <span style={{ color: "var(--ink-muted)", fontSize: 12 }}>Vazio</span>
                              ) : null}
                            </div>
                          </td>
                          <td>
                            <span
                              className={`badge ${
                                c.is_active ? "badge--emerald" : "badge--crimson"
                              }`}
                            >
                              {c.is_active ? "Ativa" : "Suspensa"}
                            </span>
                          </td>
                        </tr>
                      );
                    })
                  )}
                </tbody>
              </table>
            </div>
          </>
        ) : null}

        {/* TAB 3: CENTRAL DE SUPORTE */}
        {tab === "support" ? (
          <>
            <div className="subview-top">
              <div>
                <h1 className="subview-title">Central de Suporte ao Cliente</h1>
                <p className="subview-sub">
                  Responda chamados em tempo real e atualize o status do atendimento.
                </p>
              </div>

              <select
                id="admin-ticket-status-filter"
                className="select"
                style={{ width: 200 }}
                value={ticketFilter}
                onChange={(e) => setTicketFilter(e.target.value)}
              >
                <option value="all">Todos os status</option>
                <option value="open">Abertos</option>
                <option value="in_progress">Em atendimento</option>
                <option value="resolved">Resolvidos</option>
                <option value="closed">Encerrados</option>
              </select>
            </div>

            <div className="support-grid">
              <div className="ticket-list">
                {tickets.length === 0 ? (
                  <div className="panel" style={{ color: "var(--ink-muted)", fontSize: 13.5 }}>
                    Nenhum chamado encontrado neste filtro.
                  </div>
                ) : (
                  tickets.map((t) => {
                    const st = TICKET_STATUS_LABELS[t.status] || {
                      label: t.status,
                      cls: "badge--slate",
                    };
                    return (
                      <button
                        key={t.id}
                        type="button"
                        className={`ticket-item ${
                          activeTicketId === t.id ? "ticket-item--active" : ""
                        }`}
                        onClick={() => setActiveTicketId(t.id)}
                      >
                        <div
                          style={{
                            display: "flex",
                            justifyContent: "space-between",
                            alignItems: "center",
                            gap: 8,
                            width: "100%",
                          }}
                        >
                          <strong
                            style={{
                              fontSize: 13.5,
                              overflow: "hidden",
                              textOverflow: "ellipsis",
                              whiteSpace: "nowrap",
                            }}
                          >
                            {t.subject}
                          </strong>
                          <span className={`badge ${st.cls}`}>{st.label}</span>
                        </div>
                        <div style={{ fontSize: 12, color: "var(--ink-secondary)" }}>
                          {t.client_name || t.user_name || t.client_email || t.user_email || "Cliente"}
                        </div>
                        <span className="mono" style={{ fontSize: 11, color: "var(--ink-muted)" }}>
                          {formatDateTime(t.updated_at)}
                        </span>
                      </button>
                    );
                  })
                )}
              </div>

              <div className="thread-box">
                {activeTicket ? (
                  <>
                    <div className="thread-head">
                      <div>
                        <div style={{ fontWeight: 700, fontSize: 14.5 }}>{activeTicket.subject}</div>
                        <div style={{ fontSize: 12, color: "var(--ink-muted)" }}>
                          {activeTicket.client_name || activeTicket.user_name || "Cliente"}{" "}
                          {activeTicket.client_email || activeTicket.user_email
                            ? `(${activeTicket.client_email || activeTicket.user_email})`
                            : ""}{" "}
                          • Prioridade: {activeTicket.priority}
                        </div>
                      </div>
                      <select
                        className="select"
                        style={{ width: 170, padding: "6px 10px", fontSize: 13 }}
                        value={activeTicket.status}
                        onChange={(e) =>
                          handleUpdateTicketStatus(
                            activeTicket.id,
                            e.target.value as "open" | "in_progress" | "resolved" | "closed"
                          )
                        }
                      >
                        <option value="open">Aberto</option>
                        <option value="in_progress">Em atendimento</option>
                        <option value="resolved">Resolvido</option>
                        <option value="closed">Encerrado</option>
                      </select>
                    </div>

                    <div className="thread-messages">
                      {ticketMessages.map((m) => (
                        <div
                          key={m.id}
                          className={`thread-msg ${
                            m.sender_role === "admin" ? "thread-msg--admin" : "thread-msg--client"
                          }`}
                        >
                          <div style={{ fontSize: 11, fontWeight: 700, marginBottom: 4, opacity: 0.75 }}>
                            {m.sender_role === "admin" ? "Admin Bclean" : "Cliente"} •{" "}
                            {formatDateTime(m.created_at)}
                          </div>
                          {m.body}
                        </div>
                      ))}
                    </div>

                    <form className="thread-composer" onSubmit={handleReplyTicket}>
                      <input
                        id="admin-support-reply-input"
                        className="input"
                        placeholder="Escreva a resposta oficial para o cliente..."
                        value={replyText}
                        onChange={(e) => setReplyText(e.target.value)}
                        disabled={replyBusy}
                      />
                      <button
                        type="submit"
                        id="admin-support-reply-btn"
                        className="btn btn--primary btn--sm"
                        disabled={replyBusy || !replyText.trim()}
                      >
                        <Send size={14} />
                        Responder
                      </button>
                    </form>
                  </>
                ) : (
                  <div
                    style={{
                      flex: 1,
                      display: "flex",
                      alignItems: "center",
                      justifyContent: "center",
                      color: "var(--ink-muted)",
                      fontSize: 14,
                    }}
                  >
                    Selecione um ticket na fila para visualizar e responder.
                  </div>
                )}
              </div>
            </div>
          </>
        ) : null}

        {/* TAB 4: AUDITORIA */}
        {tab === "audit" ? (
          <>
            <div>
              <h1 className="subview-title">Logs de Auditoria &amp; Segurança</h1>
              <p className="subview-sub">
                Registro imutável de eventos críticos: cofre AES-256, execuções OCO, assinaturas e
                ajustes administrativos.
              </p>
            </div>

            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Data / Hora</th>
                    <th>Ação</th>
                    <th>Ator</th>
                    <th>Recurso</th>
                    <th>Detalhes</th>
                  </tr>
                </thead>
                <tbody>
                  {auditLogs.length === 0 ? (
                    <tr>
                      <td colSpan={5} style={{ textAlign: "center", padding: 28, color: "var(--ink-muted)" }}>
                        Nenhum evento de auditoria registrado ainda.
                      </td>
                    </tr>
                  ) : (
                    auditLogs.map((log) => (
                      <tr key={log.id}>
                        <td className="mono" style={{ whiteSpace: "nowrap", color: "var(--ink-muted)" }}>
                          {formatDateTime(log.created_at)}
                        </td>
                        <td>
                          <span className="badge badge--slate mono">
                            <Activity size={12} />
                            {log.action}
                          </span>
                        </td>
                        <td>
                          <div style={{ fontSize: 12.5 }}>{log.user_email || log.user_id || "Sistema"}</div>
                          <div style={{ fontSize: 11, color: "var(--ink-muted)" }}>{log.actor_role}</div>
                        </td>
                        <td className="mono" style={{ fontSize: 12 }}>
                          {log.resource_type}
                          {log.resource_id ? `:${log.resource_id.slice(0, 12)}` : ""}
                        </td>
                        <td className="mono" style={{ fontSize: 11.5, color: "var(--ink-secondary)", maxWidth: 320, overflow: "hidden", textOverflow: "ellipsis" }}>
                          {log.metadata
                            ? JSON.stringify(log.metadata)
                            : log.metadata_json || "{}"}
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </>
        ) : null}
      </main>

      {/* Client Dossier Slide-over Drawer */}
      {selectedClient || dossierLoading ? (
        <div
          className="modal-backdrop"
          role="dialog"
          aria-modal="true"
          aria-label="Dossiê do Cliente"
          onClick={(e) => {
            if (e.target === e.currentTarget) setSelectedClient(null);
          }}
        >
          <div className="drawer-panel">
            <div className="drawer-head">
              <div>
                <h2 style={{ margin: 0, fontSize: 17, fontWeight: 700 }}>
                  Dossiê do Cliente {selectedClient ? `— ${selectedClient.full_name}` : ""}
                </h2>
                {selectedClient ? (
                  <div style={{ fontSize: 12.5, color: "var(--ink-muted)" }}>
                    {selectedClient.email} • ID{" "}
                    <span className="mono">{selectedClient.id.slice(0, 8)}</span>
                  </div>
                ) : null}
              </div>
              <button
                type="button"
                className="btn btn--ghost btn--icon"
                aria-label="Fechar dossiê"
                onClick={() => setSelectedClient(null)}
              >
                <X size={18} />
              </button>
            </div>

            <div className="drawer-body">
              {dossierLoading || !selectedClient ? (
                <div style={{ color: "var(--ink-muted)", fontSize: 14 }}>
                  Carregando dossiê completo...
                </div>
              ) : (
                <>
                  {dossierNotice ? (
                    <div className={`alert alert--${dossierNotice.kind}`}>
                      {dossierNotice.kind === "emerald" ? (
                        <CheckCircle2 size={16} />
                      ) : (
                        <AlertCircle size={16} />
                      )}
                      <span>{dossierNotice.text}</span>
                    </div>
                  ) : null}

                  {/* Summary & Toggle Active */}
                  <div className="panel" style={{ padding: 16 }}>
                    <div
                      style={{
                        display: "flex",
                        justifyContent: "space-between",
                        alignItems: "center",
                        gap: 12,
                        marginBottom: 14,
                      }}
                    >
                      <span
                        className={`badge ${
                          selectedClient.is_active ? "badge--emerald" : "badge--crimson"
                        }`}
                      >
                        Conta {selectedClient.is_active ? "Ativa" : "Suspensa"}
                      </span>
                      <button
                        type="button"
                        id="admin-toggle-active-btn"
                        className={`btn btn--sm ${
                          selectedClient.is_active ? "btn--danger-soft" : "btn--primary"
                        }`}
                        onClick={handleToggleClientActive}
                      >
                        {selectedClient.is_active ? "Suspender Conta" : "Reativar Conta"}
                      </button>
                    </div>

                    <div className="inline-grid" style={{ marginBottom: 0 }}>
                      <div className="metric-tile">
                        <span className="metric-tile__label">Plano</span>
                        <span className="metric-tile__val">
                          {selectedClient.subscription?.plan_name ||
                            selectedClient.plan_name ||
                            "Nenhum"}
                        </span>
                      </div>
                      <div className="metric-tile">
                        <span className="metric-tile__label">Créditos IA</span>
                        <span className="metric-tile__val mono">
                          {formatBRL(selectedClient.llm_credit_balance_brl)}
                        </span>
                      </div>
                      <div className="metric-tile">
                        <span className="metric-tile__label">Modo LLM</span>
                        <span className="metric-tile__val">{selectedClient.llm_mode}</span>
                      </div>
                      <div className="metric-tile">
                        <span className="metric-tile__label">Modo Trading</span>
                        <span className="metric-tile__val">{selectedClient.trading_mode}</span>
                      </div>
                    </div>
                  </div>

                  {/* Manual LLM Credit Adjustment */}
                  <form className="panel" style={{ padding: 16 }} onSubmit={handleAdjustCredits}>
                    <h3 style={{ margin: "0 0 10px", fontSize: 14.5, fontWeight: 700 }}>
                      Ajuste Manual de Créditos de IA
                    </h3>
                    <div className="two-col" style={{ marginBottom: 10 }}>
                      <div className="field">
                        <label className="field__label">Valor (R$, positivo ou negativo)</label>
                        <input
                          id="admin-credit-delta"
                          type="number"
                          step="0.01"
                          className="input mono"
                          placeholder="Ex.: 25.00 ou -10.00"
                          value={creditDelta}
                          onChange={(e) => setCreditDelta(e.target.value)}
                          required
                        />
                      </div>
                      <div className="field">
                        <label className="field__label">Motivo (auditoria)</label>
                        <input
                          className="input"
                          value={creditReason}
                          onChange={(e) => setCreditReason(e.target.value)}
                          required
                        />
                      </div>
                    </div>
                    <button type="submit" id="admin-credit-submit" className="btn btn--dark btn--sm">
                      Aplicar Ajuste no Ledger
                    </button>
                  </form>

                  {/* Positions */}
                  <div>
                    <h3 style={{ margin: "0 0 8px", fontSize: 14.5, fontWeight: 700 }}>
                      Posições / Cestas ({selectedClient.positions?.length ?? 0})
                    </h3>
                    {selectedClient.positions && selectedClient.positions.length > 0 ? (
                      <div className="table-wrap">
                        <table className="data-table">
                          <thead>
                            <tr>
                              <th>Par</th>
                              <th>Status</th>
                              <th>Entrada</th>
                              <th>Valor</th>
                            </tr>
                          </thead>
                          <tbody>
                            {selectedClient.positions.map((pos) => (
                              <tr key={pos.id}>
                                <td className="mono">
                                  <strong>{pos.symbol}</strong>
                                </td>
                                <td>{pos.status}</td>
                                <td className="mono">{formatPrice(pos.entry_price)}</td>
                                <td className="mono">{formatUSDT(pos.quote_spent_usdt)}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    ) : (
                      <p style={{ margin: 0, fontSize: 13, color: "var(--ink-muted)" }}>
                        Nenhuma posição registrada.
                      </p>
                    )}
                  </div>

                  {/* Transactions */}
                  <div>
                    <h3 style={{ margin: "0 0 8px", fontSize: 14.5, fontWeight: 700 }}>
                      Transações ({selectedClient.transactions?.length ?? 0})
                    </h3>
                    {selectedClient.transactions && selectedClient.transactions.length > 0 ? (
                      <div className="table-wrap">
                        <table className="data-table">
                          <thead>
                            <tr>
                              <th>Tipo</th>
                              <th>Valor</th>
                              <th>Status</th>
                              <th>Data</th>
                            </tr>
                          </thead>
                          <tbody>
                            {selectedClient.transactions.map((tx) => (
                              <tr key={tx.id}>
                                <td>{tx.kind}</td>
                                <td className="mono">{formatBRL(tx.amount_brl)}</td>
                                <td>{tx.status}</td>
                                <td className="mono">{formatDateTime(tx.created_at)}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    ) : (
                      <p style={{ margin: 0, fontSize: 13, color: "var(--ink-muted)" }}>
                        Nenhuma transação registrada.
                      </p>
                    )}
                  </div>

                  {/* Ledger */}
                  <div>
                    <h3 style={{ margin: "0 0 8px", fontSize: 14.5, fontWeight: 700 }}>
                      Ledger de IA ({selectedClient.llm_ledger?.length ?? 0})
                    </h3>
                    {selectedClient.llm_ledger && selectedClient.llm_ledger.length > 0 ? (
                      <div className="table-wrap">
                        <table className="data-table">
                          <thead>
                            <tr>
                              <th>Tipo</th>
                              <th>Valor</th>
                              <th>Saldo</th>
                              <th>Descrição</th>
                            </tr>
                          </thead>
                          <tbody>
                            {selectedClient.llm_ledger.slice(0, 15).map((l) => (
                              <tr key={l.id}>
                                <td>{l.entry_type}</td>
                                <td className="mono">
                                  {toNumber(l.amount_brl) >= 0 ? "+" : ""}
                                  {formatBRL(l.amount_brl)}
                                </td>
                                <td className="mono">{formatBRL(l.balance_after_brl)}</td>
                                <td>{l.description}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    ) : (
                      <p style={{ margin: 0, fontSize: 13, color: "var(--ink-muted)" }}>
                        Sem lançamentos de IA ainda.
                      </p>
                    )}
                  </div>
                </>
              )}
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
}
