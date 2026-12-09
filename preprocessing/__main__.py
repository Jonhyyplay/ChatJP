"""Interface de linha de comando para executar o pré-processamento e chunking."""

from __future__ import annotations

import argparse
from pathlib import Path

from preprocessing.chunking import (
    OVERLAP_PADRAO,
    TAMANHO_CHUNK_PADRAO,
    TAMANHO_MINIMO_PADRAO,
)
from preprocessing.pipeline import (
    INPUT_PAGINAS_PADRAO,
    OUTPUT_CHUNKS_PADRAO,
    OUTPUT_STATS_PADRAO,
    executar_pipeline,
)


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="python -m preprocessing",
        description="Limpa páginas extraídas de PDFs, gera chunks com overlap e preserva metadados.",
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=INPUT_PAGINAS_PADRAO,
        help=f"Arquivo JSON de páginas extraídas (padrão: {INPUT_PAGINAS_PADRAO})",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=OUTPUT_CHUNKS_PADRAO,
        help=f"Arquivo JSON de saída dos chunks (padrão: {OUTPUT_CHUNKS_PADRAO})",
    )
    parser.add_argument(
        "--stats",
        type=Path,
        default=OUTPUT_STATS_PADRAO,
        help=f"Arquivo JSON de estatísticas (padrão: {OUTPUT_STATS_PADRAO})",
    )
    parser.add_argument(
        "--chunk-size",
        type=int,
        default=TAMANHO_CHUNK_PADRAO,
        help=f"Tamanho alvo de cada chunk em caracteres (padrão: {TAMANHO_CHUNK_PADRAO})",
    )
    parser.add_argument(
        "--overlap",
        type=int,
        default=OVERLAP_PADRAO,
        help=f"Sobreposição entre chunks consecutivos em caracteres (padrão: {OVERLAP_PADRAO})",
    )
    parser.add_argument(
        "--min-size",
        type=int,
        default=TAMANHO_MINIMO_PADRAO,
        help=f"Tamanho mínimo para evitar fragmentos finais muito curtos (padrão: {TAMANHO_MINIMO_PADRAO})",
    )
    args = parser.parse_args()

    chunks, stats = executar_pipeline(
        arquivo_entrada=args.input,
        arquivo_saida=args.output,
        arquivo_estatisticas=args.stats,
        tamanho_chunk=args.chunk_size,
        overlap=args.overlap,
        tamanho_minimo=args.min_size,
    )

    tams = stats["tamanho_caracteres"]
    print(f"[OK] Páginas processadas: {stats['total_paginas_entrada']} (vazias ignoradas: {stats['paginas_vazias_ignoradas']})")
    print(f"[OK] Chunks gerados:      {len(chunks)}")
    print(
        f"[OK] Tamanho (chars):     min={tams['minimo']} | mediana={tams['mediana']} | "
        f"média={tams['media']} | max={tams['maximo']}"
    )
    print(f"[OK] Categorias:          {stats['chunks_por_categoria']}")
    print(f"[OK] Saída salva em:      {args.output}")


if __name__ == "__main__":
    main()
