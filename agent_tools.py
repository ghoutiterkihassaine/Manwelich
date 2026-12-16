"""Multi-turn tool-calling agent for Algerian administrative paperwork.

Run directly for a single question:
    uv run agent_tools.py "What documents do I need for a passport?"
Or run `uv run main.py` for an interactive chat session.
"""
import json
import re
import sys

import httpx

from fetcher import fetch_links, fetch_page
from sources import OFFICIAL_SOURCES, format_sources_for_prompt, is_allowed_url

OLLAMA_CHAT_URL = "http://localhost:11434/api/chat"
MODEL = "qwen3.5:4b"  # exact name from `ollama list`
NUM_CTX = 16384
MAX_CHARS = 4000
LINKS_LIMIT = 25

TOOLS = [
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
    "- When the user asks about a procedure, choose 1 or 2 relevant official URL(s) above "
    "(or any URL the user gives you) and call fetch_page.\n"
    "- NEVER guess or invent URL paths (such as adding /Ar/default.aspx to another domain). "
    "Only fetch exact URLs from the list above, URLs given by the user, or exact URLs returned by get_links.\n"
    "- If a portal page is just a menu or lacks the details, call get_links on it and then fetch_page on the relevant subpage.\n"
    "- Do not keep fetching unrelated portals. If after 2-3 fetches the information is not on the site, stop calling tools and explain clearly what you checked and what was or was not found.\n"
    "- Answer ONLY from the fetched text. Never invent procedures, fees, or documents.\n"
    "- Always mention the source URL(s) you used.\n"
    "- Use clear, simple, well-structured numbered steps and short sentences so elderly users can read them easily."
)

LANGUAGE_DIRECTIVES = {
    "auto": (
        "Reply in the same language the user uses (Arabic, French, or English). "
        "If the user writes in Arabic or Algerian Darija, reply in clear, simple, polite Arabic "
        "(العربية الفصحى البسيطة والواضحة) without mixing English phrases."
    ),
    "ar": (
        "ALWAYS reply in clear, simple, polite Arabic (العربية الفصحى البسيطة والواضحة المناسبة لكبار السن) "
        "with clear numbered steps, even if the fetched website or question contains French or English."
    ),
    "fr": "ALWAYS reply in clear, simple French.",
    "en": "ALWAYS reply in clear, simple English.",
}


def is_arabic_text(text: str) -> bool:
    return bool(re.search(r"[\u0600-\u06FF]", text))


def _build_system_prompt(language: str) -> str:
    directive = LANGUAGE_DIRECTIVES.get(language, LANGUAGE_DIRECTIVES["auto"])
    return f"{BASE_SYSTEM}\n- {directive}"


def _strip_thinking(text: str) -> str:
    return re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL).strip()


def _extract_urls(text: str) -> set[str]:
    return {u.rstrip(".,;:!?)") for u in re.findall(r"https?://[^\s<>\"')]+", text)}


def _norm_url(url: str) -> str:
    return url.strip().rstrip("/")


def _extract_reply_text(message: dict) -> str:
    """Extract reply text from message['content'], falling back to thinking/reasoning if empty."""
    reply = _strip_thinking(str(message.get("content") or ""))
    if reply:
        return reply
    reasoning = message.get("thinking") or message.get("reasoning") or ""
    return _strip_thinking(str(reasoning))


def _call_ollama(messages: list[dict], tools: list[dict] | None = None) -> dict:
    """Call Ollama's native /api/chat so options.num_ctx is honored (the /v1 endpoint caps at 4096)."""
    payload: dict = {
        "model": MODEL,
        "messages": messages,
        "stream": False,
        "options": {"num_ctx": NUM_CTX, "temperature": 0},
    }
    if tools:
        payload["tools"] = tools

    response = httpx.post(OLLAMA_CHAT_URL, json=payload, timeout=120)
    response.raise_for_status()
    return response.json()


def run_tool(
    name: str,
    args: dict,
    extra_urls: set[str] | None = None,
    known_urls: set[str] | None = None,
    arabic_ui: bool = False,
) -> str:
    """Execute a model tool call with URL allowlist and known-URL checks."""
    url = str(args.get("url", "")).strip()
    if not url:
        return "Error: 'url' argument is required."

    if not is_allowed_url(url, extra_urls=extra_urls):
        return (
            f"Blocked URL '{url}': only the configured official Algerian portals "
            "(or URLs provided by the user) may be fetched."
        )

    if known_urls is not None and _norm_url(url) not in known_urls:
        return (
            f"Rejected guessed URL '{url}': that exact URL is not in the official portal list "
            "and was not returned by get_links. Call fetch_page or get_links on an exact portal URL first."
        )

    if name == "fetch_page":
        print(f"  -> {'جاري قراءة الصفحة:' if arabic_ui else 'fetching'} {url}")
        try:
            page = fetch_page(url)
            if known_urls is not None:
                known_urls.add(_norm_url(page["url"]))
            text = page["text"][:MAX_CHARS]
            if not text:
                return f"Fetched {page['url']}, but no readable text was found (the site may require JavaScript)."
            return f"URL: {page['url']}\n\n{text}"
        except Exception as error:
            return f"Error fetching page: {error}"

    if name == "get_links":
        print(f"  -> {'جاري فحص الروابط في:' if arabic_ui else 'reading links on'} {url}")
        try:
            links = [
                item for item in fetch_links(url, limit=LINKS_LIMIT)
                if is_allowed_url(item["url"], extra_urls=extra_urls)
            ]
            if known_urls is not None:
                for item in links:
                    known_urls.add(_norm_url(item["url"]))
            if not links:
                return "No internal/official links found on that page."
            return "\n".join(f"- {item['text']}: {item['url']}" for item in links)
        except Exception as error:
            return f"Error reading links: {error}"

    return f"Unknown tool: {name}"


class ChatAgent:
    """Stateful multi-turn chat agent backed by local Ollama + official URL fetching."""

    def __init__(self, max_steps: int = 6, language: str = "auto") -> None:
        self.max_steps = max_steps
        self.language = language if language in LANGUAGE_DIRECTIVES else "auto"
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
        self.known_urls = {_norm_url(src["url"]) for src in OFFICIAL_SOURCES}
        self.messages = [{"role": "system", "content": _build_system_prompt(self.language)}]

    def _use_arabic(self, user_message: str) -> bool:
        return self.language == "ar" or (self.language == "auto" and is_arabic_text(user_message))

    def _summarize_without_tools(self, arabic_reply: bool) -> str:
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
            if arabic_reply:
                return f"تعذر الاتصال بالنموذج المحلي ({MODEL}): {error}"
            return f"Could not reach the local model ({MODEL}) at {OLLAMA_CHAT_URL}: {error}"

        reply = _extract_reply_text(data.get("message", {}))
        if not reply:
            reply = (
                "لم أجد هذه المعلومة بالتحديد في الصفحات الرسمية التي تم فحصها."
                if arabic_reply
                else "I could not find that specific information in the fetched official pages."
            )
        self.messages.append({"role": "assistant", "content": reply})
        return reply

    def send(self, user_message: str) -> str:
        arabic_reply = self._use_arabic(user_message)
        new_urls = _extract_urls(user_message)
        self.user_urls.update(new_urls)
        self.known_urls.update(_norm_url(u) for u in new_urls)
        self.messages.append({"role": "user", "content": user_message})

        for _ in range(self.max_steps):
            try:
                data = _call_ollama(self.messages, tools=TOOLS)
            except Exception as error:
                if arabic_reply:
                    return (
                        f"تعذر الاتصال بالنموذج المحلي ({MODEL}) على {OLLAMA_CHAT_URL}: {error}\n"
                        "يرجى التأكد من تشغيل برنامج Ollama."
                    )
                return (
                    f"Could not reach the local model ({MODEL}) at {OLLAMA_CHAT_URL}: {error}\n"
                    "Make sure Ollama is running (`ollama serve`) and the model is installed (`ollama list`)."
                )

            message = data.get("message", {})
            tool_calls = message.get("tool_calls") or []

            if not tool_calls:
                reply = _extract_reply_text(message)
                if not reply:
                    reply = (
                        "أرجع النموذج إجابة فارغة. يرجى إعادة طرح السؤال بطريقة أخرى."
                        if arabic_reply
                        else "The model returned an empty response. Please try asking again or rephrasing."
                    )
                self.messages.append({"role": "assistant", "content": reply})
                return reply

            self.messages.append({
                "role": "assistant",
                "content": message.get("content") or "",
                "tool_calls": tool_calls,
            })
            for call in tool_calls:
                fn = call.get("function", {})
                fn_name = fn.get("name", "")
                raw_args = fn.get("arguments", {})
                if isinstance(raw_args, str):
                    try:
                        args = json.loads(raw_args or "{}")
                    except json.JSONDecodeError as error:
                        result = f"Invalid JSON tool arguments: {error}"
                        args = None
                else:
                    args = raw_args if isinstance(raw_args, dict) else {}

                if args is not None:
                    result = run_tool(
                        fn_name,
                        args,
                        extra_urls=self.user_urls,
                        known_urls=self.known_urls,
                        arabic_ui=arabic_reply,
                    )

                self.messages.append({
                    "role": "tool",
                    "tool_name": fn_name,
                    "content": result,
                })

        return self._summarize_without_tools(arabic_reply)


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
