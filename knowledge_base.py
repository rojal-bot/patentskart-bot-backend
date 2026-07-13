"""
knowledge_base.py

Stores and retrieves the bot's "memory":
- Past posts (manually added or pulled from LinkedIn via the extension)
- Website content snapshots
- Brand voice notes
- A simple topic list extracted from past posts (so the bot avoids repeats)

Storage is a single JSON file. Simple by design — no database needed
at this scale, and it's easy to inspect/edit by hand if needed.
"""

import json
import os
from datetime import datetime

KB_PATH = os.path.join(os.path.dirname(__file__), "knowledge_base.json")

DEFAULT_KB = {
    "brand_voice": "",
    "past_posts": [],      # [{ "text": ..., "source": "linkedin"|"manual"|"instagram", "added_at": ... }]
    "website_snapshots": [],  # [{ "url": ..., "content": ..., "fetched_at": ... }]
}

MAX_PAST_POSTS = 100          # keep the file from growing unbounded
MAX_WEBSITE_SNAPSHOTS = 20
POSTS_INJECTED_INTO_PROMPT = 12   # how many recent posts get sent to Gemini per request
WEBSITE_CHARS_INJECTED = 1200


def _load():
    if not os.path.exists(KB_PATH):
        return dict(DEFAULT_KB)
    with open(KB_PATH, "r") as f:
        data = json.load(f)
    # Ensure all expected keys exist even if file is older/partial
    for key, default_val in DEFAULT_KB.items():
        data.setdefault(key, default_val)
    return data


def _save(data):
    with open(KB_PATH, "w") as f:
        json.dump(data, f, indent=2)


# ---------------------------------------------------------------------------
# Brand voice
# ---------------------------------------------------------------------------

def set_brand_voice(text: str) -> str:
    data = _load()
    data["brand_voice"] = text.strip()
    _save(data)
    return "Brand voice updated."


def get_brand_voice() -> str:
    return _load().get("brand_voice", "")


# ---------------------------------------------------------------------------
# Past posts
# ---------------------------------------------------------------------------

def add_post(text: str, source: str = "manual") -> str:
    """
    Adds one post's text to the knowledge base.
    Used by: manual 'add to knowledge base' command, and the
    LinkedIn extension's 'read posts into KB' button.
    """
    text = text.strip()
    if not text:
        return "No text provided, nothing added."

    data = _load()
    if any(p["text"] == text for p in data["past_posts"]):
        return "That post is already in the knowledge base."

    data["past_posts"].append({
        "text": text,
        "source": source,
        "added_at": datetime.now().isoformat(),
    })
    # Keep only the most recent N posts
    data["past_posts"] = data["past_posts"][-MAX_PAST_POSTS:]
    _save(data)
    return f"Added 1 post to the knowledge base (source: {source})."


def add_posts_bulk(raw_text_block: str, source: str = "linkedin") -> str:
    """
    Splits a multi-post text block (e.g. from the extension's scraped
    LinkedIn text, separated by '---') into individual post entries.
    Skips posts whose text already exists in the knowledge base, so
    re-clicking "Read posts into KB" doesn't create duplicates.
    """
    posts = [p.strip() for p in raw_text_block.split("---") if p.strip()]
    if not posts:
        return "No posts found in the provided text."

    data = _load()
    existing_texts = {p["text"] for p in data["past_posts"]}

    now = datetime.now().isoformat()
    added_count = 0
    skipped_count = 0

    for p in posts:
        if p in existing_texts:
            skipped_count += 1
            continue
        data["past_posts"].append({"text": p, "source": source, "added_at": now})
        existing_texts.add(p)
        added_count += 1

    data["past_posts"] = data["past_posts"][-MAX_PAST_POSTS:]
    _save(data)

    if added_count == 0:
        return f"No new posts to add — all {skipped_count} were already in the knowledge base."

    summary = f"Added {added_count} new post(s) to the knowledge base (source: {source})."
    if skipped_count > 0:
        summary += f" Skipped {skipped_count} already-saved post(s)."
    return summary


def get_recent_posts(limit: int = POSTS_INJECTED_INTO_PROMPT):
    data = _load()
    return data["past_posts"][-limit:]


def get_post_count() -> int:
    return len(_load()["past_posts"])


# ---------------------------------------------------------------------------
# Website content
# ---------------------------------------------------------------------------

def add_website_snapshot(url: str, content: str) -> str:
    data = _load()
    data["website_snapshots"].append({
        "url": url,
        "content": content.strip()[:5000],  # cap stored size per snapshot
        "fetched_at": datetime.now().isoformat(),
    })
    data["website_snapshots"] = data["website_snapshots"][-MAX_WEBSITE_SNAPSHOTS:]
    _save(data)
    return f"Website content saved ({len(content)} characters captured)."


def get_latest_website_content() -> str:
    data = _load()
    snapshots = data["website_snapshots"]
    if not snapshots:
        return ""
    return snapshots[-1]["content"]


# ---------------------------------------------------------------------------
# Prompt context builder
# ---------------------------------------------------------------------------

def build_context_block() -> str:
    """
    Assembles a compact context block to inject into Gemini prompts,
    combining brand voice + recent post topics + latest website content.
    Kept short on purpose to control token usage on the free tier.
    """
    data = _load()
    parts = []

    if data.get("brand_voice"):
        parts.append(f"BRAND VOICE:\n{data['brand_voice'][:500]}")

    recent_posts = data["past_posts"][-POSTS_INJECTED_INTO_PROMPT:]
    if recent_posts:
        topics_list = "\n".join(f"- {p['text'][:140]}" for p in recent_posts)
        parts.append(f"RECENTLY COVERED TOPICS (avoid repeating these):\n{topics_list}")

    website_content = get_latest_website_content()
    if website_content:
        parts.append(f"WEBSITE CONTENT REFERENCE:\n{website_content[:WEBSITE_CHARS_INJECTED]}")

    if not parts:
        return ""

    return "\n\n".join(parts)


def has_any_knowledge() -> bool:
    data = _load()
    return bool(data.get("brand_voice") or data["past_posts"] or data["website_snapshots"])