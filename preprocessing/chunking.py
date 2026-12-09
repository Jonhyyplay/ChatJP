"""Divisão de textos em chunks com overlap e respeito a fronteiras semânticas."""

from __future__ import annotations

import re

TAMANHO_CHUNK_PADRAO = 800
OVERLAP_PADRAO = 150
TAMANHO_MINIMO_PADRAO = 80

_FIM_SENTENCA = re.compile(r"(?<=[.!?])\s+")


def _encontrar_ponto_corte(texto: str, inicio: int, limite: int) -> int:
    """Escolhe o melhor ponto de corte até `limite` preservando parágrafos, frases e palavras."""
    if limite >= len(texto):
        return len(texto)

    janela = texto[inicio:limite]
    minimo_util = max(1, int(len(janela) * 0.45))

    # 1. Prioriza quebra de parágrafo (\n\n)
    pos = janela.rfind("\n\n")
    if pos >= minimo_util:
        return inicio + pos + 2

    # 2. Prioriza fim de sentença (. ! ?)
    melhor_sentenca = -1
    for match in _FIM_SENTENCA.finditer(janela):
        if match.end() >= minimo_util:
            melhor_sentenca = match.end()
    if melhor_sentenca != -1:
        return inicio + melhor_sentenca

    # 3. Prioriza quebra de linha simples (\n)
    pos = janela.rfind("\n")
    if pos >= minimo_util:
        return inicio + pos + 1

    # 4. Prioriza fronteira de palavra (espaço)
    pos = janela.rfind(" ")
    if pos >= minimo_util:
        return inicio + pos + 1

    # 5. Fallback: corta no limite exato (evita loop infinito em tokens gigantes)
    return limite


def _calcular_proximo_inicio(texto: str, inicio_atual: int, fim_atual: int, overlap: int) -> int:
    """Calcula o início do próximo chunk garantindo avanço e alinhamento em início de palavra."""
    if overlap <= 0 or fim_atual >= len(texto):
        return fim_atual

    alvo = max(inicio_atual + 1, fim_atual - overlap)
    # Alinha para não começar no meio de uma palavra
    if alvo > inicio_atual + 1 and alvo < fim_atual and not texto[alvo - 1].isspace():
        prox_espaco = texto.find(" ", alvo, fim_atual)
        if prox_espaco != -1 and prox_espaco + 1 < fim_atual:
            alvo = prox_espaco + 1

    # Garante progresso mínimo estrito
    if alvo <= inicio_atual:
        return fim_atual
    return alvo


def dividir_em_chunks(
    texto: str,
    *,
    tamanho_chunk: int = TAMANHO_CHUNK_PADRAO,
    overlap: int = OVERLAP_PADRAO,
    tamanho_minimo: int = TAMANHO_MINIMO_PADRAO,
) -> list[str]:
    """Divide `texto` em trechos de até `tamanho_chunk` caracteres com `overlap` entre adjacentes."""
    if tamanho_chunk <= 0:
        raise ValueError("tamanho_chunk deve ser maior que zero.")
    if overlap < 0 or overlap >= tamanho_chunk:
        raise ValueError("overlap deve ser >= 0 e estritamente menor que tamanho_chunk.")
    if tamanho_minimo < 0:
        raise ValueError("tamanho_minimo não pode ser negativo.")

    base = (texto or "").strip()
    if not base:
        return []

    if len(base) <= tamanho_chunk:
        return [base]

    chunks: list[str] = []
    inicio = 0
    comprimento = len(base)

    while inicio < comprimento:
        # Avança espaços iniciais
        while inicio < comprimento and base[inicio].isspace():
            inicio += 1
        if inicio >= comprimento:
            break

        limite = min(inicio + tamanho_chunk, comprimento)
        fim = _encontrar_ponto_corte(base, inicio, limite)
        trecho = base[inicio:fim].strip()

        if trecho:
            # Evita criar um último fragmento minúsculo isolado, absorvendo-o se couber com folga
            eh_ultimo = fim >= comprimento
            if (
                eh_ultimo
                and chunks
                and len(trecho) < tamanho_minimo
                and len(chunks[-1]) + 1 + len(trecho) <= int(tamanho_chunk * 1.25)
            ):
                # Evita duplicar texto que já veio pelo overlap
                if not chunks[-1].endswith(trecho):
                    chunks[-1] = f"{chunks[-1]}\n{trecho}".strip()
            elif not chunks or trecho != chunks[-1]:
                chunks.append(trecho)

        if fim >= comprimento:
            break

        inicio = _calcular_proximo_inicio(base, inicio, fim, overlap)

    return chunks
