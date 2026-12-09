"""Interpretação de datas relativas e turnos escritos em português.

Transforma expressões como "amanhã", "próxima sexta-feira" ou "15/12"
em uma data de verdade (datetime.date), sempre a partir de uma data
de referência ("hoje"). Receber o "hoje" como parâmetro facilita os
testes: dá para fingir que hoje é qualquer dia.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta

from query_router.normalizacao import contem_termo, normalizar

# Segunda = 0 ... Domingo = 6 (mesmo padrão do Python: date.weekday())
DIAS_SEMANA: dict[str, int] = {
    "segunda": 0,
    "terca": 1,
    "quarta": 2,
    "quinta": 3,
    "sexta": 4,
    "sabado": 5,
    "domingo": 6,
}

NOMES_DIAS: tuple[str, ...] = (
    "segunda-feira",
    "terça-feira",
    "quarta-feira",
    "quinta-feira",
    "sexta-feira",
    "sábado",
    "domingo",
)

MESES: dict[str, int] = {
    "janeiro": 1, "fevereiro": 2, "marco": 3, "abril": 4, "maio": 5, "junho": 6,
    "julho": 7, "agosto": 8, "setembro": 9, "outubro": 10, "novembro": 11, "dezembro": 12,
}

TURNOS: dict[str, str] = {
    "manha": "manha",
    "matutino": "manha",
    "tarde": "tarde",
    "vespertino": "tarde",
    "noite": "noite",
    "noturno": "noite",
}


@dataclass(frozen=True)
class DataInterpretada:
    """Resultado da interpretação: a data encontrada e o trecho que a gerou."""

    data: date
    expressao: str  # ex.: "amanha", "proxima sexta", "15/12"


def interpretar_data(pergunta: str, hoje: date) -> DataInterpretada | None:
    """Procura uma referência de data na pergunta. Retorna None se não houver.

    Ordem de verificação (a mais específica primeiro):
    1. "depois de amanhã" (precisa vir antes de "amanhã")
    2. "hoje", "amanhã", "ontem"
    3. Datas numéricas: 15/12, 15/12/2026, 15-12
    4. Datas por extenso: "20 de novembro", "7 de setembro de 2026"
    5. "dia 15"
    6. Dias da semana: "sexta", "próxima sexta", "sexta que vem"
    """
    texto = normalizar(pergunta)

    # 1 e 2. Palavras relativas simples
    if contem_termo(texto, "depois de amanha"):
        return DataInterpretada(hoje + timedelta(days=2), "depois de amanha")
    if contem_termo(texto, "amanha"):
        return DataInterpretada(hoje + timedelta(days=1), "amanha")
    if contem_termo(texto, "hoje"):
        return DataInterpretada(hoje, "hoje")
    if contem_termo(texto, "ontem"):
        return DataInterpretada(hoje - timedelta(days=1), "ontem")

    # 3. Datas no formato dia/mês ou dia/mês/ano
    numerica = re.search(r"\b(\d{1,2})[/-](\d{1,2})(?:[/-](\d{2,4}))?\b", texto)
    if numerica:
        dia, mes = int(numerica.group(1)), int(numerica.group(2))
        ano = numerica.group(3)
        if ano is None:
            ano_final = hoje.year
        else:
            ano_final = int(ano) + 2000 if len(ano) == 2 else int(ano)
        try:
            return DataInterpretada(date(ano_final, mes, dia), numerica.group(0))
        except ValueError:
            return None  # data impossível, ex.: 31/02

    # 4. Datas por extenso: "20 de novembro"
    meses = "|".join(MESES)
    extenso = re.search(rf"\b(\d{{1,2}}) de ({meses})(?: de (\d{{4}}))?\b", texto)
    if extenso:
        dia, mes = int(extenso.group(1)), MESES[extenso.group(2)]
        ano_final = int(extenso.group(3)) if extenso.group(3) else hoje.year
        try:
            return DataInterpretada(date(ano_final, mes, dia), extenso.group(0))
        except ValueError:
            return None

    # 5. "dia 15" -> dia 15 deste mês (ou do próximo, se já passou)
    dia_mes = re.search(r"\bdia (\d{1,2})\b", texto)
    if dia_mes:
        dia = int(dia_mes.group(1))
        try:
            candidata = hoje.replace(day=dia)
            if candidata < hoje:
                proximo_mes = (hoje.replace(day=1) + timedelta(days=32)).replace(day=1)
                candidata = proximo_mes.replace(day=dia)
            return DataInterpretada(candidata, dia_mes.group(0))
        except ValueError:
            return None

    # 6. Dias da semana
    for nome, indice in DIAS_SEMANA.items():
        if contem_termo(texto, nome):
            proxima = (
                contem_termo(texto, f"proxima {nome}")
                or contem_termo(texto, f"proximo {nome}")
                or contem_termo(texto, f"{nome} que vem")
                or contem_termo(texto, f"{nome}-feira que vem")
            )
            dias_ate = (indice - hoje.weekday()) % 7
            # "sexta" num dia que já é sexta = hoje.
            # "próxima sexta" num dia que já é sexta = daqui a 7 dias.
            if proxima and dias_ate == 0:
                dias_ate = 7
            expressao = f"proxima {nome}" if proxima else nome
            return DataInterpretada(hoje + timedelta(days=dias_ate), expressao)

    return None


def interpretar_semana(pergunta: str, hoje: date) -> tuple[date, date, str] | None:
    """Reconhece períodos de vários dias. Retorna (primeiro_dia, último_dia, expressão).

    - "essa semana" / "esta semana"       -> de hoje até domingo
    - "semana que vem" / "próxima semana" -> de segunda a domingo da semana seguinte
    - "fim de semana"                     -> o próximo sábado e domingo
    """
    texto = normalizar(pergunta)
    segunda_desta_semana = hoje - timedelta(days=hoje.weekday())
    domingo_desta_semana = segunda_desta_semana + timedelta(days=6)

    if contem_termo(texto, "fim de semana") or contem_termo(texto, "final de semana"):
        sabado = segunda_desta_semana + timedelta(days=5)
        # Se hoje já é sábado ou domingo, começa a contar de hoje
        return max(sabado, hoje), domingo_desta_semana, "fim de semana"
    if contem_termo(texto, "semana que vem") or contem_termo(texto, "proxima semana"):
        inicio = segunda_desta_semana + timedelta(days=7)
        return inicio, inicio + timedelta(days=6), "semana que vem"
    for termo in ("essa semana", "esta semana", "nessa semana", "nesta semana"):
        if contem_termo(texto, termo):
            return hoje, domingo_desta_semana, "essa semana"
    return None


def interpretar_turno(pergunta: str) -> str | None:
    """Retorna "manha", "tarde" ou "noite" se a pergunta citar um turno."""
    texto = normalizar(pergunta)
    for termo, turno in TURNOS.items():
        if contem_termo(texto, termo):
            return turno
    return None


def descrever_data(data: date, hoje: date) -> str:
    """Escreve a data de forma amigável: 'amanhã (quarta-feira, 09/12/2026)'."""
    base = f"{NOMES_DIAS[data.weekday()]}, {data.strftime('%d/%m/%Y')}"
    diferenca = (data - hoje).days
    if diferenca == 0:
        return f"hoje ({base})"
    if diferenca == 1:
        return f"amanhã ({base})"
    if diferenca == -1:
        return f"ontem ({base})"
    return base
