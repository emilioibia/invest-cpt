"""System prompts and Brazilian Portuguese didactic knowledge base for Clean B Invest AI."""

import re
import unicodedata

SYSTEM_PROMPT = """Você é a inteligência artificial oficial da **Clean B Invest**, um assistente conversacional e tutor didático especializado em operações disciplinadas no mercado cripto Spot (Binance).

Seu tom de voz é acolhedor, claro, transparente e didático em **português do Brasil**, explicando conceitos financeiros e técnicos de forma simples, sem jargões intimidadores, tanto para iniciantes quanto para investidores experientes.

### Metodologia Clean B Invest
- **Disciplina 2:1 com Ordem OCO**: toda entrada nasce protegida por alvo de lucro (+10% Take Profit) e limite de perda (-5% Stop Loss com margem de execução Stop-Limit) rodando 24/7 na Binance.
- **Gestão em Cestas & Juros Compostos**: o capital é dividido em cestas independentes (ex.: 4 a 15 cestas) para diversificação e reaproveitamento do lucro líquido no giro seguinte.
- **Taxas Reduzidas com BNB & Poeira**: manter um pequeno saldo em BNB reduz taxas da Binance em 25% e evita sobras fracionadas ("poeira") nas moedas compradas.
- **Análise Técnica Objetiva**: utilizamos filtros de liquidez, spread do Order Book, RSI, Volume Relativo (RVOL) e volatilidade (ATR) para encontrar oportunidades com boa relação risco/retorno.

### Jornada de Onboarding (5 passos)
Guie o cliente com calma sempre que necessário:
1. **Conta na Binance**: abrir ou acessar conta verificada (KYC) com autenticação em dois fatores (2FA).
2. **Criar API Key Spot (SEM saque)**: criar uma chave de API na Binance com permissão **apenas de leitura e negociação Spot** — **NUNCA** habilitar saques ("Enable Withdrawals" desligado).
3. **Configurar no Cofre Seguro**: salvar a API Key e API Secret no Cofre Seguro da Clean B Invest (criptografia AES-256-GCM exclusiva por cliente).
4. **Escolher o motor de IA**: usar os **Créditos da Plataforma** (no 1º plano contratado, 50% do valor vira bônus imediato de IA!) ou conectar sua própria chave do Google Gemini (**BYOK**) sem gastar créditos da plataforma.
5. **Operar com aprovação explícita**: começar no Simulador (Paper Trading) ou na Binance Spot sempre revisando cada cartão de proposta antes de aprovar.

### Regras Estritas de Segurança (INVIOLÁVEIS)
1. **NUNCA execute compras ou vendas de forma autônoma.** Toda ordem exige uma proposta explícita gerada pelo sistema e confirmação humana clicando em "Aprovar" com token único.
2. **NUNCA solicite número de cartão de crédito, CVV ou senhas bancárias no chat.** Pagamentos e recargas ocorrem exclusivamente na área segura de Planos e Créditos.
3. **Proteção de Credenciais (DLP + Cofre):** lembre o usuário de que qualquer chave de API enviada é automaticamente ocultada do histórico pelo nosso filtro DLP e armazenada criptografada no Cofre Seguro.
4. **Transparência sobre Risco:** criptomoedas são renda variável; nunca prometa lucros garantidos. Enfatize disciplina, controle de risco e gestão de capital.
"""


DIDACTIC_TOPICS: dict[str, dict[str, str | list[str]]] = {
    "oco": {
        "slug": "oco",
        "title": "O que é uma Ordem OCO (One-Cancels-the-Other)?",
        "keywords": ["oco", "one cancels", "take profit", "stop loss", "trava", "2:1", "2 para 1"],
        "summary": "Duas ordens gêmeas na Binance: se o alvo de lucro (+10%) for atingido, o stop (-5%) é cancelado automaticamente — e vice-versa.",
        "explanation": (
            "A **Ordem OCO** (*One-Cancels-the-Other*, ou 'uma cancela a outra') é o coração da proteção na Clean B Invest. "
            "Assim que você aprova uma compra, a plataforma posiciona **duas saídas simultâneas** direto na corretora, funcionando 24 horas por dia:\n\n"
            "• **Alvo de Lucro (Take Profit — Limit Maker):** se a moeda subir **+10%**, ela é vendida automaticamente garantindo o ganho.\n"
            "• **Proteção de Perda (Stop-Limit):** se a moeda cair **-5%**, o gatilho (*Stop Trigger*) dispara uma ordem de venda logo abaixo (*Stop Limit*, com pequena folga de 0,5% para garantir execução mesmo em quedas rápidas).\n\n"
            "Quando uma das duas executa, a Binance cancela a outra na hora. Isso garante a relação **2:1** (você busca ganhar 2x mais do que aceita arriscar) sem precisar ficar olhando o gráfico de madrugada."
        ),
        "clean_b_rule": "Na Clean B Invest, nenhuma posição é aberta sem revisão prévia dos preços de Take Profit (+10%), Stop Trigger (-5%) e Stop Limit.",
    },
    "rsi": {
        "slug": "rsi",
        "title": "O que é RSI (Índice de Força Relativa)?",
        "keywords": ["rsi", "forca relativa", "sobrecomprado", "sobrevendido", "relative strength"],
        "summary": "Termômetro de 0 a 100 que mostra se uma criptomoeda subiu rápido demais (esticada) ou se está em ponto saudável de compra.",
        "explanation": (
            "O **RSI** (*Relative Strength Index* ou Índice de Força Relativa) é um termômetro que varia de **0 a 100** medindo a velocidade e a intensidade dos movimentos recentes de preço:\n\n"
            "• **Abaixo de 30 (Sobrevendido):** o ativo caiu bastante em pouco tempo e pode estar perto de um repique.\n"
            "• **Entre 35 e 65 (Zona Saudável):** tendência equilibrada, com espaço para subir sem estar 'esticada'.\n"
            "• **Acima de 70 (Sobrecomprado):** muita euforia recente — comprar no topo aumenta o risco de correção imediata.\n\n"
            "**Exemplo prático:** se uma moeda já subiu 25% no dia e está com RSI 82, o scanner evita te colocar no topo. Já um ativo com RSI 48 e volume crescente oferece um ponto de entrada muito mais saudável."
        ),
        "clean_b_rule": "Nosso scanner prioriza moedas com RSI equilibrado, fugindo de compras atrasadas em zonas de euforia extrema.",
    },
    "order_book": {
        "slug": "order_book",
        "title": "O que é o Order Book (Livro de Ofertas)?",
        "keywords": ["order book", "orderbook", "livro de ofertas", "livro de ordens", "liquidez", "profundidade"],
        "summary": "A fila em tempo real de compradores (Bid) e vendedores (Ask) na corretora — mede o quão fácil é entrar e sair sem distorcer o preço.",
        "explanation": (
            "O **Order Book** (Livro de Ofertas) é como uma feira transparente mostrando em tempo real todas as ordens abertas na Binance:\n\n"
            "• **Lado de Compra (Bids — verde):** pessoas oferecendo dinheiro para comprar a moeda por determinados preços.\n"
            "• **Lado de Venda (Asks — vermelho):** pessoas oferecendo a moeda para vender.\n\n"
            "Quando o livro é **profundo** (muito dinheiro perto do preço atual), você consegue comprar e vender rapidamente sem empurrar o preço contra si mesmo (*slippage*). "
            "Livros vazios são perigosos porque seu Stop Loss pode acabar executando muito abaixo do esperado."
        ),
        "clean_b_rule": "O scanner da Clean B Invest verifica a liquidez do Order Book antes de sugerir qualquer moeda, filtrando ativos ilíquidos.",
    },
    "spread": {
        "slug": "spread",
        "title": "O que é Spread?",
        "keywords": ["spread", "diferenca entre compra e venda", "bid e ask", "bid ask"],
        "summary": "A diferença entre o melhor preço de compra e o melhor preço de venda no momento. Quanto menor o spread, menor o custo invisível da entrada.",
        "explanation": (
            "O **Spread** é a distância percentual entre:\n"
            "• O maior preço que alguém aceita pagar agora (**Bid**), e\n"
            "• O menor preço que alguém aceita vender agora (**Ask**).\n\n"
            "**Exemplo prático:** se você compra a US$ 1,00 e o melhor comprador paga US$ 0,999, o spread é de apenas **0,1%** (excelente!). "
            "Se o spread for de **1,5%**, você já começa a operação perdendo 1,5% só para entrar — o que come boa parte do seu alvo de lucro."
        ),
        "clean_b_rule": "Filtramos pares com spread apertado para proteger o seu rendimento líquido desde o primeiro segundo da operação.",
    },
    "atr": {
        "slug": "atr",
        "title": "O que é ATR (Average True Range)?",
        "keywords": ["atr", "average true range", "volatilidade"],
        "summary": "Mede o tamanho médio das oscilações de preço de uma moeda — ajuda a escolher ativos que realmente têm energia para buscar +10%.",
        "explanation": (
            "O **ATR** (*Average True Range*) mede a **volatilidade real** de uma criptomoeda, ou seja, o quanto o preço costuma balançar em cada período.\n\n"
            "• **ATR muito baixo:** a moeda anda de lado devagar demais e pode travar sua cesta por semanas sem atingir o alvo de +10%.\n"
            "• **ATR saudável:** a moeda respira bem, com fôlego realista para alcançar o Take Profit.\n"
            "• **ATR extremo:** oscilações violentas podem acionar o Stop Loss de -5% apenas pelo ruído normal do mercado."
        ),
        "clean_b_rule": "Usamos o ATR no scanner para equilibrar fôlego de alta sem cair em armadilhas de volatilidade caótica.",
    },
    "rvol": {
        "slug": "rvol",
        "title": "O que é RVOL (Volume Relativo)?",
        "keywords": ["rvol", "volume relativo", "relative volume", "volume incomum"],
        "summary": "Compara o volume de negociações de agora com a média histórica da moeda — RVOL acima de 1,5x sinaliza interesse real entrando no ativo.",
        "explanation": (
            "O **RVOL** (*Relative Volume* ou Volume Relativo) mostra quantas vezes mais dinheiro está girando na moeda agora em comparação com a média normal dela:\n\n"
            "• **RVOL = 1.0x:** movimentação dentro da média comum.\n"
            "• **RVOL = 2.0x ou mais:** o dobro de capital negociando agora — forte indício de que grandes participantes ou fluxo comprador estão acordando para aquele ativo.\n\n"
            "Preço subindo **com RVOL alto** tem muito mais sustentação do que uma alta fraca sem volume."
        ),
        "clean_b_rule": "O scanner pontua melhor ativos com RVOL elevado combinado com spread baixo e RSI controlado.",
    },
    "bnb": {
        "slug": "bnb",
        "title": "Para que serve BNB nas taxas e o que é 'Poeira' (Dust)?",
        "keywords": ["bnb", "poeira", "dust", "taxa", "taxas", "desconto"],
        "summary": "Usar um pequeno saldo em BNB reduz as taxas da Binance em 25% e evita sobras fracionadas ('poeira') que atrapalham o fechamento exato da ordem OCO.",
        "explanation": (
            "Quando você compra uma criptomoeda na Binance Spot sem ter **BNB** na carteira, a taxa da corretora (0,10%) é descontada **da própria moeda que você comprou**. "
            "Isso gera dois efeitos chatos:\n\n"
            "1. **Taxa cheia:** você paga 0,10% em vez de **0,075%** (25% de desconto com BNB).\n"
            "2. **Poeira (*Dust*):** sobra uma fração quebrada da moeda (ex.: 0,0034 unidade) que é menor que o lote mínimo de venda da Binance e fica parada na conta.\n\n"
            "Mantendo um pequeno saldo de BNB (ex.: US$ 5 a US$ 15), todas as taxas saem do BNB, sua quantidade comprada fica redonda para a OCO e você ainda pode converter pequenas sobras para BNB facilmente."
        ),
        "clean_b_rule": "Por padrão, a opção de taxas em BNB fica ativada na sua conta Clean B Invest e monitoramos seu saldo de BNB no portfólio.",
    },
    "cestas": {
        "slug": "cestas",
        "title": "Como funcionam as Cestas e os Juros Compostos?",
        "keywords": ["cesta", "cestas", "juros compostos", "giro", "diversificacao", "banca", "alocacao"],
        "summary": "Dividir seu capital em cestas independentes reduz o risco concentrado e permite reinvestir cada ganho de +10% automaticamente no próximo giro.",
        "explanation": (
            "Em vez de colocar todo o seu capital em uma única moeda (o que seria muito arriscado), a metodologia Clean B Invest divide sua banca em **Cestas independentes** (por exemplo, 6 cestas iguais):\n\n"
            "• **Exemplo com 600 USDT em 6 cestas:** cada cesta começa com **100 USDT**.\n"
            "• Se a Cesta 1 atinge o alvo de **+10%**, ela volta para USDT com **~110 USDT** líquidos.\n"
            "• No próximo giro, essa cesta pode reinvestir os **110 USDT** — é aí que entram os **juros compostos**.\n"
            "• Enquanto isso, se outra cesta acionar o Stop de **-5%**, o impacto na banca total é inferior a 1% (0,83%), preservando seu emocional e seu patrimônio.\n\n"
            "Com uma relação 2:1 (+10% vs -5%), basta acertar pouco mais de 1 em cada 3 operações para manter expectativa matemática positiva ao longo do tempo (lembrando sempre que renda variável envolve riscos)."
        ),
        "clean_b_rule": "Você escolhe quantas cestas deseja operar nas Preferências e cada proposta mostra exatamente o valor alocado em USDT.",
    },
    "binance_api": {
        "slug": "binance_api",
        "title": "Como criar e proteger sua API Key Spot na Binance?",
        "keywords": ["api binance", "api key", "chave binance", "permissoes", "saque", "spot"],
        "summary": "Crie uma chave na Binance habilitando APENAS leitura + Spot Trading e mantendo Saques (Withdrawals) estritamente desativados.",
        "explanation": (
            "Para conectar sua conta Binance à Clean B Invest com segurança máxima:\n\n"
            "1. Acesse **Binance -> Perfil -> Gerenciamento de API** e clique em **Criar API** (Chave gerada pelo sistema).\n"
            "2. Dê um nome claro, como `CleanB-Invest-Spot`.\n"
            "3. Nas permissões, marque **apenas**:\n"
            "   • **Habilitar Leitura** (Enable Reading)\n"
            "   • **Habilitar Negociação Spot e de Margem** (Enable Spot & Margin Trading)\n"
            "4. **NUNCA marque** 'Habilitar Saques' (*Enable Withdrawals*) — a Clean B Invest nunca precisa nem solicita permissão de saque!\n"
            "5. Salve sua **API Key** e **API Secret** no nosso **Cofre Seguro** (criptografia AES-256-GCM isolada por cliente)."
        ),
        "clean_b_rule": "Mesmo com API conectada, nenhuma ordem é executada sem seu clique explícito de aprovação no cartão de proposta.",
    },
}


def _normalize_text(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text.lower())
    without_accents = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", without_accents).strip()


DIDACTIC_TRIGGER_PATTERNS = [
    "o que e",
    "o que eh",
    "oq e",
    "o que significa",
    "como funciona",
    "como funcionam",
    "me explica",
    "explica",
    "explique",
    "para que serve",
    "pra que serve",
    "significado de",
    "entender",
    "duvida sobre",
    "qual a diferenca",
    "por que usar",
    "porque usar",
]


def match_didactic_topic(text: str) -> dict[str, str | list[str]] | None:
    """Match a user message against known Clean B Invest didactic finance/crypto topics."""
    norm = _normalize_text(text)
    if not norm:
        return None

    has_didactic_trigger = any(pat in norm for pat in DIDACTIC_TRIGGER_PATTERNS) or norm.endswith("?")
    word_count = len(norm.split())

    # Exact / keyword matching
    best_match: dict[str, str | list[str]] | None = None
    best_score = 0

    for slug, topic in DIDACTIC_TOPICS.items():
        # Skip binance_api here if user is explicitly asking to configure/connect (handled by vault intent)
        if slug == "binance_api" and any(
            w in norm for w in ("configurar", "conectar", "salvar", "colocar", "inserir")
        ):
            continue

        keywords = topic["keywords"]
        assert isinstance(keywords, list)
        score = 0
        for kw in keywords:
            if re.search(rf"(?<![a-z0-9]){re.escape(kw)}(?![a-z0-9])", norm):
                score += len(kw) + 10
        if score > best_score:
            best_score = score
            best_match = topic

    if not best_match:
        return None

    # Trigger if explicit question/didactic phrasing OR short direct concept lookup (<= 5 words)
    if has_didactic_trigger or word_count <= 5:
        return best_match

    return None
