"""Pipeline de pré-processamento: limpa páginas extraídas, gera chunks e preserva metadados."""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from contracts import ChunkDocumental
from preprocessing.chunking import (
    OVERLAP_PADRAO,
    TAMANHO_CHUNK_PADRAO,
    TAMANHO_MINIMO_PADRAO,
    dividir_em_chunks,
)
from preprocessing.limpeza import detectar_linhas_repetidas, limpar_texto
from preprocessing.metadados import construir_chunk_documental, inferir_curso

BASE_DIR = Path(__file__).resolve().parent.parent
INPUT_PAGINAS_PADRAO = BASE_DIR / "data" / "processed" / "documentos_paginas.json"
OUTPUT_CHUNKS_PADRAO = BASE_DIR / "data" / "processed" / "chunks.json"
OUTPUT_STATS_PADRAO = BASE_DIR / "data" / "processed" / "chunks_estatisticas.json"


def processar_paginas_para_chunks(
    paginas: list[dict[str, Any]],
    *,
    tamanho_chunk: int = TAMANHO_CHUNK_PADRAO,
    overlap: int = OVERLAP_PADRAO,
    tamanho_minimo: int = TAMANHO_MINIMO_PADRAO,
) -> tuple[list[ChunkDocumental], dict[str, Any]]:
    """Executa limpeza textual, chunking com overlap e preservação de metadados em memória."""
    # Agrupa textos por documento para detectar cabeçalhos/rodapés repetidos
    textos_por_doc: dict[str, list[str]] = defaultdict(list)
    for item in paginas:
        chave = str(item.get("arquivo") or item.get("documento") or item.get("doc_id") or "")
        textos_por_doc[chave].append(str(item.get("texto") or ""))

    ruido_por_doc: dict[str, set[str]] = {
        chave: detectar_linhas_repetidas(textos)
        for chave, textos in textos_por_doc.items()
    }

    chunks: list[ChunkDocumental] = []
    paginas_vazias = 0
    chunks_por_documento: Counter[str] = Counter()
    chunks_por_categoria: Counter[str] = Counter()
    chunks_por_curso: Counter[str] = Counter()

    for item in paginas:
        arquivo = str(item.get("arquivo") or item.get("documento") or "desconhecido.pdf")
        doc_id = str(item.get("doc_id") or "")
        pagina_raw = item.get("pagina")
        pagina = int(pagina_raw) if pagina_raw is not None else None
        texto_bruto = str(item.get("texto") or "")

        texto_limpo = limpar_texto(texto_bruto, linhas_ruido=ruido_por_doc.get(arquivo))
        if not texto_limpo:
            paginas_vazias += 1
            continue

        trechos = dividir_em_chunks(
            texto_limpo,
            tamanho_chunk=tamanho_chunk,
            overlap=overlap,
            tamanho_minimo=tamanho_minimo,
        )
        if not trechos:
            paginas_vazias += 1
            continue

        curso = inferir_curso(arquivo)
        for idx, trecho in enumerate(trechos, start=1):
            chunk = construir_chunk_documental(
                doc_id=doc_id,
                arquivo=arquivo,
                pagina=pagina,
                indice_chunk=idx,
                texto=trecho,
            )
            chunks.append(chunk)
            chunks_por_documento[chunk.documento] += 1
            chunks_por_categoria[chunk.categoria] += 1
            chunks_por_curso[curso] += 1

    tamanhos = sorted(len(c.texto) for c in chunks)
    estatisticas: dict[str, Any] = {
        "parametros": {
            "tamanho_chunk": tamanho_chunk,
            "overlap": overlap,
            "tamanho_minimo": tamanho_minimo,
        },
        "total_paginas_entrada": len(paginas),
        "paginas_vazias_ignoradas": paginas_vazias,
        "total_chunks_gerados": len(chunks),
        "tamanho_caracteres": {
            "minimo": tamanhos[0] if tamanhos else 0,
            "mediana": tamanhos[len(tamanhos) // 2] if tamanhos else 0,
            "media": round(sum(tamanhos) / len(tamanhos), 1) if tamanhos else 0.0,
            "maximo": tamanhos[-1] if tamanhos else 0,
        },
        "chunks_por_documento": dict(sorted(chunks_por_documento.items())),
        "chunks_por_categoria": dict(sorted(chunks_por_categoria.items())),
        "chunks_por_curso": dict(sorted(chunks_por_curso.items())),
        "linhas_repetidas_removidas": {
            doc: sorted(linhas) for doc, linhas in sorted(ruido_por_doc.items()) if linhas
        },
    }
    return chunks, estatisticas


def carregar_chunks(caminho_chunks: Path = OUTPUT_CHUNKS_PADRAO) -> list[ChunkDocumental]:
    """Lê `chunks.json` e reconstrói instâncias válidas de `ChunkDocumental`."""
    dados = json.loads(caminho_chunks.read_text(encoding="utf-8"))
    return [ChunkDocumental.from_dict(item) for item in dados]


def executar_pipeline(
    arquivo_entrada: Path = INPUT_PAGINAS_PADRAO,
    arquivo_saida: Path = OUTPUT_CHUNKS_PADRAO,
    arquivo_estatisticas: Path | None = OUTPUT_STATS_PADRAO,
    *,
    tamanho_chunk: int = TAMANHO_CHUNK_PADRAO,
    overlap: int = OVERLAP_PADRAO,
    tamanho_minimo: int = TAMANHO_MINIMO_PADRAO,
) -> tuple[list[ChunkDocumental], dict[str, Any]]:
    """Lê `documentos_paginas.json`, gera os chunks limpos e persiste os JSONs de saída."""
    if not arquivo_entrada.is_file():
        raise FileNotFoundError(
            f"Arquivo de páginas extraídas não encontrado: {arquivo_entrada}"
        )

    paginas = json.loads(arquivo_entrada.read_text(encoding="utf-8"))
    chunks, stats = processar_paginas_para_chunks(
        paginas,
        tamanho_chunk=tamanho_chunk,
        overlap=overlap,
        tamanho_minimo=tamanho_minimo,
    )

    arquivo_saida.parent.mkdir(parents=True, exist_ok=True)
    arquivo_saida.write_text(
        json.dumps([c.to_dict() for c in chunks], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    if arquivo_estatisticas is not None:
        arquivo_estatisticas.parent.mkdir(parents=True, exist_ok=True)
        arquivo_estatisticas.write_text(
            json.dumps(stats, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    return chunks, stats
