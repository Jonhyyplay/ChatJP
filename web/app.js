(() => {
  const messagesEl = document.getElementById("messages");
  const emptyStateEl = document.getElementById("empty-state");
  const suggestionsListEl = document.getElementById("suggestions-list");
  const modeDescriptionEl = document.getElementById("mode-description");
  const backendBadgeEl = document.getElementById("backend-badge");
  const formEl = document.getElementById("chat-form");
  const inputEl = document.getElementById("pergunta-input");
  const btnEnviarEl = document.getElementById("btn-enviar");
  const btnLimparEl = document.getElementById("btn-limpar");
  const modeInputs = document.querySelectorAll('input[name="modo"]');

  const FALLBACK_SUGESTOES = [
    { categoria: "Calendário / data relativa", pergunta: "Vai ter aula amanhã?" },
    { categoria: "Horários", pergunta: "Quais aulas o 1º período tem na segunda?" },
    { categoria: "Contatos", pergunta: "Qual o contato do gabinete do campus?" },
    { categoria: "Pré-requisitos", pergunta: "Quais são os pré-requisitos de Cálculo III?" },
    { categoria: "Ementas", pergunta: "Quais conteúdos são abordados em Banco de Dados?" },
    {
      categoria: "Sem informação",
      pergunta: "Qual é o horário de atendimento do setor de bolsas internacionais?",
    },
  ];

  const MODE_DESCRIPTIONS = {
    auto: "<strong>Modo Automático:</strong> encaminha consultas objetivas (calendário, horários e contatos) para dados estruturados e consultas documentais (PPC e ementas) para RAG.",
    com_rag: "<strong>Modo Com RAG:</strong> recupera os trechos mais relevantes (TF-IDF + cosseno) e envia apenas o contexto filtrado para a LLM, reduzindo tokens e destacando documento, página e trecho.",
    sem_rag: "<strong>Modo Sem RAG:</strong> envia apenas a pergunta diretamente para a LLM, sem consulta aos documentos oficiais, para comparação direta de fundamentação, tokens e latência.",
  };

  const MODE_LABELS = {
    com_rag: { texto: "Com RAG", classe: "pill-rag" },
    sem_rag: { texto: "Sem RAG", classe: "pill-sem-rag" },
    estruturado: { texto: "Estruturado", classe: "pill-estruturado" },
  };

  // Sugestões que dependem do roteador estruturado (calendário, horários e contatos)
  // só funcionam corretamente no modo "auto"; em "com_rag"/"sem_rag" não há datas relativas.
  const PREFIXOS_CATEGORIA_ESTRUTURADA = ["calend", "horário", "horario", "contato"];

  let carregando = false;

  function categoriaUsaRoteadorEstruturado(categoria) {
    const texto = String(categoria || "").trim().toLowerCase();
    return PREFIXOS_CATEGORIA_ESTRUTURADA.some((prefixo) => texto.startsWith(prefixo));
  }

  function selecionarModoAutomatico() {
    const radioAuto = document.querySelector('input[name="modo"][value="auto"]');
    if (radioAuto && !radioAuto.checked) {
      radioAuto.checked = true;
      atualizarDescricaoModo();
    }
  }

  function obterModoSelecionado() {
    const selecionado = document.querySelector('input[name="modo"]:checked');
    return selecionado ? selecionado.value : "auto";
  }

  function atualizarDescricaoModo() {
    const modo = obterModoSelecionado();
    modeDescriptionEl.innerHTML = MODE_DESCRIPTIONS[modo] || MODE_DESCRIPTIONS.auto;
  }

  function definirEstadoCarregamento(ativo) {
    carregando = ativo;
    inputEl.disabled = ativo;
    btnEnviarEl.disabled = ativo;
    btnLimparEl.disabled = ativo;
    btnEnviarEl.classList.toggle("is-loading", ativo);
    btnEnviarEl.querySelector(".btn-label").textContent = ativo ? "Consultando..." : "Enviar";

    suggestionsListEl.querySelectorAll("button").forEach((btn) => {
      btn.disabled = ativo;
    });
  }

  function esconderEstadoVazio() {
    if (emptyStateEl) {
      emptyStateEl.hidden = true;
    }
  }

  function rolarParaFinal() {
    messagesEl.scrollTop = messagesEl.scrollHeight;
  }

  function formatarLatencia(ms) {
    if (typeof ms !== "number" || Number.isNaN(ms)) return "—";
    if (ms >= 1000) {
      return `${(ms / 1000).toFixed(2).replace(".", ",")} s`;
    }
    return `${Math.round(ms)} ms`;
  }

  function formatarNumero(valor) {
    if (typeof valor !== "number" || Number.isNaN(valor)) return "0";
    return valor.toLocaleString("pt-BR");
  }

  function adicionarMensagemUsuario(texto) {
    esconderEstadoVazio();
    const wrapper = document.createElement("article");
    wrapper.className = "message message-user";

    const bubble = document.createElement("div");
    bubble.className = "bubble";
    bubble.textContent = texto;

    wrapper.appendChild(bubble);
    messagesEl.appendChild(wrapper);
    rolarParaFinal();
  }

  function adicionarIndicadorCarregamento() {
    const wrapper = document.createElement("div");
    wrapper.className = "message message-loading";
    wrapper.setAttribute("role", "status");

    const card = document.createElement("div");
    card.className = "loading-card";

    const dots = document.createElement("span");
    dots.className = "dots";
    dots.setAttribute("aria-hidden", "true");
    dots.innerHTML = "<span></span><span></span><span></span>";

    const label = document.createElement("span");
    label.textContent = "Consultando fontes e gerando resposta...";

    card.append(dots, label);
    wrapper.appendChild(card);
    messagesEl.appendChild(wrapper);
    rolarParaFinal();
    return wrapper;
  }

  function adicionarMensagemErro(mensagem, perguntaOriginal, modoOriginal) {
    const wrapper = document.createElement("article");
    wrapper.className = "message message-error";
    wrapper.setAttribute("role", "alert");

    const card = document.createElement("div");
    card.className = "error-card";

    const textoWrap = document.createElement("div");
    const titulo = document.createElement("strong");
    titulo.textContent = "Não foi possível obter a resposta";
    const detalhe = document.createElement("span");
    detalhe.textContent = mensagem;
    textoWrap.append(titulo, detalhe);

    const retryBtn = document.createElement("button");
    retryBtn.type = "button";
    retryBtn.className = "btn btn-retry";
    retryBtn.textContent = "Tentar novamente";
    retryBtn.addEventListener("click", () => {
      wrapper.remove();
      enviarPergunta(perguntaOriginal, modoOriginal, { repetirSemBolhaUsuario: true });
    });

    card.append(textoWrap, retryBtn);
    wrapper.appendChild(card);
    messagesEl.appendChild(wrapper);
    rolarParaFinal();
  }

  function criarSecaoFontes(fontes, semEvidencia) {
    const section = document.createElement("div");
    section.className = "sources-section";

    const titulo = document.createElement("h3");
    titulo.className = "sources-title";
    const total = Array.isArray(fontes) ? fontes.length : 0;
    titulo.textContent = total > 0 ? `Fontes consultadas (${total})` : "Fontes consultadas";
    section.appendChild(titulo);

    if (!Array.isArray(fontes) || fontes.length === 0) {
      const vazio = document.createElement("p");
      vazio.className = "sources-empty";
      vazio.textContent = semEvidencia
        ? "Nenhuma evidência documental suficiente foi encontrada para sustentar a resposta."
        : "Nenhuma fonte retornada para esta consulta.";
      section.appendChild(vazio);
      return section;
    }

    fontes.forEach((fonte) => {
      const item = document.createElement("div");
      item.className = "source-item";

      const meta = document.createElement("div");
      meta.className = "source-meta";

      const docEl = document.createElement("span");
      docEl.className = "source-doc";
      docEl.textContent = fonte.documento || "Documento sem identificação";
      meta.appendChild(docEl);

      const pagEl = document.createElement("span");
      pagEl.className = "source-tag";
      pagEl.textContent =
        fonte.pagina !== null && fonte.pagina !== undefined
          ? `Página ${fonte.pagina}`
          : "Registro estruturado";
      meta.appendChild(pagEl);

      if (fonte.categoria) {
        const catEl = document.createElement("span");
        catEl.className = "source-tag";
        catEl.textContent = fonte.categoria;
        meta.appendChild(catEl);
      }

      if (typeof fonte.score === "number") {
        const scoreEl = document.createElement("span");
        scoreEl.className = "source-tag";
        scoreEl.textContent = `Similaridade ${Math.round(fonte.score * 100)}%`;
        meta.appendChild(scoreEl);
      }

      item.appendChild(meta);

      const trechoEl = document.createElement("p");
      trechoEl.className = "source-excerpt";
      trechoEl.textContent = fonte.trecho
        ? `“${fonte.trecho}”`
        : "Trecho não informado pelo módulo de recuperação.";
      item.appendChild(trechoEl);

      section.appendChild(item);
    });

    return section;
  }

  function adicionarRespostaAssistente(dados) {
    const wrapper = document.createElement("article");
    wrapper.className = "message message-assistant";

    const card = document.createElement("div");
    card.className = "assistant-card";
    if (dados.sem_evidencia) {
      card.classList.add("no-evidence");
    }

    // Cabeçalho com badges de modo e evidência
    const header = document.createElement("div");
    header.className = "assistant-header";

    const infoModo = MODE_LABELS[dados.modo] || {
      texto: dados.modo || "Assistente",
      classe: "pill-rag",
    };
    const modePill = document.createElement("span");
    modePill.className = `pill ${infoModo.classe}`;
    modePill.textContent = infoModo.texto;
    header.appendChild(modePill);

    if (dados.sem_evidencia) {
      const warnPill = document.createElement("span");
      warnPill.className = "pill pill-warning";
      warnPill.textContent = "Sem evidência suficiente";
      header.appendChild(warnPill);
    }

    // Corpo da resposta
    const body = document.createElement("div");
    body.className = "assistant-body";
    body.textContent = dados.resposta || "";

    // Métricas básicas (latência e tokens)
    const tokensEntrada = Number(dados.tokens_entrada || 0);
    const tokensSaida = Number(dados.tokens_saida || 0);
    const totalTokens = tokensEntrada + tokensSaida;

    const metrics = document.createElement("div");
    metrics.className = "metrics-bar";
    metrics.setAttribute("aria-label", "Métricas da resposta");

    const chips = [
      ["Latência", formatarLatencia(Number(dados.latencia_ms))],
      ["Tokens entrada", formatarNumero(tokensEntrada)],
      ["Tokens saída", formatarNumero(tokensSaida)],
      ["Total tokens", formatarNumero(totalTokens)],
    ];

    chips.forEach(([rotulo, valor]) => {
      const chip = document.createElement("span");
      chip.className = "metric-chip";
      chip.innerHTML = `${rotulo}: <strong>${valor}</strong>`;
      metrics.appendChild(chip);
    });

    // Fontes (documento, página e trecho)
    const sources = criarSecaoFontes(dados.fontes, Boolean(dados.sem_evidencia));

    card.append(header, body, metrics, sources);
    wrapper.appendChild(card);
    messagesEl.appendChild(wrapper);
    rolarParaFinal();
  }

  async function enviarPergunta(pergunta, modo, opcoes = {}) {
    const texto = pergunta.trim();
    if (!texto || carregando) {
      return;
    }

    if (!opcoes.repetirSemBolhaUsuario) {
      adicionarMensagemUsuario(texto);
    }

    definirEstadoCarregamento(true);
    const loadingEl = adicionarIndicadorCarregamento();
    const controller = new AbortController();
    const timeoutId = setTimeout(() => controller.abort(), 45000);

    try {
      const response = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ pergunta: texto, modo }),
        signal: controller.signal,
      });

      let payload = null;
      try {
        payload = await response.json();
      } catch {
        payload = null;
      }

      if (!response.ok) {
        const msgErro =
          (payload && payload.erro) ||
          `O servidor retornou erro HTTP ${response.status}.`;
        throw new Error(msgErro);
      }

      if (!payload || typeof payload.resposta !== "string") {
        throw new Error("Resposta em formato inesperado recebida do servidor.");
      }

      loadingEl.remove();
      adicionarRespostaAssistente(payload);
    } catch (erro) {
      loadingEl.remove();
      let mensagem = "Falha de comunicação com o servidor local. Verifique se web_app.py está em execução.";
      if (erro && erro.name === "AbortError") {
        mensagem = "Tempo limite excedido ao aguardar resposta do servidor.";
      } else if (erro instanceof Error && erro.message) {
        mensagem = erro.message;
      }
      adicionarMensagemErro(mensagem, texto, modo);
    } finally {
      clearTimeout(timeoutId);
      definirEstadoCarregamento(false);
      inputEl.focus();
    }
  }

  function renderizarSugestoes(sugestoes) {
    suggestionsListEl.innerHTML = "";
    sugestoes.forEach((item) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "suggestion-btn";

      const cat = document.createElement("span");
      cat.className = "suggestion-category";
      cat.textContent = item.categoria;

      const txt = document.createElement("span");
      txt.className = "suggestion-text";
      txt.textContent = item.pergunta;

      btn.append(cat, txt);
      btn.addEventListener("click", () => {
        if (carregando) return;
        inputEl.value = "";
        if (categoriaUsaRoteadorEstruturado(item.categoria)) {
          selecionarModoAutomatico();
        }
        enviarPergunta(item.pergunta, obterModoSelecionado());
      });

      suggestionsListEl.appendChild(btn);
    });
  }

  async function carregarSugestoes() {
    try {
      const resp = await fetch("/api/sugestoes");
      if (!resp.ok) throw new Error("Falha ao buscar sugestões");
      const data = await resp.json();
      if (Array.isArray(data.sugestoes) && data.sugestoes.length > 0) {
        renderizarSugestoes(data.sugestoes);
        return;
      }
    } catch {
      // Usa lista padrão caso a consulta falhe
    }
    renderizarSugestoes(FALLBACK_SUGESTOES);
  }

  // Eventos
  modeInputs.forEach((radio) => {
    radio.addEventListener("change", atualizarDescricaoModo);
  });

  formEl.addEventListener("submit", (event) => {
    event.preventDefault();
    const texto = inputEl.value.trim();
    if (!texto) {
      inputEl.focus();
      return;
    }
    inputEl.value = "";
    enviarPergunta(texto, obterModoSelecionado());
  });

  inputEl.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      formEl.requestSubmit();
    }
  });

  btnLimparEl.addEventListener("click", () => {
    if (carregando) return;
    messagesEl.querySelectorAll(".message").forEach((el) => el.remove());
    if (emptyStateEl) {
      emptyStateEl.hidden = false;
    }
    inputEl.focus();
  });

  async function carregarStatusBackend() {
    if (!backendBadgeEl) return;

    try {
      const resp = await fetch("/api/health");
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const data = await resp.json();
      const modulos = data.modulos || {};
      const rotAtivo = Boolean(modulos.roteador_estruturado && modulos.roteador_estruturado.ativo);
      const chunksAtivo = Boolean(modulos.base_chunks && modulos.base_chunks.ativo);
      const llmAtivo = Boolean(modulos.llm_rag && modulos.llm_rag.ativo);
      const totalChunks = modulos.base_chunks ? modulos.base_chunks.total_chunks : 0;

      backendBadgeEl.classList.remove("env-badge-real", "env-badge-partial", "env-badge-fallback");

      if (data.modo_operacao === "real" || (rotAtivo && chunksAtivo && llmAtivo)) {
        backendBadgeEl.textContent = "Dados Reais + RAG";
        backendBadgeEl.classList.add("env-badge-real");
      } else if (data.modo_operacao === "parcial" || rotAtivo || chunksAtivo) {
        backendBadgeEl.textContent = llmAtivo ? "Dados Parciais + RAG" : "Dados Reais (sem LLM)";
        backendBadgeEl.classList.add("env-badge-partial");
      } else {
        backendBadgeEl.textContent = "Modo Fallback";
        backendBadgeEl.classList.add("env-badge-fallback");
      }

      const detalhes = [
        `Roteador estruturado: ${rotAtivo ? "ativo (data/structured)" : "fallback"}`,
        `Base de chunks: ${chunksAtivo ? `ativa (${totalChunks} chunks)` : "fallback"}`,
        `LLM/RAG: ${llmAtivo ? `ativo (${(modulos.llm_rag && modulos.llm_rag.modelo) || "padrão"})` : "inativo (fallback)"}`,
      ];
      backendBadgeEl.title = detalhes.join(" | ");
    } catch {
      backendBadgeEl.textContent = "Status indisponível";
      backendBadgeEl.classList.remove("env-badge-real", "env-badge-partial");
      backendBadgeEl.classList.add("env-badge-fallback");
      backendBadgeEl.title = "Não foi possível consultar /api/health.";
    }
  }

  atualizarDescricaoModo();
  carregarStatusBackend();
  carregarSugestoes();
})();
