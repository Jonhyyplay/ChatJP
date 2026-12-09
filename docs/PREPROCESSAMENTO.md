# Pré-processamento Textual, Chunking e Metadados

Documentação da etapa do **Integrante 02 (Branch `feature/chunking`)**, responsável por limpar os textos extraídos dos PDFs institucionais do IFMA Campus Imperatriz, dividi-los em trechos (*chunks*) com sobreposição (*overlap*) e preservar os metadados conforme o contrato compartilhado em `contracts.py`.

---

## Arquitetura do Módulo (`preprocessing/`)

```text
preprocessing/
├── __init__.py          # API pública do pacote
├── __main__.py          # Interface de linha de comando (python -m preprocessing)
├── limpeza.py           # Limpeza textual e remoção automática de cabeçalhos repetidos
├── metadados.py         # Classificação de categorias, cursos e geração de ChunkDocumental
├── chunking.py          # Algoritmo de divisão com overlap e respeito a fronteiras
├── pipeline.py          # Orquestração completa e geração de chunks.json + estatísticas
└── tests/
    └── test_preprocessing.py
```

---

## Etapas do Pipeline

1. **Detecção automática de cabeçalhos e rodapés repetidos (`limpeza.py`):**
   - Agrupa páginas por documento e identifica linhas que se repetem nas extremidades em pelo menos 30% das páginas (mínimo de 3 ocorrências), removendo ruídos como `PPC do Curso Técnico em Informática ❚Campus Imperatriz` e numeração isolada de página.
2. **Normalização e limpeza textual (`limpeza.py`):**
   - Normalização Unicode (`NFC`), remoção de caracteres invisíveis de controle, junção de palavras hifenizadas na quebra de linha (`palavra-\ncontinuação`), compactação de pontilhados de sumário e normalização de espaços preservando quebras de parágrafo (`\n\n`).
3. **Chunking com Overlap (`chunking.py`):**
   - **Tamanho alvo padrão:** `800` caracteres (calibrado para caber com folga no limite de `5` chunks / `6000` caracteres da camada de contexto em `rag_integration.py`).
   - **Overlap padrão:** `150` caracteres (~18,75%), alinhado a início de palavra para evitar cortes no meio de termos e preservar continuidade semântica entre trechos adjacentes.
   - **Corte consciente de fronteiras:** prioriza `\n\n` (parágrafo) → fim de sentença (`.`, `!`, `?`) → `\n` → espaço entre palavras.
   - **Absorção de fragmentos finais curtos:** trechos residuais menores que `80` caracteres são incorporados ao chunk anterior quando cabem com folga, evitando ruído na indexação TF-IDF.
4. **Preservação de Metadados (`metadados.py`):**
   - Cada trecho é serializado exatamente no contrato `contracts.ChunkDocumental` (`id`, `documento`, `pagina`, `categoria`, `texto`), com ID determinístico (`<doc_slug>_p<NNN>_c<NNN>`) e classificação automática entre `calendario`, `horarios`, `curriculo`, `ementa` e `regulamento`.

---

## Resultados na Base Atual do IFMA

- **Entrada:** `data/processed/documentos_paginas.json` (9 PDFs, `507` páginas)
- **Páginas vazias ignoradas:** `3`
- **Saída:** `data/processed/chunks.json` (**`1.593` chunks**)
- **Tamanho dos chunks:** mínimo `6` | mediana `691` | média `631,4` | máximo `799` caracteres
- **Distribuição por categoria:** `curriculo` (935), `ementa` (568), `calendario` (49), `regulamento` (34), `horarios` (7)

---

## Como Executar e Testar

```bash
# Gerar data/processed/chunks.json e data/processed/chunks_estatisticas.json
python3 -m preprocessing

# Exemplo com parâmetros personalizados
python3 -m preprocessing --chunk-size 1000 --overlap 200

# Rodar a suíte de testes unitários e de integração
python3 -m unittest discover -s preprocessing/tests -v
```
