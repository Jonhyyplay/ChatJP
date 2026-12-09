"""Interface web leve para o Chatbot Acadêmico com RAG (ChatJP).

Servidor HTTP simples baseado apenas na biblioteca padrão do Python, consumindo
os contratos definidos em ``contracts.py``. Enquanto os demais módulos (extração,
TF-IDF/RAG, roteamento estruturado e integração LLM) são desenvolvidos em PRs
paralelos, este módulo usa ``responder_mock`` para simular os fluxos completos.

Execução local:
    python web_app.py
"""

from __future__ import annotations

import json
import os
import time
import unicodedata
from datetime import date, datetime, timedelta, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlparse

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
    from rag_integration import responder_rag
except ImportError:
    load_dotenv = None
    responder_rag = None

ModoSelecionado = Literal["auto", "com_rag", "sem_rag"]

BASE_DIR = Path(__file__).resolve().parent
WEB_DIR = BASE_DIR / "web"
FUSO_BRASILIA = timezone(timedelta(hours=-3))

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
        "pergunta": "Quais disciplinas acontecem sexta à noite?",
    },
    {
        "categoria": "Contatos",
        "pergunta": "Qual o contato institucional do professor Carlos Silva?",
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

# Chunks simulados alinhados ao formato JSON especificado no projeto.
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


def _formatar_data_pt(data_alvo: date) -> str:
    dia_semana = DIAS_SEMANA_PT[data_alvo.weekday()]
    return f"{data_alvo.strftime('%d/%m/%Y')} ({dia_semana})"


def _simular_roteamento_estruturado(
    pergunta_norm: str,
) -> ResultadoConsultaEstruturada | None:
    """Simula o módulo de Query Routing + consultas estruturadas (calendário/horários/contatos)."""
    agora_bsb = datetime.now(FUSO_BRASILIA)

    if any(termo in pergunta_norm for termo in ("amanha", "hoje", "vai ter aula", "ferias", "calendario")):
        data_ref = agora_bsb.date() + timedelta(days=1 if "amanha" in pergunta_norm else 0)
        if "ferias" in pergunta_norm:
            return ResultadoConsultaEstruturada(
                rota="calendario",
                intencao="consulta_calendario",
                data_resolvida=date(data_ref.year, 12, 22),
                dados_encontrados=[
                    {
                        "data_inicio": f"{data_ref.year}-12-22",
                        "evento": "Início do recesso/férias acadêmicas",
                        "publico": "Discentes de graduação",
                    }
                ],
                fontes=[
                    FonteReferencia(
                        documento="calendario_academico.json",
                        pagina=None,
                        categoria="calendario",
                        atualizado_em="2026-02-10",
                        trecho=(
                            f"22/12/{data_ref.year}: Início das férias/recesso acadêmico após "
                            "o encerramento do período letivo regular."
                        ),
                    )
                ],
            )

        eh_fim_de_semana = data_ref.weekday() >= 5
        status_letivo = (
            "Não há aula regular (fim de semana)."
            if eh_fim_de_semana
            else "Dia letivo normal, sem feriados, recessos ou comunicados de suspensão."
        )
        return ResultadoConsultaEstruturada(
            rota="misto",
            intencao="verificar_aula_data_relativa",
            data_resolvida=data_ref,
            dados_encontrados=[
                {
                    "data": data_ref.isoformat(),
                    "dia_semana": DIAS_SEMANA_PT[data_ref.weekday()],
                    "dia_letivo": not eh_fim_de_semana,
                    "comunicados_suspensao": [],
                }
            ],
            pedido_esclarecimento=(
                "Se quiser confirmar as disciplinas exatas da sua turma, informe o código "
                "da turma (ex.: BCC-2024.1)."
                if not eh_fim_de_semana
                else None
            ),
            fontes=[
                FonteReferencia(
                    documento="calendario_academico.json",
                    pagina=None,
                    categoria="calendario",
                    atualizado_em="2026-02-10",
                    trecho=f"{_formatar_data_pt(data_ref)}: {status_letivo}",
                ),
                FonteReferencia(
                    documento="comunicados_oficiais.pdf",
                    pagina=1,
                    chunk_id="com_003",
                    categoria="comunicado",
                    atualizado_em=agora_bsb.date().isoformat(),
                    trecho="Nenhum comunicado de suspensão de aulas vigente para esta data.",
                ),
            ],
        )

    if "atendimento" not in pergunta_norm and any(
        termo in pergunta_norm
        for termo in (
            "sexta",
            "horario de aula",
            "horarios de aula",
            "horarios das aulas",
            "grade",
            "noite",
            "disciplinas acontecem",
            "quais aulas",
        )
    ):
        return ResultadoConsultaEstruturada(
            rota="horarios",
            intencao="consultar_horarios",
            turno_resolvido="noturno" if "noite" in pergunta_norm else None,
            dados_encontrados=[
                {
                    "disciplina": "Banco de Dados I",
                    "turma": "BCC-4P",
                    "professor": "Prof. Carlos Silva",
                    "dia": "sexta-feira",
                    "horario": "18:30–20:10",
                    "sala": "Lab. Informática 03",
                },
                {
                    "disciplina": "Engenharia de Software",
                    "turma": "BCC-4P",
                    "professor": "Profa. Mariana Costa",
                    "dia": "sexta-feira",
                    "horario": "20:20–22:00",
                    "sala": "Sala B-12",
                },
            ],
            fontes=[
                FonteReferencia(
                    documento="horarios_aulas.csv",
                    pagina=None,
                    categoria="horarios",
                    atualizado_em="2026-03-01",
                    trecho=(
                        "Sexta-feira (Noturno) — 18:30–20:10: Banco de Dados I (BCC-4P, Lab. 03); "
                        "20:20–22:00: Engenharia de Software (BCC-4P, Sala B-12)."
                    ),
                )
            ],
        )

    if any(termo in pergunta_norm for termo in ("contato", "email", "e-mail", "telefone", "ramal", "professor")):
        return ResultadoConsultaEstruturada(
            rota="contatos",
            intencao="consultar_contato_docente",
            dados_encontrados=[
                {
                    "nome": "Prof. Carlos Silva",
                    "cargo": "Docente EBTT / Coordenador de Laboratório",
                    "setor": "Departamento de Computação (DCOMP)",
                    "email": "carlos.silva@ifma.edu.br",
                    "ramal": "(98) 3215-0000 — Ramal 412",
                }
            ],
            fontes=[
                FonteReferencia(
                    documento="contatos_institucionais.json",
                    pagina=None,
                    categoria="contatos",
                    atualizado_em="2026-02-20",
                    trecho=(
                        "Prof. Carlos Silva | DCOMP | E-mail institucional: "
                        "carlos.silva@ifma.edu.br | Ramal público: 412."
                    ),
                )
            ],
        )

    return None


def responder_mock(
    pergunta: str,
    modo: ModoSelecionado = "auto",
    *,
    simular_atraso: bool = True,
) -> RespostaAssistente:
    """Simula a resposta unificada do Chatbot Acadêmico usando os contratos de ``contracts.py``.

    Cobre os modos ``com_rag``, ``sem_rag`` e ``estruturado`` (quando ``modo == 'auto'``),
    incluindo fontes com documento/página/trecho, métricas simuladas e cenário sem evidência.
    """
    inicio = time.perf_counter()
    pergunta_limpa = pergunta.strip()
    pergunta_norm = _normalizar(pergunta_limpa)

    if pergunta_norm in {"/erro", "simular erro"}:
        raise RuntimeError(
            "Falha simulada na comunicação com o serviço de inferência. Tente novamente."
        )

    estruturado = _simular_roteamento_estruturado(pergunta_norm)

    # 1) Consultas objetivas roteadas para dados estruturados (no modo automático)
    if estruturado is not None and modo == "auto":
        if simular_atraso:
            time.sleep(0.25)

        if estruturado.rota == "misto" and estruturado.data_resolvida is not None:
            registro = estruturado.dados_encontrados[0]
            data_txt = _formatar_data_pt(estruturado.data_resolvida)
            if registro["dia_letivo"]:
                texto = (
                    f"Sim. De acordo com o calendário acadêmico (horário de Brasília), "
                    f"{data_txt} é dia letivo normal e não há comunicados de suspensão de aulas."
                )
                if estruturado.pedido_esclarecimento:
                    texto += f"\n\nEsclarecimento: {estruturado.pedido_esclarecimento}"
            else:
                texto = (
                    f"Não há aula regular em {data_txt}, pois corresponde a fim de semana "
                    f"no calendário acadêmico."
                )
        elif estruturado.rota == "calendario":
            registro = estruturado.dados_encontrados[0]
            texto = (
                f"Segundo o calendário acadêmico, o {registro['evento'].lower()} começa em "
                f"{_formatar_data_pt(estruturado.data_resolvida)}."
                if estruturado.data_resolvida
                else "Consulte o calendário acadêmico vigente."
            )
        elif estruturado.rota == "horarios":
            linhas = [
                f"• {item['horario']} — {item['disciplina']} ({item['turma']}, {item['professor']}, {item['sala']})"
                for item in estruturado.dados_encontrados
            ]
            texto = (
                "Aulas cadastradas para sexta-feira à noite:\n"
                + "\n".join(linhas)
                + "\n\nSe você pertence a outra turma, informe o código da turma para filtrar."
            )
        else:
            contato = estruturado.dados_encontrados[0]
            texto = (
                f"Contato institucional público de {contato['nome']}:\n"
                f"• Setor: {contato['setor']}\n"
                f"• E-mail: {contato['email']}\n"
                f"• Telefone/Ramal: {contato['ramal']}"
            )

        latencia_ms = round((time.perf_counter() - inicio) * 1000, 1)
        return RespostaAssistente(
            resposta=texto,
            modo="estruturado",
            fontes=estruturado.fontes,
            tokens_entrada=85,
            tokens_saida=62,
            latencia_ms=max(latencia_ms, 42.0),
            sem_evidencia=False,
        )

    # 2) Consultas documentais (pré-requisitos, ementas, regulamentos) ou estruturadas forçadas em RAG/sem RAG
    chunks_selecionados: list[ChunkDocumental] = []
    resposta_base = ""

    if any(termo in pergunta_norm for termo in ("calculo", "pre-requisito", "prerequisito")):
        chunks_selecionados = MOCK_CHUNKS["calculo_iii"]
        resposta_base = (
            "De acordo com o PPC do curso, os pré-requisitos obrigatórios de Cálculo "
            "Diferencial e Integral III (COMP018) são:\n"
            "• Cálculo Diferencial e Integral II (COMP012)\n"
            "• Geometria Analítica e Álgebra Linear (COMP007)\n\n"
            "A matrícula exige aprovação prévia nesses componentes, salvo dispensa do colegiado."
        )
    elif any(termo in pergunta_norm for termo in ("banco de dados", "ementa", "conteudos")):
        chunks_selecionados = MOCK_CHUNKS["banco_de_dados"]
        resposta_base = (
            "A ementa de Banco de Dados I (COMP025) aborda:\n"
            "• Conceitos fundamentais de SGBD;\n"
            "• Modelagem conceitual (MER e EER) e mapeamento relacional;\n"
            "• Normalização (1FN, 2FN, 3FN e BCNF) e álgebra relacional;\n"
            "• Linguagem SQL (DDL, DML e consultas avançadas) e introdução a transações."
        )
    elif "estagio" in pergunta_norm:
        chunks_selecionados = MOCK_CHUNKS["estagio"]
        resposta_base = (
            "O estágio curricular supervisionado obrigatório exige carga horária mínima "
            "de 160 horas e pode ser iniciado a partir do 6º período, mediante plano de "
            "atividades aprovado pelo orientador e pela coordenação de estágios."
        )
    elif estruturado is not None:
        # Usuário forçou explicitamente 'com_rag' ou 'sem_rag' para uma pergunta estruturada.
        resposta_base = (
            "Consulta processada diretamente via contexto textual (modo forçado pelo seletor):\n"
            + "\n".join(
                f"• {fonte.trecho}" for fonte in estruturado.fontes if fonte.trecho
            )
        )
        modo_efetivo: ModoResposta = "sem_rag" if modo == "sem_rag" else "com_rag"
        if simular_atraso:
            time.sleep(0.55 if modo_efetivo == "sem_rag" else 0.3)
        latencia_ms = round((time.perf_counter() - inicio) * 1000, 1)
        return RespostaAssistente(
            resposta=resposta_base,
            modo=modo_efetivo,
            fontes=estruturado.fontes,
            tokens_entrada=5120 if modo_efetivo == "sem_rag" else 410,
            tokens_saida=78,
            latencia_ms=max(latencia_ms, 1480.0 if modo_efetivo == "sem_rag" else 520.0),
            sem_evidencia=False,
        )

    # 3) Cenário sem evidência documental (ex.: bolsas internacionais ou assunto fora do escopo)
    if not chunks_selecionados:
        modo_efetivo = "sem_rag" if modo == "sem_rag" else "com_rag"
        if simular_atraso:
            time.sleep(0.45 if modo_efetivo == "sem_rag" else 0.3)
        latencia_ms = round((time.perf_counter() - inicio) * 1000, 1)
        return RespostaAssistente(
            resposta=(
                "Não encontrei evidências suficientes nos documentos institucionais indexados "
                "(PPC, ementas, calendário acadêmico, horários e contatos públicos) para responder "
                "com segurança a essa pergunta.\n\n"
                "Recomendo verificar diretamente nos canais oficiais do campus ou junto à coordenação do curso."
            ),
            modo=modo_efetivo,
            fontes=[],
            tokens_entrada=6420 if modo_efetivo == "sem_rag" else 390,
            tokens_saida=54,
            latencia_ms=max(latencia_ms, 1620.0 if modo_efetivo == "sem_rag" else 480.0),
            sem_evidencia=True,
        )

    # 4) Resposta documental diferenciando métricas entre Com RAG e Sem RAG
    modo_efetivo = "sem_rag" if modo == "sem_rag" else "com_rag"
    if simular_atraso:
        time.sleep(0.6 if modo_efetivo == "sem_rag" else 0.35)

    if modo_efetivo == "sem_rag":
        fontes = [
            FonteReferencia(
                documento=chunks_selecionados[0].documento,
                pagina=None,
                categoria=chunks_selecionados[0].categoria,
                trecho=(
                    "Documento enviado integralmente na janela de contexto (cenário Sem RAG), "
                    "sem filtragem prévia de trechos por TF-IDF."
                ),
            )
        ]
        tokens_entrada = 7480
        tokens_saida = 112
        latencia_base = 1890.0
    else:
        scores = (0.89, 0.74, 0.68)
        fontes = [
            FonteReferencia.de_chunk(chunk, score=scores[idx % len(scores)])
            for idx, chunk in enumerate(chunks_selecionados)
        ]
        tokens_entrada = 540
        tokens_saida = 98
        latencia_base = 610.0

    latencia_ms = round((time.perf_counter() - inicio) * 1000, 1)
    return RespostaAssistente(
        resposta=resposta_base,
        modo=modo_efetivo,
        fontes=fontes,
        tokens_entrada=tokens_entrada,
        tokens_saida=tokens_saida,
        latencia_ms=max(latencia_ms, latencia_base),
        sem_evidencia=False,
    )


def _rag_llm_disponivel() -> bool:
    """Verifica se a camada real de LLM/RAG está instalada e com GEMINI_API_KEY configurada."""
    if responder_rag is None:
        return False
    if load_dotenv is not None:
        load_dotenv()
    return bool(os.getenv("GEMINI_API_KEY"))


def _recuperar_chunks_provisorio(pergunta: str) -> list[ChunkRecuperado]:
    """Recuperação simples sobre MOCK_CHUNKS enquanto a branch de retrieval real não entra."""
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


def responder_pergunta(
    pergunta: str,
    modo: ModoSelecionado = "auto",
) -> RespostaAssistente:
    """Ponto único de entrada chamado pela rota ``POST /api/chat``.

    Quando ``GEMINI_API_KEY`` está configurada, utiliza a integração real em
    ``rag_integration.responder_rag``. Caso contrário, mantém o fallback
    para ``responder_mock``.
    """
    if _rag_llm_disponivel() and responder_rag is not None:
        modo_efetivo: ModoResposta = "sem_rag" if modo == "sem_rag" else "com_rag"
        chunks = _recuperar_chunks_provisorio(pergunta) if modo_efetivo == "com_rag" else []
        return responder_rag(
            pergunta=pergunta,
            chunks_recuperados=chunks,
            modo=modo_efetivo,
        )

    return responder_mock(pergunta=pergunta, modo=modo)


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

    def do_GET(self) -> None:
        rota = urlparse(self.path).path

        if rota in ("/", "/index.html"):
            self._enviar_arquivo(WEB_DIR / "index.html", "text/html; charset=utf-8")
            return

        if rota == "/api/sugestoes":
            self._enviar_json(HTTPStatus.OK, {"sugestoes": SUGESTOES_PERGUNTAS})
            return

        if rota == "/api/health":
            backend = "rag_llm" if _rag_llm_disponivel() else "mock"
            self._enviar_json(HTTPStatus.OK, {"status": "ok", "backend": backend})
            return

        if rota.startswith("/static/"):
            nome_arquivo = rota.removeprefix("/static/")
            alvo = (WEB_DIR / nome_arquivo).resolve()
            if WEB_DIR.resolve() not in alvo.parents:
                self._enviar_json(HTTPStatus.FORBIDDEN, {"erro": "Acesso negado."})
                return

            tipos = {
                ".css": "text/css; charset=utf-8",
                ".js": "application/javascript; charset=utf-8",
                ".svg": "image/svg+xml",
            }
            content_type = tipos.get(alvo.suffix.lower())
            if not content_type:
                self._enviar_json(HTTPStatus.NOT_FOUND, {"erro": "Arquivo não suportado."})
                return

            self._enviar_arquivo(alvo, content_type)
            return

        self._enviar_json(HTTPStatus.NOT_FOUND, {"erro": "Rota não encontrada."})

    def do_POST(self) -> None:
        rota = urlparse(self.path).path
        if rota != "/api/chat":
            self._enviar_json(HTTPStatus.NOT_FOUND, {"erro": "Rota não encontrada."})
            return

        try:
            tamanho = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._enviar_json(HTTPStatus.BAD_REQUEST, {"erro": "Cabeçalho Content-Length inválido."})
            return

        if tamanho <= 0 or tamanho > 64_000:
            self._enviar_json(HTTPStatus.BAD_REQUEST, {"erro": "Corpo da requisição vazio ou grande demais."})
            return

        try:
            bruto = self.rfile.read(tamanho).decode("utf-8")
            dados = json.loads(bruto)
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._enviar_json(HTTPStatus.BAD_REQUEST, {"erro": "JSON inválido no corpo da requisição."})
            return

        if not isinstance(dados, dict):
            self._enviar_json(HTTPStatus.BAD_REQUEST, {"erro": "O corpo da requisição deve ser um objeto JSON."})
            return

        pergunta = dados.get("pergunta")
        modo = dados.get("modo", "auto")

        if not isinstance(pergunta, str) or not pergunta.strip():
            self._enviar_json(HTTPStatus.BAD_REQUEST, {"erro": "Informe uma pergunta válida."})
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
