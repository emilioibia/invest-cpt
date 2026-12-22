"use client";

import React, { Suspense, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { AlertCircle, ArrowLeft, Lock, ShieldCheck } from "lucide-react";
import { BrandMark } from "@/components/BrandMark";
import { ApiError, authApi, setClientToken } from "@/lib/api";

const PLAN_LABELS: Record<string, string> = {
  clean_start: "Clean Start (R$ 79/mês)",
  clean_pro: "Clean Pro (R$ 149/mês)",
  clean_scale: "Clean Scale (R$ 299/mês)",
};

function AuthFormInner() {
  const router = useRouter();
  const searchParams = useSearchParams();

  const initialMode = searchParams.get("mode") === "register" ? "register" : "login";
  const selectedPlan = searchParams.get("plan") || "";

  const [mode, setMode] = useState<"login" | "register">(initialMode);
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [phone, setPhone] = useState("");
  const [password, setPassword] = useState("");
  const [acceptedRisk, setAcceptedRisk] = useState(false);

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const paramMode = searchParams.get("mode");
    if (paramMode === "register") setMode("register");
    if (paramMode === "login") setMode("login");
  }, [searchParams]);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);

    if (mode === "register" && !acceptedRisk) {
      setError(
        "Para criar sua conta, confirme a ciência de risco sobre execução assistida sem custódia."
      );
      return;
    }

    setLoading(true);
    try {
      if (mode === "register") {
        const res = await authApi.register({
          email: email.trim(),
          full_name: fullName.trim(),
          password,
          phone: phone.trim() || undefined,
          accepted_risk_terms: acceptedRisk,
        });
        setClientToken(res.access_token);
        const target = selectedPlan
          ? `/app?checkout=${encodeURIComponent(selectedPlan)}`
          : "/app";
        router.push(target);
      } else {
        const res = await authApi.login({
          email: email.trim(),
          password,
        });
        setClientToken(res.access_token);
        const target = selectedPlan
          ? `/app?checkout=${encodeURIComponent(selectedPlan)}`
          : "/app";
        router.push(target);
      }
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.detail);
      } else {
        setError("Ocorreu um erro inesperado ao autenticar. Tente novamente.");
      }
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="auth-page">
      <header className="auth-topbar">
        <Link href="/" aria-label="Voltar para página inicial">
          <BrandMark />
        </Link>
        <Link href="/" className="btn btn--ghost btn--sm">
          <ArrowLeft size={15} />
          Voltar ao início
        </Link>
      </header>

      <main className="auth-main">
        <div className="auth-card">
          <div style={{ display: "flex", justifyContent: "center", marginBottom: 18 }}>
            <BrandMark layout="stacked" size={88} />
          </div>
          <div style={{ marginBottom: 20, textAlign: "center" }}>
            <h1 style={{ margin: "0 0 6px", fontSize: 22, fontWeight: 700 }}>
              {mode === "login" ? "Acesse sua conta" : "Crie sua conta Bclean"}
            </h1>
            <p style={{ margin: 0, fontSize: 13.5, color: "var(--ink-secondary)" }}>
              {mode === "login"
                ? "Entre para conversar com seu assistente e acompanhar seus investimentos protegidos."
                : "Comece no modo simulação gratuito e experimente antes de investir de verdade."}
            </p>
          </div>

          {selectedPlan && PLAN_LABELS[selectedPlan] ? (
            <div className="alert alert--blue" style={{ marginBottom: 18 }}>
              <ShieldCheck size={17} style={{ flexShrink: 0, marginTop: 1 }} />
              <span>
                Plano selecionado: <strong>{PLAN_LABELS[selectedPlan]}</strong> — você poderá
                concluir a assinatura com 50% de bônus em IA logo após entrar.
              </span>
            </div>
          ) : null}

          <div className="auth-tabs" role="tablist" aria-label="Modo de autenticação">
            <button
              type="button"
              role="tab"
              id="auth-tab-login"
              aria-selected={mode === "login"}
              className={`auth-tab ${mode === "login" ? "auth-tab--active" : ""}`}
              onClick={() => {
                setMode("login");
                setError(null);
              }}
            >
              Entrar
            </button>
            <button
              type="button"
              role="tab"
              id="auth-tab-register"
              aria-selected={mode === "register"}
              className={`auth-tab ${mode === "register" ? "auth-tab--active" : ""}`}
              onClick={() => {
                setMode("register");
                setError(null);
              }}
            >
              Criar Conta
            </button>
          </div>

          {error ? (
            <div className="alert alert--crimson" role="alert" style={{ marginBottom: 16 }}>
              <AlertCircle size={17} style={{ flexShrink: 0, marginTop: 1 }} />
              <span>{error}</span>
            </div>
          ) : null}

          <form className="auth-form" onSubmit={handleSubmit}>
            {mode === "register" ? (
              <div className="field">
                <label className="field__label" htmlFor="auth-full-name">
                  Nome completo
                </label>
                <input
                  id="auth-full-name"
                  className="input"
                  type="text"
                  required
                  minLength={2}
                  placeholder="Ex.: Mariana Souza"
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  autoComplete="name"
                />
              </div>
            ) : null}

            <div className="field">
              <label className="field__label" htmlFor="auth-email">
                E-mail
              </label>
              <input
                id="auth-email"
                className="input"
                type="email"
                required
                placeholder="voce@exemplo.com"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                autoComplete="email"
              />
            </div>

            {mode === "register" ? (
              <div className="field">
                <label className="field__label" htmlFor="auth-phone">
                  Telefone / WhatsApp <span style={{ color: "var(--ink-muted)", fontWeight: 400 }}>(opcional)</span>
                </label>
                <input
                  id="auth-phone"
                  className="input"
                  type="tel"
                  placeholder="(11) 99999-9999"
                  value={phone}
                  onChange={(e) => setPhone(e.target.value)}
                  autoComplete="tel"
                />
              </div>
            ) : null}

            <div className="field">
              <label className="field__label" htmlFor="auth-password">
                Senha
              </label>
              <input
                id="auth-password"
                className="input"
                type="password"
                required
                minLength={mode === "register" ? 8 : 1}
                placeholder={mode === "register" ? "Mínimo de 8 caracteres" : "Sua senha"}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                autoComplete={mode === "register" ? "new-password" : "current-password"}
              />
            </div>

            {mode === "register" ? (
              <label className="checkbox-row" htmlFor="auth-risk-terms">
                <input
                  id="auth-risk-terms"
                  type="checkbox"
                  checked={acceptedRisk}
                  onChange={(e) => setAcceptedRisk(e.target.checked)}
                />
                <span>
                  Declaro estar ciente de que criptoativos envolvem risco de mercado e que a
                  Bclean Invest atua exclusivamente como ferramenta de apoio sem custódia,
                  exigindo minha aprovação individual antes de cada operação.
                </span>
              </label>
            ) : null}

            <button
              type="submit"
              id="auth-submit-btn"
              className="btn btn--primary btn--full btn--lg"
              disabled={loading}
            >
              {loading
                ? "Processando..."
                : mode === "login"
                ? "Entrar na plataforma"
                : "Criar conta e começar"}
            </button>
          </form>

          <div
            style={{
              marginTop: 20,
              paddingTop: 16,
              borderTop: "1px solid var(--border-hairline)",
              display: "flex",
              alignItems: "center",
              gap: 8,
              fontSize: 12.5,
              color: "var(--ink-muted)",
            }}
          >
            <Lock size={14} color="#3FB950" />
            <span>Sessão protegida • Cofre criptografado exclusivo por conta</span>
          </div>
        </div>
      </main>
    </div>
  );
}

export default function AuthPage() {
  return (
    <Suspense
      fallback={
        <div className="auth-page" style={{ alignItems: "center", justifyContent: "center" }}>
          <span style={{ color: "var(--ink-muted)", fontSize: 14 }}>Carregando...</span>
        </div>
      }
    >
      <AuthFormInner />
    </Suspense>
  );
}
