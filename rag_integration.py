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
MODELO_PADRAO_DEFAULT = "gemini-3.5-flash-lite"
MODELOS_DISPONIVEIS: tuple[str, ...] = (
    "gemini-3.5-flash-lite",
    "gemma-4-31b-it",
    "gemma-4-27b-it",
    "gemini-2.5-flash",
    "gemini-2.5-pro",
)


def obter_modelo_padrao() -> str:
    """Retorna o modelo configurado em CHATJP_MODEL ou gemini-3.5-flash-lite por padrão."""
    load_dotenv()
    return (os.getenv("CHATJP_MODEL") or MODELO_PADRAO_DEFAULT).strip()


MODELO_PADRAO = obter_modelo_padrao()  # Usa o modelo do .env ou gemini-3.5-flash-lite como padrão
MAX_CHUNKS_CONTEXTO = 5  # Máximo de 5 trechos por pergunta (evita excesso de ruído)
MAX_CARACTERES_CONTEXTO = 6000  # Teto de caracteres enviados (~1.500 tokens) para controlar a janela
MAX_OUTPUT_TOKENS = 600  # Teto de tokens na resposta da IA (respostas objetivas e rápidas)
SCORE_MINIMO_RELEVANCIA = 0.12  # Nota mínima de similaridade para aceitar um trecho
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


SEPARADOR_CONTEXTO = "\n\n---\n\n"  # Separador entre blocos de fontes no contexto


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
    total_caracteres = 0  # Contador exato (blocos + separadores) para não estourar max_caracteres

    # Passo 2.2: Pega até 'max_chunks' trechos e monta o cabeçalho de cada fonte.
    for item in candidatos[:max_chunks]:
        chunk = item.chunk  # Pega os dados do trecho (documento, página, texto)
        pagina_str = f"p. {chunk.pagina}" if chunk.pagina is not None else "página n/d"  # Formata a página

        bloco = (  # Monta o "carimbo" de origem + conteúdo do trecho
            f"[Fonte {len(blocos) + 1} | {chunk.documento} | {pagina_str}]\n"
            f"{chunk.texto.strip()}"
        )

        # Passo 2.3: Garante que o primeiro bloco e os separadores nunca ultrapassem max_caracteres.
        if not blocos:
            if len(bloco) > max_caracteres:
                bloco = (
                    bloco[: max_caracteres - 3].rstrip() + "..."
                    if max_caracteres > 3
                    else bloco[:max_caracteres]
                )
            tamanho_adicional = len(bloco)
        else:
            tamanho_adicional = len(SEPARADOR_CONTEXTO) + len(bloco)
            if total_caracteres + tamanho_adicional > max_caracteres:
                break

        blocos.append(bloco)  # Adiciona o bloco formatado na lista
        chunks_utilizados.append(item)  # Registra que este trecho foi usado (para citar na Etapa 4)
        total_caracteres += tamanho_adicional  # Atualiza o total exato de caracteres

    # Passo 2.4: Junta todos os blocos com "---" entre eles e devolve também os trechos usados.
    return SEPARADOR_CONTEXTO.join(blocos), chunks_utilizados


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
        timeout=25_000,  # Espera no máximo 25 segundos por resposta (dentro do limite da Vercel)
        retry_options=types.HttpRetryOptions(attempts=1),  # 1 tentativa (evita estourar timeout do front/Vercel)
    )
    return genai.Client(api_key=chave, http_options=http_options)  # Cria e devolve o cliente pronto


def _extrair_finish_reason(response: object) -> str | None:
    """Extrai o motivo de encerramento (finish_reason) do primeiro candidato da LLM."""
    candidatos = getattr(response, "candidates", None) or []
    if not candidatos:
        return None
    motivo = getattr(candidatos[0], "finish_reason", None)
    if motivo is None:
        return None
    nome = getattr(motivo, "name", None) or str(motivo)
    return nome.split(".")[-1].upper()


def gerar_resposta_llm(
    pergunta: str,  # Pergunta digitada pelo usuário
    contexto: str | None = None,  # Texto montado na Etapa 2 (ou None se for sem RAG)
    modo: ModoResposta = "com_rag",  # Define se usa documentos ou IA pura
    modelo: str | None = None,  # Nome do modelo (None -> lê CHATJP_MODEL ou padrão)
    client: genai.Client | None = None,  # Cliente opcional (útil para testes)
) -> tuple[str, int, int, float, str | None]:
    modelo_efetivo = (modelo or obter_modelo_padrao()).strip()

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
    try:
        if client is not None:
            response = client.models.generate_content(  # Usa o cliente já aberto
                model=modelo_efetivo,
                contents=prompt_usuario,
                config=config,
            )
        else:
            with criar_cliente_genai() as novo_client:  # Abre e fecha o cliente automaticamente
                response = novo_client.models.generate_content(
                    model=modelo_efetivo,
                    contents=prompt_usuario,
                    config=config,
                )
    except Exception as erro:
        raise RuntimeError(
            f"Falha ao gerar resposta no modelo '{modelo_efetivo}': {erro}"
        ) from erro
    latencia_ms = round((time.perf_counter() - inicio) * 1000.0, 2)  # Converte o tempo para milissegundos

    # Passo 3.4: Extrai texto gerado, motivo de parada (finish_reason) e tokens reais da API.
    texto = (getattr(response, "text", None) or "").strip()  # Pega a resposta em texto limpo
    finish_reason = _extrair_finish_reason(response)  # Identifica se parou normalmente (STOP) ou foi cortada
    usage = getattr(response, "usage_metadata", None)  # Pega os metadados de uso (se existirem)
    tokens_entrada = int(getattr(usage, "prompt_token_count", 0) or 0)  # Tokens enviados
    tokens_saida = int(getattr(usage, "candidates_token_count", 0) or 0)  # Tokens gerados

    return texto, tokens_entrada, tokens_saida, latencia_ms, finish_reason  # Devolve tudo para a Etapa 4


# =============================================================================
# ETAPA 4: JUNTAR TUDO E DEVOLVER NO FORMATO DA INTERFACE (RespostaAssistente)
# Entrada: pergunta + chunks + modo | Saída: RespostaAssistente completa
# =============================================================================


def responder_rag(
    pergunta: str,  # Pergunta do usuário
    chunks_recuperados: list[ChunkRecuperado] | None = None,  # Trechos vindos da busca
    modo: ModoResposta = "com_rag",  # "com_rag" ou "sem_rag"
    modelo: str | None = None,  # Modelo usado (None -> lê CHATJP_MODEL ou padrão)
    client: genai.Client | None = None,  # Cliente opcional
) -> RespostaAssistente:
    contexto: str | None = None  # Começa vazio (usado só se modo == "com_rag")
    chunks_utilizados: list[ChunkRecuperado] = []  # Começa vazio

    # Passo 4.1: Se for COM RAG, monta o contexto (Etapa 2).
    if modo == "com_rag":
        contexto, chunks_utilizados = montar_contexto(chunks_recuperados or [])

        # Ausência real de evidências documentais: para aqui sem chamar a LLM.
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

    # Passo 4.2: Chama a LLM (Etapa 3) e pega texto, métricas reais e finish_reason.
    texto, tokens_entrada, tokens_saida, latencia_ms, finish_reason = gerar_resposta_llm(
        pergunta=pergunta,
        contexto=contexto,
        modo=modo,
        modelo=modelo,
        client=client,
    )

    # Passo 4.3: Diferencia falha na geração / interrupção de ausência de evidências documentais.
    if not texto:
        motivo = f" (finish_reason={finish_reason})" if finish_reason else ""
        raise RuntimeError(
            f"A LLM não retornou texto na geração{motivo}. Tente novamente."
        )

    if finish_reason == "MAX_TOKENS":
        texto = f"{texto}\n\n[Aviso: resposta interrompida por atingir o limite de tokens de saída.]"
    elif finish_reason and finish_reason not in ("STOP", "FINISH_REASON_UNSPECIFIED"):
        texto = f"{texto}\n\n[Aviso: geração encerrada antecipadamente ({finish_reason}).]"

    # Passo 4.4: Converte só os trechos usados em FonteReferencia para exibir na tela.
    fontes = [
        FonteReferencia.de_chunk(item.chunk, score=round(item.score, 4))  # Cria referência com documento, página e score
        for item in chunks_utilizados
    ]

    # Passo 4.5: Devolve o objeto final esperado pelo web_app.py.
    return RespostaAssistente(
        resposta=texto,  # Texto gerado pela IA
        modo=modo,  # Modo executado ("com_rag" ou "sem_rag")
        fontes=fontes,  # Lista de fontes reais consultadas
        tokens_entrada=tokens_entrada,  # Tokens de entrada reais
        tokens_saida=tokens_saida,  # Tokens de saída reais
        latencia_ms=latencia_ms,  # Tempo real em ms
        sem_evidencia=False,  # Houve geração válida (ausência de evidência já foi tratada no Passo 4.1)
    )
