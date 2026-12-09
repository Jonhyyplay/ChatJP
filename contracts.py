"""Contratos de dados compartilhados entre os módulos do Chatbot Acadêmico com RAG.

Define os tipos esperados na comunicação entre extração/chunking, indexação e
busca (TF-IDF + cosseno), roteamento e consultas estruturadas, camada de LLM
(ChatJP) e avaliação comparativa (com RAG vs. sem RAG).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Any, Literal

ModoResposta = Literal["com_rag", "sem_rag", "estruturado"]

RotaConsulta = Literal[
    "calendario",
    "horarios",
    "contatos",
    "misto",
    "rag",
    "esclarecimento",
]


@dataclass(slots=True)
class ChunkDocumental:
    """Trecho extraído de um documento institucional para indexação e RAG."""

    id: str
    documento: str
    pagina: int | None
    categoria: str
    texto: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ChunkDocumental:
        pagina = data.get("pagina")
        return cls(
            id=str(data["id"]),
            documento=str(data["documento"]),
            pagina=int(pagina) if pagina is not None else None,
            categoria=str(data["categoria"]),
            texto=str(data["texto"]),
        )


@dataclass(slots=True)
class ChunkRecuperado:
    """Chunk documental retornado pela recuperação com pontuação de similaridade."""

    chunk: ChunkDocumental
    score: float


@dataclass(slots=True)
class FonteReferencia:
    """Referência documental ou estruturada utilizada para fundamentar uma resposta."""

    documento: str
    pagina: int | None = None
    chunk_id: str | None = None
    categoria: str | None = None
    atualizado_em: str | None = None
    score: float | None = None
    trecho: str | None = None

    @classmethod
    def de_chunk(
        cls,
        chunk: ChunkDocumental,
        score: float | None = None,
        atualizado_em: str | None = None,
    ) -> FonteReferencia:
        return cls(
            documento=chunk.documento,
            pagina=chunk.pagina,
            chunk_id=chunk.id,
            categoria=chunk.categoria,
            atualizado_em=atualizado_em,
            score=score,
            trecho=chunk.texto,
        )


@dataclass(slots=True)
class ResultadoConsultaEstruturada:
    """Resultado do roteamento de intenção e eventual consulta em dados estruturados."""

    rota: RotaConsulta
    intencao: str
    data_resolvida: date | None = None
    turma_resolvida: str | None = None
    turno_resolvido: str | None = None
    dados_encontrados: list[dict[str, Any]] = field(default_factory=list)
    pedido_esclarecimento: str | None = None
    fontes: list[FonteReferencia] = field(default_factory=list)

    @property
    def precisa_esclarecimento(self) -> bool:
        return bool(self.pedido_esclarecimento) or self.rota == "esclarecimento"

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["data_resolvida"] = (
            self.data_resolvida.isoformat() if self.data_resolvida is not None else None
        )
        return payload


@dataclass(slots=True)
class RespostaAssistente:
    """Resposta unificada devolvida pelo assistente nos diferentes modos de execução."""

    resposta: str
    modo: ModoResposta
    fontes: list[FonteReferencia] = field(default_factory=list)
    tokens_entrada: int = 0
    tokens_saida: int = 0
    latencia_ms: float = 0.0
    sem_evidencia: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
