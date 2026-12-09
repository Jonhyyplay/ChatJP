import csv
from collections import defaultdict
from pathlib import Path


def gerar_resumo():
    caminho_csv = Path(__file__).parent / "resultados_ab.csv"
    caminho_md = Path(__file__).parent / "relatorio_metricas.md"

    dados = defaultdict(list)

    with open(caminho_csv, "r", encoding="utf-8") as f:
        for linha in csv.DictReader(f):
            dados[linha["modo"]].append(linha)

    linhas_md = [
        "# Comparativo de Benchmark: Sem RAG vs. Com RAG\n",
        "| Modo | Perguntas | Tempo Médio (s) | Tokens Médios | Taxa de Acerto (%) | Alucinações (%) |",
        "| :--- | :---: | :---: | :---: | :---: | :---: |",
    ]

    for modo in ["SEM_RAG", "COM_RAG"]:
        registros = dados.get(modo, [])
        total = len(registros)
        if total == 0:
            continue

        tempo_medio = sum(float(r["tempo_segundos"]) for r in registros) / total
        tokens_medios = sum(float(r["tokens_consumidos"]) for r in registros) / total

        acertos = sum(1 for r in registros if r["acerto"].strip().lower() == "correta")
        alucinacoes = sum(1 for r in registros if r["alucinacao"].strip().lower() == "sim")

        taxa_acerto = (acertos / total) * 100
        taxa_alucinacao = (alucinacoes / total) * 100

        linhas_md.append(
            f"| **{modo}** | {total} | {tempo_medio:.3f}s | {tokens_medios:.1f} | {taxa_acerto:.1f}% | {taxa_alucinacao:.1f}% |"
        )

    caminho_md.write_text("\n".join(linhas_md), encoding="utf-8")
    print(f"Relatório gerado com sucesso em: {caminho_md}")


if __name__ == "__main__":
    gerar_resumo()