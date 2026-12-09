"""Integração RAG do ChatJP (camada de IA, prompts e fontes).

Resumo direto do fluxo (4 etapas):
  1. Configurações -> define o modelo, limites e regras de resposta.
  2. Contexto      -> filtra, ordena e junta os melhores trechos dos PDFs.
  3. Chamada IA    -> envia tudo para o Gemma 4 e mede tempo + tokens.
  4. Resposta      -> devolve o texto + lista de fontes no formato da interface.
"""

from __future__ import annotations

import os  # Lê variáveis de ambiente (como a chave da API)
import time  # Mede quanto tempo a IA demorou para responder

from dotenv import load_dotenv  # Carrega as variáveis do arquivo .env
from google import genai  # Biblioteca oficial do Google para chamar o Gemma/Gemini
from google.genai import types  # Tipos de configuração da API (temperatura, timeout, etc.)

from contracts import (  # Contratos compartilhados com o resto do projeto
    ChunkRecuperado,  # Trecho de documento + nota de similaridade (score)
    FonteReferencia,  # Fonte formatada para aparecer na interface
    ModoResposta,  # Tipo do modo: "com_rag", "sem_rag" ou "estruturado"
    RespostaAssistente,  # Objeto final que a interface web espera receber
)


# =============================================================================
# ETAPA 1: CONFIGURAÇÕES E REGRAS (O QUE A IA PODE OU NÃO FAZER)
# =============================================================================

load_dotenv()  # Carrega o arquivo .env antes de ler CHATJP_MODEL

MODELO_PADRAO_GEMMA = "gemma-4-31b-it"
MODELOS_DISPONIVEIS: tuple[str, ...] = (
    "gemma-4-31b-it",
    "gemma-4-27b-it",
    "gemini-2.5-flash",
    "gemini-2.5-pro",
)


def obter_modelo_padrao() -> str:
    """Retorna o modelo configurado em CHATJP_MODEL ou o Gemma 4 open source por padrão."""
    load_dotenv()
    return (os.getenv("CHATJP_MODEL") or MODELO_PADRAO_GEMMA).strip()


MODELO_PADRAO = obter_modelo_padrao()  # Usa o modelo do .env ou Gemma 4 como padrão
MAX_CHUNKS_CONTEXTO = 5  # Máximo de 5 trechos por pergunta (evita excesso de ruído)
MAX_CARACTERES_CONTEXTO = 6000  # Teto de caracteres enviados (~1.500 tokens) para controlar a janela
MAX_OUTPUT_TOKENS = 600  # Teto de tokens na resposta da IA (respostas objetivas e rápidas)
SCORE_MINIMO_RELEVANCIA = 0.05  # Nota mínima de similaridade para aceitar um trecho
TEMPERATURA_RAG = 0.2  # Baixa = mais fiel aos documentos, menos chance de inventar dados

# Resposta fixa quando nenhum trecho relevante é encontrado na base.
MENSAGEM_SEM_EVIDENCIA = (
    "Não encontrei essa informação nos documentos oficiais disponíveis na base."
)

# Regra fixa enviada à IA no modo COM RAG (obriga fidelidade e citação).
SYSTEM_PROMPT_RAG = (
    "Você é o assistente acadêmico oficial do IFMA Campus Imperatriz (ChatJP). "
    "Responda à pergunta do usuário utilizando EXCLUSIVAMENTE os trechos de documentos "
    "fornecidos no contexto.\n"
    "Regras obrigatórias:\n"
    "1. Cite explicitamente o nome do documento e a página de cada informação usada.\n"
    "2. Se os trechos não contiverem a resposta, responda claramente que não encontrou "
    "essa informação na base oficial — nunca invente dados.\n"
    "3. Seja objetivo, claro e responda em português."
)

# Regra fixa no modo SEM RAG (usado para comparar a IA pura contra a IA com documentos).
SYSTEM_PROMPT_SEM_RAG = (
    "Você é um assistente acadêmico (ChatJP). "
    "Responda à pergunta do usuário de forma clara e objetiva em português."
)


# =============================================================================
# ETAPA 2: MONTAR O CONTEXTO (FILTRAR, ORDENAR E FORMATAR OS TRECHOS)
# Entrada: lista de trechos com score | Saída: texto pronto + trechos usados
# =============================================================================


def montar_contexto(
    chunks_recuperados: list[ChunkRecuperado],  # Trechos trazidos pela busca
    max_chunks: int = MAX_CHUNKS_CONTEXTO,  # Limite de quantidade de trechos
    max_caracteres: int = MAX_CARACTERES_CONTEXTO,  # Limite de tamanho do texto
    score_minimo: float = SCORE_MINIMO_RELEVANCIA,  # Nota mínima para aceitar o trecho
) -> tuple[str, list[ChunkRecuperado]]:
    # Passo 2.1: Remove trechos fracos e ordena do maior score para o menor.
    candidatos = sorted(
        (item for item in chunks_recuperados if item.score >= score_minimo),  # Filtra por nota mínima
        key=lambda item: item.score,  # Critério de ordenação: score
        reverse=True,  # Maior score primeiro ("mais quente" no topo)
    )

    blocos: list[str] = []  # Guarda os textos já formatados com cabeçalho
    chunks_utilizados: list[ChunkRecuperado] = []  # Guarda só os trechos que realmente couberam
    total_caracteres = 0  # Contador de caracteres para não estourar o limite

    # Passo 2.2: Pega até 'max_chunks' trechos e monta o cabeçalho de cada fonte.
    for item in candidatos[:max_chunks]:
        chunk = item.chunk  # Pega os dados do trecho (documento, página, texto)
        pagina_str = f"p. {chunk.pagina}" if chunk.pagina is not None else "página n/d"  # Formata a página

        bloco = (  # Monta o "carimbo" de origem + conteúdo do trecho
            f"[Fonte {len(blocos) + 1} | {chunk.documento} | {pagina_str}]\n"
            f"{chunk.texto.strip()}"
        )

        # Passo 2.3: Se este bloco passar do limite de caracteres, para de adicionar.
        if blocos and total_caracteres + len(bloco) > max_caracteres:
            break

        blocos.append(bloco)  # Adiciona o bloco formatado na lista
        chunks_utilizados.append(item)  # Registra que este trecho foi usado (para citar na Etapa 4)
        total_caracteres += len(bloco)  # Atualiza o total de caracteres

    # Passo 2.4: Junta todos os blocos com "---" entre eles e devolve também os trechos usados.
    return "\n\n---\n\n".join(blocos), chunks_utilizados


# =============================================================================
# ETAPA 3: CHAMAR A IA (GEMMA 4) E MEDIR TEMPO + TOKENS
# Entrada: pergunta + contexto | Saída: resposta, tokens e latência (ms)
# =============================================================================


def criar_cliente_genai(api_key: str | None = None) -> genai.Client:
    load_dotenv()  # Lê o arquivo .env na raiz do projeto
    chave = api_key or os.getenv("GEMINI_API_KEY")  # Pega a chave passada ou a do .env
    if not chave:  # Se não tiver chave, avisa com erro claro
        raise RuntimeError(
            "Variável GEMINI_API_KEY não encontrada. Configure-a no arquivo .env."
        )

    http_options = types.HttpOptions(  # Proteções de rede da chamada
        timeout=60_000,  # Espera no máximo 60 segundos por resposta
        retry_options=types.HttpRetryOptions(attempts=2),  # Tenta até 2 vezes se falhar
    )
    return genai.Client(api_key=chave, http_options=http_options)  # Cria e devolve o cliente pronto


def gerar_resposta_llm(
    pergunta: str,  # Pergunta digitada pelo usuário
    contexto: str | None = None,  # Texto montado na Etapa 2 (ou None se for sem RAG)
    modo: ModoResposta = "com_rag",  # Define se usa documentos ou IA pura
    modelo: str = MODELO_PADRAO,  # Nome do modelo (padrão: Gemma 4)
    client: genai.Client | None = None,  # Cliente opcional (útil para testes)
) -> tuple[str, int, int, float]:
    # Passo 3.1: Define o prompt e a temperatura conforme o modo.
    if modo == "com_rag" and contexto:
        system_prompt = SYSTEM_PROMPT_RAG  # Regras rígidas de citação
        prompt_usuario = (  # Cola o contexto antes da pergunta
            f"Contexto documental:\n{contexto}\n\n"
            f"Pergunta do usuário:\n{pergunta}"
        )
        temperatura = TEMPERATURA_RAG  # Temperatura baixa (0.2) para evitar alucinação
    else:
        system_prompt = SYSTEM_PROMPT_SEM_RAG  # Regra simples, sem documentos
        prompt_usuario = pergunta  # Envia só a pergunta pura
        temperatura = 0.5  # Temperatura moderada no modo sem RAG

    # Passo 3.2: Empacota as configurações da chamada.
    config = types.GenerateContentConfig(
        system_instruction=system_prompt,  # Regras de comportamento da IA
        temperature=temperatura,  # Controle de criatividade/fidelidade
        max_output_tokens=MAX_OUTPUT_TOKENS,  # Limite máximo de tamanho da resposta
    )

    # Passo 3.3: Chama a API medindo o tempo exato de resposta.
    inicio = time.perf_counter()  # Marca o horário de início
    if client is not None:
        response = client.models.generate_content(  # Usa o cliente já aberto
            model=modelo,
            contents=prompt_usuario,
            config=config,
        )
    else:
        with criar_cliente_genai() as novo_client:  # Abre e fecha o cliente automaticamente
            response = novo_client.models.generate_content(
                model=modelo,
                contents=prompt_usuario,
                config=config,
            )
    latencia_ms = round((time.perf_counter() - inicio) * 1000.0, 2)  # Converte o tempo para milissegundos

    # Passo 3.4: Extrai o texto gerado e a contagem real de tokens da API.
    texto = (response.text or "").strip()  # Pega a resposta em texto limpo
    usage = getattr(response, "usage_metadata", None)  # Pega os metadados de uso (se existirem)
    tokens_entrada = int(getattr(usage, "prompt_token_count", 0) or 0)  # Tokens enviados
    tokens_saida = int(getattr(usage, "candidates_token_count", 0) or 0)  # Tokens gerados

    return texto, tokens_entrada, tokens_saida, latencia_ms  # Devolve tudo para a Etapa 4


# =============================================================================
# ETAPA 4: JUNTAR TUDO E DEVOLVER NO FORMATO DA INTERFACE (RespostaAssistente)
# Entrada: pergunta + chunks + modo | Saída: RespostaAssistente completa
# =============================================================================


def responder_rag(
    pergunta: str,  # Pergunta do usuário
    chunks_recuperados: list[ChunkRecuperado] | None = None,  # Trechos vindos da busca
    modo: ModoResposta = "com_rag",  # "com_rag" ou "sem_rag"
    modelo: str = MODELO_PADRAO,  # Modelo usado (padrão: Gemma 4)
    client: genai.Client | None = None,  # Cliente opcional
) -> RespostaAssistente:
    contexto: str | None = None  # Começa vazio (usado só se modo == "com_rag")
    chunks_utilizados: list[ChunkRecuperado] = []  # Começa vazio

    # Passo 4.1: Se for COM RAG, monta o contexto (Etapa 2).
    if modo == "com_rag":
        contexto, chunks_utilizados = montar_contexto(chunks_recuperados or [])

        # Se nenhum trecho passou do filtro, para aqui e avisa que não há evidência.
        if not chunks_utilizados:
            return RespostaAssistente(
                resposta=MENSAGEM_SEM_EVIDENCIA,  # Mensagem honesta de falta de dado
                modo="com_rag",
                fontes=[],  # Nenhuma fonte usada
                tokens_entrada=0,  # Não gastou tokens (não chamou a IA)
                tokens_saida=0,
                latencia_ms=0.0,
                sem_evidencia=True,  # Flag avisando a interface que não houve evidência
            )

    # Passo 4.2: Chama o Gemma 4 (Etapa 3) e pega texto + métricas reais.
    texto, tokens_entrada, tokens_saida, latencia_ms = gerar_resposta_llm(
        pergunta=pergunta,
        contexto=contexto,
        modo=modo,
        modelo=modelo,
        client=client,
    )

    # Passo 4.3: Converte só os trechos usados em FonteReferencia para exibir na tela.
    fontes = [
        FonteReferencia.de_chunk(item.chunk, score=round(item.score, 4))  # Cria referência com documento, página e score
        for item in chunks_utilizados
    ]

    # Passo 4.4: Devolve o objeto final esperado pelo web_app.py.
    return RespostaAssistente(
        resposta=texto or MENSAGEM_SEM_EVIDENCIA,  # Texto da IA (ou fallback se vier vazio)
        modo=modo,  # Modo executado ("com_rag" ou "sem_rag")
        fontes=fontes,  # Lista de fontes reais consultadas
        tokens_entrada=tokens_entrada,  # Tokens de entrada reais
        tokens_saida=tokens_saida,  # Tokens de saída reais
        latencia_ms=latencia_ms,  # Tempo real em ms
        sem_evidencia=not bool(texto),  # True só se a resposta vier vazia
    )
