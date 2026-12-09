"""Motor de indexação e busca vetorial TF-IDF + Similaridade de Cosseno."""

from __future__ import annotations

import json
import math
from collections import Counter, defaultdict
from pathlib import Path

from contracts import ChunkDocumental, ChunkRecuperado
from .texto import normalizar_texto, tokenizar


class IndiceTFIDF:
    """Índice vetorial TF-IDF com normalização L2 e busca por similaridade de cosseno."""

    def __init__(self, chunks: list[ChunkDocumental]) -> None:
        self.chunks: list[ChunkDocumental] = list(chunks)
        self._idf: dict[str, float] = {}
        self._invertido: dict[str, list[tuple[int, float]]] = defaultdict(list)
        self._indexar()

    @classmethod
    def de_arquivo_json(cls, caminho: str | Path) -> IndiceTFIDF:
        """Carrega chunks de um arquivo JSON e constrói o índice."""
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
            # Dá leve reforço ao nome do documento e categoria além do conteúdo
            texto_indexavel = f"{chunk.documento} {chunk.categoria} {chunk.texto}"
            tokens = tokenizar(texto_indexavel)
            contagem = Counter(tokens)
            contagens_por_doc.append(contagem)
            for termo in contagem:
                df[termo] += 1

        self._idf = {
            termo: math.log((total_docs + 1) / (freq + 1)) + 1.0
            for termo, freq in df.items()
        }

        for doc_idx, contagem in enumerate(contagens_por_doc):
            if not contagem:
                continue
            pesos = {
                termo: (1.0 + math.log(freq)) * self._idf[termo]
                for termo, freq in contagem.items()
            }
            norma = math.sqrt(sum(peso * peso for peso in pesos.values())) or 1.0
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
            peso_norm_q = peso / norma_q
            for doc_idx, peso_norm_doc in self._invertido[termo]:
                scores[doc_idx] += peso_norm_q * peso_norm_doc

        categoria_norm = normalizar_texto(categoria) if categoria else None
        resultados: list[ChunkRecuperado] = []

        for doc_idx, score in sorted(scores.items(), key=lambda item: item[1], reverse=True):
            if score <= 0.0 or score < score_minimo:
                continue
            chunk = self.chunks[doc_idx]
            if categoria_norm and normalizar_texto(chunk.categoria) != categoria_norm:
                continue
            resultados.append(
                ChunkRecuperado(chunk=chunk, score=round(min(score, 1.0), 4))
            )
            if len(resultados) >= top_k:
                break

        return resultados


def recuperar_chunks(
    pergunta: str,
    chunks: list[ChunkDocumental],
    top_k: int = 5,
    score_minimo: float = 0.0,
    categoria: str | None = None,
) -> list[ChunkRecuperado]:
    """Função utilitária direta sobre uma lista de ChunkDocumental."""
    return IndiceTFIDF(chunks).buscar(
        pergunta=pergunta,
        top_k=top_k,
        score_minimo=score_minimo,
        categoria=categoria,
    )