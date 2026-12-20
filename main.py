"""Interactive chat agent for Algerian administrative procedures.

Usage:
    uv run main.py              # start interactive chat (auto-detects Arabic/French/English)
    uv run main.py --ar         # start with full Arabic interface
    uv run main.py --demo       # answer saved questions instantly from demo_answers.json
    uv run main.py <url>        # fetch one URL and save structured JSON for review
"""
import json
import sys
import time
import unicodedata
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

import agent_tools
from agent_tools import ChatAgent, is_arabic_text
from extractor import extract_procedure
from fetcher import fetch_page
from sources import OFFICIAL_SOURCES
from terminal_text import ArabicTerminal, terminal_prompt

DEMO_FILE = Path(__file__).resolve().parent / "demo_answers.json"


def _normalize_question(text: str) -> str:
    """Ignore case, spaces and punctuation when matching saved demo questions."""
    return "".join(
        char
        for char in text.casefold()
        if not char.isspace() and not unicodedata.category(char).startswith("P")
    )


def _load_demo_answers() -> list[dict]:
    if not DEMO_FILE.exists():
        return []
    try:
        data = json.loads(DEMO_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        print(f"Warning: could not read {DEMO_FILE.name}: {error}")
        return []
    if not isinstance(data, list):
        print(f"Warning: {DEMO_FILE.name} is not a list; ignoring it.")
        return []
    return [
        item
        for item in data
        if isinstance(item, dict) and item.get("question") and item.get("answer")
    ]


def _save_demo_answers(entries: list[dict]) -> None:
    DEMO_FILE.write_text(json.dumps(entries, ensure_ascii=False, indent=2), encoding="utf-8")


def _find_demo_answer(entries: list[dict], question: str) -> dict | None:
    key = _normalize_question(question)
    for entry in entries:
        if _normalize_question(str(entry.get("question", ""))) == key:
            return entry
    return None


def _progress_line(language: str, kind: str, value: object = "") -> str:
    if language == "ar":
        templates = {
            "fetch": "جاري قراءة {value}...",
            "links": "البحث عن الروابط في {value}...",
            "got": "تم الحصول على {value} حرفاً",
            "writing": "جاري كتابة الإجابة...",
        }
    elif language == "fr":
        templates = {
            "fetch": "Lecture de {value}...",
            "links": "Recherche des liens sur {value}...",
            "got": "{value} caractères reçus",
            "writing": "Rédaction de la réponse...",
        }
    else:
        templates = {
            "fetch": "Reading {value}...",
            "links": "Looking for links on {value}...",
            "got": "Got {value} characters",
            "writing": "Writing the answer...",
        }
    return templates[kind].format(value=value)


def _ui_text(language: str, arabic: str, french: str, english: str) -> str:
    if language == "ar":
        return arabic
    if language == "fr":
        return french
    return english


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


def _print_sources(ui_lang: str) -> None:
    if ui_lang == "ar":
        print("\nالمواقع الرسمية المتاحة:")
        for src in OFFICIAL_SOURCES:
            print(f"  - {src['name_ar']}: {src['url']}")
            print(f"    {src['description_ar']}")
    elif ui_lang == "fr":
        print("\nSites officiels configurés :")
        for src in OFFICIAL_SOURCES:
            print(f"  - {src['name']}: {src['url']}")
            print(f"    {src['description']}")
    else:
        print("\nConfigured official URLs:")
        for src in OFFICIAL_SOURCES:
            print(f"  - {src['name']}: {src['url']}")
            print(f"    {src['description']}")
    print()


def _print_help(ui_lang: str) -> None:
    if ui_lang == "ar":
        print(
            "\nالأوامر المتاحة:\n"
            "  /urls               عرض جميع المواقع الرسمية التي يمكن للوكيل قراءتها\n"
            "  /extract <url>      استخراج صفحة واحدة إلى ملف JSON في مجلد data/\n"
            "  /save               حفظ آخر سؤال وجواب حقيقي في demo_answers.json\n"
            "  /clear              بدء محادثة جديدة\n"
            "  /help               عرض هذه التعليمات\n"
            "  /ar /fr /en         تغيير اللغة (العربية / الفرنسية / الإنجليزية)\n"
            "  /auto               اكتشاف اللغة تلقائياً من كل رسالة\n"
            "  exit                إغلاق البرنامج (أيضاً: خروج، quit)\n"
            "  --demo              البدء بالإجابات المحفوظة في demo_answers.json\n"
        )
    elif ui_lang == "fr":
        print(
            "\nCommandes :\n"
            "  /urls               Afficher tous les portails officiels que l'agent peut consulter\n"
            "  /extract <url>      Extraire une URL dans un fichier JSON structuré sous data/\n"
            "  /save               Enregistrer la dernière réponse réelle de l'agent dans demo_answers.json\n"
            "  /clear              Effacer l'historique de la conversation\n"
            "  /help               Afficher cette aide\n"
            "  /ar /fr /en         Changer de langue (arabe / français / anglais)\n"
            "  /auto               Détecter automatiquement la langue de chaque message\n"
            "  exit                Quitter le programme (aussi : quit, خروج)\n"
            "  --demo              Démarrer avec les réponses enregistrées dans demo_answers.json\n"
        )
    else:
        print(
            "\nCommands:\n"
            "  /urls               Show all official portals the agent can fetch from\n"
            "  /extract <url>      Extract a single URL into structured JSON under data/\n"
            "  /save               Save the last real agent answer to demo_answers.json\n"
            "  /clear              Reset conversation history\n"
            "  /help               Show this help message\n"
            "  /ar /fr /en         Switch language (Arabic / French / English)\n"
            "  /auto               Auto-detect the language of each message\n"
            "  exit                Close the chat (also: quit, خروج)\n"
            "  --demo              Start with saved answers from demo_answers.json\n"
        )


def _print_banner(ui_lang: str) -> None:
    if ui_lang == "ar":
        print("مرحباً بكم في مساعد الوثائق الإدارية الجزائري")
        print("اسألني بالعربية عن أي إجراء إداري (جواز السفر، شهادة الميلاد 12س، بطاقة الشفاء، التصديق...).")
        print("اكتب 'الروابط' لعرض المواقع الرسمية، أو 'مساعدة' للتعليمات، أو 'خروج' للإنهاء.\n")
    elif ui_lang == "fr":
        print("Agent de documents administratifs algériens | مساعد الوثائق الإدارية الجزائري")
        print("Posez votre question en arabe, en français ou en anglais (par exemple : passeport, 12S, شهادة الميلاد, بطاقة الشفاء).")
        print("Tapez /ar, /fr ou /en pour changer de langue, /urls pour les portails, /help pour les commandes, ou 'exit' / 'خروج' pour quitter.\n")
    else:
        print("Algerian Paperwork Chat Agent | مساعد الوثائق الإدارية الجزائري")
        print("Ask in Arabic, French, or English (e.g. passport, 12S, شهادة الميلاد, بطاقة الشفاء).")
        print("Type /ar, /fr or /en to change language, /urls for portals, /help for commands, or 'exit' / 'خروج' to quit.\n")


def run_chat(initial_lang: str = "auto", demo: bool = False) -> None:
    ui_lang = initial_lang if initial_lang in {"ar", "fr", "en"} else "en"
    turn_sources: list[str] = []

    def on_event(event: dict) -> None:
        kind = event.get("type")
        if kind == "tool_call":
            name = event.get("name", "")
            url = str((event.get("args") or {}).get("url", ""))
            if url and url not in turn_sources:
                turn_sources.append(url)
            host = urlparse(url).hostname or url or "?"
            if name == "fetch_page":
                print(_progress_line(ui_lang, "fetch", host), flush=True)
            elif name == "get_links":
                print(_progress_line(ui_lang, "links", host), flush=True)
        elif kind == "tool_result":
            text = str(event.get("text") or event.get("preview") or "")
            if text.startswith((
                "Error",
                "Blocked URL",
                "Rejected guessed URL",
                "Invalid JSON tool arguments",
                "Unknown tool",
            )):
                print(text, flush=True)
            else:
                chars = event.get("chars")
                if chars is None:
                    chars = len(text)
                print(_progress_line(ui_lang, "got", chars), flush=True)
        elif kind == "writing":
            print(_progress_line(ui_lang, "writing"), flush=True)

    agent = ChatAgent(language=initial_lang, on_event=on_event)
    demo_answers = _load_demo_answers() if demo else []
    last_real: dict | None = None
    _print_banner(ui_lang)

    while True:
        prompt_label = _ui_text(ui_lang, "أنت: ", "Vous : ", "You: ")
        try:
            user_input = input(terminal_prompt(prompt_label)).strip().lstrip("\ufeff")
        except (EOFError, KeyboardInterrupt):
            print(_ui_text(ui_lang, "\nمع السلامة!", "\nAu revoir !", "\nGoodbye!"))
            break

        if not user_input:
            continue

        lower = user_input.lower()
        if lower in {"exit", "quit", "/exit", "/quit", "خروج", "إنهاء", "انهاء"}:
            print(_ui_text(ui_lang, "مع السلامة!", "Au revoir !", "Goodbye!"))
            break
        if lower in {"/help", "مساعدة", "المساعدة"}:
            _print_help(ui_lang)
            continue
        if lower in {"/urls", "الروابط", "المواقع"}:
            _print_sources(ui_lang)
            continue
        if lower in {"/clear", "مسح", "جديد"}:
            agent.reset()
            print(
                _ui_text(
                    ui_lang,
                    "تم مسح المحادثة. يمكنك طرح سؤال جديد.\n",
                    "Conversation effacée. Vous pouvez poser une nouvelle question.\n",
                    "Conversation cleared.\n",
                )
            )
            continue
        if lower in {"/ar", "عربي", "العربية"}:
            agent.set_language("ar")
            ui_lang = "ar"
            print(
                _ui_text(
                    ui_lang,
                    "تم تفعيل اللغة العربية.\n",
                    "Langue changée en arabe.\n",
                    "Switched to Arabic.\n",
                )
            )
            continue
        if lower == "/en":
            agent.set_language("en")
            ui_lang = "en"
            print(
                _ui_text(
                    ui_lang,
                    "تم تغيير اللغة إلى الإنجليزية.\n",
                    "Langue changée en anglais.\n",
                    "Switched to English.\n",
                )
            )
            continue
        if lower == "/fr":
            agent.set_language("fr")
            ui_lang = "fr"
            print(
                _ui_text(
                    ui_lang,
                    "تم تغيير اللغة إلى الفرنسية.\n",
                    "Langue changée en français.\n",
                    "Switched to French.\n",
                )
            )
            continue
        if lower == "/auto":
            agent.set_language("auto")
            print(
                _ui_text(
                    ui_lang,
                    "تم تفعيل الاكتشاف التلقائي للغة.\n",
                    "Détection automatique de la langue activée.\n",
                    "Language auto-detection enabled.\n",
                )
            )
            continue
        if lower == "/save":
            if last_real is None:
                print(
                    _ui_text(
                        ui_lang,
                        "لا يوجد جواب حقيقي لحفظه بعد.\n",
                        "Aucune réponse réelle à enregistrer pour le moment.\n",
                        "No real agent answer to save yet.\n",
                    )
                )
                continue
            entries = _load_demo_answers()
            key = _normalize_question(last_real["question"])
            entry = {
                "question": last_real["question"],
                "answer": last_real["answer"],
                "sources": list(last_real["sources"]),
                "saved_on": date.today().isoformat(),
            }
            for index, existing in enumerate(entries):
                if _normalize_question(str(existing.get("question", ""))) == key:
                    entries[index] = entry
                    break
            else:
                entries.append(entry)
            _save_demo_answers(entries)
            demo_answers = entries
            print(
                _ui_text(
                    ui_lang,
                    "تم حفظ الجواب في demo_answers.json.\n",
                    "Réponse enregistrée dans demo_answers.json.\n",
                    "Saved answer to demo_answers.json.\n",
                )
            )
            continue
        if lower.startswith("/extract "):
            target_url = user_input.split(maxsplit=1)[1].strip()
            extract_and_save(target_url)
            print()
            continue

        # Under auto mode, follow the language of each new message.
        if agent.language == "auto":
            if is_arabic_text(user_input):
                ui_lang = "ar"
            else:
                ui_lang = agent_tools.detect_latin_language(user_input)

        if demo:
            saved = _find_demo_answer(demo_answers, user_input)
            if saved is not None:
                sources = saved.get("sources") or []
                if isinstance(sources, str):
                    sources_text = sources
                else:
                    sources_text = ", ".join(str(item) for item in sources) or "-"
                reply_label = _ui_text(ui_lang, "المساعد", "Agent", "Agent")
                print(f"\n{reply_label}: {saved.get('answer', '')}\n")
                print(
                    f"(saved answer from {saved.get('saved_on', '?')}, sources: {sources_text})\n"
                )
                continue

        turn_sources.clear()
        started = time.perf_counter()
        history_len = len(agent.messages)
        try:
            reply = agent.send(user_input)
        except KeyboardInterrupt:
            del agent.messages[history_len:]
            print(_ui_text(ui_lang, "تم الإلغاء.", "Annulé.", "Cancelled."))
            continue
        except Exception as error:
            del agent.messages[history_len:]
            print(
                _ui_text(
                    ui_lang,
                    f"حدث خطأ ({type(error).__name__}): {error}",
                    f"Une erreur s'est produite ({type(error).__name__}) : {error}",
                    f"An error occurred ({type(error).__name__}): {error}",
                )
            )
            continue
        elapsed = time.perf_counter() - started
        last_real = {
            "question": user_input,
            "answer": reply,
            "sources": list(turn_sources),
        }
        reply_label = _ui_text(ui_lang, "المساعد", "Agent", "Agent")
        print(f"\n{reply_label}: {reply}\n")
        print(f"({elapsed:.0f} s)\n")


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8", errors="replace")
    sys.stdout = ArabicTerminal(sys.stdout)
    args = sys.argv[1:]
    if not args:
        run_chat()
    elif args in (["--ar"], ["-ar"], ["ar"]):
        run_chat(initial_lang="ar")
    elif args == ["--demo"]:
        run_chat(demo=True)
    elif sorted(args) == ["--ar", "--demo"]:
        run_chat(initial_lang="ar", demo=True)
    elif len(args) == 1 and args[0].startswith(("http://", "https://")):
        extract_and_save(args[0])
    elif len(args) == 1:
        print(ChatAgent().send(args[0]))
    else:
        print('Usage: uv run main.py [--ar | --demo | <url> | "<question>"]')
        sys.exit(1)
