"""Módulo de pré-processamento textual, chunking e preservação de metadados do ChatJP."""

from __future__ import annotations

from preprocessing.chunking import (
    OVERLAP_PADRAO,
    TAMANHO_CHUNK_PADRAO,
    TAMANHO_MINIMO_PADRAO,
    dividir_em_chunks,
)
from preprocessing.limpeza import detectar_linhas_repetidas, limpar_texto
from preprocessing.metadados import (
    construir_chunk_documental,
    gerar_chunk_id,
    inferir_categoria,
    inferir_curso,
)
from preprocessing.pipeline import (
    carregar_chunks,
    executar_pipeline,
    processar_paginas_para_chunks,
)

__all__ = [
    "TAMANHO_CHUNK_PADRAO",
    "OVERLAP_PADRAO",
    "TAMANHO_MINIMO_PADRAO",
    "limpar_texto",
    "detectar_linhas_repetidas",
    "inferir_categoria",
    "inferir_curso",
    "gerar_chunk_id",
    "construir_chunk_documental",
    "dividir_em_chunks",
    "processar_paginas_para_chunks",
    "carregar_chunks",
    "executar_pipeline",
]
