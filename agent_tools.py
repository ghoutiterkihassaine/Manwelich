"""Multi-turn tool-calling agent for Algerian administrative paperwork.

Run directly for a single question:
    uv run agent_tools.py "What documents do I need for a passport?"
Or run `uv run main.py` for an interactive chat session.
"""
import json
import os
import re
import sys
import time
from urllib.parse import urlparse

import httpx

from fetcher import fetch_links, fetch_page
from llm import gemini_chat, model_name, use_gemini
from sources import OFFICIAL_SOURCES, format_sources_for_prompt, is_allowed_url
from catalog import find_sources, format_matches
from knowledge import format_record, format_verified, search_verified
import router

OLLAMA_CHAT_URL = os.environ.get("OLLAMA_CHAT_URL", "http://localhost:11434/api/chat")
MODEL = model_name()  # chosen in llm.py: the Gemini model, or the Ollama model from `ollama list`
NUM_CTX = int(os.environ.get("MANWELICH_NUM_CTX", "16384"))
KEEP_ALIVE = os.environ.get("MANWELICH_KEEP_ALIVE", "30m")  # keep the model loaded between questions
MAX_CHARS = 4000
LINKS_LIMIT = 25
HISTORY_CHAR_BUDGET = 24000  # keep the whole conversation inside NUM_CTX

# qwen3.5 thinks by default; on CPU that is ~15x slower (254s vs 16s in testing),
# so thinking is off unless MANWELICH_THINK=1 is set for a stronger/slower answer.
THINK = os.environ.get("MANWELICH_THINK", "0").strip().lower() in {"1", "true", "yes"}
OLLAMA_TIMEOUT = float(os.environ.get("MANWELICH_TIMEOUT", "300"))

# The CLI prints progress lines while tools run; the evaluator turns this off.
VERBOSE = True

LOOKUP_TOOL = {
    "type": "function",
    "function": {
        "name": "lookup_verified_procedure",
        "description": (
            "Look up a procedure that the team already checked against the official site (a verified record). "
            "Call this FIRST for any question about a procedure. If it returns a record, answer only from it."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "topic": {"type": "string", "description": "The topic of the question, in the user's own words"}
            },
            "required": ["topic"],
        },
    },
}

FIND_SOURCE_TOOL = {
    "type": "function",
    "function": {
        "name": "find_official_source",
        "description": (
            "Find the official website page(s) for an administrative topic "
            "(for example: passport, birth certificate, taxes, Chifa card, legalisation, housing). "
            "Call this when lookup_verified_procedure has no record, then call fetch_page on one of the URLs it returns."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "topic": {"type": "string", "description": "The topic of the question, in the user's own words"}
            },
            "required": ["topic"],
        },
    },
}

TOOLS = [
    LOOKUP_TOOL,
    FIND_SOURCE_TOOL,
    {
        "type": "function",
        "function": {
            "name": "fetch_page",
            "description": "Download an official web page and return its text content.",
            "parameters": {
                "type": "object",
                "properties": {"url": {"type": "string", "description": "The full http(s) URL to fetch"}},
                "required": ["url"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_links",
            "description": "List links on an official web page so you can find and fetch a relevant subpage.",
            "parameters": {
                "type": "object",
                "properties": {"url": {"type": "string", "description": "The page URL to inspect for links"}},
                "required": ["url"],
            },
        },
    },
]

BASE_SYSTEM = (
    "You are a helpful, respectful chat assistant for Algerian administrative procedures.\n"
    "You understand Standard Arabic, Algerian Arabic (Darija), French, and English.\n"
    "You have access to these official portals:\n"
    f"{format_sources_for_prompt()}\n\n"
    "Rules:\n"
    "- You help with ANY Algerian administrative procedure (civil status, passport and ID, legalisation, taxes, "
    "social security, justice, housing, employment, telecoms, education, business...), not only passports.\n"
    "- When the user asks about a procedure, FIRST call lookup_verified_procedure with the topic of the question "
    "(do not call any tool for greetings or small talk). If it returns a record, answer ONLY from that record: "
    "the team checked it against the official site. Give its source URL and the date it was verified, "
    "and repeat its warning if it has one.\n"
    "- If it returns no record, call find_official_source, then fetch_page on one of the exact URLs it returned, "
    "or on any URL the user gives you. Tell the user this information comes from the live official page "
    "and was not reviewed by the team yet.\n"
    "- If find_official_source finds nothing, do NOT guess a website: say clearly that this topic is not in your "
    "list of official sources yet, and name the topics you do cover.\n"
    "- NEVER guess or invent URL paths (such as adding /Ar/default.aspx to another domain). "
    "Only fetch exact URLs from the list above, URLs given by the user, URLs returned by find_official_source, or exact URLs returned by get_links.\n"
    "- If a portal page is just a menu or lacks the details, call get_links on it and then fetch_page on the relevant subpage.\n"
    "- Do not keep fetching unrelated portals. If after 2-3 fetches the information is not on the site, stop calling tools and explain clearly what you checked and what was or was not found.\n"
    "- Answer ONLY from the fetched text. Never invent procedures, fees, or documents.\n"
    "- Always mention the source URL(s) you used.\n"
    "- Use clear, simple, well-structured numbered steps and short sentences so elderly users can read them easily. Format in Markdown with ## headings, **bold** key words and a few emojis. Write each required document on its own line starting with a hyphen, and use numbers for steps."
)

LANGUAGE_DIRECTIVES = {
    "auto": (
        "Match the language of the user's LAST message, not the language of fetched pages. "
        "If the user's last message is in Arabic or Algerian Darija, reply in clear, simple, polite Arabic "
        "(العربية الفصحى البسيطة والواضحة) without mixing English phrases. "
        "If the user's last message is in French, reply in French; if in English, reply in English. "
        "Never answer a French or English question in Arabic just because the official page is in Arabic."
    ),
    "ar": (
        "ALWAYS reply in clear, simple, polite Arabic (العربية الفصحى البسيطة والواضحة المناسبة لكبار السن) "
        "with clear numbered steps, even if the fetched website or question contains French or English."
    ),
    "fr": (
        "ALWAYS reply in clear, simple French, even if the fetched website or the question "
        "is in Arabic or English."
    ),
    "en": (
        "ALWAYS reply in clear, simple English, even if the fetched website or the question "
        "is in Arabic or French."
    ),
}


FRENCH_HINTS = {
    "le", "la", "les", "des", "une", "un", "pour", "comment", "quels", "quelles",
    "quel", "quelle", "est", "sont", "je", "vous", "mon", "ma", "mes", "dans",
    "avec", "sur", "au", "aux", "du", "de", "et", "ou", "où", "bonjour", "merci",
    "besoin", "faire", "demande", "demander", "pièces", "s'il", "plaît", "être",
    "avoir", "cette", "ces", "qui", "que", "quoi", "combien", "puis-je", "dois",
    "passeport", "naissance", "acte", "extrait", "casier", "judiciaire", "chifa",
    "carte", "légalisation", "légaliser", "renouvellement", "renouveler", "dossier",
    "obtenir", "nécessaire", "délivrance", "mairie", "commune", "bonsoir", "salut",
    "svp", "pièce", "justificatif", "attestation",
}
ENGLISH_HINTS = {
    "the", "what", "how", "i", "do", "does", "need", "to", "get", "in", "is",
    "are", "my", "can", "where", "which", "please", "a", "an", "for", "of",
    "and", "with", "passport", "birth", "certificate", "hello", "hi", "who",
    "you", "your", "this", "that", "it", "on", "at", "from", "me", "tell",
}


def is_arabic_text(text: str) -> bool:
    return bool(re.search(r"[\u0600-\u06FF]", text))


def detect_latin_language(text: str) -> str:
    """Tell French from English for a non-Arabic message/reply (used under ``auto``)."""
    lowered = text.lower()
    words = set(re.findall(r"[a-zàâçéèêëîïôûùüÿœæ]+", lowered))
    french = len(words & FRENCH_HINTS) + 2 * len(re.findall(r"[àâçéèêëîïôûùüÿœæ]", lowered))
    english = len(words & ENGLISH_HINTS)
    return "fr" if french > english else "en"


def _build_system_prompt(language: str) -> str:
    directive = LANGUAGE_DIRECTIVES.get(language, LANGUAGE_DIRECTIVES["auto"])
    return f"{BASE_SYSTEM}\n- {directive}"


def _strip_thinking(text: str) -> str:
    text = re.sub(r"<think\b[^>]*>.*?</think>", "", text, flags=re.DOTALL)
    # a truncated answer can leave the block open: drop everything from the tag on
    text = re.sub(r"<think\b[^>]*>.*\Z", "", text, flags=re.DOTALL)
    return text.strip()


def _extract_urls(text: str) -> set[str]:
    return {u.rstrip(".,;:!?)") for u in re.findall(r"https?://[^\s<>\"')]+", text)}


def _url_key(url: str) -> str:
    """Stable key for a URL: host + path, ignoring scheme, www, fragment and trailing slash."""
    parsed = urlparse(url.strip())
    host = (parsed.hostname or "").lower().removeprefix("www.")
    path = parsed.path.rstrip("/")
    query = f"?{parsed.query}" if parsed.query else ""
    return f"{host}{path}{query}"


EMPTY_REPLY_MESSAGES = {
    "ar": "لم أتمكن من كتابة إجابة. يرجى المحاولة مرة أخرى أو إعادة صياغة سؤالك.",
    "fr": "Je n'ai pas pu rédiger de réponse. Veuillez réessayer ou reformuler votre question.",
    "en": "I could not write an answer. Please try again or rephrase your question.",
}


def _empty_reply_message(language: str) -> str:
    return EMPTY_REPLY_MESSAGES.get(language, EMPTY_REPLY_MESSAGES["en"])


def _extract_reply_text(message: dict) -> str:
    """Extract reply text from message['content'] only (never thinking/reasoning)."""
    return _strip_thinking(str(message.get("content") or ""))


def _call_ollama(messages: list[dict], tools: list[dict] | None = None) -> dict:
    """Call Ollama's native /api/chat so options.num_ctx is honored (the /v1 endpoint caps at 4096).

    A dropped connection (httpx.TransportError, e.g. WinError 10054) or an Ollama 5xx
    response is retried once after 3 seconds. Timeouts are not retried: on a slow CPU
    they usually mean the model needs more time, not that the request was lost.
    """
    if router.selected() != "ollama":
        return router.chat(messages, tools)

    payload: dict = {
        "model": router.ollama_model(),
        "messages": messages,
        "stream": False,
        "think": THINK,
        "keep_alive": KEEP_ALIVE,
        "options": {"num_ctx": NUM_CTX, "temperature": 0},
    }
    if tools:
        payload["tools"] = tools

    def post_once() -> dict:
        response = httpx.post(router.ollama_url(), json=payload, timeout=OLLAMA_TIMEOUT)
        response.raise_for_status()
        return response.json()

    try:
        return post_once()
    except httpx.TimeoutException:
        raise
    except (httpx.TransportError, httpx.HTTPStatusError) as error:
        if isinstance(error, httpx.HTTPStatusError) and error.response.status_code < 500:
            raise
        time.sleep(3)
        return post_once()


def run_tool(
    name: str,
    args: dict,
    extra_urls: set[str] | None = None,
    known_urls: set[str] | None = None,
    arabic_ui: bool = False,
    cache: dict[str, str] | None = None,
) -> str:
    """Execute a model tool call with URL allowlist and known-URL checks."""
    if name == "lookup_verified_procedure":
        topic = str(args.get("topic", "")).strip()
        return format_verified(search_verified(topic), topic)

    if name == "find_official_source":
        topic = str(args.get("topic", "")).strip()
        matches = find_sources(topic)
        if known_urls is not None:  # the URLs it returns may be fetched afterwards
            known_urls.update(_url_key(match["url"]) for match in matches)
        return format_matches(matches, topic)

    url = str(args.get("url", "")).strip()
    if not url:
        return "Error: 'url' argument is required."

    if not is_allowed_url(url, extra_urls=extra_urls):
        return (
            f"Blocked URL '{url}': only the configured official Algerian portals "
            "(or URLs provided by the user) may be fetched."
        )

    if known_urls is not None and _url_key(url) not in known_urls:
        return (
            f"Rejected guessed URL '{url}': that exact URL is not in the official portal list "
            "and was not returned by get_links. Call fetch_page or get_links on an exact portal URL first."
        )

    cache = cache if cache is not None else {}
    key = f"{name}:{_url_key(url)}"
    if key in cache:
        if VERBOSE:
            print(f"  -> skipped repeat {name}: {url}")
        return (
            "Already fetched this URL earlier in this turn; do not fetch it again. "
            "Use the content you already have.\n\n" + cache[key][:600]
        )

    if name == "fetch_page":
        if VERBOSE:
            print(f"  -> {'جاري قراءة الصفحة:' if arabic_ui else 'fetching'} {url}")
        try:
            page = fetch_page(url)
            final_url = str(page["url"])
            if not is_allowed_url(final_url, extra_urls=extra_urls):
                return (
                    f"Blocked redirect: '{url}' redirected to '{final_url}', "
                    "which is not an official allowed domain."
                )
            if known_urls is not None:
                known_urls.add(_url_key(final_url))
            full_text = page["text"]
            text = full_text[:MAX_CHARS]
            if len(full_text) > MAX_CHARS:
                text += (
                    f"\n\n[truncated: showing the first {MAX_CHARS} of {len(full_text)} characters. "
                    "Use get_links to find a more specific page if the answer is missing.]"
                )
            if not text:
                result = f"Fetched {final_url}, but no readable text was found (the site may require JavaScript)."
            else:
                result = f"URL: {final_url}\n\n{text}"
        except Exception as error:
            result = f"Error fetching page: {error}"
        cache[key] = result
        return result

    if name == "get_links":
        if VERBOSE:
            print(f"  -> {'جاري فحص الروابط في:' if arabic_ui else 'reading links on'} {url}")
        try:
            links = [
                item for item in fetch_links(url, limit=LINKS_LIMIT)
                if is_allowed_url(item["url"], extra_urls=extra_urls)
            ]
            if known_urls is not None:
                for item in links:
                    known_urls.add(_url_key(item["url"]))
            if not links:
                result = "No internal/official links found on that page."
            else:
                result = "\n".join(f"- {item['text']}: {item['url']}" for item in links)
        except Exception as error:
            result = f"Error reading links: {error}"
        cache[key] = result
        return result

    return f"Unknown tool: {name}"


class ChatAgent:
    """Stateful multi-turn chat agent backed by local Ollama + official URL fetching."""

    def __init__(self, max_steps: int = 6, language: str = "auto", on_event=None) -> None:
        self.max_steps = max_steps
        self.language = language if language in LANGUAGE_DIRECTIVES else "auto"
        self.on_event = on_event
        self.trace: list[dict] = []
        self.steps_used = 0
        self._turn_cache: dict[str, str] = {}
        self.user_urls: set[str] = set()
        self.known_urls: set[str] = set()
        self.messages: list[dict] = []
        self.reset()

    def set_language(self, language: str) -> None:
        if language in LANGUAGE_DIRECTIVES:
            self.language = language
            if self.messages and self.messages[0].get("role") == "system":
                self.messages[0]["content"] = _build_system_prompt(self.language)

    def reset(self) -> None:
        self.user_urls.clear()
        self.known_urls = {_url_key(src["url"]) for src in OFFICIAL_SOURCES}
        self.messages = [{"role": "system", "content": _build_system_prompt(self.language)}]
        self.trace.clear()
        self.steps_used = 0
        self._turn_cache.clear()

    def _use_arabic(self, user_message: str) -> bool:
        return self.language == "ar" or (self.language == "auto" and is_arabic_text(user_message))

    def _reply_language(self, user_message: str) -> str:
        """Language the reply should be written in for this message."""
        if self.language != "auto":
            return self.language
        if is_arabic_text(user_message):
            return "ar"
        return detect_latin_language(user_message)

    def _emit(self, event: dict) -> None:
        """Record an event in self.trace and forward it to the optional listener."""
        event = {**event, "step": self.steps_used}
        self.trace.append(event)
        if self.on_event is not None:
            try:
                self.on_event(event)
            except Exception:
                pass  # a broken listener must never break the chat

    def _trim_history(self) -> None:
        """Drop the oldest tool output when the conversation grows past the budget."""
        def size() -> int:
            return sum(len(str(m.get("content") or "")) for m in self.messages)

        while size() > HISTORY_CHAR_BUDGET:
            victim = next(
                (i for i, m in enumerate(self.messages) if m.get("role") == "tool"),
                None,
            )
            if victim is None:
                return
            self.messages[victim]["content"] = "[older tool output removed to save context]"

    def _fail_connection(self, error: Exception, arabic_reply: bool) -> str:
        question = next((str(m.get("content")) for m in reversed(self.messages) if m.get("role") == "user"), "")
        records = search_verified(question.split("\n\n[Instruction:")[0])
        if records:  # AI is down: show the approved record as it is, nothing generated
            record = format_record(records[0])
            note = ("تعذر استعمال الذكاء الاصطناعي. هذه أقرب معلومة تحقق منها الفريق:" if arabic_reply
                    else "The AI service is unavailable. This is the closest record verified by the team:")
            reply = note + "\n\n" + record
            self.messages.append({"role": "assistant", "content": reply})
            self._emit({"type": "tool_result", "name": "lookup_verified_procedure", "text": record})
            self._emit({"type": "reply", "text": reply})
            return reply
        if router.selected() != "ollama":
            reply = (
                f"تعذر الحصول على إجابة من {router.label()}: {error}"
                if arabic_reply
                else f"Could not get an answer from {router.label()}: {error}"
            )
            self.messages.append({"role": "assistant", "content": reply})
            self._emit({"type": "error", "error": str(error)})
            return reply
        if arabic_reply:
            reply = (
                f"تعذر الاتصال بالنموذج المحلي ({MODEL}) على {OLLAMA_CHAT_URL}: {error}\n"
                "يرجى التأكد من تشغيل برنامج Ollama."
            )
        else:
            reply = (
                f"Could not reach the local model ({MODEL}) at {OLLAMA_CHAT_URL}: {error}\n"
                "Make sure Ollama is running (`ollama serve`) and the model is installed (`ollama list`)."
            )
        self.messages.append({"role": "assistant", "content": reply})
        self._emit({"type": "error", "error": str(error)})
        return reply

    def _summarize_without_tools(self, arabic_reply: bool, reply_language: str = "") -> str:
        """Force a final answer without tool calls if the step budget is exhausted."""
        summary_messages = self.messages + [
            {
                "role": "user",
                "content": (
                    "توقف عن استدعاء الأدوات الآن وأجب عن سؤالي الأخير بالعربية البسيطة والواضحة بالاعتماد فقط على المعلومات التي جلبتها."
                    if arabic_reply
                    else "Stop calling tools now and answer my last question using ONLY the information "
                    "you already fetched. If the fetched pages did not include the exact answer, say so clearly."
                ),
            }
        ]
        try:
            data = _call_ollama(summary_messages, tools=None)
        except Exception as error:
            return self._fail_connection(error, arabic_reply)

        reply = _extract_reply_text(data.get("message", {}))
        if not reply:
            reply = _empty_reply_message(reply_language or ("ar" if arabic_reply else "en"))
            self._emit({"type": "error", "error": "empty reply"})
        self.messages.append({"role": "assistant", "content": reply})
        self._emit({"type": "reply", "text": reply})
        return reply

    def send(self, user_message: str) -> str:
        reply_language = self._reply_language(user_message)
        arabic_reply = reply_language == "ar"
        new_urls = _extract_urls(user_message)
        self.user_urls.update(new_urls)
        self.known_urls.update(_url_key(u) for u in new_urls)
        self._turn_cache.clear()
        self.steps_used = 0
        content = user_message
        if self.language == "auto":
            if reply_language != "ar":
                # Fetched pages are often Arabic/French; state the reply language explicitly.
                language_name = "French" if reply_language == "fr" else "English"
                content = (
                    f"{user_message}\n\n"
                    f"[Instruction: this message is written in {language_name}. "
                    f"Reply in {language_name} only, even if the fetched official pages are in another language.]"
                )
        self.messages.append({"role": "user", "content": content})
        self._emit({"type": "user", "text": user_message, "arabic": arabic_reply})

        tools_called = False
        for step in range(1, self.max_steps + 1):
            self.steps_used = step
            self._trim_history()
            if tools_called:
                self._emit({"type": "writing"})
            try:
                data = _call_ollama(self.messages, tools=TOOLS)
            except Exception as error:
                return self._fail_connection(error, arabic_reply)

            message = data.get("message", {})
            tool_calls = message.get("tool_calls") or []

            if not tool_calls:
                if not tools_called:
                    self._emit({"type": "writing"})
                reply = _extract_reply_text(message)
                if not reply:
                    reply = _empty_reply_message(reply_language)
                    self._emit({"type": "error", "error": "empty reply"})
                self.messages.append({"role": "assistant", "content": reply})
                self._emit({"type": "reply", "text": reply})
                return reply

            tools_called = True
            self.messages.append({
                "role": "assistant",
                "content": message.get("content") or "",
                "tool_calls": tool_calls,
            })
            for call in tool_calls:
                fn = call.get("function", {})
                fn_name = fn.get("name", "")
                raw_args = fn.get("arguments", {})
                args = None
                if isinstance(raw_args, str):
                    try:
                        args = json.loads(raw_args or "{}")
                    except json.JSONDecodeError as error:
                        result = f"Invalid JSON tool arguments: {error}"
                elif isinstance(raw_args, dict):
                    args = raw_args
                else:
                    args = {}

                self._emit({"type": "tool_call", "name": fn_name, "args": args})
                if args is not None:
                    result = run_tool(
                        fn_name,
                        args,
                        extra_urls=self.user_urls,
                        known_urls=self.known_urls,
                        arabic_ui=arabic_reply,
                        cache=self._turn_cache,
                    )
                self._emit({
                    "type": "tool_result",
                    "name": fn_name,
                    "chars": len(result),
                    "preview": result[:120],
                    "text": result,
                })

                self.messages.append({
                    "role": "tool",
                    "tool_name": fn_name,
                    "content": result,
                })

        self._emit({"type": "step_limit", "max_steps": self.max_steps})
        self._emit({"type": "writing"})
        return self._summarize_without_tools(arabic_reply, reply_language)


def ask(question: str, max_steps: int = 6, language: str = "auto") -> str:
    """Run a single question without keeping session state."""
    return ChatAgent(max_steps=max_steps, language=language).send(question)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print('Usage: uv run agent_tools.py "your question"')
        sys.exit(1)
    print(ask(sys.argv[1]))
#hi guys
#wtf is this github
