"""Connect catalog.py to the agent: run this ONCE, from the project folder.

    uv run apply_catalog_patch.py

It edits three files of your teammates (agent_tools.py, sources.py, evaluator.py) with small,
exact replacements. It is safe:
  - if any expected piece of code is not found (a teammate changed it), NOTHING is modified,
    and you are told which piece is missing;
  - running it twice does no harm;
  - the Windows/Linux line-endings of each file are kept.
After running it, use `git diff` to see exactly what changed.
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent

NEW_TOOL = '''FIND_SOURCE_TOOL = {
    "type": "function",
    "function": {
        "name": "find_official_source",
        "description": (
            "Find the official website page(s) for an administrative topic "
            "(for example: passport, birth certificate, taxes, Chifa card, legalisation, housing). "
            "Call this first, then call fetch_page on one of the URLs it returns."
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

'''

EDITS: dict[str, list[tuple[str, str]]] = {
    "agent_tools.py": [
        (  # 1. import the catalog
            "from sources import OFFICIAL_SOURCES, format_sources_for_prompt, is_allowed_url\n",
            "from sources import OFFICIAL_SOURCES, format_sources_for_prompt, is_allowed_url\n"
            "from catalog import find_sources, format_matches\n",
        ),
        (  # 2. a third tool, listed first
            'TOOLS = [\n    {\n        "type": "function",\n        "function": {\n            "name": "fetch_page",',
            NEW_TOOL
            + 'TOOLS = [\n    FIND_SOURCE_TOOL,\n    {\n        "type": "function",\n        "function": {\n            "name": "fetch_page",',
        ),
        (  # 3. new rules: any topic, find the source first, never guess
            '    "- When the user asks about a procedure, choose 1 or 2 relevant official URL(s) above "\n'
            '    "(or any URL the user gives you) and call fetch_page.\\n"\n',
            '    "- You help with ANY Algerian administrative procedure (civil status, passport and ID, legalisation, taxes, "\n'
            '    "social security, justice, housing, employment, telecoms, education, business...), not only passports.\\n"\n'
            '    "- When the user asks about a procedure, FIRST call find_official_source with the topic of the question "\n'
            '    "(do not call any tool for greetings or small talk). It returns the official page(s) to read.\\n"\n'
            '    "- Then call fetch_page on one of the exact URLs it returned, or on any URL the user gives you.\\n"\n'
            '    "- If find_official_source finds nothing, do NOT guess a website: say clearly that this topic is not in your "\n'
            '    "list of official sources yet, and name the topics you do cover.\\n"\n',
        ),
        (  # 4. the URLs it returns may be fetched
            '"Only fetch exact URLs from the list above, URLs given by the user, or exact URLs returned by get_links.\\n"',
            '"Only fetch exact URLs from the list above, URLs given by the user, URLs returned by find_official_source, '
            'or exact URLs returned by get_links.\\n"',
        ),
        (  # 5. run the new tool
            '    """Execute a model tool call with URL allowlist and known-URL checks."""\n'
            '    url = str(args.get("url", "")).strip()\n',
            '    """Execute a model tool call with URL allowlist and known-URL checks."""\n'
            '    if name == "find_official_source":\n'
            '        topic = str(args.get("topic", "")).strip()\n'
            "        matches = find_sources(topic)\n"
            "        if known_urls is not None:  # the URLs it returns may be fetched afterwards\n"
            '            known_urls.update(_url_key(match["url"]) for match in matches)\n'
            "        return format_matches(matches, topic)\n"
            "\n"
            '    url = str(args.get("url", "")).strip()\n',
        ),
    ],
    "sources.py": [
        (
            "from urllib.parse import urlparse\n",
            "from urllib.parse import urlparse\n\nfrom catalog import extra_allowed_domains\n",
        ),
        (
            '    "joradp.dz",\n)\n',
            '    "joradp.dz",\n'
            '    "gov.dz",  # any official Algerian government site (ministries, agencies)\n'
            ")\n\n"
            "# Every portal added to catalog.py is allowed automatically.\n"
            "ALLOWED_DOMAINS = ALLOWED_DOMAINS + extra_allowed_domains()\n",
        ),
    ],
    "evaluator.py": [
        (
            'ALLOWED_TOOLS = {"fetch_page", "get_links"}',
            'ALLOWED_TOOLS = {"fetch_page", "get_links", "find_official_source"}',
        ),
    ],
}


def main() -> int:
    new_texts: dict[Path, tuple[str, bool]] = {}
    problems: list[str] = []

    for filename, edits in EDITS.items():
        path = HERE / filename
        if not path.exists():
            problems.append(f"{filename}: file not found next to this script")
            continue
        raw = path.read_bytes().decode("utf-8")
        crlf = "\r\n" in raw
        text = raw.replace("\r\n", "\n")
        changed = False
        for number, (old, new) in enumerate(edits, start=1):
            if new in text:
                continue  # already applied
            if text.count(old) != 1:
                problems.append(f"{filename}, edit {number}: expected code not found exactly once:\n    {old.splitlines()[0]}")
                continue
            text = text.replace(old, new)
            changed = True
        if changed:
            new_texts[path] = (text, crlf)

    if problems:
        print("NOTHING was changed, because:")
        for problem in problems:
            print(f"  - {problem}")
        print("A teammate probably edited these lines. Send this message to Claude or merge by hand.")
        return 1

    if not new_texts:
        print("Already patched. Nothing to do.")
        return 0

    for path, (text, crlf) in new_texts.items():
        path.write_bytes((text.replace("\n", "\r\n") if crlf else text).encode("utf-8"))
        print(f"Patched {path.name}")
    print("Done. Run `git diff` to see the changes, then `uv run tests_catalog.py`.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
