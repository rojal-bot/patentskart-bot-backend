"""
main.py

The core backend the Chrome extension popup talks to.

Flow for every incoming message:
1. Check usage limit (free tier safety net)
2. Check if it's a calendar-edit request ("change the calendar...")
3. Check if it's a knowledge-base command ("add this to knowledge base...",
   "set brand voice...", LinkedIn bulk post capture)
4. Otherwise, classify: calendar-anchored ("today's post") vs open-ended.
5. Route accordingly, injecting knowledge base context into the prompt,
   and call Gemini for the actual generation.

Run locally with:
    uvicorn main:app --reload --port 8000
"""

from dotenv import load_dotenv
load_dotenv()

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

import calendar_manager
import usage_tracker
import knowledge_base as kb
from gemini_client import call_gemini
import serper_client
from groq_client import call_groq

app = FastAPI()


def generate_text(prompt: str, max_tokens: int = 800) -> str:
    """
    Unified text generation: tries Gemini first (better quality), and
    automatically falls back to Groq if Gemini's quota/rate limit is hit.
    This is what every generation function below should call instead of
    call_gemini directly, so the whole bot keeps working once Gemini's
    (often very low) free daily limit is exhausted.
    """
    try:
        return call_gemini(prompt, max_tokens=max_tokens)
    except RuntimeError as e:
        error_text = str(e)
        is_quota_or_rate_error = (
            "RESOURCE_EXHAUSTED" in error_text
            or "429" in error_text
            or "GEMINI_API_KEY is not set" in error_text
        )
        if not is_quota_or_rate_error:
            # A different kind of failure (bad request, network issue, etc) -
            # don't mask it by falling back, surface the real error.
            raise

        print("[INFO] Gemini unavailable (quota/rate limit), falling back to Groq.")
        return call_groq(prompt, max_tokens=max_tokens)


if not serper_client.SERPER_API_KEY:
    print("[WARNING] SERPER_API_KEY is not set - SEO keyword requests will fall back to "
          "general knowledge without live search grounding. Get a free key at serper.dev "
          "and set it as an environment variable for accurate, current keyword data.")

import groq_client
if not groq_client.GROQ_API_KEY:
    print("[WARNING] GROQ_API_KEY is not set - the bot has no fallback once Gemini's free "
          "daily limit is reached (which can be as low as 20 requests/day on some accounts). "
          "Get a free key at console.groq.com and set it as an environment variable.")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # tighten this once deployed
    allow_methods=["*"],
    allow_headers=["*"],
)


class ChatRequest(BaseModel):
    message: str
    page_context: str | None = None
    page_text: str | None = None


class ChatResponse(BaseModel):
    reply: str
    remaining_today: int


# ---------------------------------------------------------------------------
# Step A: Calendar edit detection + parsing
# ---------------------------------------------------------------------------

def handle_calendar_edit(user_message: str) -> str:
    parse_prompt = f"""The user wants to edit a weekly content calendar.
Extract the day of the week and the new content type/description from their message.

User message: "{user_message}"

Respond ONLY in this exact format, nothing else:
DAY: <day name>
TYPE: <short content type, e.g. "IP poll", "fun IP post", "giveaway post">

If no clear day or type can be found, respond exactly with:
UNCLEAR
"""
    result = generate_text(parse_prompt, max_tokens=100).strip()

    if result == "UNCLEAR" or "DAY:" not in result:
        return ("I couldn't quite figure out which day or what change you want. "
                "Try something like: \"change Friday to a giveaway post\".")

    lines = result.splitlines()
    day = None
    new_type = None
    for line in lines:
        if line.startswith("DAY:"):
            day = line.replace("DAY:", "").strip()
        elif line.startswith("TYPE:"):
            new_type = line.replace("TYPE:", "").strip()

    if not day or not new_type:
        return "I couldn't parse that clearly. Try: \"change Friday to a giveaway post\"."

    success, message = calendar_manager.update_day(day, new_type)
    return message


# ---------------------------------------------------------------------------
# Step B: Knowledge base commands
# ---------------------------------------------------------------------------

KB_ADD_TRIGGERS = ["add this to knowledge base", "add to knowledge base", "save this to knowledge base"]
KB_VOICE_TRIGGERS = ["set brand voice", "update brand voice", "brand voice is", "set the brand voice"]
KB_STATUS_TRIGGERS = ["what do you know", "knowledge base status", "what's in the knowledge base", "whats in the knowledge base"]


def is_kb_add_request(msg: str) -> bool:
    lowered = msg.lower()
    return any(t in lowered for t in KB_ADD_TRIGGERS)


def is_kb_voice_request(msg: str) -> bool:
    lowered = msg.lower()
    return any(t in lowered for t in KB_VOICE_TRIGGERS)


def is_kb_status_request(msg: str) -> bool:
    lowered = msg.lower()
    return any(t in lowered for t in KB_STATUS_TRIGGERS)


def handle_kb_add(user_message: str) -> str:
    # Strip the trigger phrase, keep whatever text follows as the post content
    lowered = user_message.lower()
    for trigger in KB_ADD_TRIGGERS:
        idx = lowered.find(trigger)
        if idx != -1:
            remainder = user_message[idx + len(trigger):].lstrip(":").strip()
            if remainder:
                return kb.add_post(remainder, source="manual")
    return ("Tell me what to add — e.g. \"add this to knowledge base: [paste post text]\".")


def handle_kb_voice(user_message: str) -> str:
    lowered = user_message.lower()
    for trigger in KB_VOICE_TRIGGERS:
        idx = lowered.find(trigger)
        if idx != -1:
            remainder = user_message[idx + len(trigger):].lstrip(":").strip()
            if remainder:
                return kb.set_brand_voice(remainder)
    return "Tell me the brand voice — e.g. \"set brand voice: professional but approachable, avoids jargon\"."


def handle_kb_status() -> str:
    post_count = kb.get_post_count()
    voice = kb.get_brand_voice()
    website = kb.get_latest_website_content()

    lines = [f"Knowledge base status:", f"- {post_count} past post(s) stored"]
    lines.append(f"- Brand voice: {'set' if voice else 'not set yet'}")
    lines.append(f"- Website content: {'captured' if website else 'not captured yet'}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Step C: Decide if request is calendar-anchored or open-ended
# ---------------------------------------------------------------------------

def is_calendar_anchored(user_message: str) -> bool:
    anchored_phrases = [
        "today's post", "todays post", "today's idea", "todays idea",
        "what's today", "whats today", "post for today",
        "this week's post", "this weeks post",
    ]
    lowered = user_message.lower()
    return any(p in lowered for p in anchored_phrases)


SEO_TRIGGERS = [
    "keyword for", "keywords for",
    "seo keywords", "seo keyword",
    "trending keywords", "trending keyword",
    "what keywords should i use for", "what keywords should i use",
    "what keywords", "suggest keywords", "suggest keyword",
    "seo for", "search keywords",
]


def is_seo_request(user_message: str) -> bool:
    lowered = user_message.lower()
    return any(t in lowered for t in SEO_TRIGGERS)


def extract_seo_topic(user_message: str) -> str:
    """
    Pulls the likely topic out of an SEO request, stripping the
    trigger phrase itself. Triggers are checked longest-first so a
    specific phrase like "keyword for" wins over a shorter overlapping
    one. Falls back to the full message if no clean split is found.
    """
    lowered = user_message.lower()

    # Sort by length descending so longer, more specific phrases match first
    for trigger in sorted(SEO_TRIGGERS, key=len, reverse=True):
        idx = lowered.find(trigger)
        if idx != -1:
            remainder = user_message[idx + len(trigger):].strip()
            remainder = remainder.lstrip(":,-").strip()
            # Strip a leading connector word like "for"/"on"/"about" if the
            # trigger didn't already consume it
            for connector in ["for ", "on ", "about "]:
                if remainder.lower().startswith(connector):
                    remainder = remainder[len(connector):].strip()
                    break
            if remainder:
                return remainder

    return user_message


# ---------------------------------------------------------------------------
# Step D: Generation (now with knowledge base context injected)
# ---------------------------------------------------------------------------

def generate_calendar_anchored_response(user_message: str) -> str:
    day_name, entry = calendar_manager.get_today_entry()

    if entry["type"] == "none":
        return f"Today is {day_name} — there's no fixed post type scheduled for today."

    kb_context = kb.build_context_block()
    kb_section = f"\n\n{kb_context}" if kb_context else ""

    prompt = f"""You are a content strategist for an IP (intellectual property) focused company.
Today is {day_name}.
The scheduled content type for today is: {entry['type']}.
Context: {entry['description']}{kb_section}

The user asked: "{user_message}"

Generate exactly 3 post ideas matching today's content type. Use the brand voice and
avoid repeating any topics listed as already covered, if provided above.

For each idea, give ONLY:
- A short hook/angle (one line)
- A sample opening line (one sentence)

STRICT FORMAT RULES:
- No introductory sentence before the list (skip "Here are some ideas...")
- No closing summary or recap after the list
- No extra commentary, caveats, or explanations between ideas
- Number the 3 ideas 1, 2, 3 - nothing else on the page"""

    return generate_text(prompt, max_tokens=900)


def generate_open_ended_response(user_message: str, page_context: str | None, page_text: str | None) -> str:
    page_available = bool(page_text)
    page_label = "LinkedIn page" if page_context == "linkedin" else "website page"

    context_note = ""
    if page_available:
        context_note = f"\n\nThe user currently has this {page_label} open. Its content:\n{page_text[:4000]}"

    kb_context = kb.build_context_block()
    kb_section = f"\n\n{kb_context}" if kb_context else ""

    page_clause = (
        f"\n- If they're asking about the {page_label} above (feedback, what to "
        f"improve, what's wrong with it, questions about what it says, etc.), "
        f"engage with the ACTUAL content shown above - name specific headlines, "
        f"sections, or claims, and give concrete rewrites, not generic advice "
        f"that could apply to any page."
        if page_available else ""
    )

    prompt = f"""You are a marketing content assistant specializing in IP (intellectual property) topics.{kb_section}{context_note}

The user asked: "{user_message}"

Answer this the way a sharp, knowledgeable colleague would - read what they're
actually asking for and respond in whatever form genuinely serves that,
rather than forcing it into a fixed template. Some guidance, not a rulebook:
- A greeting or small talk deserves a short, natural, human reply - not a list.
- A bare acknowledgment with no clear ask ("ok", "cool", "got it", "nice",
  "sounds good", "thanks") is NOT a request for new content or ideas. Treat
  it as closing out the last exchange - reply with a brief, natural
  acknowledgment back, or a short relevant follow-up question at most. Never
  invent a request that wasn't actually made just because the message is short.
- A request for post ideas deserves a tight numbered list, each idea in 1-2 lines.
- A request for finished content (a post, caption, blog) deserves just that
  content, written in full, nothing else.
- A specific question deserves a direct, specific answer - not a generic list
  padded out to look thorough.
- If something is genuinely ambiguous (not just short), make the most
  reasonable interpretation and answer it fully rather than hedging between
  formats.{page_clause}

If brand voice is provided above, match that tone (a casual reply can still be
natural). If recently covered topics are listed above, avoid repeating them
when generating new ideas or content.

Regardless of what shape the answer takes:
- Never explain, narrate, or justify what kind of message you decided this
  is or why. FORBIDDEN example: "Since you said 'ok', here are some ideas..."
  - go straight to the actual answer with zero framing around it.
- No introductory sentence before the answer (skip "Here are some ideas...", "Sure, I'd be happy to...")
- No closing summary, recap, or "let me know if..." after the answer
- Answer directly, nothing before or after it
- Do not mention any calendar or schedule unless explicitly asked about it
- Exception: for genuine small talk or acknowledgments, a brief natural sentence is fine and the list/content formatting rules don't apply"""

    return generate_text(prompt, max_tokens=1200)


def generate_seo_response(user_message: str) -> str:
    """
    Combines live web search data (via Serper) with Gemini to produce
    keyword suggestions grounded in what's actually ranking and being
    searched right now, rather than Gemini's static training knowledge.

    Two distinct context sources, used for different jobs:
    - The short topic extracted from the message (e.g. a page title) is
      used as the actual SEARCH QUERY, since search engines work best
      with short, specific phrases.
    - The saved KB website content (richer, full page text) is used as
      GROUNDING CONTEXT for Gemini, so suggestions stay relevant to what
      the site already says rather than search results alone.
    """
    message_topic = extract_seo_topic(user_message)
    saved_website_content = kb.get_latest_website_content()

    # Search query: always the short, clean topic - never raw page dump
    research_block = serper_client.build_seo_research_block(message_topic)

    if research_block:
        research_section = f"\n\nLIVE SEARCH DATA (real, current results for this topic):\n{research_block}"
        grounding_note = ("Base your suggestions on the live search data above where relevant - "
                          "it reflects what's actually ranking and being searched right now.")
    else:
        research_section = ""
        grounding_note = ("Live search data wasn't available for this request, so base suggestions "
                          "on general SEO best practices for this topic.")

    # Grounding context: the richer saved page content, if we have it
    website_section = (f"\n\nSAVED WEBSITE CONTENT (what this page actually says):\n{saved_website_content[:1500]}"
                       if saved_website_content else "")
    topic_source_note = f'for "{message_topic}"'

    prompt = f"""You are an SEO specialist for an IP (intellectual property) focused company.
The user wants SEO keyword suggestions {topic_source_note}.{website_section}{research_section}

{grounding_note}

Provide ONLY:
1. 5 primary keywords (note search intent: informational / commercial / transactional)
2. 8 long-tail keyword variations
3. 5 question-based keywords (good for FAQ sections or blog headers)
4. 2 meta description options (under 155 characters each)

SOURCE LABELING (important, keep compact):
- Pulled directly from the live search data above (matches a "People Also
  Ask" question or related search term): end the line with 🔴
- Generated by you based on patterns or general SEO knowledge: end the
  line with 🔵
- Every single keyword/question must end with one of these two symbols.

STRICT FORMAT RULES:
- Start with exactly this line and nothing else before it: "🔴 = live trend data, 🔵 = AI suggested"
- No other introductory sentence before the lists
- No closing summary or recap after the lists
- No explanation of your methodology beyond the per-item symbols above
- Just the legend line + the 4 labeled lists with source symbols, nothing else
- Be specific to IP/legal/patent topics where relevant, not generic SEO advice"""

    return generate_text(prompt, max_tokens=1200)


# ---------------------------------------------------------------------------
# Main endpoint
# ---------------------------------------------------------------------------

@app.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest):
    if not usage_tracker.can_make_request():
        return ChatResponse(
            reply="Daily free usage limit reached. Please try again tomorrow.",
            remaining_today=0,
        )

    user_message = req.message.strip()

    if not user_message:
        return ChatResponse(
            reply="Send me a message and I'll help with ideas, content, or SEO keywords.",
            remaining_today=usage_tracker.remaining_today(),
        )

    try:
        # Knowledge base commands don't need to call Gemini (except KB-add which is pure storage)
        if calendar_manager.is_calendar_edit_request(user_message):
            reply = handle_calendar_edit(user_message)
            usage_tracker.record_request()
        elif is_kb_add_request(user_message):
            reply = handle_kb_add(user_message)
            # no Gemini call, no usage counted
        elif is_kb_voice_request(user_message):
            reply = handle_kb_voice(user_message)
            # no Gemini call, no usage counted
        elif is_kb_status_request(user_message):
            reply = handle_kb_status()
            # no Gemini call, no usage counted
        elif is_seo_request(user_message):
            reply = generate_seo_response(user_message)
            usage_tracker.record_request()
        elif is_calendar_anchored(user_message):
            reply = generate_calendar_anchored_response(user_message)
            usage_tracker.record_request()
        else:
            reply = generate_open_ended_response(user_message, req.page_context, req.page_text)
            usage_tracker.record_request()
    except RuntimeError as e:
        error_text = str(e)
        print(f"[ERROR] RuntimeError while generating response: {error_text}")
        # If we land here, generate_text() already tried Gemini and fell back
        # to Groq, and Groq also failed - or Groq's key isn't set at all.
        if "GROQ_API_KEY is not set" in error_text:
            reply = ("Gemini's daily free limit is reached, and the Groq fallback key isn't "
                      "configured yet. Get a free key at console.groq.com and set GROQ_API_KEY "
                      "in the server terminal.")
        elif "RESOURCE_EXHAUSTED" in error_text or "429" in error_text:
            reply = ("Both the primary and backup AI services have hit their free-tier limits "
                      "right now. Please wait a few minutes and try again.")
        else:
            reply = "Something went wrong generating a response. Please try rephrasing or try again in a moment."
    except Exception:
        import traceback
        print("[ERROR] Unexpected exception in /chat:")
        traceback.print_exc()
        reply = "An unexpected error occurred. Please try again."

    return ChatResponse(reply=reply, remaining_today=usage_tracker.remaining_today())


@app.post("/kb/add_bulk")
def kb_add_bulk(payload: dict):
    """
    Used by the extension's 'Read posts into KB' button to save
    multiple scraped LinkedIn posts in one call.
    """
    raw_text = payload.get("text", "")
    source = payload.get("source", "linkedin")
    message = kb.add_posts_bulk(raw_text, source=source)
    return {"message": message}


@app.post("/kb/website_snapshot")
def kb_website_snapshot(payload: dict):
    """Saves a website content snapshot, used by the manual refresh flow."""
    url = payload.get("url", "")
    content = payload.get("content", "")
    message = kb.add_website_snapshot(url, content)
    return {"message": message}


@app.get("/health")
def health():
    return {
        "status": "ok",
        "remaining_today": usage_tracker.remaining_today(),
        "kb_post_count": kb.get_post_count(),
        "groq_fallback_configured": bool(groq_client.GROQ_API_KEY),
        "serper_configured": bool(serper_client.SERPER_API_KEY),
    }