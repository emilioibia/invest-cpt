"use client";

import React, { useState } from "react";
import {
  AlertCircle,
  CheckCircle2,
  Cpu,
  KeyRound,
  Lock,
  ShieldCheck,
  Sliders,
  Trash2,
} from "lucide-react";
import {
  ApiError,
  authApi,
  formatDateTime,
  UserProfile,
  vaultApi,
} from "@/lib/api";

interface VaultSettingsViewProps {
  profile: UserProfile;
  onRefresh: () => Promise<void>;
}

const SECRET_LABELS: Record<string, string> = {
  binance_api_key: "Binance API Key",
  binance_api_secret: "Binance API Secret",
  gemini_api_key: "Google Gemini API Key (BYOK)",
};

export function VaultSettingsView({ profile, onRefresh }: VaultSettingsViewProps) {
  const [binanceKey, setBinanceKey] = useState("");
  const [binanceSecret, setBinanceSecret] = useState("");
  const [geminiKey, setGeminiKey] = useState("");

  const [llmMode, setLlmMode] = useState<"platform_credits" | "byok_gemini">(
    profile.llm_mode === "byok_gemini" ? "byok_gemini" : "platform_credits"
  );
  const [tradingMode, setTradingMode] = useState<"paper" | "testnet" | "live">(
    profile.trading_mode === "live"
      ? "live"
      : profile.trading_mode === "testnet"
      ? "testnet"
      : "paper"
  );
  const [bnbFeeEnabled, setBnbFeeEnabled] = useState(profile.bnb_fee_enabled);
  const [basketCount, setBasketCount] = useState(profile.basket_count);

  const [savingSecret, setSavingSecret] = useState<string | null>(null);
  const [savingPrefs, setSavingPrefs] = useState(false);
  const [feedback, setFeedback] = useState<{ kind: "emerald" | "crimson"; text: string } | null>(
    null
  );

  async function handleSaveBinance(e: React.FormEvent) {
    e.preventDefault();
    setFeedback(null);
    if (!binanceKey.trim() && !binanceSecret.trim()) {
      setFeedback({ kind: "crimson", text: "Preencha ao menos uma credencial Binance para salvar." });
      return;
    }
    setSavingSecret("binance");
    try {
      if (binanceKey.trim()) {
        await vaultApi.save({
          secret_type: "binance_api_key",
          secret_value: binanceKey.trim(),
        });
      }
      if (binanceSecret.trim()) {
        await vaultApi.save({
          secret_type: "binance_api_secret",
          secret_value: binanceSecret.trim(),
        });
      }
      setBinanceKey("");
      setBinanceSecret("");
      setFeedback({
        kind: "emerald",
        text: "Credenciais da Binance cifradas com AES-256-GCM e gravadas no cofre.",
      });
      await onRefresh();
    } catch (err) {
      setFeedback({
        kind: "crimson",
        text: err instanceof ApiError ? err.detail : "Erro ao salvar chaves da Binance.",
      });
    } finally {
      setSavingSecret(null);
    }
  }

  async function handleSaveGemini(e: React.FormEvent) {
    e.preventDefault();
    setFeedback(null);
    if (!geminiKey.trim()) {
      setFeedback({ kind: "crimson", text: "Informe sua Google Gemini API Key." });
      return;
    }
    setSavingSecret("gemini");
    try {
      await vaultApi.save({
        secret_type: "gemini_api_key",
        secret_value: geminiKey.trim(),
      });
      setGeminiKey("");
      setFeedback({
        kind: "emerald",
        text: "Chave Gemini (BYOK) cifrada e salva no seu cofre.",
      });
      await onRefresh();
    } catch (err) {
      setFeedback({
        kind: "crimson",
        text: err instanceof ApiError ? err.detail : "Erro ao salvar chave Gemini.",
      });
    } finally {
      setSavingSecret(null);
    }
  }

  async function handleRemoveSecret(secretType: string) {
    setFeedback(null);
    setSavingSecret(`del-${secretType}`);
    try {
      await vaultApi.remove(secretType);
      setFeedback({
        kind: "emerald",
        text: `${SECRET_LABELS[secretType] || secretType} removida do cofre com sucesso.`,
      });
      await onRefresh();
    } catch (err) {
      setFeedback({
        kind: "crimson",
        text: err instanceof ApiError ? err.detail : "Erro ao remover credencial.",
      });
    } finally {
      setSavingSecret(null);
    }
  }

  async function handleSavePreferences(e: React.FormEvent) {
    e.preventDefault();
    setFeedback(null);
    setSavingPrefs(true);
    try {
      await authApi.updatePreferences({
        llm_mode: llmMode,
        trading_mode: tradingMode,
        bnb_fee_enabled: bnbFeeEnabled,
        basket_count: basketCount,
      });
      setFeedback({
        kind: "emerald",
        text: "Preferências de IA e operação atualizadas com sucesso.",
      });
      await onRefresh();
    } catch (err) {
      setFeedback({
        kind: "crimson",
        text: err instanceof ApiError ? err.detail : "Erro ao atualizar preferências.",
      });
    } finally {
      setSavingPrefs(false);
    }
  }

  return (
    <div className="subview-scroll">
      <div className="subview-container">
        <div>
          <h1 className="subview-title">Cofre Criptografado &amp; Preferências de IA</h1>
          <p className="subview-sub">
            Gerencie suas chaves da Binance Spot e Google Gemini (BYOK) com criptografia
            AES-256-GCM isolada por conta.
          </p>
        </div>

        {feedback ? (
          <div className={`alert alert--${feedback.kind}`}>
            {feedback.kind === "emerald" ? <CheckCircle2 size={17} /> : <AlertCircle size={17} />}
            <span>{feedback.text}</span>
          </div>
        ) : null}

        {/* Stored Secrets Summary */}
        <section className="panel">
          <div
            style={{
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              marginBottom: 14,
            }}
          >
            <div>
              <h2 className="panel__title" style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <Lock size={17} color="#059669" />
                Credenciais Armazenadas no Cofre
              </h2>
              <p className="panel__desc" style={{ marginBottom: 0 }}>
                Apenas prévia mascarada é exibida. O valor original nunca retorna ao navegador.
              </p>
            </div>
            <span className="badge badge--emerald">AES-256-GCM</span>
          </div>

          {profile.vault_secrets.length === 0 ? (
            <div className="alert alert--amber">
              <KeyRound size={16} />
              <span>
                Nenhuma credencial salva ainda. Você pode operar normalmente no Modo Paper Simulador
                ou cadastrar suas chaves abaixo.
              </span>
            </div>
          ) : (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Tipo de Credencial</th>
                    <th>Prévia Mascarada</th>
                    <th>Status</th>
                    <th>Atualizada em</th>
                    <th>Ação</th>
                  </tr>
                </thead>
                <tbody>
                  {profile.vault_secrets.map((sec) => (
                    <tr key={sec.secret_type}>
                      <td>
                        <strong>{SECRET_LABELS[sec.secret_type] || sec.secret_type}</strong>
                      </td>
                      <td className="mono">{sec.masked_preview}</td>
                      <td>
                        <span className={`badge ${sec.is_valid ? "badge--emerald" : "badge--crimson"}`}>
                          {sec.is_valid ? "Ativa" : "Inválida"}
                        </span>
                      </td>
                      <td className="mono" style={{ color: "var(--ink-muted)" }}>
                        {formatDateTime(sec.updated_at)}
                      </td>
                      <td>
                        <button
                          type="button"
                          className="btn btn--danger-soft btn--sm"
                          disabled={savingSecret === `del-${sec.secret_type}`}
                          onClick={() => handleRemoveSecret(sec.secret_type)}
                        >
                          <Trash2 size={14} />
                          Remover
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        {/* Forms for Binance & Gemini */}
        <div className="two-col">
          <form className="panel" onSubmit={handleSaveBinance}>
            <h2 className="panel__title" style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <ShieldCheck size={17} color="#059669" />
              Conectar Binance Spot
            </h2>
            <p className="panel__desc">
              Habilite apenas <strong>Leitura</strong> e <strong>Spot &amp; Margin Trading</strong>.
              Mantenha saques permanentemente desativados.
            </p>

            <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
              <div className="field">
                <label className="field__label" htmlFor="vault-binance-key">
                  Binance API Key
                </label>
                <input
                  id="vault-binance-key"
                  type="password"
                  className="input mono"
                  placeholder="Nova API Key da Binance"
                  value={binanceKey}
                  onChange={(e) => setBinanceKey(e.target.value)}
                  autoComplete="off"
                />
              </div>

              <div className="field">
                <label className="field__label" htmlFor="vault-binance-secret">
                  Binance API Secret
                </label>
                <input
                  id="vault-binance-secret"
                  type="password"
                  className="input mono"
                  placeholder="Nova API Secret da Binance"
                  value={binanceSecret}
                  onChange={(e) => setBinanceSecret(e.target.value)}
                  autoComplete="off"
                />
              </div>

              <button
                type="submit"
                id="vault-save-binance-btn"
                className="btn btn--primary"
                disabled={savingSecret === "binance"}
              >
                {savingSecret === "binance" ? "Criptografando..." : "Salvar Chaves Binance"}
              </button>
            </div>
          </form>

          <form className="panel" onSubmit={handleSaveGemini}>
            <h2 className="panel__title" style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <Cpu size={17} color="#059669" />
              Chave Própria Gemini (BYOK)
            </h2>
            <p className="panel__desc">
              Opcional: cadastre sua chave do Google AI Studio para conversar com o assistente sem
              consumir créditos de IA da plataforma.
            </p>

            <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
              <div className="field">
                <label className="field__label" htmlFor="vault-gemini-key">
                  Google Gemini API Key
                </label>
                <input
                  id="vault-gemini-key"
                  type="password"
                  className="input mono"
                  placeholder="AIza..."
                  value={geminiKey}
                  onChange={(e) => setGeminiKey(e.target.value)}
                  autoComplete="off"
                />
                <span className="field__hint">
                  Gerada gratuitamente em aistudio.google.com/apikey
                </span>
              </div>

              <button
                type="submit"
                id="vault-save-gemini-btn"
                className="btn btn--dark"
                disabled={savingSecret === "gemini"}
              >
                {savingSecret === "gemini" ? "Criptografando..." : "Salvar Chave Gemini"}
              </button>
            </div>
          </form>
        </div>

        {/* Operating Preferences */}
        <form className="panel" onSubmit={handleSavePreferences}>
          <h2 className="panel__title" style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <Sliders size={17} color="#059669" />
            Preferências de Execução &amp; Motor de IA
          </h2>
          <p className="panel__desc">
            Ajuste o ambiente de negociação, o provedor de IA, uso de BNB nas taxas e a quantidade
            de cestas para divisão do seu capital.
          </p>

          <div className="two-col" style={{ marginBottom: 16 }}>
            <div className="field">
              <label className="field__label" htmlFor="pref-llm-mode">
                Fonte de IA (LLM)
              </label>
              <select
                id="pref-llm-mode"
                className="select"
                value={llmMode}
                onChange={(e) =>
                  setLlmMode(e.target.value as "platform_credits" | "byok_gemini")
                }
              >
                <option value="platform_credits">Créditos da Plataforma B Clean</option>
                <option value="byok_gemini">Minha Chave Gemini (BYOK)</option>
              </select>
            </div>

            <div className="field">
              <label className="field__label" htmlFor="pref-trading-mode">
                Modo de Negociação
              </label>
              <select
                id="pref-trading-mode"
                className="select"
                value={tradingMode}
                onChange={(e) =>
                  setTradingMode(e.target.value as "paper" | "testnet" | "live")
                }
              >
                <option value="paper">Paper Simulador (sem dinheiro real)</option>
                <option value="testnet">Binance Testnet</option>
                <option value="live">Binance Real (Produção)</option>
              </select>
            </div>

            <div className="field">
              <label className="field__label" htmlFor="pref-basket-count">
                Número de Cestas (Divisão do Capital)
              </label>
              <input
                id="pref-basket-count"
                type="number"
                className="input mono"
                min={1}
                max={20}
                value={basketCount}
                onChange={(e) => setBasketCount(Math.max(1, Math.min(20, Number(e.target.value) || 1)))}
              />
              <span className="field__hint">
                Recomendado: entre 4 e 8 cestas para diversificação disciplinada.
              </span>
            </div>

            <div className="field" style={{ justifyContent: "center" }}>
              <label className="checkbox-row" htmlFor="pref-bnb-fee" style={{ marginTop: 18 }}>
                <input
                  id="pref-bnb-fee"
                  type="checkbox"
                  checked={bnbFeeEnabled}
                  onChange={(e) => setBnbFeeEnabled(e.target.checked)}
                />
                <span>
                  <strong>Usar BNB nas taxas da Binance</strong> — evita sobras de moedas (poeira)
                  e garante travamento integral na ordem OCO.
                </span>
              </label>
            </div>
          </div>

          <button
            type="submit"
            id="pref-save-btn"
            className="btn btn--primary"
            disabled={savingPrefs}
          >
            {savingPrefs ? "Salvando..." : "Salvar Preferências"}
          </button>
        </form>
      </div>
    </div>
  );
}
