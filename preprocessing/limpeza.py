"""Rotinas de limpeza e normalização textual para páginas extraídas de PDFs."""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from typing import Iterable

_CONTROLE_INVISIVEL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u200b-\u200f\ufeff\ufffd]")
_HIFEN_QUEBRA_LINHA = re.compile(r"([A-Za-zÀ-ÿ])-\s*\n\s*([a-zà-ÿ])")
_PAGINACAO_ISOLADA = re.compile(
    r"^\s*(?:p[aá]gina\s+\d+(?:\s+de\s+\d+)?|p[aá]g\.?\s*\d+|\d{1,4})\s*$",
    flags=re.IGNORECASE,
)
_ESPACOS_HORIZONTAIS = re.compile(r"[ \t\u00a0]+")
_MULTIPLAS_QUEBRAS = re.compile(r"\n{3,}")
_PONTILHADO_SUMARIO = re.compile(r"\.{5,}")


def detectar_linhas_repetidas(
    textos_paginas: Iterable[str],
    *,
    proporcao_minima: float = 0.30,
    ocorrencias_minimas: int = 3,
) -> set[str]:
    """Detecta cabeçalhos e rodapés repetidos nas extremidades das páginas de um documento."""
    paginas = [t for t in textos_paginas if t and t.strip()]
    total = len(paginas)
    if total < ocorrencias_minimas:
        return set()

    contagem: Counter[str] = Counter()
    for texto in paginas:
        linhas = [ln.strip() for ln in texto.splitlines() if ln.strip()]
        if not linhas:
            continue
        candidatas = set(linhas[:2] + linhas[-2:])
        for linha in candidatas:
            if len(linha) <= 140:
                contagem[linha] += 1

    limite = max(ocorrencias_minimas, int(total * proporcao_minima))
    return {linha for linha, qtd in contagem.items() if qtd >= limite}


def limpar_texto(
    texto: str,
    *,
    linhas_ruido: set[str] | None = None,
) -> str:
    """Limpa ruídos comuns de extração de PDF preservando a estrutura de parágrafos."""
    if not texto:
        return ""

    # 1. Normalização Unicode e remoção de caracteres de controle invisíveis
    limpo = unicodedata.normalize("NFC", texto)
    limpo = limpo.replace("\r\n", "\n").replace("\r", "\n")
    limpo = _CONTROLE_INVISIVEL.sub("", limpo)

    # 2. Remove cabeçalhos/rodapés repetidos e numeração isolada nas bordas
    ruido = linhas_ruido or set()
    linhas_filtradas: list[str] = []
    linhas_brutas = limpo.split("\n")
    total_linhas = len(linhas_brutas)

    for idx, linha in enumerate(linhas_brutas):
        stripada = linha.strip()
        if stripada and stripada in ruido:
            continue
        eh_borda = idx < 2 or idx >= total_linhas - 2
        if eh_borda and stripada and _PAGINACAO_ISOLADA.match(stripada):
            continue
        linhas_filtradas.append(linha)

    limpo = "\n".join(linhas_filtradas)

    # 3. Reúne palavras hifenizadas quebradas no fim da linha
    limpo = _HIFEN_QUEBRA_LINHA.sub(r"\1\2", limpo)

    # 4. Compacta sequências longas de pontos (ex.: sumários) e espaços excessivos
    limpo = _PONTILHADO_SUMARIO.sub(" ... ", limpo)
    linhas_norm = [_ESPACOS_HORIZONTAIS.sub(" ", ln).strip() for ln in limpo.split("\n")]
    limpo = "\n".join(linhas_norm)
    limpo = _MULTIPLAS_QUEBRAS.sub("\n\n", limpo)

    return limpo.strip()
