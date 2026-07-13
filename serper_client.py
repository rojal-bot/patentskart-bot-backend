"""
serper_client.py

Thin wrapper around Serper.dev's free Google Search API.
Get a free API key (2,500 free queries, no credit card) at:
    https://serper.dev

Set it as an environment variable before running:

"""

import os
import requests

SERPER_URL = "https://google.serper.dev/search"


def _get_api_key() -> str:
    key = os.getenv("SERPER_API_KEY")
    if not key:
        raise RuntimeError(
            "SERPER_API_KEY is not set. Set it in your environment before running."
        )
    return key


def search_web(query: str, num_results: int = 8) -> dict:
    """
    Runs a live Google search via Serper and returns structured results:
    organic results, "people also ask" questions, and related searches.
    These are exactly the signals useful for keyword research.

    Raises RuntimeError on failure so the caller can handle it gracefully.
    """
    headers = {
        "X-API-KEY": _get_api_key(),
        "Content-Type": "application/json",
    }
    body = {"q": query, "num": num_results}

    response = requests.post(SERPER_URL, headers=headers, json=body, timeout=20)

    if response.status_code != 200:
        raise RuntimeError(f"Serper API error {response.status_code}: {response.text}")

    return response.json()


def build_seo_research_block(topic: str) -> str:
    """
    Runs a live search for the given topic and condenses the results into
    a compact text block suitable for injecting into a Gemini prompt.
    This is what makes keyword suggestions reflect *current* search
    results rather than Gemini's static training knowledge.
    """
    try:
        data = search_web(topic, num_results=8)
    except RuntimeError:
        # Don't let a search failure break the whole keyword flow -
        # fall back to no live data, the prompt will note this.
        return ""

    parts = []

    organic = data.get("organic", [])
    if organic:
        titles = [f"- {r.get('title', '')}" for r in organic[:6] if r.get("title")]
        if titles:
            parts.append("CURRENT TOP-RANKING PAGE TITLES FOR THIS TOPIC:\n" + "\n".join(titles))

    paa = data.get("peopleAlsoAsk", [])
    if paa:
        questions = [f"- {q.get('question', '')}" for q in paa[:5] if q.get("question")]
        if questions:
            parts.append("PEOPLE ALSO ASK (real current questions):\n" + "\n".join(questions))

    related = data.get("relatedSearches", [])
    if related:
        terms = [f"- {r.get('query', '')}" for r in related[:8] if r.get("query")]
        if terms:
            parts.append("RELATED SEARCHES (real current data):\n" + "\n".join(terms))

    if not parts:
        return ""

    return "\n\n".join(parts)