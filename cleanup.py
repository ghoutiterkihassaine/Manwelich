"""Tidy the project: moves files nobody needs any more into _trash/. Nothing is deleted.

    uv run cleanup.py            shows what it would do (changes nothing)
    uv run cleanup.py --apply    moves the files into _trash/ (and adds _trash/ to .gitignore)

To undo: move a file back out of _trash/. When you are happy, delete _trash/ yourself.
"""
import ast
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TRASH = ROOT / "_trash"

# One-time patch scripts: moved only once their change is really inside the code.
PATCHES = {
    "apply_catalog_patch.py": ("agent_tools.py", "find_official_source"),
    "apply_agent_patch.py": ("agent_tools.py", "lookup_verified_procedure"),
    "apply_gemini_patch.py": ("agent_tools.py", "from llm import"),
}
# Old evaluation reports (the reports of the latest run are kept; run evaluator.py again to refresh them).
OLD_REPORTS = ["eval_report_before_fix.json", "eval_report_before_fix.md", "eval_report_mock.json", "eval_report_mock.md"]
# Files you run yourself (nothing imports them), so they are never reported as unused.
RUN_DIRECTLY = {"main.py", "api_server.py", "webapp.py", "evaluator.py", "review.py", "review_reports.py",
                "llm.py", "agent_tools.py", "cleanup.py", "extract_save.py"}
DUPLICATE = re.compile(r"^.+ \(\d+\)\.[A-Za-z]+$|^.+\.py\.txt$")  # "extractor (1).py", "fetcher.py.txt"


def imported_modules() -> set[str]:
    names: set[str] = set()
    for path in ROOT.glob("*.py"):
        try:
            tree = ast.parse(path.read_text(encoding="utf-8-sig"))
        except (SyntaxError, UnicodeDecodeError):
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                names.add(node.module.split(".")[0])
    return names


def plan() -> tuple[list[tuple[Path, str]], list[str], list[str]]:
    move: list[tuple[Path, str]] = []
    skipped: list[str] = []
    check: list[str] = []

    for name, (target, marker) in PATCHES.items():
        path = ROOT / name
        if not path.exists():
            continue
        code = ROOT / target
        if code.exists() and marker in code.read_text(encoding="utf-8-sig"):
            move.append((path, "one-time patch, already applied"))
        else:
            skipped.append(f"{name}: its change is NOT in {target} yet, so it is kept")

    for name in OLD_REPORTS:
        if (ROOT / name).exists():
            move.append((ROOT / name, "old evaluation report"))

    for path in sorted(ROOT.iterdir()):
        if path.is_file() and DUPLICATE.match(path.name):
            move.append((path, "duplicate copy made by a download"))

    imported = imported_modules()
    for path in sorted(ROOT.glob("*.py")):
        if path.name in RUN_DIRECTLY or path.stem in imported or path.name.startswith(("tests_", "apply_")):
            continue
        if path.name in {p.name for p, _ in move}:
            continue
        check.append(f"{path.name}: nothing imports it and it is not a script you run: look at it by hand")

    data = ROOT / "data"
    if data.is_dir() and any(data.iterdir()):
        check.append(f"data/: still holds {sum(1 for _ in data.iterdir())} old file(s) (records now live in knowledge/): check, then delete by hand")
    return move, skipped, check


def main() -> None:
    apply = "--apply" in sys.argv
    move, skipped, check = plan()
    print("Files to move into _trash/:" if move else "Nothing to move.")
    for path, why in move:
        print(f"  {path.name}  ({why})")
    for line in skipped:
        print(f"  kept: {line}")
    if check:
        print("\nLook at these by hand (the script does not touch them):")
        for line in check:
            print(f"  {line}")
    if not apply:
        if move:
            print("\nNothing was changed. Run `uv run cleanup.py --apply` to move them.")
        return
    if move:
        TRASH.mkdir(exist_ok=True)
        for path, _ in move:
            shutil.move(str(path), str(TRASH / path.name))
        ignore = ROOT / ".gitignore"
        text = ignore.read_text(encoding="utf-8") if ignore.exists() else ""
        if "_trash/" not in text:
            ignore.write_text(text.rstrip("\n") + "\n_trash/\n", encoding="utf-8")
        print(f"\nMoved {len(move)} file(s) into _trash/.")


if __name__ == "__main__":
    main()
