"""Demonstração no terminal.

    python -m query_router                       -> modo interativo
    python -m query_router "Vai ter aula amanhã?"  -> responde uma pergunta
    python -m query_router --demo                -> roda as perguntas de exemplo
    python -m query_router --avaliar             -> mede o acerto do roteamento
"""

import sys

from query_router.roteador import RoteadorConsultas

PERGUNTAS_DEMO = (
    "Vai ter aula amanhã?",
    "Quais aulas o 1º período tem na segunda-feira?",
    "Qual minha próxima aula?",
    "Qual a próxima aula do 1º período?",
    "Quais dias tem aula essa semana?",
    "Quem dá aula de Algoritmos?",
    "Quando é a reposição?",
    "Tem aula no dia 20 de novembro?",
    "Qual o horário da biblioteca?",
    "Qual o e-mail da coordenação de Ciência da Computação?",
    "Qual o telefone do restaurante universitário?",
    "Quais são os pré-requisitos de Inteligência Artificial?",
)


def mostrar(roteador: RoteadorConsultas, pergunta: str) -> None:
    r = roteador.responder(pergunta)
    print(f"\nPergunta : {r.pergunta}")
    print(f"Intenção : {r.intencao}  (confiança {r.confianca:.0%})  -> rota {r.rota.upper()}")
    if r.expressao_data:
        print(f"Data     : '{r.expressao_data}' -> {r.data_referencia}")
    if r.turno:
        print(f"Turno    : {r.turno}")
    if r.rota == "rag":
        print("Resposta : [encaminhada ao RAG: busca nos documentos + LLM]")
    else:
        print("Resposta :")
        print("  " + r.resposta.replace("\n", "\n  "))
        fontes = [
            f"{f['documento']}" + (f", p. {f['pagina']}" if f.get("pagina") else "") for f in r.fontes
        ]
        if fontes:
            print(f"Fontes   : {'; '.join(fontes)}")
        if r.pedido_esclarecimento:
            print("(o sistema pediu um esclarecimento ao aluno)")


def main() -> None:
    roteador = RoteadorConsultas()
    argumentos = sys.argv[1:]

    if argumentos == ["--avaliar"]:
        from query_router.avaliacao import (
            PERGUNTAS_TESTE,
            avaliar,
            carregar_benchmark,
            imprimir_relatorio,
        )

        imprimir_relatorio(avaliar(), "CONJUNTO DE AJUSTE (perguntas usadas para calibrar)")
        print()
        imprimir_relatorio(
            avaliar(perguntas=PERGUNTAS_TESTE),
            "CONJUNTO DE TESTE (perguntas novas, nunca usadas para calibrar)",
        )
        benchmark = carregar_benchmark()
        if benchmark:
            print()
            imprimir_relatorio(
                avaliar(perguntas=benchmark),
                "BENCHMARK DO GRUPO (30 perguntas do Integrante 06)",
            )
        return
    if argumentos == ["--demo"]:
        for pergunta in PERGUNTAS_DEMO:
            mostrar(roteador, pergunta)
        return
    if argumentos:
        mostrar(roteador, " ".join(argumentos))
        return

    print('Roteador de perguntas. Digite "fim" para sair.')
    while True:
        try:
            pergunta = input("\nPergunta: ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if pergunta.lower() == "fim":
            break
        if pergunta:
            mostrar(roteador, pergunta)


if __name__ == "__main__":
    main()
