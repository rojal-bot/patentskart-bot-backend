"""
gemini_client.py

Thin wrapper around Google's Gemini free-tier API.
Get a free API key at: https://aistudio.google.com/app/apikey

Set it as an environment variable before running:
   
"""

import os

try:
    import google.generativeai as genai
except ImportError:  # pragma: no cover
    genai = None


def _get_api_key() -> str:
    key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    if not key:
        raise RuntimeError(
            "GEMINI_API_KEY (or GOOGLE_API_KEY) is not set. "
            "Set it in your environment before running."
        )
    return key


def generate_text(prompt: str) -> str:
    if genai is None:
        raise RuntimeError("google-generativeai is not installed.")

    api_key = _get_api_key()
    genai.configure(api_key=api_key)
    model = genai.GenerativeModel("gemini-1.5-flash")
    response = model.generate_content(prompt)
    return getattr(response, "text", str(response))


def generate_response(prompt: str) -> str:
    return generate_text(prompt)