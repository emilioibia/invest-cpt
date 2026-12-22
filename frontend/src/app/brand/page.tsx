"use client";

import React, { useState } from "react";
import Link from "next/link";
import {
  ArrowLeft,
  Check,
  CheckCircle2,
  Copy,
  Grid,
  Palette,
  Sparkles,
  Type,
  XCircle,
} from "lucide-react";
import { BrandMark } from "@/components/BrandMark";

interface Swatch {
  name: string;
  role: string;
  hex: string;
  rgb: string;
  group: "base" | "ink" | "accent" | "semantic";
  lightText?: boolean;
}

const SWATCHES: Swatch[] = [
  { name: "Obsidian Black", role: "Fundo principal (Canvas)", hex: "#010409", rgb: "1, 4, 9", group: "base", lightText: true },
  { name: "Carbon Surface", role: "Cartões, painéis e sidebar", hex: "#0D1117", rgb: "13, 17, 23", group: "base", lightText: true },
  { name: "Graphite Elevated", role: "Inputs, tabelas e prévia", hex: "#161B22", rgb: "22, 27, 34", group: "base", lightText: true },
  { name: "Slate Hover", role: "Hover e divisórias sutis", hex: "#21262D", rgb: "33, 38, 45", group: "base", lightText: true },
  { name: "Hairline Steel", role: "Bordas estruturais 1px", hex: "#30363D", rgb: "48, 54, 61", group: "base", lightText: true },

  { name: "Pure Signal White", role: "Títulos, texto principal e CTA branco", hex: "#F0F6FC", rgb: "240, 246, 252", group: "ink", lightText: false },
  { name: "Silver Ink", role: "Corpo de texto e descrições", hex: "#C9D1D9", rgb: "201, 209, 217", group: "ink", lightText: false },
  { name: "Muted Slate", role: "Legendas, rótulos e timestamps", hex: "#8B949E", rgb: "139, 148, 158", group: "ink", lightText: false },

  { name: "Clean Green Action", role: "Botão primário e borda de pílula verde", hex: "#238636", rgb: "35, 134, 54", group: "accent", lightText: true },
  { name: "Clean Green Bright", role: "Texto positivo, metas (+10%) e pílula ativa", hex: "#3FB950", rgb: "63, 185, 80", group: "accent", lightText: false },
  { name: "Signal Blue", role: "Borda de pílula azul, foco e aba ativa", hex: "#1F6FEB", rgb: "31, 111, 235", group: "accent", lightText: true },
  { name: "Signal Blue Bright", role: "Kickers, links, modo voz e pílula New", hex: "#58A6FF", rgb: "88, 166, 255", group: "accent", lightText: false },

  { name: "Stop Crimson", role: "Limite de proteção (-5%) e alertas críticos", hex: "#F85149", rgb: "248, 81, 73", group: "semantic", lightText: true },
  { name: "Paper Amber", role: "Modo simulação e avisos de atenção", hex: "#D29922", rgb: "210, 153, 34", group: "semantic", lightText: false },
];

type BgPreview = "obsidian" | "carbon" | "white" | "blue" | "green";

const BG_OPTIONS: { id: BgPreview; label: string; bg: string; isLight: boolean }[] = [
  { id: "obsidian", label: "Obsidian (#010409)", bg: "#010409", isLight: false },
  { id: "carbon", label: "Carbon (#0D1117)", bg: "#0D1117", isLight: false },
  { id: "white", label: "Claro / Impressão (#FFFFFF)", bg: "#FFFFFF", isLight: true },
  { id: "blue", label: "Signal Blue (#1F6FEB)", bg: "#1F6FEB", isLight: false },
  { id: "green", label: "Clean Green (#238636)", bg: "#238636", isLight: false },
];

export default function BrandBookPage() {
  const [copiedHex, setCopiedHex] = useState<string | null>(null);
  const [bgMode, setBgMode] = useState<BgPreview>("obsidian");
  const [showGrid, setShowGrid] = useState(false);

  const activeBg = BG_OPTIONS.find((b) => b.id === bgMode) || BG_OPTIONS[0];
  const activeBadge = activeBg.isLight
    ? "/logo-bclean-badge-dark.png"
    : "/logo-bclean-badge.png";
  const activeInk = activeBg.isLight ? "#010409" : "#F0F6FC";
  const activeSubInk = activeBg.isLight ? "#475569" : "rgba(240,246,252,0.72)";

  function copyColor(hex: string) {
    if (typeof navigator !== "undefined" && navigator.clipboard) {
      navigator.clipboard.writeText(hex).catch(() => {});
    }
    setCopiedHex(hex);
    setTimeout(() => setCopiedHex(null), 1600);
  }

  return (
    <div className="lp-shell">
      {/* Topbar */}
      <header className="lp-nav">
        <div className="lp-container lp-nav__inner">
          <Link href="/" aria-label="Bclean Invest Início">
            <BrandMark subtitle="Brand Book v1.0" />
          </Link>
          <div className="lp-nav__actions">
            <Link href="/" className="btn btn--secondary btn--sm">
              <ArrowLeft size={15} />
              Voltar ao site
            </Link>
            <Link href="/app" className="btn btn--primary btn--sm">
              Abrir plataforma
            </Link>
          </div>
        </div>
      </header>

      {/* Hero */}
      <section className="lp-section" style={{ borderTop: "none", paddingTop: 56, paddingBottom: 48 }}>
        <div className="lp-container">
          <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 10, marginBottom: 16 }}>
            <span className="badge badge--blue">Identidade Oficial v1.0</span>
            <span className="badge badge--emerald">Logo Definitiva</span>
          </div>
          <h1 className="lp-hero__title" style={{ maxWidth: 760 }}>
            Manual de Identidade Visual — Bclean Invest
          </h1>
          <p className="lp-hero__lead" style={{ maxWidth: 680 }}>
            Sistema completo de marca construído em torno da nossa essência:{" "}
            <strong style={{ color: "var(--ink-primary)" }}>
              &ldquo;Investir em cripto com a simplicidade de uma conversa.&rdquo;
            </strong>{" "}
            Clique em qualquer cor abaixo para copiar o código HEX.
          </p>

          {/* 75/15/10 Visual Proportion Bar */}
          <div className="surface-card" style={{ padding: 20, marginTop: 24 }}>
            <div style={{ display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: 8, marginBottom: 10, fontSize: 13 }}>
              <strong>Proporção Cromática Oficial (Regra 75 / 15 / 10)</strong>
              <span style={{ color: "var(--ink-muted)" }}>Alto contraste, descanso visual e foco em ação</span>
            </div>
            <div style={{ display: "flex", height: 14, borderRadius: 9999, overflow: "hidden", border: "1px solid var(--border-strong)" }}>
              <div style={{ width: "45%", background: "#010409" }} title="Obsidian Black 45%" />
              <div style={{ width: "30%", background: "#0D1117" }} title="Carbon Surface 30%" />
              <div style={{ width: "15%", background: "#F0F6FC" }} title="Pure White & Silver 15%" />
              <div style={{ width: "5%", background: "#238636" }} title="Clean Green 5%" />
              <div style={{ width: "5%", background: "#1F6FEB" }} title="Signal Blue 5%" />
            </div>
            <div style={{ display: "flex", flexWrap: "wrap", gap: 16, marginTop: 10, fontSize: 12, color: "var(--ink-secondary)" }}>
              <span><strong style={{ color: "#F0F6FC" }}>75%</strong> Base Obsidian &amp; Carbon</span>
              <span><strong style={{ color: "#F0F6FC" }}>15%</strong> Branco &amp; Prata Tipográfico</span>
              <span><strong style={{ color: "#3FB950" }}>5%</strong> Verde Funcional</span>
              <span><strong style={{ color: "#58A6FF" }}>5%</strong> Azul Informativo</span>
            </div>
          </div>
        </div>
      </section>

      {/* 1. Interactive Logo System */}
      <section className="lp-section lp-section--white">
        <div className="lp-container">
          <div className="lp-section__header">
            <div className="lp-kicker">01 / Sistema de Logotipo</div>
            <h2 className="lp-section__title">A raposa em recorte circular + wordmark Bclean.</h2>
            <p className="lp-section__desc">
              Teste a aplicação da logo definitiva em diferentes fundos e ative a grade de área de
              respiro (<span className="mono">0,25×</span> o diâmetro do círculo).
            </p>
          </div>

          <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", justifyContent: "space-between", gap: 12, marginBottom: 18 }}>
            <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
              {BG_OPTIONS.map((opt) => (
                <button
                  key={opt.id}
                  type="button"
                  className={`btn btn--sm ${bgMode === opt.id ? "btn--blue" : "btn--secondary"}`}
                  onClick={() => setBgMode(opt.id)}
                >
                  {opt.label}
                </button>
              ))}
            </div>
            <button
              type="button"
              className={`btn btn--sm ${showGrid ? "btn--primary" : "btn--secondary"}`}
              onClick={() => setShowGrid((v) => !v)}
            >
              <Grid size={14} />
              {showGrid ? "Ocultar área de respiro" : "Mostrar área de respiro (0,25×)"}
            </button>
          </div>

          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(280px, 1fr))", gap: 18 }}>
            {/* Horizontal Lockup */}
            <div
              style={{
                background: activeBg.bg,
                border: "1px solid var(--border-strong)",
                borderRadius: 16,
                padding: 36,
                display: "flex",
                flexDirection: "column",
                alignItems: "center",
                justifyContent: "center",
                minHeight: 220,
                gap: 18,
              }}
            >
              <div
                style={{
                  padding: showGrid ? 18 : 0,
                  border: showGrid ? "1px dashed #58A6FF" : "1px solid transparent",
                  borderRadius: 10,
                  display: "inline-flex",
                  alignItems: "center",
                  gap: 12,
                }}
              >
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src={activeBadge} alt="Bclean" width={48} height={48} style={{ display: "block" }} />
                <div style={{ display: "flex", flexDirection: "column", lineHeight: 1.02 }}>
                  <span style={{ fontSize: 28, fontWeight: 700, letterSpacing: "-0.03em", color: activeInk }}>
                    Bclean
                  </span>
                  <span style={{ fontSize: 10, fontWeight: 600, letterSpacing: "0.3em", color: activeSubInk, marginTop: 3 }}>
                    INVEST
                  </span>
                </div>
              </div>
              <span style={{ fontSize: 12, color: activeSubInk }}>Lockup Horizontal (Padrão Web/App)</span>
            </div>

            {/* Stacked Lockup */}
            <div
              style={{
                background: activeBg.bg,
                border: "1px solid var(--border-strong)",
                borderRadius: 16,
                padding: 36,
                display: "flex",
                flexDirection: "column",
                alignItems: "center",
                justifyContent: "center",
                minHeight: 220,
                gap: 14,
              }}
            >
              <div
                style={{
                  padding: showGrid ? 18 : 0,
                  border: showGrid ? "1px dashed #3FB950" : "1px solid transparent",
                  borderRadius: 10,
                  display: "inline-flex",
                  flexDirection: "column",
                  alignItems: "center",
                  gap: 10,
                }}
              >
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src={activeBadge} alt="Bclean" width={72} height={72} style={{ display: "block" }} />
                <div style={{ textAlign: "center", lineHeight: 1.02 }}>
                  <div style={{ fontSize: 28, fontWeight: 700, letterSpacing: "-0.035em", color: activeInk }}>
                    Bclean
                  </div>
                  <div style={{ fontSize: 10, fontWeight: 600, letterSpacing: "0.32em", color: activeSubInk, marginTop: 4 }}>
                    INVEST
                  </div>
                </div>
              </div>
              <span style={{ fontSize: 12, color: activeSubInk }}>Lockup Empilhada (Login / Capas)</span>
            </div>

            {/* Standalone Emblem */}
            <div
              style={{
                background: activeBg.bg,
                border: "1px solid var(--border-strong)",
                borderRadius: 16,
                padding: 36,
                display: "flex",
                flexDirection: "column",
                alignItems: "center",
                justifyContent: "center",
                minHeight: 220,
                gap: 16,
              }}
            >
              <div
                style={{
                  padding: showGrid ? 20 : 0,
                  border: showGrid ? "1px dashed #58A6FF" : "1px solid transparent",
                  borderRadius: 12,
                }}
              >
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src={activeBadge} alt="Emblema Bclean" width={88} height={88} style={{ display: "block" }} />
              </div>
              <span style={{ fontSize: 12, color: activeSubInk }}>Emblema Reduzido (Avatar / Favicon / App)</span>
            </div>
          </div>
        </div>
      </section>

      {/* 2. Official Color Palette */}
      <section className="lp-section">
        <div className="lp-container">
          <div className="lp-section__header">
            <div className="lp-kicker">02 / Paleta de Cores Oficial</div>
            <h2 className="lp-section__title">Preto Obsidian, Branco Puro e acentos em Verde &amp; Azul.</h2>
            <p className="lp-section__desc">
              Clique em qualquer cartão para copiar o código HEX diretamente para a área de transferência.
            </p>
          </div>

          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(220px, 1fr))", gap: 14 }}>
            {SWATCHES.map((s) => {
              const copied = copiedHex === s.hex;
              return (
                <button
                  key={s.hex}
                  type="button"
                  onClick={() => copyColor(s.hex)}
                  className="surface-card"
                  style={{
                    padding: 0,
                    overflow: "hidden",
                    textAlign: "left",
                    cursor: "pointer",
                  }}
                >
                  <div
                    style={{
                      height: 82,
                      backgroundColor: s.hex,
                      borderBottom: "1px solid var(--border-hairline)",
                      padding: 12,
                      display: "flex",
                      justifyContent: "space-between",
                      alignItems: "flex-start",
                    }}
                  >
                    <span
                      className="mono"
                      style={{
                        fontSize: 12.5,
                        fontWeight: 700,
                        color: s.lightText ? "#F0F6FC" : "#010409",
                      }}
                    >
                      {s.hex}
                    </span>
                    <span
                      style={{
                        display: "inline-flex",
                        alignItems: "center",
                        gap: 4,
                        fontSize: 11,
                        fontWeight: 600,
                        color: s.lightText ? "#F0F6FC" : "#010409",
                        opacity: 0.85,
                      }}
                    >
                      {copied ? <Check size={13} /> : <Copy size={13} />}
                      {copied ? "Copiado" : "Copiar"}
                    </span>
                  </div>
                  <div style={{ padding: 14 }}>
                    <div style={{ fontWeight: 700, fontSize: 14, color: "var(--ink-primary)" }}>{s.name}</div>
                    <div style={{ fontSize: 12.5, color: "var(--ink-secondary)", marginTop: 3 }}>{s.role}</div>
                    <div className="mono" style={{ fontSize: 11.5, color: "var(--ink-muted)", marginTop: 6 }}>
                      RGB({s.rgb})
                    </div>
                  </div>
                </button>
              );
            })}
          </div>
        </div>
      </section>

      {/* 3. Typography & UI Components */}
      <section className="lp-section lp-section--white">
        <div className="lp-container">
          <div className="lp-section__header">
            <div className="lp-kicker">03 / Tipografia &amp; Componentes</div>
            <h2 className="lp-section__title">Plus Jakarta Sans + JetBrains Mono + Pílulas de Assinatura.</h2>
          </div>

          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(320px, 1fr))", gap: 20 }}>
            <div className="surface-card" style={{ padding: 24, display: "flex", flexDirection: "column", gap: 14 }}>
              <div style={{ display: "flex", alignItems: "center", gap: 8, color: "#58A6FF", fontWeight: 700, fontSize: 13 }}>
                <Type size={16} />
                Escala Tipográfica
              </div>
              <div style={{ fontSize: 32, fontWeight: 700, letterSpacing: "-0.03em", lineHeight: 1.15 }}>
                Bclean Invest — Display
              </div>
              <div style={{ fontSize: 20, fontWeight: 700, letterSpacing: "-0.02em" }}>
                Investir em cripto com a simplicidade de uma conversa.
              </div>
              <p style={{ margin: 0, fontSize: 15, color: "var(--ink-secondary)" }}>
                Texto de conversa e interface em Plus Jakarta Sans Regular (15px) — limpo, humano e
                de leitura confortável em fundos escuros.
              </p>
              <div className="mono" style={{ padding: "10px 12px", borderRadius: 8, background: "var(--bg-canvas)", border: "1px solid var(--border-hairline)", fontSize: 13.5, color: "#3FB950" }}>
                JetBrains Mono • +10,00% • US$ 148.20 • R$ 149,00
              </div>
            </div>

            <div className="surface-card" style={{ padding: 24, display: "flex", flexDirection: "column", gap: 16 }}>
              <div style={{ display: "flex", alignItems: "center", gap: 8, color: "#3FB950", fontWeight: 700, fontSize: 13 }}>
                <Palette size={16} />
                Pílulas &amp; Botões Oficiais
              </div>
              <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
                <span className="badge badge--blue">New</span>
                <span className="badge badge--emerald">Preview</span>
                <span className="badge badge--blue">Texto ou Voz</span>
                <span className="badge badge--emerald">Protegida 24h</span>
                <span className="badge badge--amber">Simulador</span>
                <span className="badge badge--crimson">-5% Proteção</span>
              </div>
              <div style={{ display: "flex", flexWrap: "wrap", gap: 10 }}>
                <button type="button" className="btn btn--primary btn--sm">Ação Primária Verde</button>
                <button type="button" className="btn btn--dark btn--sm">Contraste Branco</button>
                <button type="button" className="btn btn--blue btn--sm">Destaque Azul</button>
                <button type="button" className="btn btn--secondary btn--sm">Secundário</button>
              </div>
              <div className="alert alert--blue" style={{ marginTop: 4 }}>
                <Sparkles size={16} style={{ flexShrink: 0, marginTop: 2 }} />
                <span>Os destaques em azul sinalizam novidades, foco e interação; o verde sinaliza confirmação e ganho.</span>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* 4. Applications & Mockups */}
      <section className="lp-section">
        <div className="lp-container">
          <div className="lp-section__header">
            <div className="lp-kicker">04 / Aplicações &amp; Regras de Uso</div>
            <h2 className="lp-section__title">Cartão de visita, redes sociais e boas práticas.</h2>
          </div>

          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(300px, 1fr))", gap: 20, marginBottom: 24 }}>
            {/* Business Card Front (Dark) */}
            <div
              style={{
                background: "#010409",
                border: "1px solid #30363D",
                borderRadius: 16,
                padding: 28,
                minHeight: 195,
                display: "flex",
                flexDirection: "column",
                justifyContent: "space-between",
              }}
            >
              <BrandMark size={36} />
              <div>
                <div style={{ fontSize: 15, fontWeight: 700, color: "#F0F6FC" }}>Emilio Bini</div>
                <div style={{ fontSize: 12.5, color: "#8B949E" }}>Founder • Bclean Invest</div>
                <div style={{ marginTop: 8, fontSize: 12, color: "#58A6FF" }}>bcleaninvest.com</div>
              </div>
            </div>

            {/* Business Card Back (Light Print) */}
            <div
              style={{
                background: "#FFFFFF",
                border: "1px solid #30363D",
                borderRadius: 16,
                padding: 28,
                minHeight: 195,
                display: "flex",
                flexDirection: "column",
                alignItems: "center",
                justifyContent: "center",
                gap: 10,
                color: "#010409",
              }}
            >
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src="/logo-bclean-badge-dark.png" alt="Bclean" width={54} height={54} />
              <div style={{ fontSize: 22, fontWeight: 700, letterSpacing: "-0.03em" }}>Bclean</div>
              <div style={{ fontSize: 12, color: "#475569", textAlign: "center" }}>
                Investir em cripto com a simplicidade de uma conversa.
              </div>
            </div>

            {/* Social Media Banner */}
            <div
              style={{
                background: "linear-gradient(135deg, #010409 0%, #0D1117 70%, #102019 100%)",
                border: "1px solid #30363D",
                borderRadius: 16,
                padding: 28,
                minHeight: 195,
                display: "flex",
                flexDirection: "column",
                justifyContent: "space-between",
              }}
            >
              <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
                <BrandMark size={28} />
                <span className="badge badge--emerald">IA Conversacional</span>
              </div>
              <div style={{ fontSize: 18, fontWeight: 700, letterSpacing: "-0.02em", lineHeight: 1.25 }}>
                Investir em cripto com a simplicidade de uma conversa.
              </div>
            </div>
          </div>

          {/* Do's and Don'ts */}
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(280px, 1fr))", gap: 18 }}>
            <div className="surface-card" style={{ padding: 22, borderColor: "var(--accent-emerald-border)" }}>
              <div style={{ display: "flex", alignItems: "center", gap: 8, color: "#3FB950", fontWeight: 700, marginBottom: 12 }}>
                <CheckCircle2 size={18} />
                Faça (Uso Correto)
              </div>
              <ul style={{ margin: 0, paddingLeft: 18, display: "flex", flexDirection: "column", gap: 8, fontSize: 13.5, color: "var(--ink-secondary)" }}>
                <li>Escreva sempre <strong>Bclean</strong> (B maiúsculo e clean minúsculo juntos).</li>
                <li>Use o emblema branco sobre fundos escuros e o emblema preto sobre fundos brancos.</li>
                <li>Respeite a proporção 75% escuro, 15% branco/prata e 10% verde/azul.</li>
                <li>Mantenha a comunicação externa clara, calma e sem jargões técnicos.</li>
              </ul>
            </div>

            <div className="surface-card" style={{ padding: 22, borderColor: "var(--accent-crimson-border)" }}>
              <div style={{ display: "flex", alignItems: "center", gap: 8, color: "#F85149", fontWeight: 700, marginBottom: 12 }}>
                <XCircle size={18} />
                Evite (Uso Proibido)
              </div>
              <ul style={{ margin: 0, paddingLeft: 18, display: "flex", flexDirection: "column", gap: 8, fontSize: 13.5, color: "var(--ink-secondary)" }}>
                <li>Não escreva <code>BCLEAN</code>, <code>B Clean</code> ou <code>bclean</code> na logo oficial.</li>
                <li>Não adicione letras sobre o rosto da raposa nem anéis fechando o recorte inferior.</li>
                <li>Não aplique sombras neon, gradientes arco-íris ou roxo sobre escuro.</li>
                <li>Não distorça o círculo nem reduza o emblema abaixo de 24px.</li>
              </ul>
            </div>
          </div>
        </div>
      </section>
    </div>
  );
}
