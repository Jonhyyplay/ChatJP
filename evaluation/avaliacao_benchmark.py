import csv
import json
import os
import sys
import time
from pathlib import Path

# Garante que a raiz do projeto (ChatJP) esteja no sys.path para importar web_app
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

try:
    from dotenv import load_dotenv
    load_dotenv(ROOT_DIR / ".env")
except ImportError:
    pass

from web_app import obter_diagnostico_saude, responder_pergunta

PAUSA_ENTRE_CHAMADAS_LLM_SEG = 2.0  # Evita erro 429 (rate limit) na API gratuita
MAX_TENTATIVAS = 3


def verificar_ambiente() -> None:
    """Confirma que o roteador, a base de chunks e a chave da API estão ativos."""
    diag = obter_diagnostico_saude()
    modulos = diag["modulos"]

    if not modulos["llm_rag"]["ativo"]:
        raise RuntimeError(
            "GEMINI_API_KEY não encontrada! Configure a chave no arquivo .env na raiz "
            "do projeto antes de rodar o benchmark para não gerar resultados em fallback."
        )

    if not modulos["roteador_estruturado"]["ativo"]:
        print("[AVISO] Roteador estruturado (data/structured/) não está ativo.")

    if not modulos["base_chunks"]["ativo"]:
        print("[AVISO] Base de chunks (data/processed/chunks.json) não está ativa; usando fallback.")

    print(
        f"Ambiente validado | Backend: {diag['backend']} | "
        f"Modelo: {modulos['llm_rag']['modelo']} | "
        f"Chunks: {modulos['base_chunks']['total_chunks']}"
    )


def formatar_fontes(fontes: list) -> str:
    """Formata a lista de FonteReferencia em texto legível para auditoria no CSV."""
    if not fontes:
        return "Nenhuma"
    itens = []
    for f in fontes:
        if f.pagina is not None:
            itens.append(f"{f.documento} (p. {f.pagina})")
        else:
            itens.append(str(f.documento))
    # Remove duplicatas preservando ordem
    return " | ".join(dict.fromkeys(itens))


def chamar_chatbot(pergunta: str, usar_rag: bool) -> dict:
    """Chama o chatbot real do grupo nos modos SEM_RAG ('sem_rag') e COM_RAG ('auto')."""
    modo_api = "auto" if usar_rag else "sem_rag"

    for tentativa in range(1, MAX_TENTATIVAS + 1):
        try:
            retorno = responder_pergunta(pergunta=pergunta, modo=modo_api)
            tokens_total = int(retorno.tokens_entrada) + int(retorno.tokens_saida)
            return {
                "resposta": retorno.resposta,
                "rota_executada": retorno.modo,
                "tokens_entrada": int(retorno.tokens_entrada),
                "tokens_saida": int(retorno.tokens_saida),
                "tokens": tokens_total,
                "fontes_citadas": formatar_fontes(retorno.fontes),
                "sem_evidencia": "Sim" if retorno.sem_evidencia else "Nao",
            }
        except Exception as erro:
            if tentativa == MAX_TENTATIVAS:
                return {
                    "resposta": f"[ERRO APÓS {MAX_TENTATIVAS} TENTATIVAS: {erro}]",
                    "rota_executada": "erro",
                    "tokens_entrada": 0,
                    "tokens_saida": 0,
                    "tokens": 0,
                    "fontes_citadas": "Erro",
                    "sem_evidencia": "Erro",
                }
            espera = 5.0 * tentativa
            print(f"  [Tentativa {tentativa} falhou: {erro}] Aguardando {espera:.0f}s...")
            time.sleep(espera)


def executar_benchmark() -> None:
    verificar_ambiente()

    caminho_perguntas = Path(__file__).parent / "perguntas_benchmark.json"
    caminho_saida = Path(__file__).parent / "resultados_ab.csv"

    with open(caminho_perguntas, "r", encoding="utf-8") as f:
        perguntas = json.load(f)

    total_execucoes = len(perguntas) * 2
    atual = 0
    resultados = []

    for item in perguntas:
        for usar_rag in (False, True):
            atual += 1
            modo = "COM_RAG" if usar_rag else "SEM_RAG"
            print(f"[{atual}/{total_execucoes}] ID {item['id']:02d} ({modo}) - {item['categoria']}...")

            inicio = time.perf_counter()
            retorno = chamar_chatbot(item["pergunta"], usar_rag=usar_rag)
            tempo_seg = round(time.perf_counter() - inicio, 3)

            resultados.append({
                "id": item["id"],
                "categoria": item["categoria"],
                "modo": modo,
                "rota_executada": retorno["rota_executada"],
                "pergunta": item["pergunta"],
                "resposta_esperada": item["resposta_esperada"],
                "resposta_chatbot": retorno["resposta"],
                "fontes_citadas": retorno["fontes_citadas"],
                "sem_evidencia": retorno["sem_evidencia"],
                "tempo_segundos": tempo_seg,
                "tokens_entrada": retorno["tokens_entrada"],
                "tokens_saida": retorno["tokens_saida"],
                "tokens_consumidos": retorno["tokens"],
                "acerto": "",       # Preencher na revisão: Correta / Parcial / Incorreta
                "alucinacao": "",   # Preencher na revisão: Sim / Nao
            })

            # Pausa apenas quando houve chamada real à LLM (tokens > 0)
            if retorno["tokens"] > 0 and atual < total_execucoes:
                time.sleep(PAUSA_ENTRE_CHAMADAS_LLM_SEG)

    campos = list(resultados[0].keys())
    with open(caminho_saida, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=campos)
        writer.writeheader()
        writer.writerows(resultados)

    print(f"\nBenchmark finalizado! {len(resultados)} registros salvos em: {caminho_saida}")


if __name__ == "__main__":
    executar_benchmark()