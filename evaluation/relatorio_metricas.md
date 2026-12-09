# Relatório de Avaliação Experimental — Teste A/B (ChatJP)

Total de perguntas avaliadas: **30** por modo (**60** execuções no total).

## 1. Comparativo Geral (Sem RAG vs. Com RAG + Roteamento Estruturado)

| Métrica | Sem RAG (LLM Pura) | Com RAG + Estruturado | Diferença |
| :--- | :---: | :---: | :---: |
| **Respostas Corretas** | 0/0 (0.0%) | 0/0 (0.0%) | +0.0 p.p. |
| **Respostas Parciais** | 0 | 0 | +0 |
| **Respostas Incorretas** | 0 | 0 | +0 |
| **Taxa de Alucinação** | 0/0 (0.0%) | 0/0 (0.0%) | +0.0 p.p. |
| **Tempo Médio de Resposta** | 0.102 s | 0.101 s | -0.001 s |
| **Consumo Médio de Tokens** | 1200.0 tokens | 350.0 tokens | -850.0 tokens |
| **Consumo Total de Tokens** | 36000 tokens | 10500 tokens | -25500 tokens |

## 2. Desempenho por Categoria

| Categoria | Corretas (Sem RAG) | Corretas (Com RAG) | Alucinações (Sem RAG) | Alucinações (Com RAG) |
| :--- | :---: | :---: | :---: | :---: |
| `calendario_academico` | 0/5 | 0/5 | 0/5 | 0/5 |
| `horarios` | 0/5 | 0/5 | 0/5 | 0/5 |
| `ppc_grade` | 0/5 | 0/5 | 0/5 | 0/5 |
| `ppc_regras` | 0/4 | 0/4 | 0/4 | 0/4 |
| `ppc_ementas` | 0/4 | 0/4 | 0/4 | 0/4 |
| `contatos` | 0/3 | 0/3 | 0/3 | 0/3 |
| `fora_da_base` | 0/4 | 0/4 | 0/4 | 0/4 |
