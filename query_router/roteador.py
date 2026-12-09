"""Roteador: decide o caminho de cada pergunta e devolve a resposta.

Fluxo:
    pergunta
       │
       ▼
    classificar_intencao()  ──►  calendario / horario / contato / rag
       │
       ├── calendario ──► data / semana / evento ──► calendario.json         (sem LLM)
       ├── horario    ──► dia / turma / turno / disciplina / hora ──► horarios.json (sem LLM)
       ├── contato    ──► setor ou docente ──► contatos.json                 (sem LLM)
       └── rag        ──► função de RAG (busca nos documentos + LLM)

Para o resto do sistema, use `RoteadorConsultas.consultar(pergunta)`, que devolve
o `ResultadoConsultaEstruturada` definido em contracts.py.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Callable

from query_router.consultas import BaseEstruturada, RespostaConsulta
from query_router.datas import (
    DataInterpretada,
    interpretar_data,
    interpretar_semana,
    interpretar_turno,
)
from query_router.intencoes import CALENDARIO, CONTATO, HORARIO, RAG, classificar_intencao
from query_router.normalizacao import contem_termo, normalizar

ROTA_ESTRUTURADA = "estruturada"
ROTA_RAG = "rag"

# Nome das rotas no contracts.py (RotaConsulta)
ROTA_CONTRATO = {CALENDARIO: "calendario", HORARIO: "horarios", CONTATO: "contatos", RAG: "rag"}


@dataclass
class RespostaRoteada:
    """Tudo o que o roteador decidiu sobre uma pergunta."""

    pergunta: str
    intencao: str  # calendario | horario | contato | rag
    rota: str  # estruturada | rag
    confianca: float
    resposta: str | None  # None quando a pergunta foi para o RAG sem função de RAG
    fontes: list[dict] = field(default_factory=list)  # {"documento", "pagina", "categoria"}
    dados: list[dict] = field(default_factory=list)
    data_referencia: str | None = None  # data interpretada (AAAA-MM-DD)
    expressao_data: str | None = None  # trecho que gerou a data ("amanha")
    turno: str | None = None
    turma: str | None = None
    pedido_esclarecimento: str | None = None
    termos_encontrados: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)

    def para_contrato(self):
        """Converte para `contracts.ResultadoConsultaEstruturada` (usado pelo web_app)."""
        from contracts import FonteReferencia, ResultadoConsultaEstruturada

        rota = ROTA_CONTRATO[self.intencao]
        if self.pedido_esclarecimento:
            rota = "esclarecimento"
        elif self.intencao == CALENDARIO and self.dados and "dia_letivo" in self.dados[0] and any(
            f["categoria"] == "horarios" for f in self.fontes
        ):
            rota = "misto"  # calendário + grade na mesma resposta
        return ResultadoConsultaEstruturada(
            rota=rota,
            intencao=self.intencao,
            data_resolvida=date.fromisoformat(self.data_referencia) if self.data_referencia else None,
            turma_resolvida=self.turma,
            turno_resolvido=self.turno,
            dados_encontrados=self.dados,
            pedido_esclarecimento=self.pedido_esclarecimento,
            fontes=[
                FonteReferencia(documento=f["documento"], pagina=f["pagina"], categoria=f["categoria"])
                for f in self.fontes
            ],
        )


class RoteadorConsultas:
    """Ponto de entrada do módulo. Uso:

        roteador = RoteadorConsultas()
        resultado = roteador.responder("Vai ter aula amanhã?")
        print(resultado.resposta)
    """

    def __init__(
        self,
        base: BaseEstruturada | None = None,
        funcao_rag: Callable[[str], str] | None = None,
        pasta_dados: Path | str | None = None,
    ) -> None:
        if base is None:
            base = BaseEstruturada(pasta_dados) if pasta_dados else BaseEstruturada()
        self.base = base
        # Função do Integrante 04: recebe a pergunta e devolve a resposta do RAG.
        self.funcao_rag = funcao_rag

    def consultar(self, pergunta: str, agora: datetime | None = None):
        """Atalho para o web_app: devolve `contracts.ResultadoConsultaEstruturada`."""
        return self.responder(pergunta, agora=agora).para_contrato()

    def responder(
        self,
        pergunta: str,
        hoje: date | None = None,
        agora: datetime | None = None,
    ) -> RespostaRoteada:
        """Responde a pergunta. `hoje`/`agora` podem ser fixados nos testes."""
        if agora is None:
            agora = datetime.combine(hoje, datetime.min.time()) if hoje else datetime.now()
        hoje = agora.date()
        intencao = classificar_intencao(pergunta)
        data = interpretar_data(pergunta, hoje)
        turno = interpretar_turno(pergunta)

        resultado = RespostaRoteada(
            pergunta=pergunta,
            intencao=intencao.intencao,
            rota=ROTA_RAG if intencao.intencao == RAG else ROTA_ESTRUTURADA,
            confianca=intencao.confianca,
            resposta=None,
            data_referencia=data.data.isoformat() if data else None,
            expressao_data=data.expressao if data else None,
            turno=turno,
            termos_encontrados=intencao.termos_encontrados,
        )

        # Pergunta sem palavra-chave forte, mas que cita uma turma E um dia/turno
        # ("disciplinas na segunda-feira para o 7º período") é pergunta de horário.
        if intencao.intencao == RAG and intencao.confianca == 0.0 and (data or turno):
            if self.base.turma_citada(pergunta)[1] is not None:
                resultado.intencao, resultado.rota = HORARIO, ROTA_ESTRUTURADA
                resultado.termos_encontrados = ["turma + dia"]

        if resultado.intencao == RAG:
            if self.funcao_rag is not None:
                resultado.resposta = self.funcao_rag(pergunta)
            return resultado

        consulta = self._consultar(resultado.intencao, pergunta, data, turno, agora)
        resultado.resposta = consulta.texto
        resultado.fontes = consulta.fontes
        resultado.dados = consulta.dados
        resultado.turma = consulta.turma
        resultado.pedido_esclarecimento = consulta.pedido_esclarecimento
        return resultado

    def _consultar(
        self,
        intencao: str,
        pergunta: str,
        data: DataInterpretada | None,
        turno: str | None,
        agora: datetime,
    ) -> RespostaConsulta:
        """Escolhe qual consulta estruturada responde melhor à pergunta."""
        base = self.base
        hoje = agora.date()
        texto = normalizar(pergunta)
        dia = data.data if data else hoje  # sem data na pergunta, vale "hoje"
        semana = None if data else interpretar_semana(pergunta, hoje)

        if intencao == CONTATO:
            return base.consultar_contato(pergunta)

        if intencao == CALENDARIO:
            if semana:  # "Quais dias tem aula essa semana?"
                return base.consultar_periodo(semana[0], semana[1], hoje)
            pergunta_de_evento = any(
                contem_termo(texto, t) for t in ("quando", "quais", "qual", "proximo", "proxima", "datas", "data", "em que")
            )
            pergunta_sim_nao = any(
                contem_termo(texto, t) for t in ("tem aula", "vai ter aula", "tera aula", "havera aula", "dia letivo")
            )
            if data is None and pergunta_de_evento and not pergunta_sim_nao:
                # "Quando é o recesso?" / "Quais os feriados?"
                return base.consultar_eventos(pergunta, hoje)
            return base.consultar_calendario(dia, hoje, pergunta)

        # intencao == HORARIO
        turma, _ = base.turma_citada(pergunta)
        disciplina = base.disciplina_citada(pergunta)
        docente = base.docente_citado(pergunta)
        if any(contem_termo(texto, t) for t in ("turno", "turnos", "funcionam")) and data is None:
            return base.consultar_turnos(pergunta)  # "Em quais turnos funcionam os cursos?"
        if not (turma or disciplina or docente) and base.buscar_setores(pergunta):
            # "Qual o horário da biblioteca?" é horário de funcionamento de setor
            return base.consultar_contato(pergunta)
        if contem_termo(texto, "proxima aula"):
            return base.consultar_agora_ou_proxima(agora, so_proxima=True, pergunta=pergunta)
        if contem_termo(texto, "agora"):
            return base.consultar_agora_ou_proxima(agora, so_proxima=False, pergunta=pergunta)
        if semana:  # "Quais aulas tenho semana que vem?"
            return base.consultar_periodo(semana[0], semana[1], hoje, turma=turma, listar_aulas=True)
        if data is None and disciplina:  # "Quem dá aula de Algoritmos?"
            return base.consultar_disciplina(disciplina)
        if data is None and docente:  # "Quais aulas o professor Emmanuel dá?"
            return base.consultar_docente(docente)
        if data is None and turma and not turno:  # "Quais aulas o 1º período tem?"
            return base.consultar_grade_turma(turma)
        return base.consultar_horario(dia, turno, hoje, pergunta, disciplina)
