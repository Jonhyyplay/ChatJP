"""Motor de indexação e busca vetorial TF-IDF + Similaridade de Cosseno."""

from __future__ import annotations

import json
import math
import re
from collections import Counter, defaultdict
from pathlib import Path

from contracts import ChunkDocumental, ChunkRecuperado
from .texto import normalizar_texto, tokenizar

PESO_BIGRAMA = 0.5
FATOR_PISO_NORMA = 3.5


def _nome_documento_limpo(documento: str) -> str:
    """Remove extensão para o nome do arquivo não injetar o token 'pdf' em todo chunk."""
    return re.sub(r"\.(pdf|json|txt)$", "", documento, flags=re.IGNORECASE)


def _preparar_metadados(chunk: ChunkDocumental) -> str:
    """Expande siglas de cursos nos nomes dos arquivos e reforça metadados do chunk."""
    nome_limpo = _nome_documento_limpo(chunk.documento)
    tokens_nome = set(re.findall(r"[a-z0-9]+", normalizar_texto(nome_limpo)))

    expansoes: list[str] = []
    if "cc" in tokens_nome or ("c" in tokens_nome and "computacao" in tokens_nome):
        expansoes.append("ciencia computacao")
    if "ee" in tokens_nome:
        expansoes.append("engenharia eletrica")
    if "sub" in tokens_nome:
        expansoes.append("tecnico subsequente")
    if "int" in tokens_nome:
        expansoes.append("tecnico integrado")
    if "ppc" in tokens_nome:
        expansoes.append("projeto pedagogico curso")
    if "tarde" in tokens_nome and "noite" in tokens_nome:
        expansoes.append("grade horaria horario aulas disciplinas turno")
    if "matriz" in tokens_nome:
        expansoes.append("matriz curricular disciplinas periodo carga horaria total")

    bloco_doc = " ".join([nome_limpo, *expansoes]).strip()
    return f"{bloco_doc} {bloco_doc} {chunk.categoria}"


class IndiceTFIDF:
    """Índice vetorial TF-IDF com normalização L2 e busca por similaridade de cosseno."""

    def __init__(self, chunks: list[ChunkDocumental]) -> None:
        self.chunks: list[ChunkDocumental] = list(chunks)
        self._idf: dict[str, float] = {}
        self._idf_desconhecido: float = 1.0
        self._categorias_norm: list[str] = [normalizar_texto(c.categoria) for c in self.chunks]
        self._invertido: dict[str, list[tuple[int, float]]] = defaultdict(list)
        self._indexar()

    @classmethod
    def de_arquivo_json(cls, caminho: str | Path) -> IndiceTFIDF:
        caminho_path = Path(caminho)
        dados = json.loads(caminho_path.read_text(encoding="utf-8"))
        chunks = [ChunkDocumental.from_dict(item) for item in dados]
        return cls(chunks)

    def _indexar(self) -> None:
        total_docs = len(self.chunks)
        if total_docs == 0:
            return

        df: Counter[str] = Counter()
        contagens_por_doc: list[Counter[str]] = []

        for chunk in self.chunks:
            texto_indexavel = f"{_preparar_metadados(chunk)} {chunk.texto}"
            contagem = Counter(tokenizar(texto_indexavel))
            contagens_por_doc.append(contagem)
            for termo in contagem:
                df[termo] += 1

        self._idf = {
            termo: math.log((total_docs + 1) / (freq + 1)) + 1.0
            for termo, freq in df.items()
        }
        # IDF de um termo que nunca apareceu (df = 0): o maior possível
        self._idf_desconhecido = math.log(total_docs + 1) + 1.0

        # Piso proporcional à escala IDF da coleção para evitar que capas/fragmentos
        # curtíssimos superem páginas densas de conteúdo na normalização L2.
        idf_referencia = math.log((total_docs + 1) / 2.0) + 1.0
        piso_norma = FATOR_PISO_NORMA * idf_referencia

        for doc_idx, contagem in enumerate(contagens_por_doc):
            if not contagem:
                continue
            pesos = {
                termo: (
                    (PESO_BIGRAMA if "_" in termo else 1.0)
                    * (1.0 + math.log(freq))
                    * self._idf[termo]
                )
                for termo, freq in contagem.items()
            }
            norma_calculada = math.sqrt(sum(p * p for p in pesos.values()))
            norma = max(norma_calculada, piso_norma) or 1.0
            for termo, peso in pesos.items():
                self._invertido[termo].append((doc_idx, peso / norma))

    def buscar(
        self,
        pergunta: str,
        top_k: int = 5,
        score_minimo: float = 0.0,
        categoria: str | None = None,
    ) -> list[ChunkRecuperado]:
        """Retorna os top_k chunks ordenados por similaridade de cosseno decrescente."""
        if not self.chunks or top_k <= 0:
            return []

        contagem_q = Counter(tokenizar(pergunta))
        if not contagem_q:
            return []

        pesos_q: dict[str, float] = {}
        for termo, freq in contagem_q.items():
            if termo in self._idf:
                fator_tipo = PESO_BIGRAMA if "_" in termo else 1.0
                pesos_q[termo] = fator_tipo * (1.0 + math.log(freq)) * self._idf[termo]
            elif "_" not in termo:
                # Unigrama fora do vocabulário: não casa com nenhum chunk, mas
                # entra na norma da consulta. Assim, perguntas cheias de termos
                # inexistentes na base recebem score menor (ajuda a detectar
                # perguntas fora da base). Bigramas desconhecidos não penalizam.
                pesos_q[termo] = (1.0 + math.log(freq)) * self._idf_desconhecido

        if not any(t in self._invertido for t in pesos_q):
            return []

        norma_q = math.sqrt(sum(p * p for p in pesos_q.values())) or 1.0
        scores: dict[int, float] = defaultdict(float)

        for termo, peso in pesos_q.items():
            lista = self._invertido.get(termo)
            if not lista:
                continue
            peso_norm_q = peso / norma_q
            for doc_idx, peso_norm_doc in lista:
                scores[doc_idx] += peso_norm_q * peso_norm_doc

        categoria_norm = normalizar_texto(categoria) if categoria else None
        resultados: list[ChunkRecuperado] = []

        for doc_idx, score in sorted(scores.items(), key=lambda item: item[1], reverse=True):
            if score < score_minimo:
                continue
            if categoria_norm and self._categorias_norm[doc_idx] != categoria_norm:
                continue
            resultados.append(
                ChunkRecuperado(chunk=self.chunks[doc_idx], score=round(min(score, 1.0), 4))
            )
            if len(resultados) >= top_k:
                break

        return resultados


_CACHE_INDICE_UTIL: tuple[int, int, tuple[str, ...], IndiceTFIDF] | None = None


def recuperar_chunks(
    pergunta: str,
    chunks: list[ChunkDocumental],
    top_k: int = 5,
    score_minimo: float = 0.0,
    categoria: str | None = None,
) -> list[ChunkRecuperado]:
    """Função utilitária sobre uma lista de ChunkDocumental com cache de índice."""
    global _CACHE_INDICE_UTIL

    assinatura = (chunks[0].id, chunks[-1].id) if chunks else ()
    chave = (id(chunks), len(chunks), assinatura)

    if _CACHE_INDICE_UTIL is not None and _CACHE_INDICE_UTIL[:3] == chave:
        indice = _CACHE_INDICE_UTIL[3]
    else:
        indice = IndiceTFIDF(chunks)
        _CACHE_INDICE_UTIL = (chave[0], chave[1], chave[2], indice)

    return indice.buscar(
        pergunta=pergunta,
        top_k=top_k,
        score_minimo=score_minimo,
        categoria=categoria,
    )