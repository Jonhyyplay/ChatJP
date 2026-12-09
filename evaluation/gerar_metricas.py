import csv
import unicodedata
from collections import defaultdict
from pathlib import Path
from statistics import mean


def _norm(texto: str) -> str:
    sem_acento = "".join(
        ch for ch in unicodedata.normalize("NFD", (texto or "").strip().lower())
        if unicodedata.category(ch) != "Mn"
    )
    return sem_acento


def gerar_relatorio() -> None:
    pasta = Path(__file__).parent
    caminho_csv = pasta / "resultados_ab.csv"
    caminho_md = pasta / "relatorio_metricas.md"

    with open(caminho_csv, "r", encoding="utf-8") as f:
        linhas = list(csv.DictReader(f))

    por_modo: dict[str, list[dict]] = defaultdict(list)
    por_categoria: dict[tuple[str, str], list[dict]] = defaultdict(list)

    for row in linhas:
        por_modo[row["modo"]].append(row)
        por_categoria[(row["categoria"], row["modo"])].append(row)

    resumo_modos = {}
    for modo in ("SEM_RAG", "COM_RAG"):
        itens = por_modo.get(modo, [])
        total = len(itens)
        if total == 0:
            continue

        corretas = sum(1 for r in itens if _norm(r["acerto"]) == "correta")
        parciais = sum(1 for r in itens if _norm(r["acerto"]) == "parcial")
        incorretas = sum(1 for r in itens if _norm(r["acerto"]) == "incorreta")
        avaliadas = corretas + parciais + incorretas

        alucinacoes = sum(1 for r in itens if _norm(r["alucinacao"]) == "sim")
        avaliadas_aluc = sum(1 for r in itens if _norm(r["alucinacao"]) in ("sim", "nao"))

        tempos = [float(r["tempo_segundos"]) for r in itens]
        tokens = [int(r["tokens_consumidos"]) for r in itens]

        resumo_modos[modo] = {
            "total": total,
            "avaliadas": avaliadas,
            "corretas": corretas,
            "parciais": parciais,
            "incorretas": incorretas,
            "taxa_acerto": (corretas / avaliadas * 100) if avaliadas else 0.0,
            "taxa_acerto_parcial": ((corretas + 0.5 * parciais) / avaliadas * 100) if avaliadas else 0.0,
            "alucinacoes": alucinacoes,
            "avaliadas_aluc": avaliadas_aluc,
            "taxa_alucinacao": (alucinacoes / avaliadas_aluc * 100) if avaliadas_aluc else 0.0,
            "tempo_medio": mean(tempos),
            "tokens_total": sum(tokens),
            "tokens_medio": mean(tokens),
        }

    sem = resumo_modos["SEM_RAG"]
    com = resumo_modos["COM_RAG"]

    linhas_md = [
        "# Relatório de Avaliação Experimental — Teste A/B (ChatJP)",
        "",
        f"Total de perguntas avaliadas: **{sem['total']}** por modo (**{len(linhas)}** execuções no total).",
        "",
        "## 1. Comparativo Geral (Sem RAG vs. Com RAG + Roteamento Estruturado)",
        "",
        "| Métrica | Sem RAG (LLM Pura) | Com RAG + Estruturado | Diferença |",
        "| :--- | :---: | :---: | :---: |",
        f"| **Respostas Corretas** | {sem['corretas']}/{sem['avaliadas']} ({sem['taxa_acerto']:.1f}%) | {com['corretas']}/{com['avaliadas']} ({com['taxa_acerto']:.1f}%) | {com['taxa_acerto'] - sem['taxa_acerto']:+.1f} p.p. |",
        f"| **Respostas Parciais** | {sem['parciais']} | {com['parciais']} | {com['parciais'] - sem['parciais']:+d} |",
        f"| **Respostas Incorretas** | {sem['incorretas']} | {com['incorretas']} | {com['incorretas'] - sem['incorretas']:+d} |",
        f"| **Taxa de Alucinação** | {sem['alucinacoes']}/{sem['avaliadas_aluc']} ({sem['taxa_alucinacao']:.1f}%) | {com['alucinacoes']}/{com['avaliadas_aluc']} ({com['taxa_alucinacao']:.1f}%) | {com['taxa_alucinacao'] - sem['taxa_alucinacao']:+.1f} p.p. |",
        f"| **Tempo Médio de Resposta** | {sem['tempo_medio']:.3f} s | {com['tempo_medio']:.3f} s | {com['tempo_medio'] - sem['tempo_medio']:+.3f} s |",
        f"| **Consumo Médio de Tokens** | {sem['tokens_medio']:.1f} tokens | {com['tokens_medio']:.1f} tokens | {com['tokens_medio'] - sem['tokens_medio']:+.1f} tokens |",
        f"| **Consumo Total de Tokens** | {sem['tokens_total']} tokens | {com['tokens_total']} tokens | {com['tokens_total'] - sem['tokens_total']:+d} tokens |",
        "",
        "## 2. Desempenho por Categoria",
        "",
        "| Categoria | Corretas (Sem RAG) | Corretas (Com RAG) | Alucinações (Sem RAG) | Alucinações (Com RAG) |",
        "| :--- | :---: | :---: | :---: | :---: |",
    ]

    categorias = list(dict.fromkeys(r["categoria"] for r in linhas))
    for cat in categorias:
        s_cat = por_categoria[(cat, "SEM_RAG")]
        c_cat = por_categoria[(cat, "COM_RAG")]
        s_ok = sum(1 for r in s_cat if _norm(r["acerto"]) == "correta")
        c_ok = sum(1 for r in c_cat if _norm(r["acerto"]) == "correta")
        s_al = sum(1 for r in s_cat if _norm(r["alucinacao"]) == "sim")
        c_al = sum(1 for r in c_cat if _norm(r["alucinacao"]) == "sim")
        linhas_md.append(
            f"| `{cat}` | {s_ok}/{len(s_cat)} | {c_ok}/{len(c_cat)} | {s_al}/{len(s_cat)} | {c_al}/{len(c_cat)} |"
        )

    caminho_md.write_text("\n".join(linhas_md) + "\n", encoding="utf-8")
    print(f"Relatório gerado com sucesso em: {caminho_md}")


if __name__ == "__main__":
    gerar_relatorio()