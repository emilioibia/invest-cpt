"use client";

import React, { Suspense, useCallback, useEffect, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import {
  AlertCircle,
  CreditCard,
  KeyRound,
  LifeBuoy,
  LogOut,
  Menu,
  MessageSquare,
  Mic,
  MicOff,
  PanelLeftClose,
  PanelLeftOpen,
  PieChart,
  Plus,
  Send,
  ShieldCheck,
  Volume2,
  VolumeX,
} from "lucide-react";
import { BrandMark } from "@/components/BrandMark";
import { FormattedMessage } from "@/components/chat/FormattedMessage";
import { ChatInlineCard } from "@/components/chat/InlineCards";
import { BasketsView } from "@/components/app/BasketsView";
import { VaultSettingsView } from "@/components/app/VaultSettingsView";
import { BillingView } from "@/components/app/BillingView";
import { SupportView } from "@/components/app/SupportView";
import {
  ApiError,
  authApi,
  chatApi,
  ChatMessage,
  ChatSession,
  detectPotentialSecret,
  formatBRL,
  formatUSDT,
  getClientToken,
  parseCardPayload,
  PortfolioResponse,
  setClientToken,
  toNumber,
  tradingApi,
  UserProfile,
} from "@/lib/api";

type ActiveTab = "chat" | "baskets" | "vault" | "billing" | "support";

const STARTER_PROMPTS = [
  {
    title: "Varrer mercado agora (5 filtros)",
    desc: "Avalia tendência 1h/15m, RSI < 75, Order Book, liquidez e ATR na Binance Spot.",
    prompt: "Varrer mercado agora com os 5 filtros técnicos na Binance Spot.",
  },
  {
    title: "Configurar minha API da Binance",
    desc: "Passo a passo guiado para salvar suas chaves no cofre AES-256 sem risco.",
    prompt: "Quero configurar minha API da Binance no cofre com segurança.",
  },
  {
    title: "Explicar RSI, Order Book e OCO",
    desc: "Entenda de forma didática como funciona a matemática 2:1 (+10% / -5%).",
    prompt: "Me explique de forma simples o que é RSI, Order Book e ordem OCO 2:1.",
  },
  {
    title: "Ver minhas cestas e saldo",
    desc: "Resumo do saldo USDT, BNB para taxas e posições abertas com trava OCO.",
    prompt: "Mostrar resumo das minhas cestas abertas e saldo USDT/BNB.",
  },
];

interface SpeechRecognitionEventLike {
  results: ArrayLike<ArrayLike<{ transcript: string }>>;
}

interface SpeechRecognitionLike {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  onresult: ((e: SpeechRecognitionEventLike) => void) | null;
  onerror: (() => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
}

function ClientWorkspaceInner() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const checkoutPlan = searchParams.get("checkout") || undefined;

  const [loadingAuth, setLoadingAuth] = useState(true);
  const [profile, setProfile] = useState<UserProfile | null>(null);
  const [portfolio, setPortfolio] = useState<PortfolioResponse | null>(null);

  const [activeTab, setActiveTab] = useState<ActiveTab>(checkoutPlan ? "billing" : "chat");
  const [sidebarOpen, setSidebarOpen] = useState(true);

  const [sessions, setSessions] = useState<ChatSession[]>([]);
  const [activeSessionId, setActiveSessionId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [chatError, setChatError] = useState<string | null>(null);

  // Voice Input & Output (pt-BR)
  const [listening, setListening] = useState(false);
  const [voiceOutput, setVoiceOutput] = useState(false);
  const recognitionRef = useRef<SpeechRecognitionLike | null>(null);

  const messagesEndRef = useRef<HTMLDivElement | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);

  const secretCheck = detectPotentialSecret(input);

  const speakText = useCallback(
    (text: string) => {
      if (!voiceOutput || typeof window === "undefined" || !("speechSynthesis" in window)) return;
      try {
        window.speechSynthesis.cancel();
        const utter = new SpeechSynthesisUtterance(text.slice(0, 600));
        utter.lang = "pt-BR";
        utter.rate = 1.03;
        window.speechSynthesis.speak(utter);
      } catch {
        // ignore speech errors
      }
    },
    [voiceOutput]
  );

  const refreshProfileAndPortfolio = useCallback(async () => {
    const [meRes, portRes] = await Promise.allSettled([
      authApi.me("client"),
      tradingApi.portfolio(),
    ]);
    if (meRes.status === "fulfilled") {
      setProfile(meRes.value);
    } else if (meRes.reason instanceof ApiError && meRes.reason.status === 401) {
      setClientToken(null);
      router.replace("/auth");
      return;
    }
    if (portRes.status === "fulfilled") {
      setPortfolio(portRes.value);
    }
  }, [router]);

  const loadSessions = useCallback(async () => {
    try {
      const list = await chatApi.listSessions();
      const safe = Array.isArray(list) ? list : [];
      setSessions(safe);
      return safe;
    } catch {
      return [];
    }
  }, []);

  const loadSessionMessages = useCallback(async (sessionId: string) => {
    try {
      const list = await chatApi.listMessages(sessionId);
      setMessages(Array.isArray(list) ? list : []);
    } catch {
      setMessages([]);
    }
  }, []);

  useEffect(() => {
    const token = getClientToken();
    if (!token) {
      router.replace("/auth");
      return;
    }

    let mounted = true;
    (async () => {
      await refreshProfileAndPortfolio();
      const list = await loadSessions();
      if (mounted) {
        if (list.length > 0) {
          setActiveSessionId(list[0].id);
          await loadSessionMessages(list[0].id);
        }
        setLoadingAuth(false);
      }
    })();

    return () => {
      mounted = false;
    };
  }, [router, refreshProfileAndPortfolio, loadSessions, loadSessionMessages]);

  useEffect(() => {
    if (checkoutPlan) {
      setActiveTab("billing");
    }
  }, [checkoutPlan]);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, sending]);

  // Auto-grow composer textarea
  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 150)}px`;
  }, [input]);

  async function handleNewChat() {
    setChatError(null);
    setActiveTab("chat");
    try {
      const created = await chatApi.createSession("Nova conversa");
      setSessions((prev) => [created, ...prev]);
      setActiveSessionId(created.id);
      setMessages(created.welcome_message ? [created.welcome_message] : []);
    } catch (err) {
      setChatError(err instanceof ApiError ? err.detail : "Não foi possível criar nova conversa.");
    }
  }

  async function handleSelectSession(sessionId: string) {
    setActiveTab("chat");
    setActiveSessionId(sessionId);
    setChatError(null);
    await loadSessionMessages(sessionId);
  }

  async function sendPrompt(textToSend: string) {
    const trimmed = textToSend.trim();
    if (!trimmed || sending) return;

    setActiveTab("chat");
    setChatError(null);
    setSending(true);
    setInput("");

    try {
      let sessionId = activeSessionId;
      if (!sessionId) {
        const created = await chatApi.createSession(trimmed.slice(0, 60));
        sessionId = created.id;
        setActiveSessionId(created.id);
        setSessions((prev) => [created, ...prev]);
      }

      // Optimistic safe placeholder (never keep raw secret in optimistic UI)
      const optimisticContent = detectPotentialSecret(trimmed).detected
        ? "[Verificando e protegendo credencial no cofre AES-256...]"
        : trimmed;
      const tempId = `temp-${Date.now()}`;
      setMessages((prev) => [
        ...prev,
        {
          id: tempId,
          session_id: sessionId!,
          role: "user",
          content: optimisticContent,
          created_at: new Date().toISOString(),
        },
      ]);

      const res = await chatApi.sendMessage(sessionId, trimmed);
      setMessages((prev) => [
        ...prev.filter((m) => m.id !== tempId),
        res.user_message,
        res.assistant_message,
      ]);

      if (res.assistant_message?.content) {
        speakText(res.assistant_message.content);
      }

      await Promise.all([refreshProfileAndPortfolio(), loadSessions()]);
    } catch (err) {
      setChatError(
        err instanceof ApiError
          ? err.detail
          : "Não foi possível enviar a mensagem. Verifique a conexão com a API."
      );
      if (activeSessionId) {
        await loadSessionMessages(activeSessionId);
      }
    } finally {
      setSending(false);
    }
  }

  function toggleVoiceInput() {
    if (typeof window === "undefined") return;
    if (listening && recognitionRef.current) {
      recognitionRef.current.stop();
      setListening(false);
      return;
    }

    const win = window as unknown as {
      SpeechRecognition?: new () => SpeechRecognitionLike;
      webkitSpeechRecognition?: new () => SpeechRecognitionLike;
    };
    const SpeechRec = win.SpeechRecognition || win.webkitSpeechRecognition;
    if (!SpeechRec) {
      setChatError(
        "Reconhecimento de voz não disponível neste navegador. Use Chrome ou Edge para falar em português."
      );
      return;
    }

    const recognition = new SpeechRec();
    recognition.lang = "pt-BR";
    recognition.interimResults = false;
    recognition.continuous = false;
    recognition.onresult = (event) => {
      const transcript = event.results?.[0]?.[0]?.transcript || "";
      if (transcript) {
        setInput((prev) => (prev ? `${prev} ${transcript}` : transcript));
      }
    };
    recognition.onerror = () => setListening(false);
    recognition.onend = () => setListening(false);

    recognitionRef.current = recognition;
    setListening(true);
    recognition.start();
  }

  function handleLogout() {
    setClientToken(null);
    router.replace("/auth");
  }

  if (loadingAuth || !profile) {
    return (
      <div
        style={{
          minHeight: "100vh",
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          backgroundColor: "var(--bg-canvas)",
          color: "var(--ink-secondary)",
          fontSize: 14,
        }}
      >
        Carregando seu ambiente Bclean Invest...
      </div>
    );
  }

  const openPositionsCount =
    portfolio?.summary?.open_baskets_used ??
    portfolio?.open_positions_count ??
    portfolio?.open_positions?.length ??
    (portfolio?.positions || []).filter(
      (p) => p.status === "open_oco" || p.status === "open_unprotected"
    ).length;

  const availableUsdt = toNumber(portfolio?.available_usdt ?? portfolio?.usdt_free, 0);
  const bnbBalance = toNumber(portfolio?.bnb_balance ?? portfolio?.bnb_free, 0);

  const modeLabel =
    profile.trading_mode === "live"
      ? "Binance Real"
      : profile.trading_mode === "testnet"
      ? "Testnet"
      : "Paper Simulador";

  const modeBadgeClass =
    profile.trading_mode === "live"
      ? "badge--emerald"
      : profile.trading_mode === "testnet"
      ? "badge--slate"
      : "badge--amber";

  const cardContext = {
    onRefreshAll: refreshProfileAndPortfolio,
    onSendPrompt: sendPrompt,
    onNavigateTab: (tab: ActiveTab) => setActiveTab(tab),
  };

  return (
    <div className="app-shell">
      {/* Left Collapsible Sidebar */}
      <aside
        className={`app-sidebar ${sidebarOpen ? "" : "app-sidebar--collapsed"}`}
        aria-label="Navegação lateral"
      >
        <div className="app-sidebar__head">
          <BrandMark size={24} />
          <button
            type="button"
            className="btn btn--ghost btn--icon"
            title="Recolher menu lateral"
            aria-label="Recolher menu lateral"
            onClick={() => setSidebarOpen(false)}
          >
            <PanelLeftClose size={17} />
          </button>
        </div>

        <div className="app-sidebar__new">
          <button
            type="button"
            id="sidebar-new-chat-btn"
            className="btn btn--dark btn--full btn--sm"
            onClick={handleNewChat}
          >
            <Plus size={15} />
            Nova conversa
          </button>
        </div>

        <div className="app-sidebar__mode">
          <button
            type="button"
            className={`badge ${modeBadgeClass}`}
            style={{ width: "100%", justifyContent: "space-between", padding: "6px 10px" }}
            onClick={() => setActiveTab("vault")}
            title="Clique para alterar o modo de negociação"
          >
            <span>Modo: {modeLabel}</span>
            <span style={{ fontSize: 11, opacity: 0.8 }}>Alterar</span>
          </button>
        </div>

        <nav className="app-sidebar__nav" aria-label="Painéis principais">
          <button
            type="button"
            id="nav-tab-chat"
            className={`nav-item ${activeTab === "chat" ? "nav-item--active" : ""}`}
            onClick={() => setActiveTab("chat")}
          >
            <span className="nav-item__left">
              <MessageSquare size={16} />
              Chat
            </span>
          </button>

          <button
            type="button"
            id="nav-tab-baskets"
            className={`nav-item ${activeTab === "baskets" ? "nav-item--active" : ""}`}
            onClick={() => setActiveTab("baskets")}
          >
            <span className="nav-item__left">
              <PieChart size={16} />
              Minhas Cestas
            </span>
            <span className="mono" style={{ fontSize: 11.5, color: "var(--ink-muted)" }}>
              {openPositionsCount}/{profile.basket_count}
            </span>
          </button>

          <button
            type="button"
            id="nav-tab-vault"
            className={`nav-item ${activeTab === "vault" ? "nav-item--active" : ""}`}
            onClick={() => setActiveTab("vault")}
          >
            <span className="nav-item__left">
              <KeyRound size={16} />
              Cofre &amp; IA
            </span>
          </button>

          <button
            type="button"
            id="nav-tab-billing"
            className={`nav-item ${activeTab === "billing" ? "nav-item--active" : ""}`}
            onClick={() => setActiveTab("billing")}
          >
            <span className="nav-item__left">
              <CreditCard size={16} />
              Planos &amp; Créditos
            </span>
          </button>

          <button
            type="button"
            id="nav-tab-support"
            className={`nav-item ${activeTab === "support" ? "nav-item--active" : ""}`}
            onClick={() => setActiveTab("support")}
          >
            <span className="nav-item__left">
              <LifeBuoy size={16} />
              Suporte
            </span>
          </button>
        </nav>

        {/* Compact Live KPI Strip */}
        <div className="kpi-strip" aria-label="Resumo rápido da carteira">
          <div className="kpi-strip__item">
            <span className="kpi-strip__label">Saldo USDT</span>
            <span className="kpi-strip__val mono">
              {availableUsdt.toLocaleString("pt-BR", {
                minimumFractionDigits: 2,
                maximumFractionDigits: 2,
              })}
            </span>
          </div>
          <div className="kpi-strip__item">
            <span className="kpi-strip__label">Saldo BNB</span>
            <span className="kpi-strip__val mono">{bnbBalance.toFixed(3)}</span>
          </div>
          <div className="kpi-strip__item">
            <span className="kpi-strip__label">Cestas</span>
            <span className="kpi-strip__val mono">
              {openPositionsCount}/{profile.basket_count}
            </span>
          </div>
          <div className="kpi-strip__item">
            <span className="kpi-strip__label">Créditos IA</span>
            <span className="kpi-strip__val mono">
              {profile.llm_mode === "byok_gemini"
                ? "BYOK Gemini"
                : formatBRL(profile.llm_credit_balance_brl)}
            </span>
          </div>
        </div>

        {/* Conversation History */}
        <div className="app-sidebar__sessions">
          <div className="app-sidebar__section-label">Conversas recentes</div>
          {sessions.length === 0 ? (
            <div style={{ padding: "8px 10px", fontSize: 12.5, color: "var(--ink-muted)" }}>
              Nenhuma conversa iniciada ainda.
            </div>
          ) : (
            sessions.map((s) => (
              <button
                key={s.id}
                type="button"
                className={`session-item ${
                  activeTab === "chat" && activeSessionId === s.id ? "session-item--active" : ""
                }`}
                onClick={() => handleSelectSession(s.id)}
                title={s.title}
              >
                <MessageSquare size={13} style={{ flexShrink: 0 }} />
                <span style={{ overflow: "hidden", textOverflow: "ellipsis" }}>{s.title}</span>
              </button>
            ))
          )}
        </div>

        <div className="app-sidebar__foot">
          <div className="user-mini">
            <span className="user-mini__name">{profile.full_name}</span>
            <span className="user-mini__email">{profile.email}</span>
          </div>
          <button
            type="button"
            id="logout-btn"
            className="btn btn--ghost btn--icon"
            title="Sair da conta"
            aria-label="Sair da conta"
            onClick={handleLogout}
          >
            <LogOut size={16} />
          </button>
        </div>
      </aside>

      {/* Main Content */}
      <div className="app-main">
        <header className="app-header">
          <div className="app-header__left">
            {!sidebarOpen ? (
              <button
                type="button"
                className="btn btn--ghost btn--icon"
                aria-label="Abrir menu lateral"
                onClick={() => setSidebarOpen(true)}
              >
                <PanelLeftOpen size={18} />
              </button>
            ) : (
              <button
                type="button"
                className="btn btn--ghost btn--icon mobile-only"
                aria-label="Alternar menu"
                onClick={() => setSidebarOpen((v) => !v)}
              >
                <Menu size={18} />
              </button>
            )}
            <h1 className="app-header__title">
              {activeTab === "chat"
                ? "Assistente Bclean"
                : activeTab === "baskets"
                ? "Minhas Cestas"
                : activeTab === "vault"
                ? "Cofre & IA"
                : activeTab === "billing"
                ? "Planos & Créditos"
                : "Suporte"}
            </h1>
          </div>

          <div className="app-header__right">
            <span className={`badge ${modeBadgeClass}`}>{modeLabel}</span>
            <span className="badge badge--slate mono" title="Saldo disponível em USDT">
              {formatUSDT(availableUsdt)}
            </span>
          </div>
        </header>

        {/* Tab Views */}
        {activeTab === "chat" ? (
          <>
            <div className="chat-viewport">
              <div className="chat-container">
                {chatError ? (
                  <div className="alert alert--crimson" role="alert">
                    <AlertCircle size={17} style={{ flexShrink: 0, marginTop: 1 }} />
                    <span>{chatError}</span>
                  </div>
                ) : null}

                {messages.length === 0 ? (
                  <div className="chat-welcome">
                    <BrandMark layout="stacked" size={112} />
                    <h2 className="chat-welcome__title">
                      Olá, {profile.full_name.split(" ")[0]}. Como posso ajudar hoje?
                    </h2>
                    <p className="chat-welcome__sub">
                      Posso buscar boas oportunidades no mercado, montar propostas protegidas
                      com meta de ganho e limite de proteção ou explicar qualquer conceito em
                      português simples.
                    </p>

                    <div className="starter-grid">
                      {STARTER_PROMPTS.map((item) => (
                        <button
                          key={item.title}
                          type="button"
                          className="starter-card"
                          onClick={() => sendPrompt(item.prompt)}
                        >
                          <span className="starter-card__title">{item.title}</span>
                          <span className="starter-card__desc">{item.desc}</span>
                        </button>
                      ))}
                    </div>
                  </div>
                ) : (
                  messages.map((msg) => {
                    const isUser = msg.role === "user";
                    const cardPayload = parseCardPayload(msg);
                    return (
                      <div
                        key={msg.id}
                        className={`msg-row ${isUser ? "msg-row--user" : "msg-row--assistant"}`}
                      >
                        {!isUser ? (
                          <div className="msg-avatar msg-avatar--assistant" aria-hidden="true">
                            {/* eslint-disable-next-line @next/next/no-img-element */}
                            <img
                              src="/logo-bclean-badge.png"
                              alt=""
                              width={30}
                              height={30}
                              style={{
                                display: "block",
                                borderRadius: "50%",
                                objectFit: "cover",
                              }}
                            />
                          </div>
                        ) : null}

                        <div className="msg-body">
                          {msg.redacted_secrets_count && msg.redacted_secrets_count > 0 ? (
                            <div className="dlp-shield">
                              <ShieldCheck size={14} />
                              Credencial ocultada e salva no cofre AES-256
                            </div>
                          ) : null}

                          <div
                            className={`msg-bubble ${
                              isUser ? "msg-bubble--user" : "msg-bubble--assistant"
                            }`}
                          >
                            <FormattedMessage content={msg.content} />
                          </div>

                          {!isUser && msg.card_type ? (
                            <ChatInlineCard
                              cardType={msg.card_type}
                              payload={cardPayload}
                              ctx={cardContext}
                            />
                          ) : null}

                          {!isUser && (msg.tokens_used || toNumber(msg.cost_brl, 0) > 0) ? (
                            <div className="msg-meta mono">
                              {msg.tokens_used ? <span>{msg.tokens_used} tokens</span> : null}
                              {toNumber(msg.cost_brl, 0) > 0 ? (
                                <span>Custo: {formatBRL(msg.cost_brl)}</span>
                              ) : null}
                            </div>
                          ) : null}
                        </div>

                        {isUser ? (
                          <div className="msg-avatar msg-avatar--user" aria-hidden="true">
                            {profile.full_name.slice(0, 1).toUpperCase()}
                          </div>
                        ) : null}
                      </div>
                    );
                  })
                )}

                {sending ? (
                  <div className="msg-row msg-row--assistant">
                    <div className="msg-avatar msg-avatar--assistant">CB</div>
                    <div className="msg-body">
                      <div className="msg-bubble msg-bubble--assistant" style={{ color: "var(--ink-muted)" }}>
                        Analisando mercado e preparando resposta...
                      </div>
                    </div>
                  </div>
                ) : null}

                <div ref={messagesEndRef} />
              </div>
            </div>

            {/* Composer Bar */}
            <div className="composer-wrap">
              <div className="composer-inner">
                {secretCheck.detected ? (
                  <div className="dlp-shield" role="status">
                    <ShieldCheck size={14} />
                    Chave detectada ({secretCheck.label}): será ocultada e criptografada no cofre
                    automaticamente
                  </div>
                ) : null}

                <form
                  className="composer-box"
                  onSubmit={(e) => {
                    e.preventDefault();
                    sendPrompt(input);
                  }}
                >
                  <textarea
                    ref={textareaRef}
                    id="chat-composer-input"
                    className="composer-textarea"
                    rows={1}
                    placeholder="Pergunte sobre cripto, peça uma varredura de 5 filtros ou monte uma cesta 2:1..."
                    value={input}
                    onChange={(e) => setInput(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" && !e.shiftKey) {
                        e.preventDefault();
                        sendPrompt(input);
                      }
                    }}
                    disabled={sending}
                  />

                  <button
                    type="button"
                    id="voice-input-btn"
                    className={`btn btn--secondary btn--icon ${listening ? "voice-active" : ""}`}
                    title={listening ? "Parar ditado por voz" : "Falar em português (microfone)"}
                    aria-label={listening ? "Parar gravação de voz" : "Ativar entrada de voz"}
                    onClick={toggleVoiceInput}
                  >
                    {listening ? <MicOff size={16} /> : <Mic size={16} />}
                  </button>

                  <button
                    type="button"
                    id="voice-output-toggle"
                    className={`btn btn--icon ${voiceOutput ? "btn--primary" : "btn--secondary"}`}
                    title={
                      voiceOutput
                        ? "Leitura em voz alta ativada (clique para silenciar)"
                        : "Ativar leitura em voz alta das respostas (pt-BR)"
                    }
                    aria-label="Alternar leitura em voz alta"
                    onClick={() => {
                      const next = !voiceOutput;
                      setVoiceOutput(next);
                      if (!next && typeof window !== "undefined" && "speechSynthesis" in window) {
                        window.speechSynthesis.cancel();
                      }
                    }}
                  >
                    {voiceOutput ? <Volume2 size={16} /> : <VolumeX size={16} />}
                  </button>

                  <button
                    type="submit"
                    id="chat-send-btn"
                    className="btn btn--primary btn--icon"
                    disabled={sending || !input.trim()}
                    aria-label="Enviar mensagem"
                  >
                    <Send size={16} />
                  </button>
                </form>

                <div className="composer-hint">
                  <span>
                    {listening
                      ? "Ouvindo em pt-BR... fale sua pergunta ou comando."
                      : "Motor automático em IDLE • Nenhuma ordem sai sem sua aprovação explícita."}
                  </span>
                  <span className="mono">
                    {profile.llm_mode === "byok_gemini"
                      ? "Modo BYOK Gemini"
                      : `Saldo IA: ${formatBRL(profile.llm_credit_balance_brl)}`}
                  </span>
                </div>
              </div>
            </div>
          </>
        ) : activeTab === "baskets" ? (
          <BasketsView
            profile={profile}
            portfolio={portfolio}
            onRefresh={refreshProfileAndPortfolio}
            onTriggerChatScan={() =>
              sendPrompt("Varrer mercado agora com os 5 filtros técnicos na Binance Spot.")
            }
          />
        ) : activeTab === "vault" ? (
          <VaultSettingsView profile={profile} onRefresh={refreshProfileAndPortfolio} />
        ) : activeTab === "billing" ? (
          <BillingView
            profile={profile}
            initialPlanSlug={checkoutPlan}
            onRefresh={refreshProfileAndPortfolio}
          />
        ) : (
          <SupportView />
        )}
      </div>
    </div>
  );
}

export default function AppPage() {
  return (
    <Suspense
      fallback={
        <div
          style={{
            minHeight: "100vh",
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            backgroundColor: "var(--bg-canvas)",
            color: "var(--ink-muted)",
          }}
        >
          Inicializando Bclean Invest...
        </div>
      }
    >
      <ClientWorkspaceInner />
    </Suspense>
  );
}
