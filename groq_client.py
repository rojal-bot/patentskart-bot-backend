"""
groq_client.py

Fallback AI provider for when Gemini's free-tier daily quota is exhausted.
Groq's free tier runs open-source models (Llama, etc) with no credit card.

Get a free key at: https://console.groq.com
Set it as an environment variable before running:

"""

import os
from typing import Any, Dict, List

try:
    from groq import Groq
except ImportError:  # pragma: no cover
    Groq = None


def _get_api_key() -> str:
    key = os.getenv("GROQ_API_KEY")
    if not key:
        raise RuntimeError(
            "GROQ_API_KEY is not set. Set it in your environment before running."
        )
    return key


def get_client():
    if Groq is None:
        raise RuntimeError("groq is not installed.")
    return Groq(api_key=_get_api_key())


def chat_completion(messages: List[Dict[str, Any]], **kwargs: Any) -> Any:
    client = get_client()
    return client.chat.completions.create(
        model=kwargs.pop("model", "llama-3.3-70b-versatile"),
        messages=messages,
        **kwargs,
    )