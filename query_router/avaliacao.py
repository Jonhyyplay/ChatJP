"""Avaliação do roteador: mede quantas perguntas vão para o caminho certo.

    python -m query_router --avaliar

As perguntas abaixo foram escritas pelo grupo imitando o jeito como
alunos perguntam (com e sem acento, formal e informal). Cada uma tem a
intenção esperada. O relatório mostra a acurácia geral, a acurácia por
intenção, os erros e o tempo médio de resposta.

Atenção: como as perguntas foram escritas por nós mesmos, o resultado
tende a ser otimista. O ideal é completar a lista com perguntas reais
de colegas que não conhecem o código.
"""

from __future__ import annotations

import json
import time
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from query_router.roteador import RoteadorConsultas

# (pergunta, intenção esperada)
PERGUNTAS_REFERENCIA: tuple[tuple[str, str], ...] = (
    # --- calendário ---
    ("Vai ter aula amanhã?", "calendario"),
    ("vai ter aula amanha", "calendario"),
    ("Tem aula hoje?", "calendario"),
    ("Hoje é feriado?", "calendario"),
    ("Amanhã é dia letivo?", "calendario"),
    ("Tem aula no dia 20 de novembro?", "calendario"),
    ("Tem aula 07/09?", "calendario"),
    ("Quando é o recesso?", "calendario"),
    ("Quando começam as férias?", "calendario"),
    ("Quando termina o semestre?", "calendario"),
    ("Quando são as provas finais?", "calendario"),
    ("Sábado tem aula?", "calendario"),
    ("Vai ter aula na próxima segunda-feira?", "calendario"),
    ("Quais dias tem aula essa semana?", "calendario"),
    ("Qual o próximo feriado?", "calendario"),
    ("O campus abre no domingo?", "calendario"),
    # --- horário ---
    ("Quais aulas tenho sexta à noite?", "horario"),
    ("quais aulas tenho sexta a noite", "horario"),
    ("Que aula eu tenho agora?", "horario"),
    ("Qual minha próxima aula?", "horario"),
    ("Qual o horário de quarta?", "horario"),
    ("Aulas de amanhã de manhã", "horario"),
    ("Quem dá aula de Algoritmos?", "horario"),
    ("Qual o horário de Lógica do 1º período?", "horario"),
    ("Que dia é a aula de Inteligência Artificial?", "horario"),
    ("Que horas começa a aula de Metodologia Científica?", "horario"),
    ("Qual o horário de Inteligência Artificial na segunda?", "horario"),
    ("Minha grade de terça", "horario"),
    ("Quais aulas tenho semana que vem?", "horario"),
    ("Qual professor dá Compiladores?", "horario"),
    # --- contato ---
    ("Qual o e-mail da coordenação?", "contato"),
    ("qual o email da coordenacao", "contato"),
    ("Qual é o contato institucional desse professor?", "contato"),
    ("Telefone da biblioteca", "contato"),
    ("Como falo com a secretaria?", "contato"),
    ("Qual o horário de atendimento do registro acadêmico?", "contato"),
    ("Contato do professor de Compiladores", "contato"),
    ("Qual o whatsapp da coordenação?", "contato"),
    ("Como entro em contato com o coordenador?", "contato"),
    ("E-mail do professor Emmanuel", "contato"),
    # --- RAG (documentos) ---
    ("Quais são os pré-requisitos dessa disciplina?", "rag"),
    ("Quais os pre requisitos de Compiladores?", "rag"),
    ("Qual a ementa de Inteligência Artificial?", "rag"),
    ("Qual a carga horária do estágio?", "rag"),
    ("Quantas horas de atividades complementares preciso?", "rag"),
    ("Como funciona o TCC?", "rag"),
    ("Qual o objetivo do curso de Ciência da Computação?", "rag"),
    ("Quais optativas existem no curso?", "rag"),
    ("Qual a bibliografia de Redes de Computadores?", "rag"),
    ("Posso fazer estágio no 5º período?", "rag"),
    ("Quantos créditos tem o curso?", "rag"),
    ("O que é extensão curricular?", "rag"),
)


# Perguntas NOVAS, escritas depois dos ajustes e nunca usadas para ajustar
# os pesos. Medem o desempenho em perguntas "nunca vistas" (conjunto de teste).
PERGUNTAS_TESTE: tuple[tuple[str, str], ...] = (
    ("Depois de amanhã tem aula?", "calendario"),
    ("Dia 15 vai ter aula?", "calendario"),
    ("Quando voltam as aulas depois do recesso?", "calendario"),
    ("Tem aula no fim de semana?", "calendario"),
    ("Quinta que vem é feriado?", "calendario"),
    ("Semestre acaba quando?", "calendario"),
    ("Que matérias eu tenho hoje à noite?", "horario"),
    ("Onde é a aula de Redes?", "horario"),
    ("Qual aula tenho quinta?", "horario"),
    ("A aula de IA é que dia?", "horario"),
    ("Me passa minha grade da semana", "horario"),
    ("Qual o telefone do registro acadêmico?", "contato"),
    ("Preciso do email do professor de Redes", "contato"),
    ("Como falo com a biblioteca?", "contato"),
    ("Qual o contato da coordenadora do curso?", "contato"),
    ("O que estuda em Compiladores?", "rag"),
    ("Qual a nota mínima para passar?", "rag"),
    ("Como pedir aproveitamento de disciplina?", "rag"),
    ("Quantos períodos tem o curso?", "rag"),
    ("O que preciso para colar grau?", "rag"),
)


# Benchmark do Integrante 06 (evaluation/perguntas_benchmark.json): perguntas
# escritas por outra pessoa, sem conhecer o roteador -> o teste mais justo.
CATEGORIA_PARA_INTENCAO = {
    "calendario_academico": "calendario",
    "horarios": "horario",
    "contatos": "contato",
    "ppc_grade": "rag",
    "ppc_regras": "rag",
    "ppc_ementas": "rag",
}
# Perguntas "fora da base": a intenção certa depende do assunto de cada uma
INTENCAO_FORA_DA_BASE = {27: "rag", 28: "horario", 29: "contato", 30: "calendario"}
ARQUIVO_BENCHMARK = Path(__file__).resolve().parent.parent / "evaluation" / "perguntas_benchmark.json"


def carregar_benchmark(caminho: Path = ARQUIVO_BENCHMARK) -> tuple[tuple[str, str], ...]:
    """Lê as perguntas do Integrante 06 e define a intenção esperada de cada uma."""
    if not caminho.exists():
        return ()
    perguntas = json.loads(caminho.read_text(encoding="utf-8"))
    return tuple(
        (
            p["pergunta"],
            INTENCAO_FORA_DA_BASE.get(p["id"]) or CATEGORIA_PARA_INTENCAO.get(p["categoria"], "rag"),
        )
        for p in perguntas
    )


def avaliar(
    agora: datetime | None = None,
    perguntas: tuple[tuple[str, str], ...] = PERGUNTAS_REFERENCIA,
    pasta_dados: Path | str | None = None,
) -> dict:
    """Roda as perguntas e devolve as métricas."""
    roteador = RoteadorConsultas(pasta_dados=pasta_dados)
    agora = agora or datetime.now()
    acertos_por_intencao: Counter = Counter()
    total_por_intencao: Counter = Counter()
    confusoes: dict[tuple[str, str], int] = defaultdict(int)
    erros: list[tuple[str, str, str]] = []
    tempos_ms: list[float] = []

    for pergunta, esperada in perguntas:
        inicio = time.perf_counter()
        resultado = roteador.responder(pergunta, agora=agora)
        tempos_ms.append((time.perf_counter() - inicio) * 1000)

        total_por_intencao[esperada] += 1
        confusoes[(esperada, resultado.intencao)] += 1
        if resultado.intencao == esperada:
            acertos_por_intencao[esperada] += 1
        else:
            erros.append((pergunta, esperada, resultado.intencao))

    total = len(perguntas)
    return {
        "total": total,
        "acertos": sum(acertos_por_intencao.values()),
        "acuracia": sum(acertos_por_intencao.values()) / total,
        "por_intencao": {
            intencao: (acertos_por_intencao[intencao], total_por_intencao[intencao])
            for intencao in total_por_intencao
        },
        "confusoes": dict(confusoes),
        "erros": erros,
        "tempo_medio_ms": sum(tempos_ms) / total,
        "tempo_max_ms": max(tempos_ms),
    }


def imprimir_relatorio(metricas: dict, titulo: str = "AVALIAÇÃO DO ROTEAMENTO DE PERGUNTAS") -> None:
    print("=" * 60)
    print(titulo)
    print("=" * 60)
    print(
        f"Acurácia geral: {metricas['acertos']}/{metricas['total']} "
        f"({metricas['acuracia']:.1%})"
    )
    print("\nPor intenção:")
    for intencao, (acertos, total) in metricas["por_intencao"].items():
        print(f"  {intencao:<11} {acertos:>2}/{total:<2} ({acertos / total:.0%})")

    intencoes = list(metricas["por_intencao"])
    print("\nMatriz de confusão (linha = esperada, coluna = prevista):")
    print(" " * 13 + "".join(f"{i[:10]:>11}" for i in intencoes))
    for esperada in intencoes:
        linha = "".join(
            f"{metricas['confusoes'].get((esperada, prevista), 0):>11}"
            for prevista in intencoes
        )
        print(f"  {esperada:<11}{linha}")

    print(
        f"\nTempo por pergunta: média {metricas['tempo_medio_ms']:.2f} ms, "
        f"máximo {metricas['tempo_max_ms']:.2f} ms (sem chamar a LLM)"
    )
    if metricas["erros"]:
        print("\nErros:")
        for pergunta, esperada, prevista in metricas["erros"]:
            print(f"  - \"{pergunta}\" -> esperado {esperada}, veio {prevista}")
    print("=" * 60)
