"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import {
  ArrowRight,
  Check,
  CheckCircle2,
  EyeOff,
  HelpCircle,
  Lock,
  ShieldCheck,
  Sparkles,
  TrendingUp,
  UserCheck,
} from "lucide-react";
import { BrandMark } from "@/components/BrandMark";
import {
  billingApi,
  FALLBACK_PLANS,
  formatBRL,
  Plan,
  toNumber,
} from "@/lib/api";

const CLEAN_PLAN_COPY: Record<
  string,
  { description: string; features: string[] }
> = {
  clean_start: {
    description:
      "Ideal para dar os primeiros passos em cripto com acompanhamento simples, didático e protegido.",
    features: [
      "Metade do 1º plano em créditos para conversar com a IA",
      "Análise inteligente do mercado explicada em português simples",
      "Até 4 investimentos independentes acompanhados 24h",
      "Modo simulação gratuito para treinar antes de investir de verdade",
      "Opção de conectar sua própria conta de IA quando preferir",
      "Suporte humano integrado dentro da plataforma",
    ],
  },
  clean_pro: {
    description:
      "Perfeito para quem quer diversificar mais, conversar por texto ou voz e evoluir com constância.",
    features: [
      "Metade do 1º plano em créditos para conversar com a IA",
      "Até 8 investimentos independentes com proteção automática 24h",
      "Conversa por texto e por voz com explicações didáticas",
      "Acompanhamento claro de metas de lucro e limites de proteção",
      "Opção de recarregar créditos ou usar sua própria conta de IA",
      "Atendimento prioritário pelo suporte",
    ],
  },
  clean_scale: {
    description:
      "Para quem busca maior diversificação na carteira, histórico completo e atendimento dedicado.",
    features: [
      "Metade do 1º plano em créditos para conversar com a IA",
      "Até 15 investimentos independentes gerenciados com clareza",
      "Relatórios simples de acompanhamento e histórico completo",
      "Conversa ilimitada por voz ou texto com tutor financeiro",
      "Recarga flexível ou uso da sua própria conta de IA",
      "Suporte dedicado com atendimento preferencial",
    ],
  },
};

export default function LandingPage() {
  const [plans, setPlans] = useState<Plan[]>(FALLBACK_PLANS);
  const [previewApproved, setPreviewApproved] = useState(false);

  useEffect(() => {
    let active = true;
    billingApi
      .plans()
      .then((res) => {
        if (active && Array.isArray(res) && res.length > 0) {
          setPlans(res);
        }
      })
      .catch(() => {
        // Keep graceful static fallback when API is offline
      });
    return () => {
      active = false;
    };
  }, []);

  return (
    <div className="lp-shell">
      {/* Top Navigation */}
      <header className="lp-nav">
        <div className="lp-container lp-nav__inner">
          <Link href="/" aria-label="Bclean Invest Início">
            <BrandMark />
          </Link>

          <nav className="lp-nav__links" aria-label="Navegação principal">
            <a href="#como-funciona">Como funciona</a>
            <a href="#por-que-clean">Por que Clean</a>
            <a href="#planos">Planos</a>
            <a href="#seguranca">Segurança</a>
            <a href="#suporte">Suporte</a>
          </nav>

          <div className="lp-nav__actions">
            <Link href="/auth" id="nav-login-btn" className="btn btn--secondary btn--sm">
              Entrar
            </Link>
            <Link
              href="/auth?mode=register"
              id="nav-register-btn"
              className="btn btn--primary btn--sm"
            >
              Começar agora
            </Link>
          </div>
        </div>
      </header>

      {/* Hero Section */}
      <section className="lp-hero">
        <div className="lp-container lp-hero__grid">
          <div>
            <div className="lp-kicker">Investimentos em Cripto Guiados por IA</div>
            <h1 className="lp-hero__title">
              Investir em cripto com a simplicidade de uma conversa.
            </h1>
            <p className="lp-hero__lead">
              Esqueça telas cheias de gráficos confusos e termos complicados. Você conversa por
              texto ou por voz, nossa inteligência artificial analisa o mercado, ensina cada passo
              em português claro e só realiza uma operação quando você aprova.
            </p>

            <div className="lp-hero__cta">
              <Link
                href="/auth?mode=register"
                id="hero-start-btn"
                className="btn btn--primary btn--lg"
              >
                Criar conta e testar grátis
                <ArrowRight size={17} />
              </Link>
              <a href="#como-funciona" className="btn btn--secondary btn--lg">
                Ver como funciona
              </a>
            </div>

            <div className="lp-hero__trust">
              <span className="lp-hero__trust-item">
                <ShieldCheck size={16} color="#3FB950" />
                Seu dinheiro continua sempre na sua conta
              </span>
              <span className="lp-hero__trust-item">
                <Lock size={16} color="#3FB950" />
                Nenhuma compra sem a sua aprovação
              </span>
            </div>
          </div>

          {/* Clean Conversational Chat Preview */}
          <div className="lp-preview" aria-label="Prévia interativa da conversa com o assistente">
            <div className="lp-preview__header">
              <div className="lp-preview__title">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img
                  src="/logo-bclean-badge.png"
                  alt=""
                  width={24}
                  height={24}
                  style={{ display: "block", borderRadius: "50%", objectFit: "cover" }}
                />
                <span>Assistente Bclean</span>
              </div>
              <span className="badge badge--blue">Texto ou Voz</span>
            </div>

            <div className="lp-preview__body">
              <div className="lp-preview__user">
                Qual moeda está com um bom momento hoje para eu investir com tranquilidade?
              </div>

              <div className="lp-preview__assistant">
                <p style={{ margin: 0, color: "var(--ink-primary)" }}>
                  Encontrei uma ótima oportunidade em <strong>Solana</strong> — ela está em
                  movimento saudável de alta, sem exagero de preço e com boa procura no mercado.
                  Preparei uma proposta já com sua meta de lucro e limite de proteção. Quer
                  confirmar?
                </p>

                <div className="lp-preview__oco-card">
                  <div className="lp-preview__oco-top">
                    <div>
                      <strong style={{ fontSize: 15 }}>Solana (SOL)</strong>
                      <span
                        style={{
                          marginLeft: 8,
                          fontSize: 12.5,
                          color: "var(--ink-muted)",
                        }}
                      >
                        Valor sugerido: US$ 100
                      </span>
                    </div>
                    <span
                      className={`badge ${
                        previewApproved ? "badge--emerald" : "badge--slate"
                      }`}
                    >
                      {previewApproved ? "Protegida 24h" : "Aguardando seu ok"}
                    </span>
                  </div>

                  <div className="lp-preview__oco-grid">
                    <div className="lp-preview__metric">
                      <span className="lp-preview__metric-label">Valor de entrada</span>
                      <span className="lp-preview__metric-val">US$ 100</span>
                    </div>
                    <div className="lp-preview__metric">
                      <span className="lp-preview__metric-label">Meta de ganho</span>
                      <span
                        className="lp-preview__metric-val"
                        style={{ color: "#3FB950" }}
                      >
                        +10%
                      </span>
                    </div>
                    <div className="lp-preview__metric">
                      <span className="lp-preview__metric-label">Limite de proteção</span>
                      <span
                        className="lp-preview__metric-val"
                        style={{ color: "var(--accent-crimson)" }}
                      >
                        -5%
                      </span>
                    </div>
                  </div>

                  {!previewApproved ? (
                    <div className="inline-actions">
                      <button
                        type="button"
                        id="hero-preview-approve"
                        className="btn btn--primary btn--sm"
                        onClick={() => setPreviewApproved(true)}
                      >
                        <CheckCircle2 size={15} />
                        Confirmar investimento
                      </button>
                      <span style={{ fontSize: 12, color: "var(--ink-muted)" }}>
                        Você decide antes de cada passo
                      </span>
                    </div>
                  ) : (
                    <div
                      style={{
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "space-between",
                        gap: 10,
                        flexWrap: "wrap",
                      }}
                    >
                      <span
                        style={{ fontSize: 12.5, color: "#3FB950", fontWeight: 600 }}
                      >
                        Confirmado! Sua meta de ganho e sua proteção já estão ativas 24h.
                      </span>
                      <button
                        type="button"
                        className="btn btn--ghost btn--sm"
                        onClick={() => setPreviewApproved(false)}
                      >
                        Ver novamente
                      </button>
                    </div>
                  )}
                </div>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* Como Funciona (4-step Human Journey) */}
      <section id="como-funciona" className="lp-section lp-section--white">
        <div className="lp-container">
          <div className="lp-section__header">
            <div className="lp-kicker">Como funciona</div>
            <h2 className="lp-section__title">
              Do primeiro contato ao seu investimento protegido em 4 passos simples.
            </h2>
            <p className="lp-section__desc">
              Sem painéis intimidadores. Você conversa normalmente — digitando ou falando — enquanto
              o assistente guia toda a configuração e explica cada detalhe no seu ritmo.
            </p>
          </div>

          <div className="lp-steps-grid">
            <article className="lp-step-card">
              <span className="lp-step-num">01 / PRIMEIROS PASSOS</span>
              <h3>Comece conversando</h3>
              <p>
                Crie sua conta e siga o passo a passo dentro do próprio chat. Se preferir, comece no
                modo simulação para experimentar tudo sem arriscar dinheiro real.
              </p>
            </article>

            <article className="lp-step-card">
              <span className="lp-step-num">02 / CONEXÃO PROTEGIDA</span>
              <h3>Conecte sua conta com segurança</h3>
              <p>
                Nosso assistente orienta você a vincular sua conta na Binance em poucos minutos.
                Seus dados ficam protegidos em um cofre exclusivo e nunca permitem saques.
              </p>
            </article>

            <article className="lp-step-card">
              <span className="lp-step-num">03 / ANÁLISE CLARA</span>
              <h3>A IA filtra o mercado para você</h3>
              <p>
                Basta perguntar pelas melhores oportunidades do dia. A inteligência artificial avalia
                o mercado nos bastidores e traduz tudo em uma recomendação clara e fácil de entender.
              </p>
            </article>

            <article className="lp-step-card">
              <span className="lp-step-num">04 / TRANQUILIDADE 24H</span>
              <h3>Aprove com um clique</h3>
              <p>
                Você revisa o resumo e decide se quer entrar. Ao confirmar, sua meta de ganho e seu
                limite de proteção passam a cuidar da operação automaticamente dia e noite.
              </p>
            </article>
          </div>
        </div>
      </section>

      {/* Por que Clean (Simple Benefits + 2:1 Clarity without Technical Jargon) */}
      <section id="por-que-clean" className="lp-section">
        <div className="lp-container">
          <div className="lp-section__header">
            <div className="lp-kicker">Essência Clean</div>
            <h2 className="lp-section__title">
              Inteligência sofisticada nos bastidores. Simplicidade absoluta na sua tela.
            </h2>
            <p className="lp-section__desc">
              Você não precisa virar especialista em gráficos para investir com método. A Clean
              cuida da parte complexa e apresenta apenas o que importa para a sua decisão.
            </p>
          </div>

          <div className="lp-strategy-grid">
            <div className="lp-filter-list">
              <div className="lp-filter-row">
                <span className="lp-filter-index">01</span>
                <div>
                  <h4>Evita comprar na hora errada</h4>
                  <p>
                    Em vez de correr atrás de moedas que já subiram demais no dia, a IA busca ativos
                    em bom ritmo e com espaço real para continuar evoluindo.
                  </p>
                </div>
              </div>

              <div className="lp-filter-row">
                <span className="lp-filter-index">02</span>
                <div>
                  <h4>Você aprende enquanto investe</h4>
                  <p>
                    Tem dúvida sobre qualquer expressão do universo cripto? Pergunte no chat e
                    receba explicações didáticas, sem jargões difíceis.
                  </p>
                </div>
              </div>

              <div className="lp-filter-row">
                <span className="lp-filter-index">03</span>
                <div>
                  <h4>Proteção ativa mesmo quando você dorme</h4>
                  <p>
                    Cada operação já entra com objetivo de lucro e limite de proteção definidos
                    direto na corretora, funcionando 24 horas por dia.
                  </p>
                </div>
              </div>

              <div className="lp-filter-row">
                <span className="lp-filter-index">04</span>
                <div>
                  <h4>Carteira organizada em partes independentes</h4>
                  <p>
                    Distribua seu valor em diferentes oportunidades para não depender de uma única
                    moeda e faça seus ganhos trabalharem a seu favor com disciplina.
                  </p>
                </div>
              </div>
            </div>

            <aside className="lp-math-card">
              <div>
                <div
                  style={{
                    display: "flex",
                    alignItems: "center",
                    gap: 8,
                    marginBottom: 12,
                  }}
                >
                  <TrendingUp size={18} color="#3FB950" />
                  <span style={{ fontWeight: 700, fontSize: 15 }}>
                    Equilíbrio simples: ganhe o dobro do que protege
                  </span>
                </div>
                <p style={{ margin: "0 0 18px", fontSize: 14, color: "var(--ink-secondary)" }}>
                  Toda entrada segue uma regra fácil de entender: buscamos o dobro de retorno em
                  relação ao limite de proteção. Assim, você investe com calma, previsibilidade e
                  sem decisões por impulso.
                </p>

                <div className="lp-math-ratio">
                  <div className="lp-math-box lp-math-box--tp">
                    <span style={{ fontSize: 12, color: "#3FB950", fontWeight: 600 }}>
                      Meta de ganho
                    </span>
                    <div
                      style={{
                        fontSize: 28,
                        fontWeight: 700,
                        color: "#3FB950",
                        marginTop: 4,
                      }}
                    >
                      +10%
                    </div>
                  </div>

                  <div className="lp-math-box lp-math-box--sl">
                    <span style={{ fontSize: 12, color: "#F85149", fontWeight: 600 }}>
                      Limite de proteção
                    </span>
                    <div
                      style={{
                        fontSize: 28,
                        fontWeight: 700,
                        color: "#F85149",
                        marginTop: 4,
                      }}
                    >
                      -5%
                    </div>
                  </div>
                </div>
              </div>

              <div
                style={{
                  padding: "14px 16px",
                  borderRadius: 10,
                  backgroundColor: "var(--bg-surface)",
                  border: "1px solid var(--border-hairline)",
                  fontSize: 13.5,
                  color: "var(--ink-secondary)",
                }}
              >
                <strong style={{ color: "var(--ink-primary)" }}>
                  Simples de acompanhar:
                </strong>{" "}
                a cada meta atingida, o resultado volta automaticamente para o seu saldo disponível,
                pronto para a próxima oportunidade que você escolher.
              </div>
            </aside>
          </div>
        </div>
      </section>

      {/* Planos Section */}
      <section id="planos" className="lp-section lp-section--white">
        <div className="lp-container">
          <div className="lp-section__header">
            <div className="lp-kicker">Planos Transparentes</div>
            <h2 className="lp-section__title">
              Comece com 50% do seu primeiro plano em créditos de conversa com a IA.
            </h2>
            <p className="lp-section__desc">
              Escolha o ritmo ideal para a sua carteira. Você já entra com créditos prontos para
              conversar com o assistente e pode recarregar ou conectar sua própria conta de IA
              quando desejar — sem fidelidade.
            </p>
          </div>

          <div className="lp-plans-grid">
            {plans.map((plan) => {
              const isPro = plan.slug === "clean_pro";
              const copy = CLEAN_PLAN_COPY[plan.slug];
              const displayDesc = copy ? copy.description : plan.description;
              const displayFeatures = copy ? copy.features : plan.features;

              return (
                <article
                  key={plan.slug}
                  className={`lp-plan-card ${isPro ? "lp-plan-card--featured" : ""}`}
                >
                  <div>
                    <div
                      style={{
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "space-between",
                        gap: 8,
                      }}
                    >
                      <h3 style={{ margin: 0, fontSize: 19, fontWeight: 700 }}>{plan.name}</h3>
                      {isPro ? (
                        <span className="badge badge--blue">Mais escolhido</span>
                      ) : (
                        <span className="badge badge--slate">
                          Até {plan.max_baskets} investimentos
                        </span>
                      )}
                    </div>

                    <div className="lp-plan-price">
                      <span className="lp-plan-price__amount">
                        {formatBRL(plan.price_brl)}
                      </span>
                      <span style={{ fontSize: 13, color: "var(--ink-muted)" }}>/mês</span>
                    </div>

                    <div
                      className="badge badge--emerald"
                      style={{ marginBottom: 14, width: "fit-content" }}
                    >
                      <Sparkles size={13} />
                      {formatBRL(plan.initial_llm_credit_brl)} em créditos de IA inclusos (50%)
                    </div>

                    <p
                      style={{
                        margin: "0 0 18px",
                        fontSize: 13.5,
                        color: "var(--ink-secondary)",
                      }}
                    >
                      {displayDesc}
                    </p>

                    <ul className="lp-plan-features">
                      {displayFeatures.map((feat) => (
                        <li key={feat}>
                          <Check
                            size={15}
                            color="#3FB950"
                            style={{ marginTop: 2, flexShrink: 0 }}
                          />
                          <span>{feat}</span>
                        </li>
                      ))}
                    </ul>
                  </div>

                  <Link
                    href={`/auth?mode=register&plan=${encodeURIComponent(plan.slug)}`}
                    id={`plan-cta-${plan.slug}`}
                    className={`btn btn--full ${isPro ? "btn--primary" : "btn--dark"}`}
                  >
                    Escolher {plan.name}
                    <ArrowRight size={15} />
                  </Link>
                </article>
              );
            })}
          </div>

          <div
            className="alert alert--blue"
            style={{ marginTop: 22, justifyContent: "space-between", alignItems: "center" }}
          >
            <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
              <Sparkles size={18} />
              <span>
                <strong>Liberdade total na IA:</strong> use os créditos inclusos no seu plano ou
                conecte sua própria conta do Google Gemini quando quiser, sem custo adicional.
              </span>
            </div>
            <span style={{ fontSize: 13, fontWeight: 600 }}>
              Bônus a partir de {formatBRL(toNumber(plans[0]?.initial_llm_credit_brl, 39.5))}
            </span>
          </div>
        </div>
      </section>

      {/* Segurança & Privacidade */}
      <section id="seguranca" className="lp-section">
        <div className="lp-container">
          <div className="lp-section__header">
            <div className="lp-kicker">Segurança e Privacidade</div>
            <h2 className="lp-section__title">
              Tranquilidade para investir sabendo que você está sempre no controle.
            </h2>
            <p className="lp-section__desc">
              Cada conta é totalmente isolada, seu saldo nunca sai da sua corretora e nenhuma
              decisão acontece sem o seu consentimento.
            </p>
          </div>

          <div className="lp-security-grid">
            <div className="lp-security-card">
              <Lock size={20} color="#3FB950" />
              <h3>Cofre exclusivo por conta</h3>
              <p>
                Suas chaves de acesso ficam isoladas e criptografadas em um cofre protegido,
                utilizadas apenas quando você autoriza uma consulta ou operação.
              </p>
            </div>

            <div className="lp-security-card">
              <EyeOff size={20} color="#3FB950" />
              <h3>Proteção automática no chat</h3>
              <p>
                Se você enviar qualquer dado sensível durante a conversa, o próprio sistema oculta
                do histórico na hora e guarda no seu cofre com segurança.
              </p>
            </div>

            <div className="lp-security-card">
              <UserCheck size={20} color="#3FB950" />
              <h3>A palavra final é sempre sua</h3>
              <p>
                A plataforma não faz compras nem vendas sozinha. A IA sugere, explica e prepara
                tudo — mas só executa quando você clica em confirmar.
              </p>
            </div>
          </div>
        </div>
      </section>

      {/* Suporte & Dúvidas */}
      <section id="suporte" className="lp-section lp-section--white">
        <div className="lp-container">
          <div className="lp-section__header">
            <div className="lp-kicker">Suporte &amp; Dúvidas Frequentes</div>
            <h2 className="lp-section__title">
              Acompanhamento humano sempre que você precisar.
            </h2>
            <p className="lp-section__desc">
              Além do assistente pronto para tirar suas dúvidas 24 horas por dia, nossa equipe
              atende você diretamente dentro da plataforma.
            </p>
          </div>

          <div className="lp-faq-grid">
            <div className="lp-faq-card">
              <h4>A plataforma pode sacar dinheiro da minha conta?</h4>
              <p>
                Não. Seu dinheiro permanece o tempo inteiro na sua própria corretora. Durante a
                configuração guiada, você habilita apenas a permissão de acompanhar e negociar, com
                saques totalmente bloqueados.
              </p>
            </div>

            <div className="lp-faq-card">
              <h4>Posso testar antes de usar dinheiro de verdade?</h4>
              <p>
                Sim. Toda nova conta já começa com um ambiente de simulação gratuito para você
                conversar com a IA, entender como funciona e praticar sem nenhum risco.
              </p>
            </div>

            <div className="lp-faq-card">
              <h4>Como funciona o bônus de 50% em créditos de IA?</h4>
              <p>
                Ao assinar seu primeiro plano, metade do valor volta automaticamente em créditos
                para você conversar com o assistente. Depois, você pode recarregar quando quiser ou
                usar sua própria conta do Google Gemini.
              </p>
            </div>

            <div className="lp-faq-card">
              <h4>Preciso já entender de criptomoedas para começar?</h4>
              <p>
                De jeito nenhum. A plataforma foi pensada justamente para descomplicar: você
                conversa normalmente por texto ou voz e aprende cada conceito no seu ritmo.
              </p>
            </div>
          </div>

          <div
            className="surface-card"
            style={{
              marginTop: 28,
              padding: "22px 24px",
              display: "flex",
              flexWrap: "wrap",
              alignItems: "center",
              justifyContent: "space-between",
              gap: 16,
            }}
          >
            <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
              <HelpCircle size={22} color="#3FB950" />
              <div>
                <div style={{ fontWeight: 700, fontSize: 15 }}>
                  Ainda tem alguma dúvida? Nossa equipe está por perto.
                </div>
                <div style={{ fontSize: 13.5, color: "var(--ink-secondary)" }}>
                  Fale com o suporte dentro da sua conta ou crie seu cadastro para conhecer a
                  plataforma.
                </div>
              </div>
            </div>
            <div className="inline-actions">
              <Link href="/auth" className="btn btn--secondary btn--sm">
                Acessar Suporte
              </Link>
              <Link href="/auth?mode=register" className="btn btn--primary btn--sm">
                Criar minha conta
              </Link>
            </div>
          </div>
        </div>
      </section>

      {/* Footer */}
      <footer className="lp-footer">
        <div className="lp-container lp-footer__inner">
          <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
            <BrandMark size={24} />
            <span>© 2026 Bclean Invest. Investir em cripto com simplicidade.</span>
          </div>
          <div className="lp-footer__links">
            <a href="#como-funciona">Como funciona</a>
            <a href="#planos">Planos</a>
            <a href="#seguranca">Segurança</a>
            <Link href="/brand">Identidade Visual</Link>
            <Link href="/auth">Entrar</Link>
            <Link href="/admin" id="footer-admin-link" style={{ color: "var(--ink-muted)" }}>
              Área Administrativa
            </Link>
          </div>
        </div>
      </footer>
    </div>
  );
}
