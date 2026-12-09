"""Pré-processamento lexical para indexação e consulta TF-IDF em português."""

from __future__ import annotations

import re
import unicodedata

STOPWORDS_PT: frozenset[str] = frozenset(
    {
        "a", "o", "as", "os", "de", "da", "do", "das", "dos", "e", "em", "no", "na",
        "nos", "nas", "um", "uma", "uns", "umas", "para", "pra", "por", "com", "que",
        "qual", "quais", "quando", "como", "onde", "quem", "se", "ao", "aos", "ou",
        "sao", "eh", "foi", "ser", "tem", "ter", "ha", "mais", "menos", "sobre",
        "entre", "seu", "sua", "seus", "suas", "este", "esta", "esse", "essa", "isso",
        "isto", "pelo", "pela", "pelos", "pelas", "num", "numa", "ate", "sem", "sob",
    }
)

_SUFIXOS_PT: tuple[str, ...] = (
    "amentos", "imentos", "amento", "imento",
    "acoes", "icoes", "acao", "icao",
    "idades", "idade", "aveis", "avel", "iveis", "ivel",
    "encias", "encia", "ancias", "ancia",
    "mente", "arias", "arios", "aria", "ario",
    "es", "s",
)


def normalizar_texto(texto: str) -> str:
    """Converte para minúsculas, remove acentos e colapsa espaços."""
    sem_acento = "".join(
        ch
        for ch in unicodedata.normalize("NFD", texto.lower())
        if unicodedata.category(ch) != "Mn"
    )
    return " ".join(sem_acento.split())


def _reduzir_radical(token: str) -> str:
    """Redução leve de plural e sufixos comuns em português."""
    if len(token) <= 4 or token.isdigit():
        return token
    for sufixo in _SUFIXOS_PT:
        if token.endswith(sufixo) and len(token) - len(sufixo) >= 4:
            return token[: -len(sufixo)]
    return token


def tokenizar(texto: str, incluir_bigramas: bool = True) -> list[str]:
    """Extrai unigramas normalizados e bigramas de termos relevantes."""
    texto_norm = normalizar_texto(texto)
    unigramas = [
        _reduzir_radical(tok)
        for tok in re.findall(r"[a-z0-9]+", texto_norm)
        if len(tok) > 1 and tok not in STOPWORDS_PT
    ]
    if not incluir_bigramas or len(unigramas) < 2:
        return unigramas

    bigramas = [
        f"{unigramas[i]}_{unigramas[i + 1]}"
        for i in range(len(unigramas) - 1)
    ]
    return unigramas + bigramas