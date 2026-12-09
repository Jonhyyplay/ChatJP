"""Funções simples para padronizar o texto antes de analisar a pergunta.

Exemplo: "Vai ter AULA amanhã?" -> "vai ter aula amanha"
Assim "amanhã", "Amanha" e "AMANHÃ" viram a mesma coisa.
"""

import re
import unicodedata


def remover_acentos(texto: str) -> str:
    """Troca letras acentuadas pela versão sem acento (á -> a, ç -> c)."""
    decomposto = unicodedata.normalize("NFD", texto)
    return "".join(c for c in decomposto if unicodedata.category(c) != "Mn")


def normalizar(texto: str) -> str:
    """Deixa o texto em minúsculas, sem acentos e sem pontuação extra.

    Barras (/) e hífens (-) são mantidos porque aparecem em datas (15/12)
    e em palavras como "sexta-feira" e "e-mail".
    """
    texto = remover_acentos(texto.lower())
    texto = re.sub(r"[^a-z0-9/\-:\s]", " ", texto)
    return re.sub(r"\s+", " ", texto).strip()


def contem_termo(texto_normalizado: str, termo: str) -> bool:
    """Verifica se um termo aparece como palavra inteira no texto.

    Usa limites de palavra (\\b) para evitar falsos positivos, por exemplo:
    o termo "manha" NÃO deve ser encontrado dentro de "amanha".
    """
    termo = normalizar(termo)
    return re.search(rf"\b{re.escape(termo)}\b", texto_normalizado) is not None
