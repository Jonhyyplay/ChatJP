import csv
import json
import time
from pathlib import Path


def chamar_chatbot(pergunta: str, usar_rag: bool) -> dict:
    """
    Função temporária (simulação) até o Integrante 04 finalizar a integração do RAG.
    Depois, basta substituir o conteúdo abaixo pela chamada real do chatbot do grupo.
    """
    time.sleep(0.1)  # Simula tempo de resposta
    if usar_rag:
        return {
            "resposta": f"[Resposta simulada COM RAG para: {pergunta}]",
            "tokens": 350,
        }
    return {
        "resposta": f"[Resposta simulada SEM RAG para: {pergunta}]",
        "tokens": 1200,
    }


def executar_benchmark():
    caminho_perguntas = Path(__file__).parent / "perguntas_benchmark.json"
    caminho_saida = Path(__file__).parent / "resultados_ab.csv"

    with open(caminho_perguntas, "r", encoding="utf-8") as f:
        perguntas = json.load(f)

    resultados = []

    for item in perguntas:
        for usar_rag in [False, True]:
            modo = "COM_RAG" if usar_rag else "SEM_RAG"

            inicio = time.perf_counter()
            retorno = chamar_chatbot(item["pergunta"], usar_rag=usar_rag)
            tempo_seg = round(time.perf_counter() - inicio, 3)

            resultados.append({
                "id": item["id"],
                "categoria": item["categoria"],
                "modo": modo,
                "pergunta": item["pergunta"],
                "resposta_esperada": item["resposta_esperada"],
                "resposta_chatbot": retorno["resposta"],
                "tempo_segundos": tempo_seg,
                "tokens_consumidos": retorno["tokens"],
                "acerto": "",       # Preencher na revisão: Correta / Parcial / Incorreta
                "alucinacao": "",   # Preencher na revisão: Sim / Nao
            })

    campos = list(resultados[0].keys())
    with open(caminho_saida, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=campos)
        writer.writeheader()
        writer.writerows(resultados)

    print(f"Benchmark finalizado! Resultados salvos em: {caminho_saida}")


if __name__ == "__main__":
    executar_benchmark()