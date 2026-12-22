"use client";

import React, { useEffect, useState } from "react";
import { AlertCircle, CheckCircle2, LifeBuoy, Plus, Send } from "lucide-react";
import {
  ApiError,
  formatDateTime,
  supportApi,
  SupportMessage,
  SupportTicket,
} from "@/lib/api";

const STATUS_LABELS: Record<string, { label: string; cls: string }> = {
  open: { label: "Aberto", cls: "badge--amber" },
  in_progress: { label: "Em atendimento", cls: "badge--emerald" },
  resolved: { label: "Resolvido", cls: "badge--slate" },
  closed: { label: "Encerrado", cls: "badge--slate" },
};

export function SupportView() {
  const [tickets, setTickets] = useState<SupportTicket[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);

  const [showNew, setShowNew] = useState(false);
  const [subject, setSubject] = useState("");
  const [priority, setPriority] = useState<"normal" | "high" | "urgent">("normal");
  const [firstMessage, setFirstMessage] = useState("");
  const [replyBody, setReplyBody] = useState("");

  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<{ kind: "emerald" | "crimson"; text: string } | null>(null);

  async function loadTickets(selectId?: string) {
    try {
      const list = await supportApi.listTickets();
      const safe = Array.isArray(list) ? list : [];
      setTickets(safe);
      if (selectId) {
        setSelectedId(selectId);
      } else if (safe.length > 0 && !selectedId) {
        setSelectedId(safe[0].id);
      }
    } catch {
      // ignore initial offline error
    }
  }

  useEffect(() => {
    loadTickets();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function handleCreateTicket(e: React.FormEvent) {
    e.preventDefault();
    setNotice(null);
    setBusy(true);
    try {
      const created = await supportApi.createTicket({
        subject: subject.trim(),
        message: firstMessage.trim(),
        priority,
      });
      setSubject("");
      setFirstMessage("");
      setPriority("normal");
      setShowNew(false);
      setNotice({ kind: "emerald", text: "Chamado aberto! Nossa equipe responderá em breve." });
      await loadTickets(created?.id);
    } catch (err) {
      setNotice({
        kind: "crimson",
        text: err instanceof ApiError ? err.detail : "Não foi possível abrir o chamado.",
      });
    } finally {
      setBusy(false);
    }
  }

  async function handleSendReply(e: React.FormEvent) {
    e.preventDefault();
    if (!selectedId || !replyBody.trim()) return;
    setBusy(true);
    setNotice(null);
    try {
      const res = await supportApi.sendMessage(selectedId, replyBody.trim());
      setReplyBody("");
      if (res?.ticket) {
        setTickets((prev) =>
          prev.map((t) => (t.id === res.ticket.id ? res.ticket : t))
        );
      } else {
        await loadTickets(selectedId);
      }
    } catch (err) {
      setNotice({
        kind: "crimson",
        text: err instanceof ApiError ? err.detail : "Erro ao enviar mensagem.",
      });
    } finally {
      setBusy(false);
    }
  }

  const activeTicket = tickets.find((t) => t.id === selectedId) || null;
  const messages: SupportMessage[] = activeTicket?.messages || [];

  return (
    <div className="subview-scroll">
      <div className="subview-container">
        <div className="subview-top">
          <div>
            <h1 className="subview-title">Central de Suporte</h1>
            <p className="subview-sub">
              Converse diretamente com a equipe Bclean Invest sobre sua conta, chaves API ou planos.
            </p>
          </div>
          <button
            type="button"
            id="support-new-ticket-btn"
            className="btn btn--primary btn--sm"
            onClick={() => setShowNew((v) => !v)}
          >
            <Plus size={15} />
            {showNew ? "Fechar formulário" : "Abrir Novo Chamado"}
          </button>
        </div>

        {notice ? (
          <div className={`alert alert--${notice.kind}`}>
            {notice.kind === "emerald" ? <CheckCircle2 size={17} /> : <AlertCircle size={17} />}
            <span>{notice.text}</span>
          </div>
        ) : null}

        {showNew ? (
          <form className="panel" onSubmit={handleCreateTicket} style={{ display: "flex", flexDirection: "column", gap: 14 }}>
            <h2 className="panel__title">Novo Chamado de Suporte</h2>
            <div className="two-col">
              <div className="field">
                <label className="field__label" htmlFor="ticket-subject">
                  Assunto
                </label>
                <input
                  id="ticket-subject"
                  className="input"
                  required
                  minLength={3}
                  placeholder="Ex.: Dúvida sobre permissão da API Binance"
                  value={subject}
                  onChange={(e) => setSubject(e.target.value)}
                />
              </div>

              <div className="field">
                <label className="field__label" htmlFor="ticket-priority">
                  Prioridade
                </label>
                <select
                  id="ticket-priority"
                  className="select"
                  value={priority}
                  onChange={(e) => setPriority(e.target.value as "normal" | "high" | "urgent")}
                >
                  <option value="normal">Normal</option>
                  <option value="high">Alta</option>
                  <option value="urgent">Urgente</option>
                </select>
              </div>
            </div>

            <div className="field">
              <label className="field__label" htmlFor="ticket-message">
                Mensagem
              </label>
              <textarea
                id="ticket-message"
                className="textarea"
                rows={4}
                required
                placeholder="Descreva sua dúvida ou solicitação. Nunca informe sua API Secret ou senha."
                value={firstMessage}
                onChange={(e) => setFirstMessage(e.target.value)}
              />
            </div>

            <div className="inline-actions">
              <button type="submit" id="ticket-submit-btn" className="btn btn--primary btn--sm" disabled={busy}>
                {busy ? "Enviando..." : "Enviar Chamado"}
              </button>
              <button
                type="button"
                className="btn btn--ghost btn--sm"
                onClick={() => setShowNew(false)}
              >
                Cancelar
              </button>
            </div>
          </form>
        ) : null}

        <div className="support-grid">
          {/* Ticket List */}
          <div className="ticket-list">
            {tickets.length === 0 ? (
              <div className="panel" style={{ textAlign: "center", padding: "32px 16px" }}>
                <LifeBuoy size={24} color="var(--ink-muted)" style={{ marginBottom: 8 }} />
                <div style={{ fontWeight: 600, fontSize: 14, marginBottom: 4 }}>
                  Nenhum chamado aberto
                </div>
                <p style={{ margin: 0, fontSize: 13, color: "var(--ink-muted)" }}>
                  Clique em &ldquo;Abrir Novo Chamado&rdquo; se precisar de ajuda humana.
                </p>
              </div>
            ) : (
              tickets.map((t) => {
                const st = STATUS_LABELS[t.status] || { label: t.status, cls: "badge--slate" };
                return (
                  <button
                    key={t.id}
                    type="button"
                    className={`ticket-item ${selectedId === t.id ? "ticket-item--active" : ""}`}
                    onClick={() => setSelectedId(t.id)}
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
                      <strong style={{ fontSize: 13.5, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                        {t.subject}
                      </strong>
                      <span className={`badge ${st.cls}`}>{st.label}</span>
                    </div>
                    <span className="mono" style={{ fontSize: 11.5, color: "var(--ink-muted)" }}>
                      Atualizado em {formatDateTime(t.updated_at)}
                    </span>
                  </button>
                );
              })
            )}
          </div>

          {/* Thread Panel */}
          <div className="thread-box">
            {activeTicket ? (
              <>
                <div className="thread-head">
                  <div>
                    <div style={{ fontWeight: 700, fontSize: 14.5 }}>{activeTicket.subject}</div>
                    <div style={{ fontSize: 12, color: "var(--ink-muted)" }}>
                      Prioridade: {activeTicket.priority} • Aberto em{" "}
                      {formatDateTime(activeTicket.created_at)}
                    </div>
                  </div>
                  <span
                    className={`badge ${
                      (STATUS_LABELS[activeTicket.status] || { cls: "badge--slate" }).cls
                    }`}
                  >
                    {(STATUS_LABELS[activeTicket.status] || { label: activeTicket.status }).label}
                  </span>
                </div>

                <div className="thread-messages">
                  {messages.length === 0 ? (
                    <span style={{ fontSize: 13, color: "var(--ink-muted)" }}>
                      Carregando mensagens...
                    </span>
                  ) : (
                    messages.map((m) => (
                      <div
                        key={m.id}
                        className={`thread-msg ${
                          m.sender_role === "admin" ? "thread-msg--admin" : "thread-msg--client"
                        }`}
                      >
                        <div
                          style={{
                            fontSize: 11,
                            fontWeight: 700,
                            marginBottom: 4,
                            opacity: 0.75,
                          }}
                        >
                          {m.sender_role === "admin" ? "Equipe Bclean" : "Você"} •{" "}
                          {formatDateTime(m.created_at)}
                        </div>
                        {m.body}
                      </div>
                    ))
                  )}
                </div>

                <form className="thread-composer" onSubmit={handleSendReply}>
                  <input
                    className="input"
                    placeholder="Escreva uma resposta para o suporte..."
                    value={replyBody}
                    onChange={(e) => setReplyBody(e.target.value)}
                    disabled={busy || activeTicket.status === "closed"}
                  />
                  <button
                    type="submit"
                    className="btn btn--primary btn--sm"
                    disabled={busy || !replyBody.trim() || activeTicket.status === "closed"}
                  >
                    <Send size={14} />
                    Enviar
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
                  padding: 24,
                  color: "var(--ink-muted)",
                  fontSize: 14,
                }}
              >
                Selecione um chamado à esquerda para ver a conversa.
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
