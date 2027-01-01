"""Connect router.py to the existing code. Changes nothing unless every edit fits."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FALLBACK = '''def _fail_connection(self, error: Exception, arabic_reply: bool) -> str:
        question = next((str(m.get("content")) for m in reversed(self.messages) if m.get("role") == "user"), "")
        records = search_verified(question.split("\\n\\n[Instruction:")[0])
        if records:  # AI is down: show the approved record as it is, nothing generated
            record = format_record(records[0])
            note = ("تعذر استعمال الذكاء الاصطناعي. هذه أقرب معلومة تحقق منها الفريق:" if arabic_reply
                    else "The AI service is unavailable. This is the closest record verified by the team:")
            reply = note + "\\n\\n" + record
            self.messages.append({"role": "assistant", "content": reply})
            self._emit({"type": "tool_result", "name": "lookup_verified_procedure", "text": record})
            self._emit({"type": "reply", "text": reply})
            return reply
'''
EDITS = {
    "agent_tools.py": [
        (r"from knowledge import format_verified, search_verified\n",
         "from knowledge import format_record, format_verified, search_verified\nimport router\n"),
        (r"if use_gemini\(\):[^\n]*\n        return gemini_chat\(messages, tools\)",
         'if router.selected() != "ollama":\n        return router.chat(messages, tools)'),
        (r'"model": MODEL,', '"model": router.ollama_model(),'),
        (r"httpx\.post\(OLLAMA_CHAT_URL,", "httpx.post(router.ollama_url(),"),
        (r"def _fail_connection\(self, error: Exception, arabic_reply: bool\) -> str:\n", FALLBACK),
        (r"if use_gemini\(\):(\n            reply = \()", r'if router.selected() != "ollama":\1'),
        (r"من Gemini: \{error\}", "من {router.label()}: {error}"),
        (r"from Gemini: \{error\}", "from {router.label()}: {error}"),
    ],
    "extractor.py": [
        (r"import llm\n", "import llm\nimport router\n"),
        (r"if llm\.use_gemini\(\):\n        return llm\.gemini_extract\(",
         'if router.selected() != "ollama":\n        return router.extract('),
        (r'"model": MODEL,', '"model": router.ollama_model(),'),
        (r"httpx\.post\(OLLAMA_CHAT_URL,", "httpx.post(router.ollama_url(),"),
    ],
    "main.py": [
        (r"    args = sys\.argv\[1:\]\n", "    import router\n    args = router.select_cli(sys.argv[1:])\n"),
    ],
}


def main() -> None:
    new = {}
    for name, edits in EDITS.items():
        text = (ROOT / name).read_text(encoding="utf-8")
        if "router." in text:
            raise SystemExit(f"{name} is already patched. Nothing changed.")
        for pattern, replacement in edits:
            if replacement is FALLBACK:
                replacement = FALLBACK.replace("\\", "\\\\")  # keep \n as written
            text, count = re.subn(pattern, replacement, text)
            if count != 1:
                raise SystemExit(f"{name}: expected 1 match, found {count} for {pattern!r}. Nothing changed.")
        compile(text, name, "exec")
        new[name] = text
    for name, text in new.items():
        (ROOT / name).write_text(text, encoding="utf-8")
        print("patched", name)
    ignore = ROOT / ".gitignore"
    old = ignore.read_text(encoding="utf-8")
    if "reports/" not in old.splitlines():
        ignore.write_text(old.rstrip("\n") + "\nreports/\n", encoding="utf-8")
        print("added reports/ to .gitignore")


if __name__ == "__main__":
    main()