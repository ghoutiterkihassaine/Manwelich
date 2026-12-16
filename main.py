"""Interactive chat agent for Algerian administrative procedures.

Usage:
    uv run main.py              # start interactive chat (auto-detects Arabic/French/English)
    uv run main.py --ar         # start with full Arabic interface
    uv run main.py <url>        # fetch one URL and save structured JSON for review
"""
import json
import sys
from pathlib import Path

from agent_tools import ChatAgent, is_arabic_text
from extractor import extract_procedure
from fetcher import fetch_page
from sources import OFFICIAL_SOURCES


def extract_and_save(url: str) -> None:
    """Fetch one URL, extract a structured Procedure, and save it under data/."""
    print(f"Fetching {url}")
    try:
        page = fetch_page(url)
    except Exception as error:
        print(f"Failed to fetch {url}: {error}")
        return

    print(f"Got {len(page['text'])} characters of text")
    if len(page["text"]) < 200:
        print("Very little text: this page probably loads its content with JavaScript.")
        print("We'll handle those later with Playwright. Try another page for now.")
        return

    try:
        procedure = extract_procedure(page["text"])
    except Exception as error:
        print(f"Extraction error (check that Ollama is running): {error}")
        return

    if procedure is None:
        print("Extraction failed after retries.")
        return

    record = {
        "source_url": page["url"],
        "fetched_at": page["fetched_at"],
        "content_hash": page["content_hash"],
        "status": "pending_review",  # a human must approve before the app uses it
        "procedure": procedure.model_dump(),
    }

    out_dir = Path("data")
    out_dir.mkdir(exist_ok=True)
    name = page["content_hash"][:12]
    (out_dir / f"{name}.json").write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / f"{name}.txt").write_text(page["text"], encoding="utf-8")
    print(f"Saved data/{name}.json (and the raw page text in data/{name}.txt)")


def _print_sources(arabic_ui: bool) -> None:
    print("\nالمواقع الرسمية المتاحة:" if arabic_ui else "\nConfigured official URLs:")
    for src in OFFICIAL_SOURCES:
        if arabic_ui:
            print(f"  - {src['name_ar']}: {src['url']}")
            print(f"    {src['description_ar']}")
        else:
            print(f"  - {src['name']}: {src['url']}")
            print(f"    {src['description']}")
    print()


def _print_help(arabic_ui: bool) -> None:
    if arabic_ui:
        print(
            "\nالأوامر المتاحة:\n"
            "  الروابط  أو /urls   عرض جميع المواقع الرسمية\n"
            "  مسح      أو /clear  بدء محادثة جديدة\n"
            "  مساعدة   أو /help   عرض هذه التعليمات\n"
            "  /ar  /fr  /en       تغيير اللغة (العربية / الفرنسية / الإنجليزية)\n"
            "  خروج     أو exit    إغلاق البرنامج\n"
        )
    else:
        print(
            "\nCommands:\n"
            "  /urls  (or الروابط)  Show all official portals the agent can fetch from\n"
            "  /ar /fr /en          Switch language (Arabic / French / English)\n"
            "  /extract <url>       Extract a single URL into structured JSON under data/\n"
            "  /clear (or مسح)      Reset conversation history\n"
            "  /help  (or مساعدة)   Show this help message\n"
            "  exit / quit / خروج   Close the chat\n"
        )


def _print_banner(arabic_ui: bool) -> None:
    if arabic_ui:
        print("مرحباً بكم في مساعد الوثائق الإدارية الجزائري")
        print("اسألني بالعربية عن أي إجراء إداري (جواز السفر، شهادة الميلاد 12س، بطاقة الشفاء، التصديق...).")
        print("اكتب 'الروابط' لعرض المواقع الرسمية، أو 'مساعدة' للتعليمات، أو 'خروج' للإنهاء.\n")
    else:
        print("Algerian Paperwork Chat Agent | مساعد الوثائق الإدارية الجزائري")
        print("Ask in Arabic, French, or English (e.g. passport, 12S, شهادة الميلاد, بطاقة الشفاء).")
        print("Type /ar for Arabic UI, /urls for portals, /help for commands, or 'exit' / 'خروج' to quit.\n")


def run_chat(initial_lang: str = "auto") -> None:
    agent = ChatAgent(language=initial_lang)
    arabic_ui = initial_lang == "ar"
    _print_banner(arabic_ui)

    while True:
        prompt_label = "أنت: " if arabic_ui else "You: "
        try:
            user_input = input(prompt_label).strip().lstrip("\ufeff")
        except (EOFError, KeyboardInterrupt):
            print("\nمع السلامة!" if arabic_ui else "\nGoodbye!")
            break

        if not user_input:
            continue

        lower = user_input.lower()
        if lower in {"exit", "quit", "/exit", "/quit", "خروج", "إنهاء", "انهاء"}:
            print("مع السلامة!" if arabic_ui else "Goodbye!")
            break
        if lower in {"/help", "مساعدة", "المساعدة"}:
            _print_help(arabic_ui)
            continue
        if lower in {"/urls", "الروابط", "المواقع"}:
            _print_sources(arabic_ui)
            continue
        if lower in {"/clear", "مسح", "جديد"}:
            agent.reset()
            print("تم مسح المحادثة. يمكنك طرح سؤال جديد.\n" if arabic_ui else "Conversation cleared.\n")
            continue
        if lower in {"/ar", "عربي", "العربية"}:
            agent.set_language("ar")
            arabic_ui = True
            print("تم تفعيل اللغة العربية.\n")
            continue
        if lower == "/en":
            agent.set_language("en")
            arabic_ui = False
            print("Switched to English.\n")
            continue
        if lower == "/fr":
            agent.set_language("fr")
            arabic_ui = False
            print("Langue changée en français.\n")
            continue
        if lower == "/auto":
            agent.set_language("auto")
            arabic_ui = False
            print("Language auto-detection enabled.\n")
            continue
        if lower.startswith("/extract "):
            target_url = user_input.split(maxsplit=1)[1].strip()
            extract_and_save(target_url)
            print()
            continue

        # Automatically switch labels to Arabic when the user writes in Arabic under auto mode
        if agent.language == "auto" and is_arabic_text(user_input):
            arabic_ui = True

        reply = agent.send(user_input)
        reply_label = "المساعد" if arabic_ui else "Agent"
        print(f"\n{reply_label}: {reply}\n")


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8", errors="replace")

    if len(sys.argv) == 1:
        run_chat()
    elif len(sys.argv) == 2 and sys.argv[1] in {"--ar", "-ar", "ar"}:
        run_chat(initial_lang="ar")
    elif len(sys.argv) == 2 and sys.argv[1].startswith(("http://", "https://")):
        extract_and_save(sys.argv[1])
    elif len(sys.argv) == 2:
        print(ChatAgent().send(sys.argv[1]))
    else:
        print("Usage: uv run main.py [--ar | <url> | \"<question>\"]")
        sys.exit(1)
