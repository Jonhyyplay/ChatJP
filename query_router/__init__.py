"""Integrante 07 — Consultas estruturadas e roteamento de perguntas.

Lê os dados de data/structured/ (Integrante 01) e devolve o contrato
ResultadoConsultaEstruturada do contracts.py (ver docs/ROTEAMENTO.md).

Uso rápido:
    from query_router import RoteadorConsultas
    resultado = RoteadorConsultas().responder("Vai ter aula amanhã?")
    print(resultado.resposta)
"""

from query_router.consultas import BaseEstruturada
from query_router.datas import interpretar_data, interpretar_semana, interpretar_turno
from query_router.intencoes import classificar_intencao
from query_router.roteador import RespostaRoteada, RoteadorConsultas

__all__ = [
    "BaseEstruturada",
    "RespostaRoteada",
    "RoteadorConsultas",
    "classificar_intencao",
    "interpretar_data",
    "interpretar_semana",
    "interpretar_turno",
]
