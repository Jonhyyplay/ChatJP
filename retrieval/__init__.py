"""Módulo de recuperação de informação (TF-IDF + Similaridade de Cosseno) do ChatJP."""

from .indexador import IndiceTFIDF, recuperar_chunks
from .texto import normalizar_texto, tokenizar

__all__ = [
    "IndiceTFIDF",
    "normalizar_texto",
    "recuperar_chunks",
    "tokenizar",
]