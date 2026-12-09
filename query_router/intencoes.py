"""Classificação da intenção da pergunta por palavras-chave com pesos.

Cada intenção tem uma lista de termos. Cada termo encontrado na pergunta
soma seu peso à pontuação daquela intenção. A intenção com maior
pontuação vence. Se nenhuma passar do limite mínimo, a pergunta vai
para o RAG (busca nos documentos), que é o caminho padrão.

Por que regras e não um modelo treinado?
- Não temos dados rotulados para treinar um classificador.
- Regras são rápidas, não gastam tokens e dá para explicar cada decisão.
- O conjunto de intenções estruturadas é pequeno (3), então é viável.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from query_router.normalizacao import contem_termo, normalizar

CALENDARIO = "calendario"
HORARIO = "horario"
CONTATO = "contato"
RAG = "rag"

# Termos que indicam cada intenção e o peso de cada um.
# Peso alto = sinal forte. Peso baixo = sinal fraco, que ajuda a desempatar.
TERMOS_POR_INTENCAO: dict[str, dict[str, float]] = {
    CALENDARIO: {
        "vai ter aula": 3.0,
        "tem aula": 3.0,
        "tem aulas": 3.0,
        "vai ter aulas": 3.0,
        "tera aula": 3.0,
        "havera aula": 3.0,
        "dia letivo": 3.0,
        "feriado": 3.0,
        "feriados": 3.0,
        "carnaval": 3.0,
        "semic": 3.0,
        "etapa": 2.5,
        "bimestre": 2.5,
        "reposicao": 3.0,
        "avaliacao final": 3.0,
        "recuperacao final": 3.0,
        "colacao de grau": 3.0,
        "formatura": 3.0,
        "matricula": 2.5,
        "rematricula": 3.0,
        "trancamento": 3.0,
        "recesso": 3.0,
        "calendario": 2.5,
        "ferias": 2.5,
        "inicio das aulas": 3.0,
        "fim do semestre": 3.0,
        "fim das aulas": 3.0,
        "provas": 2.5,
        "avaliacoes finais": 3.0,
        "letivo": 1.5,
        "semestre": 1.0,
        "quando": 1.0,
        "termina o semestre": 3.0,
        "comecam as aulas": 3.0,
    },
    HORARIO: {
        "quais aulas": 3.0,
        "que aulas": 3.0,
        "que aula": 2.5,
        "qual aula": 2.5,
        "aulas tenho": 3.0,
        "aula tenho": 3.0,
        "horario": 2.5,
        "horarios": 2.5,
        "grade": 2.0,
        "sala": 2.0,
        "aulas": 2.0,
        "materias": 2.0,
        "que materias": 3.0,
        "quais materias": 3.0,
        "materias tenho": 3.0,
        "onde e a aula": 3.0,
        "onde fica a aula": 3.0,
        "que dia": 2.0,
        "quem da aula": 3.0,
        "quem ensina": 3.0,
        "docentes": 2.0,
        "turnos": 2.5,
        "turno": 2.0,
        "qual professor": 2.5,
        "proxima aula": 3.0,
        "aula agora": 3.0,
        "que horas": 2.0,
    },
    CONTATO: {
        "contato": 3.0,
        "e-mail": 3.0,
        "email": 3.0,
        "telefone": 3.0,
        "whatsapp": 2.5,
        "ramal": 2.5,
        "falar com": 2.0,
        "falo com": 2.5,
        "como encontro": 1.5,
        "atendimento": 3.0,
        "funcionamento": 3.0,
        "endereco": 3.0,
        "site": 2.0,
        "coordenador": 2.5,
        "coordenadores": 2.5,
    },
    # Termos que mostram que a resposta está nos documentos (PPC, ementas).
    # Servem para "puxar" a pergunta para o RAG mesmo que ela tenha
    # palavras parecidas com as outras intenções.
    # Ex.: "carga horária" contém "horária", mas não é pergunta de horário.
    RAG: {
        "pre-requisito": 3.0,
        "pre-requisitos": 3.0,
        "prerequisito": 3.0,
        "ementa": 3.0,
        "ppc": 3.0,
        "carga horaria": 3.0,
        "bibliografia": 3.0,
        "objetivo da disciplina": 3.0,
        "estagio": 1.5,
        "tcc": 1.5,
    },
}

LIMITE_MINIMO = 2.0  # pontuação mínima para considerar uma intenção estruturada


@dataclass
class ResultadoIntencao:
    intencao: str
    confianca: float  # de 0 a 1
    pontuacoes: dict[str, float] = field(default_factory=dict)
    termos_encontrados: list[str] = field(default_factory=list)


def classificar_intencao(pergunta: str) -> ResultadoIntencao:
    """Decide se a pergunta é de calendário, horário, contato ou RAG."""
    texto = normalizar(pergunta)
    pontuacoes: dict[str, float] = {}
    termos_por_intencao: dict[str, list[str]] = {}

    for intencao, termos in TERMOS_POR_INTENCAO.items():
        pontuacoes[intencao] = 0.0
        termos_por_intencao[intencao] = []
        restante = texto
        # Termos mais longos primeiro. Quando um termo é encontrado, aquele
        # trecho é "apagado", para não contar de novo dentro de um termo menor.
        # Ex.: em "quais materias", "quais materias" conta, mas "materias" não.
        for termo in sorted(termos, key=len, reverse=True):
            if contem_termo(restante, termo):
                pontuacoes[intencao] += termos[termo]
                termos_por_intencao[intencao].append(termo)
                restante = re.sub(rf"\b{re.escape(normalizar(termo))}\b", " | ", restante)

    vencedora = max(pontuacoes, key=lambda nome: pontuacoes[nome])
    melhor = pontuacoes[vencedora]

    # Vai para o RAG se: nada passou do limite, o RAG venceu ou o RAG empatou.
    # Em caso de dúvida, o RAG é o caminho mais seguro (busca nos documentos).
    if melhor < LIMITE_MINIMO or pontuacoes[RAG] >= melhor:
        # Sem nenhum termo encontrado, a confiança é 0: o RAG é só a rota padrão.
        total = sum(pontuacoes.values())
        confianca = 0.0 if total == 0 else pontuacoes[RAG] / total
        return ResultadoIntencao(
            RAG, round(confianca, 2), pontuacoes, termos_por_intencao[RAG]
        )

    # Confiança = quanto a vencedora representa do total de pontos
    confianca = melhor / sum(pontuacoes.values())
    return ResultadoIntencao(
        vencedora, round(confianca, 2), pontuacoes, termos_por_intencao[vencedora]
    )
