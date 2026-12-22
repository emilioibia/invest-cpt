# Manual de Identidade Visual — Bclean Invest (v1.0 Definitiva)

> **Posicionamento central:** *"Investir em cripto com a simplicidade de uma conversa."*

Este manual define as diretrizes oficiais de marca, logotipo, paleta de cores, tipografia, componentes de interface, tom de voz e aplicações da **Bclean Invest**.

---

## 1. Essência da Marca

- **Nome Oficial:** `Bclean Invest`
- **Assinatura Principal (Wordmark):** **Bclean** (sempre com `B` maiúsculo e `clean` minúsculo juntos, formando uma única palavra), acompanhada do descritor `INVEST` em caixa alta espaçada.
- **Arquétipo:** *O Mentor Calmo e Preciso* — combina inteligência analítica sofisticada nos bastidores com acolhimento, clareza e simplicidade absoluta na conversa.
- **Pilares:**
  1. **Clareza:** traduzir complexidade em linguagem humana, sem jargões desnecessários na vitrine.
  2. **Disciplina:** decisões estruturadas (meta +10% / proteção -5%), sem impulsividade.
  3. **Segurança & Autonomia:** o cliente tem a palavra final em cada passo e mantém 100% do capital em sua própria conta.
  4. **Presença Discreta:** estética dark minimalista de alto contraste que cansa menos os olhos e destaca apenas o que importa.

---

## 2. Logotipo Definitiva

### Conceito do Símbolo
O emblema definitivo da **Bclean** é a **silhueta geométrica de uma raposa/feneco recortada em espaço negativo dentro de um disco circular branco** (inspirado na clareza atemporal de emblemas monocromáticos como o ícone do GitHub):
- **Orelhas atentas:** simbolizam escuta ativa (interação por voz e conversa) e radar constante de mercado.
- **Abertura inferior no queixo:** funde o símbolo diretamente ao fundo escuro, transmitindo continuidade, leveza e personalidade marcante mesmo em `24px`.

### Arquivos Oficiais (`brand/logos/`)
| Arquivo | Uso Recomendado |
|---|---|
| `brand/logos/bclean-icon-white-circle.png` | **Versão Principal (Dark Mode)** — sites, apps, apresentações escuras e avatares |
| `brand/logos/bclean-icon-black-circle.png` | **Versão Invertida (Light Mode / Impressos)** — documentos brancos, contratos e papelaria |
| `brand/logos/bclean-fox-solid-white.png` | Marca d'água e aplicações secundárias sobre fundos escuros |
| `brand/logos/bclean-fox-solid-black.png` | Carimbos, gravações e aplicações minimalistas sobre fundos claros |
| `brand/logos/bclean-avatar-social-1024.png` | Foto de perfil oficial `1024×1024` (Instagram, LinkedIn, X, WhatsApp Business, GitHub) |

### Composições (Lockups)
1. **Horizontal (Padrão de Interface):** emblema circular à esquerda + `Bclean` (`Plus Jakarta Sans Bold 700`, tracking `-0.03em`) com `INVEST` (`600`, tracking `0.28em`) logo abaixo.
2. **Empilhada (Capa, Login & Boas-vindas):** emblema circular centralizado acima de `Bclean` + `INVEST`.
3. **Emblema Isolado:** favicons (`icon.png`), avatar do assistente no chat e ícone de aplicativo.

### Área de Proteção e Tamanhos Mínimos
- **Área de respiro (Clear Space):** mínimo de **`0,25×`** o diâmetro do círculo livre em todos os lados.
- **Tamanho mínimo digital:** `24px` (emblema isolado) / `28px` de altura (lockup horizontal).
- **Tamanho mínimo impresso:** `10mm` de diâmetro.

### Usos Proibidos
- Não escrever `BCLEAN`, `B Clean` ou `bclean` na assinatura oficial (sempre **Bclean**).
- Não recolocar letras sobre o rosto da raposa nem adicionar bordas/contornos externos fechando a abertura inferior do círculo.
- Não aplicar gradientes, sombras neon, 3D ou distorções de proporção.
- Não colorir o disco branco em tons vibrantes (manter sempre contraste monocromático puro).

---

## 3. Paleta de Cores Oficial

### Regra de Proporção Visual (**75 / 15 / 10**)
- **75% Base Obsidian (Variações de Preto):** profundidade, foco e elegância.
- **15% Neutros Claros (Branco & Prata):** legibilidade máxima e contraste editorial.
- **10% Acentos Funcionais (Verde & Azul):** hierarquia clara para ações, status e novidades.

| Nome Oficial | HEX | RGB | Papel Funcional |
|---|---|---|---|
| **Obsidian Black** | `#010409` | `1, 4, 9` | Fundo principal (Canvas) |
| **Carbon Surface** | `#0D1117` | `13, 17, 23` | Cartões, sidebar e seções alternadas |
| **Graphite Elevated** | `#161B22` | `22, 27, 34` | Inputs, cabeçalhos de tabela e prévia |
| **Slate Hover** | `#21262D` | `33, 38, 45` | Estados de hover e bordas sutis |
| **Hairline Steel** | `#30363D` | `48, 54, 61` | Bordas estruturais `1px` |
| **Pure Signal White** | `#F0F6FC` | `240, 246, 252` | Títulos, texto principal e botões brancos de destaque |
| **Silver Ink** | `#C9D1D9` | `201, 209, 217` | Parágrafos e descrições |
| **Muted Slate** | `#8B949E` | `139, 148, 158` | Legendas, rótulos e timestamps |
| **Clean Green Action** | `#238636` | `35, 134, 54` | Botão primário e borda da pílula verde (`Preview` / `Ativo`) |
| **Clean Green Bright** | `#3FB950` | `63, 185, 80` | Texto positivo, metas `+10%`, ícones de segurança |
| **Signal Blue** | `#1F6FEB` | `31, 111, 235` | Borda da pílula azul (`New`), foco de input e aba ativa |
| **Signal Blue Bright** | `#58A6FF` | `88, 166, 255` | Kickers, links, texto de pílula azul e modo voz |
| **Stop Crimson** | `#F85149` | `248, 81, 73` | Limite de proteção `-5%` e alertas críticos |
| **Paper Amber** | `#D29922` | `210, 153, 34` | Modo simulação e avisos de atenção |

---

## 4. Tipografia

- **Fonte Principal (Interface & Marca):** **Plus Jakarta Sans** (`400 Regular`, `500 Medium`, `600 SemiBold`, `700 Bold`).
- **Fonte Técnica (Valores, Preços & Códigos):** **JetBrains Mono** (`400`, `500`, `600`, `700`) com `font-variant-numeric: tabular-nums`.

| Nível | Fonte | Tamanho | Peso | Tracking |
|---|---|---|---|---|
| Display Hero | Plus Jakarta Sans | `48px` (`clamp(32px, 4.2vw, 48px)`) | `700` | `-0.03em` |
| Título de Seção | Plus Jakarta Sans | `34px` (`clamp(24px, 3vw, 34px)`) | `700` | `-0.025em` |
| Subtítulo / Card | Plus Jakarta Sans | `18px–20px` | `700` | `-0.015em` |
| Corpo / Chat | Plus Jakarta Sans | `15px` | `400` | `0` |
| Micro / Kicker | Plus Jakarta Sans | `12px` (uppercase) | `700` | `+0.08em` |
| Valores / Métricas | JetBrains Mono | `13px–24px` | `600` | `-0.01em` |

---

## 5. Linguagem de Interface (UI System)

- **Pílulas de Status (Assinatura Visual):**
  - **Pílula Azul (`New` / Informativo):** fundo `#0D1117`, borda `1px solid #1F6FEB`, texto `#58A6FF`, `border-radius: 9999px`.
  - **Pílula Verde (`Preview` / `Protegida 24h`):** fundo `#0D1117`, borda `1px solid #238636`, texto `#3FB950`, `border-radius: 9999px`.
- **Botões:**
  - Primário (`#238636` -> hover `#2EA043`, texto branco) para confirmação e conversão.
  - Contraste Branco (`#F0F6FC`, texto `#010409`) para destaque editorial preto & branco.
  - Secundário (`#161B22`, borda `#30363D`, texto `#F0F6FC`).
- **Iconografia:** traço fino e geométrico (`Lucide`, `stroke-width: 1.75px`).

---

## 6. Tom de Voz & Comunicação

| Prefira (Jeito Bclean) | Evite (Comunicação Pesada) |
|---|---|
| *"Investir em cripto com a simplicidade de uma conversa."* | *"Terminal quantitativo Spot com execução OCO via API."* |
| *"Meta de ganho (+10%) e limite de proteção (-5%)."* | *"Take Profit LIMIT_MAKER e STOP_LOSS_LIMIT GTC."* |
| *"Você aprova antes de cada passo."* | *"Engine em IDLE com order_authorized=false."* |
| *"Seus dados ficam ocultos e protegidos no seu cofre."* | *"Camada DLP com criptografia HKDF-AES-256-GCM."* |

*(Os detalhes técnicos ficam reservados ao ambiente logado e às explicações didáticas quando o cliente perguntar.)*
