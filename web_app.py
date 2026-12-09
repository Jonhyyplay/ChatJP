"""Interface web leve para o Chatbot Acadêmico com RAG (ChatJP).

Servidor HTTP simples baseado na biblioteca padrão do Python, consumindo os
contratos definidos em ``contracts.py`` e conectado aos módulos reais do projeto:
  - ``query_router`` (consultas estruturadas em ``data/structured/``);
  - ``data/processed/chunks.json`` (recuperação TF-IDF + similaridade de cosseno);
  - ``rag_integration.responder_rag`` (geração fundamentada via Gemini/Gemma).

Mantém fallback seguro caso algum arquivo de dados ou ``GEMINI_API_KEY`` não
esteja disponível no ambiente.

Execução local:
    python web_app.py
"""

from __future__ import annotations

import json
import math
import os
import re
import time
import unicodedata
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Literal
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from contracts import (
    ChunkDocumental,
    ChunkRecuperado,
    FonteReferencia,
    ModoResposta,
    RespostaAssistente,
    ResultadoConsultaEstruturada,
)

try:
    from dotenv import load_dotenv
except ImportError:
    load_dotenv = None

try:
    from rag_integration import (
        MENSAGEM_SEM_EVIDENCIA,
        SCORE_MINIMO_RELEVANCIA,
        obter_modelo_padrao,
        responder_rag,
    )
except ImportError:
    MENSAGEM_SEM_EVIDENCIA = (
        "Não encontrei essa informação nos documentos oficiais disponíveis na base."
    )
    SCORE_MINIMO_RELEVANCIA = 0.05
    obter_modelo_padrao = None
    responder_rag = None

try:
    from query_router import RoteadorConsultas
    from query_router.roteador import ROTA_ESTRUTURADA
except ImportError:
    RoteadorConsultas = None
    ROTA_ESTRUTURADA = "estruturada"

try:
    from preprocessing.pipeline import carregar_chunks
except ImportError:
    carregar_chunks = None

ModoSelecionado = Literal["auto", "com_rag", "sem_rag"]

BASE_DIR = Path(__file__).resolve().parent
WEB_DIR = BASE_DIR / "web"
STRUCTURED_DIR = BASE_DIR / "data" / "structured"
CHUNKS_PATH = BASE_DIR / "data" / "processed" / "chunks.json"
FUSO_BRASILIA = timezone(timedelta(hours=-3))

ROTAS_API_SEM_PREFIXO = {"/health", "/sugestoes", "/chat"}
ARQUIVOS_ESTRUTURADOS = ("calendario.json", "horarios.json", "contatos.json")
HEADERS_ROTA_ORIGINAL = (
    "x-original-url",
    "x-forwarded-uri",
    "x-invoke-path",
    "x-vercel-original-path",
    "x-matched-path",
)

STOPWORDS_PT = {
    "a", "o", "as", "os", "de", "da", "do", "das", "dos", "e", "em", "no", "na",
    "nos", "nas", "um", "uma", "uns", "umas", "para", "pra", "por", "com", "que",
    "qual", "quais", "quando", "como", "onde", "quem", "se", "ao", "aos", "ou",
    "sao", "eh", "foi", "ser", "tem", "ter", "ha", "mais", "menos", "sobre",
    "entre", "seu", "sua", "seus", "suas", "este", "esta", "esse", "essa", "isso",
    "isto", "pelo", "pela", "pelos", "pelas", "num", "numa",
}

DIAS_SEMANA_PT = (
    "segunda-feira",
    "terça-feira",
    "quarta-feira",
    "quinta-feira",
    "sexta-feira",
    "sábado",
    "domingo",
)

SUGESTOES_PERGUNTAS: list[dict[str, str]] = [
    {
        "categoria": "Calendário / data relativa",
        "pergunta": "Vai ter aula amanhã?",
    },
    {
        "categoria": "Horários",
        "pergunta": "Quais aulas o 1º período tem na segunda?",
    },
    {
        "categoria": "Contatos",
        "pergunta": "Qual o contato do gabinete do campus?",
    },
    {
        "categoria": "Pré-requisitos",
        "pergunta": "Quais são os pré-requisitos de Cálculo III?",
    },
    {
        "categoria": "Ementas",
        "pergunta": "Quais conteúdos são abordados em Banco de Dados?",
    },
    {
        "categoria": "Sem informação",
        "pergunta": "Qual é o horário de atendimento do setor de bolsas internacionais?",
    },
]

# Chunks de fallback caso data/processed/chunks.json não esteja disponível.
MOCK_CHUNKS: dict[str, list[ChunkDocumental]] = {
    "calculo_iii": [
        ChunkDocumental(
            id="ppc_042",
            documento="PPC_Computacao.pdf",
            pagina=38,
            categoria="curriculo",
            texto=(
                "Disciplina: Cálculo Diferencial e Integral III (COMP018) — 60h. "
                "Pré-requisitos obrigatórios: Cálculo Diferencial e Integral II (COMP012) "
                "e Geometria Analítica e Álgebra Linear (COMP007)."
            ),
        ),
        ChunkDocumental(
            id="ppc_043",
            documento="PPC_Computacao.pdf",
            pagina=39,
            categoria="curriculo",
            texto=(
                "A matrícula em disciplinas com pré-requisito exige aprovação prévia nos "
                "componentes listados na matriz curricular vigente, salvo dispensa aprovada "
                "pelo colegiado do curso."
            ),
        ),
    ],
    "banco_de_dados": [
        ChunkDocumental(
            id="eme_019",
            documento="Ementas_Computacao.pdf",
            pagina=24,
            categoria="ementa",
            texto=(
                "Banco de Dados I (COMP025): conceitos fundamentais de SGBD; modelagem "
                "conceitual (Modelo Entidade-Relacionamento e EER); modelo relacional e "
                "mapeamento; normalização (1FN, 2FN, 3FN e BCNF); álgebra relacional; "
                "linguagem SQL (DDL, DML e consultas avançadas); introdução a transações."
            ),
        ),
        ChunkDocumental(
            id="ppc_067",
            documento="PPC_Computacao.pdf",
            pagina=51,
            categoria="curriculo",
            texto=(
                "Bibliografia básica de Banco de Dados: Elmasri & Navathe (Sistemas de Banco "
                "de Dados) e Silberschatz, Korth & Sudarshan (Sistema de Banco de Dados)."
            ),
        ),
    ],
    "estagio": [
        ChunkDocumental(
            id="ppc_112",
            documento="PPC_Computacao.pdf",
            pagina=74,
            categoria="regulamento",
            texto=(
                "O estágio curricular supervisionado obrigatório possui carga horária mínima "
                "de 160 horas e pode ser iniciado a partir do 6º período, mediante plano de "
                "atividades aprovado pelo professor orientador e pela coordenação de estágios."
            ),
        ),
    ],
}


def _normalizar(texto: str) -> str:
    sem_acento = "".join(
        ch
        for ch in unicodedata.normalize("NFD", texto.lower())
        if unicodedata.category(ch) != "Mn"
    )
    return " ".join(sem_acento.split())


def _tokenizar(texto: str) -> list[str]:
    texto_norm = _normalizar(texto)
    return [
        token
        for token in re.findall(r"[a-z0-9]+", texto_norm)
        if len(token) > 1 and token not in STOPWORDS_PT
    ]


def _formatar_data_pt(data_alvo: date) -> str:
    dia_semana = DIAS_SEMANA_PT[data_alvo.weekday()]
    return f"{data_alvo.strftime('%d/%m/%Y')} ({dia_semana})"


def _agora_brasilia_naive() -> datetime:
    """Retorna data/hora atual no fuso de Brasília (UTC-3) como datetime naive."""
    return datetime.now(FUSO_BRASILIA).replace(tzinfo=None)


# =============================================================================
# NORMALIZAÇÃO DE ROTAS HTTP (LOCAL + VERCEL PYTHON SERVERLESS)
# =============================================================================


def _extrair_caminho_headers(headers: Any) -> str | None:
    """Inspeciona headers de proxy da Vercel quando self.path chega como /api/index.py."""
    if headers is None:
        return None

    for nome in HEADERS_ROTA_ORIGINAL:
        valor = headers.get(nome)
        if not valor:
            continue
        candidato = urlsplit(str(valor).strip()).path
        if candidato and candidato not in ("/api/index.py", "/api/index"):
            return candidato

    route_matches = headers.get("x-now-route-matches")
    if route_matches:
        pares = dict(parse_qsl(str(route_matches), keep_blank_values=True))
        subrota = (pares.get("1") or pares.get("rota") or "").strip("/")
        if subrota and subrota not in ("index.py", "index"):
            if subrota.startswith("api/"):
                subrota = subrota.removeprefix("api/")
            return f"/api/{subrota}"

    return None


def normalizar_caminho_http(path: str, headers: Any = None) -> str:
    """Normaliza rotas recebidas localmente ou via rewrites da Vercel.

    Cobre:
      - query param ``__rota`` enviado por ``vercel.json`` (``/api/index.py?__rota=$1``);
      - encaminhamento direto para ``/api/index.py`` ou ``/api/index`` com headers da Vercel;
      - ausência do prefixo ``/api`` (``/health``, ``/sugestoes``, ``/chat``);
      - duplicação do prefixo (``/api/api/...``) e barra final (``/api/health/``).
    """
    partes = urlsplit(path or "/")
    caminho = partes.path or "/"
    query_pares = parse_qsl(partes.query, keep_blank_values=True)

    rota_rewrite: str | None = None
    query_filtrada: list[tuple[str, str]] = []
    for chave, valor in query_pares:
        if chave == "__rota" and rota_rewrite is None:
            rota_rewrite = valor
        else:
            query_filtrada.append((chave, valor))

    if rota_rewrite is not None:
        sub = rota_rewrite.strip("/")
        if sub and sub not in ("index.py", "index"):
            while sub.startswith("api/"):
                sub = sub.removeprefix("api/")
            caminho = f"/api/{sub}" if sub else "/api"
    elif caminho.rstrip("/") in ("/api/index.py", "/api/index"):
        caminho_header = _extrair_caminho_headers(headers)
        if caminho_header:
            caminho = caminho_header

    if len(caminho) > 1:
        caminho = caminho.rstrip("/")

    for prefixo in ("/api/index.py/", "/api/index/"):
        if caminho.startswith(prefixo):
            caminho = "/api/" + caminho.removeprefix(prefixo)

    while caminho.startswith("/api/api/"):
        caminho = "/api/" + caminho.removeprefix("/api/api/")

    if caminho in ROTAS_API_SEM_PREFIXO:
        caminho = f"/api{caminho}"

    nova_query = urlencode(query_filtrada, doseq=True)
    return urlunsplit((partes.scheme, partes.netloc, caminho, nova_query, partes.fragment))


# =============================================================================
# MÓDULO REAL 1: ROTEADOR ESTRUTURADO (query_router + data/structured/)
# =============================================================================

_ROTEADOR_CACHE: Any = None
_ROTEADOR_INICIALIZADO = False
_ROTEADOR_ERRO: str | None = None


def _obter_roteador_estruturado() -> Any | None:
    """Carrega e mantém em cache o ``RoteadorConsultas`` com os JSONs oficiais."""
    global _ROTEADOR_CACHE, _ROTEADOR_INICIALIZADO, _ROTEADOR_ERRO
    if _ROTEADOR_INICIALIZADO:
        return _ROTEADOR_CACHE

    _ROTEADOR_INICIALIZADO = True
    if RoteadorConsultas is None:
        _ROTEADOR_ERRO = "módulo query_router indisponível"
        return None

    ausentes = [
        nome for nome in ARQUIVOS_ESTRUTURADOS if not (STRUCTURED_DIR / nome).is_file()
    ]
    if ausentes:
        _ROTEADOR_ERRO = f"arquivos estruturados ausentes: {', '.join(ausentes)}"
        return None

    try:
        _ROTEADOR_CACHE = RoteadorConsultas(pasta_dados=STRUCTURED_DIR)
        _ROTEADOR_ERRO = None
    except Exception as erro:
        _ROTEADOR_CACHE = None
        _ROTEADOR_ERRO = str(erro)

    return _ROTEADOR_CACHE


def _parece_sem_evidencia_estruturada(
    texto: str,
    contrato: ResultadoConsultaEstruturada,
) -> bool:
    if contrato.precisa_esclarecimento:
        return False
    if contrato.dados_encontrados:
        return False

    texto_norm = _normalizar(texto)
    sinais_ausencia = (
        "nao encontrei",
        "a base oficial nao tem",
        "nao constam na base",
        "nao consta na base",
        "nao tem grade",
        "so cobre",
    )
    return any(sinal in texto_norm for sinal in sinais_ausencia) or not contrato.fontes


def _resumir_trecho_estruturado(texto: str, contrato: ResultadoConsultaEstruturada) -> str:
    linhas = [linha.strip() for linha in texto.splitlines() if linha.strip()]
    resumo = " ".join(linhas[:2]) if linhas else "Consulta em base estruturada oficial."
    if len(resumo) > 220:
        resumo = resumo[:217].rstrip() + "..."
    if contrato.data_resolvida is not None:
        return f"[{_formatar_data_pt(contrato.data_resolvida)}] {resumo}"
    return resumo


def _responder_estruturado_real(pergunta: str) -> RespostaAssistente | None:
    """Executa o roteador estruturado real e converte para ``RespostaAssistente``."""
    roteador = _obter_roteador_estruturado()
    if roteador is None:
        return None

    inicio = time.perf_counter()
    resposta_roteada = roteador.responder(pergunta, agora=_agora_brasilia_naive())
    if resposta_roteada.rota != ROTA_ESTRUTURADA:
        return None

    contrato: ResultadoConsultaEstruturada = resposta_roteada.para_contrato()
    texto_final = (resposta_roteada.resposta or "").strip() or MENSAGEM_SEM_EVIDENCIA
    trecho_padrao = _resumir_trecho_estruturado(texto_final, contrato)

    fontes = [
        FonteReferencia(
            documento=f.documento,
            pagina=f.pagina,
            chunk_id=f.chunk_id,
            categoria=f.categoria,
            atualizado_em=f.atualizado_em,
            score=f.score,
            trecho=f.trecho or trecho_padrao,
        )
        for f in contrato.fontes
    ]

    sem_evidencia = _parece_sem_evidencia_estruturada(texto_final, contrato)
    latencia_ms = round((time.perf_counter() - inicio) * 1000.0, 2)

    return RespostaAssistente(
        resposta=texto_final,
        modo="estruturado",
        fontes=fontes,
        tokens_entrada=0,
        tokens_saida=0,
        latencia_ms=latencia_ms,
        sem_evidencia=sem_evidencia,
    )


# =============================================================================
# MÓDULO REAL 2: BASE DE CHUNKS + RECUPERAÇÃO TF-IDF (data/processed/chunks.json)
# =============================================================================


class IndiceTFIDF:
    """Índice leve TF-IDF + similaridade de cosseno usando apenas stdlib."""

    def __init__(self, chunks: list[ChunkDocumental]) -> None:
        self.chunks = chunks
        self._idf: dict[str, float] = {}
        self._invertido: dict[str, list[tuple[int, float]]] = defaultdict(list)
        self._indexar()

    def _indexar(self) -> None:
        total_docs = len(self.chunks)
        if total_docs == 0:
            return

        df: Counter[str] = Counter()
        contagens_por_doc: list[Counter[str]] = []

        for chunk in self.chunks:
            tokens = _tokenizar(f"{chunk.documento} {chunk.categoria} {chunk.texto}")
            contagem = Counter(tokens)
            contagens_por_doc.append(contagem)
            for termo in contagem:
                df[termo] += 1

        self._idf = {
            termo: math.log((total_docs + 1) / (freq + 1)) + 1.0
            for termo, freq in df.items()
        }

        for idx, contagem in enumerate(contagens_por_doc):
            if not contagem:
                continue
            pesos = {
                termo: (1.0 + math.log(freq)) * self._idf[termo]
                for termo, freq in contagem.items()
            }
            norma = math.sqrt(sum(peso * peso for peso in pesos.values())) or 1.0
            for termo, peso in pesos.items():
                self._invertido[termo].append((idx, peso / norma))

    def buscar(self, pergunta: str, top_k: int = 5) -> list[ChunkRecuperado]:
        if not self.chunks:
            return []

        contagem_q = Counter(_tokenizar(pergunta))
        if not contagem_q:
            return []

        pesos_q = {
            termo: (1.0 + math.log(freq)) * self._idf[termo]
            for termo, freq in contagem_q.items()
            if termo in self._idf
        }
        if not pesos_q:
            return []

        norma_q = math.sqrt(sum(peso * peso for peso in pesos_q.values())) or 1.0
        scores: dict[int, float] = defaultdict(float)

        for termo, peso in pesos_q.items():
            peso_norm = peso / norma_q
            for doc_idx, peso_doc in self._invertido[termo]:
                scores[doc_idx] += peso_norm * peso_doc

        ordenados = sorted(scores.items(), key=lambda par: par[1], reverse=True)[:top_k]
        return [
            ChunkRecuperado(chunk=self.chunks[doc_idx], score=round(score, 4))
            for doc_idx, score in ordenados
            if score > 0.0
        ]


_INDICE_CHUNKS_CACHE: IndiceTFIDF | None = None
_INDICE_INICIALIZADO = False
_INDICE_ERRO: str | None = None


def _carregar_chunks_arquivo(caminho: Path) -> list[ChunkDocumental]:
    if carregar_chunks is not None:
        return carregar_chunks(caminho)
    dados = json.loads(caminho.read_text(encoding="utf-8"))
    return [ChunkDocumental.from_dict(item) for item in dados]


def _obter_indice_chunks() -> IndiceTFIDF | None:
    """Carrega e indexa ``data/processed/chunks.json`` uma única vez por processo."""
    global _INDICE_CHUNKS_CACHE, _INDICE_INICIALIZADO, _INDICE_ERRO
    if _INDICE_INICIALIZADO:
        return _INDICE_CHUNKS_CACHE

    _INDICE_INICIALIZADO = True
    if not CHUNKS_PATH.is_file():
        _INDICE_ERRO = f"arquivo não encontrado: {CHUNKS_PATH.name}"
        return None

    try:
        chunks = _carregar_chunks_arquivo(CHUNKS_PATH)
        if not chunks:
            _INDICE_ERRO = "base de chunks vazia"
            return None
        _INDICE_CHUNKS_CACHE = IndiceTFIDF(chunks)
        _INDICE_ERRO = None
    except Exception as erro:
        _INDICE_CHUNKS_CACHE = None
        _INDICE_ERRO = str(erro)

    return _INDICE_CHUNKS_CACHE


def _recuperar_chunks_fallback(pergunta: str) -> list[ChunkRecuperado]:
    """Fallback mínimo sobre MOCK_CHUNKS usado apenas se chunks.json não existir."""
    pergunta_norm = _normalizar(pergunta)
    if any(termo in pergunta_norm for termo in ("calculo", "pre-requisito", "prerequisito")):
        selecionados = MOCK_CHUNKS["calculo_iii"]
    elif any(termo in pergunta_norm for termo in ("banco de dados", "ementa", "conteudos")):
        selecionados = MOCK_CHUNKS["banco_de_dados"]
    elif "estagio" in pergunta_norm:
        selecionados = MOCK_CHUNKS["estagio"]
    else:
        return []

    scores = (0.89, 0.74, 0.68)
    return [
        ChunkRecuperado(chunk=chunk, score=scores[idx % len(scores)])
        for idx, chunk in enumerate(selecionados)
    ]


def recuperar_chunks(pergunta: str, top_k: int = 5) -> list[ChunkRecuperado]:
    """Recupera trechos via TF-IDF na base real ou fallback se a base faltar."""
    indice = _obter_indice_chunks()
    if indice is not None:
        return indice.buscar(pergunta, top_k=top_k)
    return _recuperar_chunks_fallback(pergunta)


# =============================================================================
# MÓDULO REAL 3: LLM/RAG + FALLBACK SEGURO
# =============================================================================


def _rag_llm_disponivel() -> bool:
    """Verifica se ``rag_integration.responder_rag`` está disponível com GEMINI_API_KEY."""
    if responder_rag is None:
        return False
    if load_dotenv is not None:
        load_dotenv()
    return bool(os.getenv("GEMINI_API_KEY"))


def responder_mock(
    pergunta: str,
    modo: ModoSelecionado = "auto",
    *,
    simular_atraso: bool = False,
) -> RespostaAssistente:
    """Fallback seguro quando a base real ou a LLM ainda não estão configuradas."""
    inicio = time.perf_counter()
    pergunta_norm = _normalizar(pergunta.strip())

    if pergunta_norm in {"/erro", "simular erro"}:
        raise RuntimeError(
            "Falha simulada na comunicação com o serviço de inferência. Tente novamente."
        )

    modo_efetivo: ModoResposta = "sem_rag" if modo == "sem_rag" else "com_rag"
    if simular_atraso:
        time.sleep(0.2)

    chunks = _recuperar_chunks_fallback(pergunta) if modo_efetivo == "com_rag" else []
    latencia_ms = round((time.perf_counter() - inicio) * 1000.0, 2)

    if modo_efetivo == "com_rag" and not chunks:
        return RespostaAssistente(
            resposta=MENSAGEM_SEM_EVIDENCIA,
            modo="com_rag",
            fontes=[],
            tokens_entrada=0,
            tokens_saida=0,
            latencia_ms=latencia_ms,
            sem_evidencia=True,
        )

    fontes = [FonteReferencia.de_chunk(item.chunk, score=item.score) for item in chunks]
    if chunks:
        trechos_txt = "\n\n".join(
            f"• {item.chunk.documento} (p. {item.chunk.pagina}): {item.chunk.texto}"
            for item in chunks[:2]
        )
        resposta = (
            "Modo fallback ativo (GEMINI_API_KEY não configurada). Trechos recuperados:\n\n"
            f"{trechos_txt}"
        )
    else:
        resposta = (
            "Modo Sem RAG em fallback: configure a variável de ambiente GEMINI_API_KEY "
            "para habilitar respostas generativas do modelo."
        )

    return RespostaAssistente(
        resposta=resposta,
        modo=modo_efetivo,
        fontes=fontes,
        tokens_entrada=0,
        tokens_saida=0,
        latencia_ms=latencia_ms,
        sem_evidencia=not bool(chunks) and modo_efetivo == "com_rag",
    )


def _responder_extrativo_sem_llm(
    chunks: list[ChunkRecuperado],
    inicio: float,
) -> RespostaAssistente:
    """Resposta honesta baseada nos chunks reais quando falta apenas GEMINI_API_KEY."""
    relevantes = [c for c in chunks if c.score >= SCORE_MINIMO_RELEVANCIA]
    latencia_ms = round((time.perf_counter() - inicio) * 1000.0, 2)

    if not relevantes:
        return RespostaAssistente(
            resposta=MENSAGEM_SEM_EVIDENCIA,
            modo="com_rag",
            fontes=[],
            tokens_entrada=0,
            tokens_saida=0,
            latencia_ms=latencia_ms,
            sem_evidencia=True,
        )

    resumo_blocos = []
    for item in relevantes[:3]:
        pagina = f"p. {item.chunk.pagina}" if item.chunk.pagina is not None else "p. n/d"
        trecho = " ".join(item.chunk.texto.split())
        if len(trecho) > 260:
            trecho = trecho[:257].rstrip() + "..."
        resumo_blocos.append(f"• [{item.chunk.documento}, {pagina}] {trecho}")

    texto = (
        "Trechos mais relevantes encontrados na base oficial (síntese generativa "
        "indisponível porque GEMINI_API_KEY não está configurada):\n\n"
        + "\n\n".join(resumo_blocos)
    )
    fontes = [
        FonteReferencia.de_chunk(item.chunk, score=round(item.score, 4))
        for item in relevantes[:5]
    ]
    return RespostaAssistente(
        resposta=texto,
        modo="com_rag",
        fontes=fontes,
        tokens_entrada=0,
        tokens_saida=0,
        latencia_ms=latencia_ms,
        sem_evidencia=False,
    )


def responder_pergunta(
    pergunta: str,
    modo: ModoSelecionado = "auto",
) -> RespostaAssistente:
    """Ponto único de entrada chamado pela rota ``POST /api/chat``.

    Fluxo integrado:
      1. Em ``modo == 'auto'``, consulta o roteador estruturado real
         (``query_router.RoteadorConsultas`` com horário de Brasília).
      2. Se a pergunta for documental (ou se o usuário selecionar ``com_rag`` /
         ``sem_rag``), recupera chunks reais via TF-IDF em ``data/processed/chunks.json``
         e chama ``rag_integration.responder_rag`` quando ``GEMINI_API_KEY`` está ativa.
      3. Mantém fallback seguro caso algum artefato ou a chave de API esteja ausente.
    """
    pergunta_limpa = pergunta.strip()
    if _normalizar(pergunta_limpa) in {"/erro", "simular erro"}:
        raise RuntimeError(
            "Falha simulada na comunicação com o serviço de inferência. Tente novamente."
        )

    # 1) Roteamento estruturado real no modo automático (0 tokens, sem chamar LLM)
    if modo == "auto":
        resposta_estruturada = _responder_estruturado_real(pergunta_limpa)
        if resposta_estruturada is not None:
            return resposta_estruturada

    # 2) Fluxo documental (Com RAG ou Sem RAG)
    inicio = time.perf_counter()
    modo_efetivo: ModoResposta = "sem_rag" if modo == "sem_rag" else "com_rag"
    chunks = recuperar_chunks(pergunta_limpa, top_k=5) if modo_efetivo == "com_rag" else []

    if _rag_llm_disponivel() and responder_rag is not None:
        return responder_rag(
            pergunta=pergunta_limpa,
            chunks_recuperados=chunks,
            modo=modo_efetivo,
        )

    # 3) Fallback seguro quando GEMINI_API_KEY não está configurada
    if modo_efetivo == "com_rag" and _obter_indice_chunks() is not None:
        return _responder_extrativo_sem_llm(chunks, inicio)

    return responder_mock(pergunta=pergunta_limpa, modo=modo)


def obter_diagnostico_saude() -> dict[str, Any]:
    """Retorna diagnósticos seguros dos módulos carregados (sem expor segredos)."""
    roteador = _obter_roteador_estruturado()
    indice = _obter_indice_chunks()
    llm_ativo = _rag_llm_disponivel()

    arquivos_presentes = [
        nome for nome in ARQUIVOS_ESTRUTURADOS if (STRUCTURED_DIR / nome).is_file()
    ]
    roteador_ativo = roteador is not None
    chunks_ativo = indice is not None
    total_chunks = len(indice.chunks) if indice is not None else sum(len(v) for v in MOCK_CHUNKS.values())

    if roteador_ativo and chunks_ativo and llm_ativo:
        backend = "producao"
        modo_operacao = "real"
    elif roteador_ativo or chunks_ativo or llm_ativo:
        backend = "parcial"
        modo_operacao = "parcial"
    else:
        backend = "fallback"
        modo_operacao = "fallback"

    modelo_llm = obter_modelo_padrao() if obter_modelo_padrao is not None else None

    return {
        "status": "ok",
        "backend": backend,
        "modo_operacao": modo_operacao,
        "modulos": {
            "roteador_estruturado": {
                "ativo": roteador_ativo,
                "fonte": "data/structured" if roteador_ativo else "fallback",
                "arquivos_carregados": arquivos_presentes,
            },
            "base_chunks": {
                "ativo": chunks_ativo,
                "fonte": "data/processed/chunks.json" if chunks_ativo else "fallback_mock",
                "total_chunks": total_chunks,
                "recuperador": "tfidf_cosseno_stdlib" if chunks_ativo else "mock",
            },
            "llm_rag": {
                "ativo": llm_ativo,
                "modulo_importado": responder_rag is not None,
                "api_key_configurada": llm_ativo,
                "modelo": modelo_llm,
            },
        },
    }


# =============================================================================
# SERVIDOR HTTP (LOCAL E BASE PARA VERCEL SERVERLESS)
# =============================================================================


class ChatbotHTTPHandler(BaseHTTPRequestHandler):
    """Handler HTTP simples para servir a interface web e a API JSON."""

    def _enviar_json(self, status: int, payload: dict[str, Any]) -> None:
        corpo = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(corpo)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(corpo)

    def _enviar_arquivo(self, caminho: Path, content_type: str) -> None:
        if not caminho.is_file():
            self._enviar_json(
                HTTPStatus.NOT_FOUND,
                {"erro": "Recurso estático não encontrado."},
            )
            return

        conteudo = caminho.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(conteudo)))
        self.end_headers()
        self.wfile.write(conteudo)

    def _rota_normalizada(self) -> str:
        caminho_completo = normalizar_caminho_http(
            self.path, getattr(self, "headers", None)
        )
        return urlsplit(caminho_completo).path

    def do_GET(self) -> None:
        rota = self._rota_normalizada()

        if rota in ("/", "/index.html", "/web/index.html"):
            self._enviar_arquivo(WEB_DIR / "index.html", "text/html; charset=utf-8")
            return

        if rota == "/api/sugestoes":
            self._enviar_json(HTTPStatus.OK, {"sugestoes": SUGESTOES_PERGUNTAS})
            return

        if rota == "/api/health":
            self._enviar_json(HTTPStatus.OK, obter_diagnostico_saude())
            return

        if rota.startswith("/static/") or rota.startswith("/web/"):
            prefixo = "/static/" if rota.startswith("/static/") else "/web/"
            nome_arquivo = rota.removeprefix(prefixo)
            alvo = (WEB_DIR / nome_arquivo).resolve()
            if WEB_DIR.resolve() not in alvo.parents:
                self._enviar_json(HTTPStatus.FORBIDDEN, {"erro": "Acesso negado."})
                return

            tipos = {
                ".css": "text/css; charset=utf-8",
                ".js": "application/javascript; charset=utf-8",
                ".svg": "image/svg+xml",
                ".html": "text/html; charset=utf-8",
            }
            content_type = tipos.get(alvo.suffix.lower())
            if not content_type:
                self._enviar_json(HTTPStatus.NOT_FOUND, {"erro": "Arquivo não suportado."})
                return

            self._enviar_arquivo(alvo, content_type)
            return

        self._enviar_json(HTTPStatus.NOT_FOUND, {"erro": "Rota não encontrada."})

    def do_POST(self) -> None:
        rota = self._rota_normalizada()
        if rota != "/api/chat":
            self._enviar_json(HTTPStatus.NOT_FOUND, {"erro": "Rota não encontrada."})
            return

        try:
            tamanho = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._enviar_json(
                HTTPStatus.BAD_REQUEST, {"erro": "Cabeçalho Content-Length inválido."}
            )
            return

        if tamanho <= 0 or tamanho > 64_000:
            self._enviar_json(
                HTTPStatus.BAD_REQUEST,
                {"erro": "Corpo da requisição vazio ou grande demais."},
            )
            return

        try:
            bruto = self.rfile.read(tamanho).decode("utf-8")
            dados = json.loads(bruto)
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._enviar_json(
                HTTPStatus.BAD_REQUEST, {"erro": "JSON inválido no corpo da requisição."}
            )
            return

        if not isinstance(dados, dict):
            self._enviar_json(
                HTTPStatus.BAD_REQUEST,
                {"erro": "O corpo da requisição deve ser um objeto JSON."},
            )
            return

        pergunta = dados.get("pergunta")
        modo = dados.get("modo", "auto")

        if not isinstance(pergunta, str) or not pergunta.strip():
            self._enviar_json(
                HTTPStatus.BAD_REQUEST, {"erro": "Informe uma pergunta válida."}
            )
            return

        if modo not in ("auto", "com_rag", "sem_rag"):
            self._enviar_json(
                HTTPStatus.BAD_REQUEST,
                {"erro": "Modo inválido. Utilize 'auto', 'com_rag' ou 'sem_rag'."},
            )
            return

        try:
            resposta = responder_pergunta(pergunta=pergunta.strip(), modo=modo)
        except Exception as erro:
            self._enviar_json(
                HTTPStatus.INTERNAL_SERVER_ERROR,
                {"erro": f"Erro ao processar a pergunta: {erro}"},
            )
            return

        self._enviar_json(HTTPStatus.OK, resposta.to_dict())

    def log_message(self, format: str, *args: Any) -> None:
        """Mantém o log de requisições limpo no terminal."""
        print(f"[ChatJP Web] {self.address_string()} - {format % args}")


def criar_servidor(host: str = "127.0.0.1", port: int = 8000) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), ChatbotHTTPHandler)


def main() -> None:
    host = os.getenv("CHATJP_HOST", "127.0.0.1")
    port = int(os.getenv("CHATJP_PORT", "8000"))
    servidor = criar_servidor(host=host, port=port)
    print(f"ChatJP Acadêmico (Web) em http://{host}:{port}")
    print("Pressione Ctrl+C para encerrar.")
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        print("\nServidor encerrado.")
    finally:
        servidor.server_close()


if __name__ == "__main__":
    main()
