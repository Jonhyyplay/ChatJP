# Integrante 07 — Consultas estruturadas e roteamento

Branch: `feature/query-routing` · Pasta: `query_router/`

## O que este módulo faz

Antes de gastar tokens com a LLM, o roteador lê a pergunta e decide o caminho:

| Intenção | Exemplo | Caminho |
|---|---|---|
| `calendario` | "Vai ter aula amanhã?", "Quando é o SEMIC?", "Quais dias tem aula essa semana?" | `data/structured/calendario.json` |
| `horario` | "Quais aulas o 1º período tem na segunda?", "Quem dá aula de Algoritmos?", "Próxima aula do C.C I?" | `data/structured/horarios.json` (+ calendário) |
| `contato` | "E-mail do gabinete?", "Horário da biblioteca?" | `data/structured/contatos.json` (+ funcionamento de setores) |
| `rag` | "Pré-requisitos de IA?", ementas, regras do PPC, qualquer outra | Encaminha ao RAG (Integrantes 03 e 04) |

As consultas diretas **não usam a LLM**: respondem em cerca de 1 ms, gastam 0 tokens e citam o PDF e a página de origem.

## Como funciona (4 etapas)

1. **Normalização** (`normalizacao.py`): minúsculas, sem acentos. "Amanhã" → "amanha".
2. **Intenção** (`intencoes.py`): cada intenção tem palavras-chave com pesos. A de maior pontuação vence, e cada trecho da pergunta conta uma vez só. Se nada passar de 2 pontos, ou se o RAG empatar, a pergunta vai para o RAG (o caminho seguro). Regra extra: uma pergunta que cita uma **turma e um dia** é de horário, mesmo sem palavra-chave.
3. **Datas, turno e turma** (`datas.py`, `consultas.py`):
   - Datas: "hoje", "amanhã", "depois de amanhã", "sexta", "próxima sexta", "15/12", "20 de novembro", "dia 20", "essa semana", "semana que vem", "fim de semana", "agora", "próxima aula".
   - Turno: manhã, tarde, noite.
   - Turma: "C.C V", "CC V", "5º período", "quinto período".
4. **Consulta** (`consultas.py`): busca nos JSONs do Integrante 01 e cruza calendário com grade. Exemplo: aulas pedidas para um feriado vêm com o aviso de que não haverá aula.

## Regras de honestidade (pedidas no guia de correção)

- **Dado inexistente → diz que não encontrou**, sem inventar nem devolver um registro padrão. Vale para curso fora da base (Medicina), período sem grade (2º), ano fora do calendário (2027), setor ausente (restaurante) e contatos vazios (coordenações, secretaria).
- **Contato vazio → sugere um contato que existe** (o Gabinete).
- **Vários resultados → mostra todos**, sem ficar preso no primeiro. Exemplo: "e-mail do Gabinete e da Comunicação".
- **Grade de 2024.1 → toda resposta de horário avisa** que pode estar desatualizada. Se a grade de uma turma estiver incompleta, isso também é avisado.
- **Datas com `revisao_manual: true`** aparecem como "data provável, a confirmar".
- **"Qual minha próxima aula?" sem turma → pergunta a turma** (rota `esclarecimento` do contrato).

## Como rodar

```bash
python -m query_router --demo                    # perguntas de exemplo
python -m query_router "Vai ter aula amanhã?"    # uma pergunta
python -m query_router                           # modo interativo
python -m query_router --avaliar                 # mede o acerto do roteamento
python -m unittest discover -s query_router/tests -t .   # 42 testes
```

Usa só a biblioteca padrão do Python. Os testes usam uma cópia dos dados reais em `query_router/tests/dados/`, então funcionam mesmo antes da branch `feature/document-loader` ser juntada.

## Integração com o site (web_app.py): para o Integrante 04/05

O módulo já devolve o contrato `ResultadoConsultaEstruturada` do `contracts.py`:

```python
from query_router import RoteadorConsultas

roteador = RoteadorConsultas()               # lê data/structured/
resposta = roteador.responder(pergunta)      # RespostaRoteada (texto pronto + metadados)
contrato = resposta.para_contrato()          # contracts.ResultadoConsultaEstruturada

if resposta.rota == "estruturada":
    texto = resposta.resposta                # já formatado, com avisos
    fontes = contrato.fontes                 # list[FonteReferencia] (documento + página)
    # modo="estruturado", tokens 0
else:
    ...                                      # seguir para o RAG
```

No `web_app.py`, isso substitui `_simular_roteamento_estruturado()` e os textos fixos do bloco "1) Consultas objetivas" de `responder_mock()`. Rotas devolvidas: `calendario`, `horarios`, `contatos`, `misto` (calendário + grade), `rag` e `esclarecimento`.

## Resultados da avaliação (`python -m query_router --avaliar`)

| Conjunto | Perguntas | Acerto |
|---|---|---|
| Ajuste: primeira versão, dados de exemplo | 52 | 90,4% |
| Ajuste: após correções | 52 | 98,1% |
| Perguntas novas, escritas depois (medidas antes de qualquer ajuste) | 20 | 85,0% |
| **Benchmark do Integrante 06, escrito por outra pessoa (1ª medição)** | 30 | **90,0% (27/30)** |
| Benchmark do Integrante 06, após corrigir 2 erros | 30 | 93,3% (28/30) |

- O número mais justo é o **90% no benchmark do grupo**: as perguntas foram escritas sem conhecer o roteador.
- Nas perguntas novas, todos os erros foram para o RAG, nunca para uma resposta estruturada errada. **O erro vai para o lado seguro.**
- Depois de corrigidos, os conjuntos deixam de ser teste independente. Por isso a tabela mostra também a primeira medição.
- Tempo médio por pergunta: cerca de 1 ms, sem chamar a LLM.

## Limitações conhecidas

- A intenção é decidida por palavras-chave. Vocabulário não previsto vai para o RAG (o caminho seguro).
- Perguntas com duas partes de tipos diferentes ("horário da biblioteca **e** duração da hora-aula") são respondidas só na parte estruturada.
- A grade da base é de **2024.1** e está incompleta (C.C III, V e VII só têm segunda-feira). Não traz salas.
- A base não tem contatos de professores nem das coordenações e da secretaria.
- Sábados letivos não aparecem no calendário extraído, então o sistema considera sábado sem aula.
- "Próxima sexta" é ambíguo em português. Aqui significa a sexta seguinte, e se hoje já for sexta, a da semana que vem.
- As regras de dia letivo (semestre, etapas) valem para o nível superior. Para o técnico, o sistema considera só feriados, férias e fins de semana.
