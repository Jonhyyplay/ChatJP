# ChatJP Acadêmico — Assistente Institucional com RAG (IFMA Campus Imperatriz)

Assistente acadêmico baseado em **RAG (Retrieval-Augmented Generation)** e **roteamento de consultas estruturadas** para responder dúvidas sobre calendário acadêmico, horários, contatos, matrizes curriculares, ementas e regulamentos dos cursos do **IFMA — Campus Imperatriz**, sempre com citação explícita de documento e página.

- **Demonstração / Página do projeto:** https://jonhyyplay.github.io/ChatJP/

---

## Arquitetura do Projeto

```text
ChatJP/
├── extrair_pdfs.py              # Extração de texto por página dos PDFs oficiais (PyMuPDF)
├── preprocessing/               # Limpeza textual, chunking com overlap e metadados
├── query_router/                # Roteamento de intenções e consultas em JSONs estruturados
├── rag_integration.py           # Camada de IA (montagem de contexto, prompts, Gemma 4 / Gemini)
├── contracts.py                 # Contratos de dados compartilhados entre os módulos
├── web_app.py                   # Servidor HTTP local e API REST (/api/chat, /api/sugestoes)
├── web/                         # Interface web (HTML, CSS e JS)
├── api/index.py                 # Ponto de entrada serverless para deploy na Vercel
├── ChatJP.py                    # Interface CLI interativa com troca de modelos
├── evaluation/                  # Benchmark comparativo (Com RAG vs. Sem RAG)
├── data/
│   ├── raw/                     # PDFs institucionais do IFMA
│   ├── processed/               # documentos_paginas.json, chunks.json e estatísticas
│   └── structured/              # calendario.json, horarios.json e contatos.json
└── docs/                        # Documentação técnica (PREPROCESSAMENTO.md, ROTEAMENTO.md)
```

---

## Configuração do Ambiente

### 1. Instalar dependências

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Configurar variáveis de ambiente (`.env`)

Copie o arquivo de exemplo e preencha sua chave do [Google AI Studio](https://aistudio.google.com/apikey):

```bash
cp .env.example .env
```

### 3. Alternância de Modelos (Gemma 4 como padrão)

Por padrão, o ChatJP utiliza **`gemma-4-31b-it`** (modelo **open source**, sem consumo de cota paga da API), mas permite alternar facilmente para outros modelos:

- **Via `.env` (afeta CLI e camada RAG):**
  ```env
  CHATJP_MODEL=gemma-4-31b-it
  ```
  Outras opções compatíveis: `gemma-4-27b-it`, `gemini-2.5-flash`, `gemini-2.5-pro`.
- **Via CLI (`ChatJP.py`):**
  ```bash
  # Usa o padrão (Gemma 4)
  python3 ChatJP.py

  # Sobrescreve o modelo na execução
  python3 ChatJP.py --model gemini-2.5-flash
  ```
  Durante a conversa no terminal, também é possível trocar em tempo real com `/modelo <nome>` ou listar sugestões com `/modelos`.

---

## Como Executar Localmente

### Interface Web

```bash
python3 web_app.py
```

Acesse **`http://127.0.0.1:8000`** no navegador.

### Pipeline de Extração e Pré-processamento

```bash
# 1. Extrair texto dos PDFs em data/raw/
python3 extrair_pdfs.py

# 2. Limpar textos e gerar data/processed/chunks.json com overlap
python3 -m preprocessing
```

### Testes Automatizados

```bash
python3 -m unittest discover -s preprocessing/tests -v
python3 -m unittest discover -s query_router/tests -v
```

---

## Deploy na Vercel

O repositório já está configurado para deploy direto na **Vercel** (Python Serverless Runtime + arquivos estáticos servidos pela CDN):

- `vercel.json` — mapeia `/` e `/static/*` para `web/` e `/api/*` para `api/index.py`.
- `api/index.py` — expõe o `ChatbotHTTPHandler` no formato esperado pela Vercel.
- `.vercelignore` — exclui PDFs brutos (`data/raw/`), testes e arquivos locais para manter o bundle leve.

**Passos no painel da Vercel:**
1. Importar o repositório `Jonhyyplay/ChatJP`.
2. Em **Settings → Environment Variables**, configurar:
   - `GEMINI_API_KEY` = sua chave do Google AI Studio
   - `CHATJP_MODEL` = `gemma-4-31b-it` *(padrão recomendado)*
3. Clicar em **Deploy**.

---

## Documentação Adicional

- [Pré-processamento, Chunking e Overlap](docs/PREPROCESSAMENTO.md)
- [Roteamento de Consultas Estruturadas](docs/ROTEAMENTO.md)
