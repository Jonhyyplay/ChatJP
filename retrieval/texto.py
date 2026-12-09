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
        # termos de pergunta/conversa que não ajudam a distinguir documentos
        "quanto", "quantos", "quanta", "quantas", "posso", "pode", "podem",
        "preciso", "quero", "fazer", "vai", "vou", "tenho", "temos", "eu", "me",
        "meu", "minha", "meus", "minhas", "voce", "voces", "existe", "existem",
        "tambem", "muito", "muita", "cada", "todo", "todos", "toda", "todas",
        "ja", "ele", "ela", "eles", "elas", "dele", "dela", "estao", "era", "sera",
        # termos institucionais presentes em praticamente toda consulta sem poder discriminativo
        "ifma", "imperatriz", "campus",
    }
)

# Algarismos romanos de 1 letra usados em disciplinas e períodos (ex.: "Cálculo I", "C.C V")
_ROMANOS_CURTOS: frozenset[str] = frozenset({"i", "v", "x"})

# Plurais irregulares: (terminação plural, terminação singular)
_PLURAIS_IRREGULARES: tuple[tuple[str, str], ...] = (
    ("oes", "ao"),
    ("aes", "ao"),
    ("ais", "al"),
    ("eis", "el"),
    ("is", "il"),
)

_SUFIXOS_PT: tuple[str, ...] = (
    "amentos", "imentos", "amento", "imento",
    "acao", "icao",
    "idades", "idade", "avel", "ivel",
    "encia", "ancia",
    "mente", "aria", "ario",
)


def normalizar_texto(texto: str) -> str:
    """Converte para minúsculas, remove acentos e colapsa espaços."""
    sem_acento = "".join(
        ch
        for ch in unicodedata.normalize("NFD", texto.lower())
        if unicodedata.category(ch) != "Mn"
    )
    return " ".join(sem_acento.split())


def _singular(token: str) -> str:
    for plural, singular in _PLURAIS_IRREGULARES:
        if token.endswith(plural) and len(token) > len(plural) + 2:
            return token[: -len(plural)] + singular
    if token.endswith("res") or token.endswith("zes"):
        # professores -> professor, mulheres -> mulher (semestres vira semestr,
        # e "semestre" perde o "e" final na etapa de vogal temática: consistente)
        return token[:-2]
    if token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    return token


def _reduzir_radical(token: str) -> str:
    """Stemming leve: plural -> sufixos derivacionais -> vogal final.

    O objetivo é consistência entre variantes (semestre/semestres,
    informacao/informacoes), não correção linguística.
    """
    if len(token) <= 4 or token.isdigit():
        return token
    token = _singular(token)
    for sufixo in _SUFIXOS_PT:
        if token.endswith(sufixo) and len(token) - len(sufixo) >= 4:
            return token[: -len(sufixo)]
    if len(token) > 4 and token[-1] in "aeo":
        return token[:-1]
    return token


def tokenizar(texto: str, incluir_bigramas: bool = True) -> list[str]:
    """Extrai unigramas normalizados e bigramas de termos relevantes."""
    texto_norm = normalizar_texto(texto)
    unigramas = [
        _reduzir_radical(tok)
        for tok in re.findall(r"[a-z0-9]+", texto_norm)
        # mantém dígito isolado ("1º semestre") e romanos curtos ("C.C I", "C.C V")
        if (len(tok) > 1 or tok.isdigit() or tok in _ROMANOS_CURTOS)
        and tok not in STOPWORDS_PT
    ]
    if not incluir_bigramas or len(unigramas) < 2:
        return unigramas

    bigramas = [
        f"{unigramas[i]}_{unigramas[i + 1]}"
        for i in range(len(unigramas) - 1)
    ]
    return unigramas + bigramas