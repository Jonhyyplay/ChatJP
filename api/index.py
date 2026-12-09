"""Ponto de entrada serverless (Vercel Python Runtime) para a API do ChatJP."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from web_app import ChatbotHTTPHandler  # noqa: E402


class handler(ChatbotHTTPHandler):
    """Handler HTTP exposto no formato esperado pelo runtime Python da Vercel."""
