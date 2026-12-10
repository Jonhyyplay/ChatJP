"""Interface de linha de comando (CLI) do ChatJP com alternância de modelos."""

from __future__ import annotations

import argparse
import os
import sys

from dotenv import load_dotenv
from google import genai
from google.genai import types

MODELO_PADRAO = "gemini-3.5-flash-lite"
MODELOS_SUGERIDOS: tuple[str, ...] = (
    "gemini-3.5-flash-lite",
    "gemma-4-31b-it",
    "gemma-4-27b-it",
    "gemini-2.5-flash",
    "gemini-2.5-pro",
)


def obter_modelo_ativo(modelo_cli: str | None = None) -> str:
    """Resolve o modelo priorizando flag CLI, depois CHATJP_MODEL (.env) e por fim gemini-3.5-flash-lite."""
    if modelo_cli and modelo_cli.strip():
        return modelo_cli.strip()
    return (os.getenv("CHATJP_MODEL") or MODELO_PADRAO).strip()


def criar_chat(client: genai.Client, modelo: str | None = None):
    """Cria uma sessão de chat configurada a partir de um cliente GenAI ativo."""
    modelo_escolhido = obter_modelo_ativo(modelo)
    config = types.GenerateContentConfig(
        candidate_count=1,
        temperature=0.5,
        top_p=0.95,
        top_k=35,
        safety_settings=[
            types.SafetySetting(
                category=types.HarmCategory.HARM_CATEGORY_HARASSMENT,
                threshold=types.HarmBlockThreshold.BLOCK_NONE,
            ),
            types.SafetySetting(
                category=types.HarmCategory.HARM_CATEGORY_HATE_SPEECH,
                threshold=types.HarmBlockThreshold.BLOCK_NONE,
            ),
            types.SafetySetting(
                category=types.HarmCategory.HARM_CATEGORY_SEXUALLY_EXPLICIT,
                threshold=types.HarmBlockThreshold.BLOCK_NONE,
            ),
            types.SafetySetting(
                category=types.HarmCategory.HARM_CATEGORY_DANGEROUS_CONTENT,
                threshold=types.HarmBlockThreshold.BLOCK_NONE,
            ),
        ],
    )

    return client.chats.create(model=modelo_escolhido, config=config)


def exibir_historico(chat) -> None:
    """Imprime o histórico completo da conversa no terminal."""
    historico = chat.get_history()
    if not historico:
        return

    print("\n================ HISTÓRICO ================\n")
    for message in historico:
        texto = "".join(
            part.text
            for part in (message.parts or [])
            if getattr(part, "text", None) and not getattr(part, "thought", False)
        )
        print(f"[{message.role}]: {texto}")
        print("-------------------------------------------")


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python ChatJP.py",
        description="ChatJP CLI — usa gemini-3.5-flash-lite por padrão e permite alternar entre modelos.",
    )
    parser.add_argument(
        "--model",
        "-m",
        default=None,
        help=(
            f"Nome do modelo a utilizar (padrão: CHATJP_MODEL ou {MODELO_PADRAO}). "
            f"Sugestões: {', '.join(MODELOS_SUGERIDOS)}"
        ),
    )
    return parser.parse_args()


def main() -> None:
    load_dotenv()
    args = _parse_args()

    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        print(
            "Erro: variável GEMINI_API_KEY não encontrada.\n"
            "Crie um arquivo .env baseado em .env.example e informe sua chave de API.",
            file=sys.stderr,
        )
        sys.exit(1)

    modelo_atual = obter_modelo_ativo(args.model)

    http_options = types.HttpOptions(
        timeout=60_000,  # 60 segundos por requisição (em ms)
        retry_options=types.HttpRetryOptions(attempts=2),
    )

    with genai.Client(api_key=api_key, http_options=http_options) as client:
        chat = criar_chat(client, modelo=modelo_atual)

        print(f'ChatJP iniciado com o modelo "{modelo_atual}"!')
        print('Comandos: "/modelo <nome>" para trocar de modelo, "/modelos" para listar, "fim" para sair.\n')

        try:
            while True:
                prompt = input("Esperando prompt: ").strip()

                if not prompt:
                    continue

                if prompt.lower() == "fim":
                    break

                if prompt.lower() == "/modelos":
                    print(f"Modelo atual: {modelo_atual}")
                    print("Modelos sugeridos:", ", ".join(
                        MODELOS_SUGERIDOS), "\n")
                    continue

                if prompt.lower().startswith("/modelo "):
                    novo_modelo = prompt.split(maxsplit=1)[1].strip()
                    if novo_modelo:
                        modelo_atual = novo_modelo
                        chat = criar_chat(client, modelo=modelo_atual)
                        print(
                            f'Modelo alterado para "{modelo_atual}" (nova sessão iniciada).\n')
                    continue

                print("\nResposta: ", end="", flush=True)
                try:
                    for chunk in chat.send_message_stream(prompt):
                        if chunk.text:
                            print(chunk.text, end="", flush=True)
                    print("\n")
                except Exception as erro:
                    print(f"\n[Erro ao gerar resposta]: {erro}\n")
        except (KeyboardInterrupt, EOFError):
            print("\nConversa encerrada.")

        exibir_historico(chat)


if __name__ == "__main__":
    main()
