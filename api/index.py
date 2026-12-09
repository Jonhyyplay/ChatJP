"""Ponto de entrada serverless (Vercel Python Runtime) para a API do ChatJP."""

from __future__ import annotations

import sys
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from web_app import ChatbotHTTPHandler, normalizar_caminho_http  # noqa: E402

ROTAS_API_SEM_PREFIXO = {"/health", "/sugestoes", "/chat"}


class handler(ChatbotHTTPHandler):
    """Normaliza rotas recebidas na Vercel antes de repassar ao handler base."""

    def _normalizar_path_vercel(self) -> None:
        self.path = normalizar_caminho_http(self.path, getattr(self, "headers", None))

    def do_GET(self) -> None:
        self._normalizar_path_vercel()
        super().do_GET()

    def do_POST(self) -> None:
        self._normalizar_path_vercel()
        super().do_POST()
