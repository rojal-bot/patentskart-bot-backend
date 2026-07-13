"""
groq_client.py

Fallback AI provider for when Gemini's free-tier daily quota is exhausted.
Groq's free tier runs open-source models (Llama, etc) with no credit card.

Get a free key at: https://console.groq.com
Set it as an environment variable before running:

"""

import os
import requests

GROQ_API_KEY=os.getenv("GROQ_API_KEY")
GROQ_MODEL = "llama-3.3-70b-versatile"  # strongest general-purpose free model on Groq
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"


def call_groq(prompt: str, max_tokens: int = 800) -> str:
    """
    Sends a prompt to Groq and returns the text response.
    Raises RuntimeError on failure, matching gemini_client's interface
    so main.py can treat both providers interchangeably.
    """
    if not GROQ_API_KEY:
        raise RuntimeError(
            "GROQ_API_KEY is not set. Get a free key at "
            "https://console.groq.com and set it as an env variable."
        )

    headers = {
        "Authorization": f"Bearer {GROQ_API_KEY}",
        "Content-Type": "application/json",
    }
    body = {
        "model": GROQ_MODEL,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": max_tokens,
        "temperature": 0.8,
    }

    response = requests.post(GROQ_URL, headers=headers, json=body, timeout=30)

    if response.status_code != 200:
        raise RuntimeError(f"Groq API error {response.status_code}: {response.text}")

    data = response.json()
    try:
        return data["choices"][0]["message"]["content"]
    except (KeyError, IndexError):
        raise RuntimeError(f"Unexpected Groq response format: {data}")