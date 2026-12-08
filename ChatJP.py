import os
import sys
from dotenv import load_dotenv
from google import genai
from google.genai import types


def criar_chat(client: genai.Client):
    """Cria uma sessão de chat configurada a partir de um cliente Gemini ativo."""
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

    return client.chats.create(model="gemini-4-hydrogen", config=config)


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


def main() -> None:
    load_dotenv()

    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        print(
            "Erro: variável GEMINI_API_KEY não encontrada.\n"
            "Crie um arquivo .env baseado em .env.example e informe sua chave de API.",
            file=sys.stderr,
        )
        sys.exit(1)

    http_options = types.HttpOptions(
        timeout=60_000,  # 60 segundos por requisição (em ms)
        retry_options=types.HttpRetryOptions(attempts=2),
    )

    with genai.Client(api_key=api_key, http_options=http_options) as client:
        chat = criar_chat(client)

        print('ChatJP iniciado! Digite "fim" para encerrar.\n')

        try:
            while True:
                prompt = input("Esperando prompt: ").strip()

                if not prompt:
                    continue

                if prompt.lower() == "fim":
                    break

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
