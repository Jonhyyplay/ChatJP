# Integração RAG e LLM (`rag_integration.py` e `ChatJP.py`)

Levantamento técnico fiel ao código atual da `main` sobre a camada de integração com a LLM (`rag_integration.py`) e a interface de linha de comando (`ChatJP.py`).

## 1. Visão geral dos arquivos

- **`rag_integration.py`**: pipeline RAG em 4 etapas — configurações/regras, montagem de contexto (`montar_contexto`), chamada ao cliente Google GenAI com medição de latência, tokens e `finish_reason` (`criar_cliente_genai`, `gerar_resposta_llm`) e empacotamento no contrato `contracts.RespostaAssistente` (`responder_rag`).
- **`ChatJP.py`**: cliente CLI interativo com streaming (`chat.send_message_stream`), histórico de conversa (`exibir_historico`) e alternância de modelos em tempo de execução (`--model`/`-m`, `/modelo <nome>`, `/modelos`).

## 2. Formatação do contexto recuperado (`montar_contexto`)

- **Filtragem e ordenação**: descarta `ChunkRecuperado` com `score < SCORE_MINIMO_RELEVANCIA` (`0.12`) e ordena os candidatos por `score` decrescente.
- **Limites de janela**:
  - `MAX_CHUNKS_CONTEXTO = 5` (máximo de 5 trechos enviados).
  - `MAX_CARACTERES_CONTEXTO = 6000` (teto de ~1.500 tokens). A contagem é exata: soma os blocos **e** os separadores `"\n\n---\n\n"` (`SEPARADOR_CONTEXTO`), e interrompe a inclusão quando o próximo bloco estouraria o teto.
  - O primeiro bloco nunca é descartado: se sozinho passar de `6000` caracteres, é truncado e termina com `...`.
- **Formato de cada bloco enviado à LLM**:

  ```text
  [Fonte N | <chunk.documento> | p. <chunk.pagina ou "página n/d">]
  <chunk.texto.strip()>
  ```

- **Prompt de usuário no modo `com_rag`**:

  ```text
  Contexto documental:
  <contexto>

  Pergunta do usuário:
  <pergunta>
  ```

## 3. Regras de fundamentação e anti-alucinação

- **`SYSTEM_PROMPT_RAG`** (enviado como `system_instruction` no modo `com_rag` quando há contexto):
  - Persona: assistente acadêmico oficial do IFMA Campus Imperatriz (`ChatJP`).
  - Exige resposta baseada **exclusivamente** nos trechos fornecidos.
  - Regras obrigatórias:
    1. Citar o **nome do documento** e a **página** de cada informação usada.
    2. Se os trechos não contiverem a resposta, informar que não encontrou a informação na base oficial — **nunca inventar dados**.
    3. Ser objetivo, claro e responder em português.
- **Curto-circuito sem evidência**: no modo `com_rag`, se nenhum chunk atingir `SCORE_MINIMO_RELEVANCIA`, `responder_rag()` **não chama a LLM** e retorna `RespostaAssistente` com `resposta = MENSAGEM_SEM_EVIDENCIA`, `fontes = []`, `tokens_entrada = 0`, `tokens_saida = 0`, `latencia_ms = 0.0` e `sem_evidencia = True`.
- **Falha de geração não é "sem evidência"**: se a LLM for chamada e devolver texto vazio, `responder_rag()` levanta `RuntimeError("A LLM não retornou texto na geração (finish_reason=...)")`. Quando há texto, `sem_evidencia` é sempre `False`, pois a ausência de evidência documental já foi tratada antes da chamada.
- **Avisos de interrupção**: se `finish_reason == "MAX_TOKENS"`, anexa ao texto o aviso de resposta interrompida pelo limite de tokens de saída; se for outro valor diferente de `STOP`/`FINISH_REASON_UNSPECIFIED`, anexa aviso de geração encerrada antecipadamente com o motivo.

## 4. Comportamento: `com_rag` vs. `sem_rag`

| Aspecto | `com_rag` | `sem_rag` |
| --- | --- | --- |
| **Contexto documental** | Top-5 chunks com `score >= 0.12` (até `6.000` caracteres) | Nenhum (`contexto = None`); envia apenas a pergunta pura |
| **`system_instruction`** | `SYSTEM_PROMPT_RAG` (fidelidade estrita + citação obrigatória) | `SYSTEM_PROMPT_SEM_RAG` (assistente acadêmico genérico em português) |
| **Temperatura** | `TEMPERATURA_RAG = 0.2` | `0.5` |
| **Limite de saída** | `MAX_OUTPUT_TOKENS = 600` | `MAX_OUTPUT_TOKENS = 600` |
| **Fontes retornadas** | `FonteReferencia.de_chunk(chunk, score=round(score, 4))` só dos chunks incluídos no contexto | Lista vazia |
| **Curto-circuito `sem_evidencia`** | Ativo quando nenhum chunk passa de `0.12` (0 tokens gastos) | Não se aplica |

> No `web_app.py`, o modo `sem_rag` chama `responder_rag(..., chunks_recuperados=[], modo="sem_rag")`; a interface descreve esse modo como "envia apenas a pergunta diretamente para a LLM, sem consulta aos documentos oficiais".

## 5. Modelos suportados e configuração

- **Modelo padrão**: `gemini-3.5-flash-lite` (`MODELO_PADRAO_DEFAULT` em `rag_integration.py` e `MODELO_PADRAO` em `ChatJP.py`).
- **Modelos listados** (`MODELOS_DISPONIVEIS` em `rag_integration.py` e `MODELOS_SUGERIDOS` em `ChatJP.py`, mesma lista e mesma ordem; o padrão vem primeiro):
  - `gemini-3.5-flash-lite` (**padrão**)
  - `gemma-4-31b-it` (alternativa open source; constante `MODELO_PADRAO_GEMMA` preservada)
  - `gemma-4-27b-it`
  - `gemini-2.5-flash`
  - `gemini-2.5-pro`
- **Resolução do modelo**:
  - `rag_integration.py`: `obter_modelo_padrao()` carrega o `.env` e retorna `CHATJP_MODEL` ou `gemini-3.5-flash-lite`. `gerar_resposta_llm()` e `responder_rag()` recebem `modelo=None` por padrão e resolvem o modelo **no momento da chamada**.
  - `ChatJP.py`: `obter_modelo_ativo()` prioriza `--model`/`-m` → `CHATJP_MODEL` → `gemini-3.5-flash-lite`; troca interativa via `/modelo <nome>` (inicia nova sessão) e listagem via `/modelos`.
- **Erros de chamada**: qualquer exceção do cliente é reempacotada em `RuntimeError("Falha ao gerar resposta no modelo '<modelo>': <erro>")`, o que o `web_app.py` converte em HTTP `500`.

## 6. Timeouts, retry e latência de ponta a ponta

| Camada | Configuração atual |
| --- | --- |
| **Backend** (`rag_integration.criar_cliente_genai`) | `timeout=25_000` ms (**25 s**) e `HttpRetryOptions(attempts=1)` — **sem retry** |
| **Frontend** (`web/app.js`, `AbortController`) | aborta o `fetch` em **45 s** (`45000` ms) |
| **Vercel** (`vercel.json`, `functions["api/index.py"]`) | `maxDuration: 60` s |
| **CLI** (`ChatJP.py`) | `timeout=60_000` ms (60 s) e `attempts=2` — configuração própria da CLI, não afeta a web |

- **Coerência**: 25 s (backend) < 45 s (navegador) < 60 s (Vercel). Uma chamada lenta falha no backend com erro explícito antes de o navegador abortar ou a Vercel encerrar a função.
- **Por que sem retry**: com timeout de 25 s, uma segunda tentativa somaria até ~50 s e estouraria o limite do frontend (45 s); por isso `attempts=1`.

## 7. Contagem de tokens e medição de latência

- **Latência (`latencia_ms`)**: medida apenas em torno de `generate_content(...)` com `time.perf_counter()`, convertida para ms com 2 casas decimais.
- **Tokens**: extraídos de `response.usage_metadata`:
  - `tokens_entrada = int(getattr(usage, "prompt_token_count", 0) or 0)`
  - `tokens_saida = int(getattr(usage, "candidates_token_count", 0) or 0)`
- **Motivo de parada (`finish_reason`)**: `_extrair_finish_reason()` lê o primeiro candidato da resposta e normaliza o nome (ex.: `STOP`, `MAX_TOKENS`); `gerar_resposta_llm()` devolve a tupla `(texto, tokens_entrada, tokens_saida, latencia_ms, finish_reason)`.
- **Texto de saída**: `(getattr(response, "text", None) or "").strip()`. No histórico da CLI, `exibir_historico()` concatena `part.text` ignorando partes internas marcadas com `thought=True`.
