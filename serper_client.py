"""
serper_client.py

Thin wrapper around Serper.dev's Google Search API.
"""

import os
import requests

# Expose the key so main.py can check it
SERPER_API_KEY = os.getenv("SERPER_API_KEY")

SERPER_URL = "https://google.serper.dev/search"


def _get_api_key() -> str:
    if not SERPER_API_KEY:
        raise RuntimeError(
            "SERPER_API_KEY is not set. Set it in your environment before running."
        )
    return SERPER_API_KEY


def search_web(query: str, num_results: int = 8) -> dict:
    """
    Runs a live Google search via Serper and returns structured results.
    """

    headers = {
        "X-API-KEY": _get_api_key(),
        "Content-Type": "application/json",
    }

    body = {
        "q": query,
        "num": num_results,
    }

    response = requests.post(
        SERPER_URL,
        headers=headers,
        json=body,
        timeout=20,
    )

    if response.status_code != 200:
        raise RuntimeError(
            f"Serper API error {response.status_code}: {response.text}"
        )

    return response.json()


def build_seo_research_block(topic: str) -> str:
    """
    Returns a compact research block for Gemini.
    """

    try:
        data = search_web(topic, num_results=8)
    except RuntimeError:
        return ""

    parts = []

    organic = data.get("organic", [])
    if organic:
        titles = [
            f"- {r.get('title', '')}"
            for r in organic[:6]
            if r.get("title")
        ]
        if titles:
            parts.append(
                "CURRENT TOP-RANKING PAGE TITLES FOR THIS TOPIC:\n"
                + "\n".join(titles)
            )

    paa = data.get("peopleAlsoAsk", [])
    if paa:
        questions = [
            f"- {q.get('question', '')}"
            for q in paa[:5]
            if q.get("question")
        ]
        if questions:
            parts.append(
                "PEOPLE ALSO ASK (real current questions):\n"
                + "\n".join(questions)
            )

    related = data.get("relatedSearches", [])
    if related:
        searches = [
            f"- {r.get('query', '')}"
            for r in related[:8]
            if r.get("query")
        ]
        if searches:
            parts.append(
                "RELATED SEARCHES (real current data):\n"
                + "\n".join(searches)
            )

    if not parts:
        return ""

    return "\n\n".join(parts)