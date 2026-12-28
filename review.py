"""Human review of extracted procedures. Only APPROVED records are used to answer users.

Owner: B (Extractor).

    uv run review.py          review the waiting records one by one
    uv run review.py --list   count the records by status
    uv run review.py --check  health check of the whole knowledge/ folder (run it before every pull request)

For each record you see what the model extracted next to the checks that ran against the page.
Compare with the raw page text (press v), fix the JSON file by hand if needed (press e), then
approve or reject. Approving asks for keywords: the words citizens use to ask about this
procedure, in any language. They decide which questions this record will answer.
"""
import argparse
import json
import os
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from pydantic import ValidationError

import knowledge
from knowledge import format_record, load_records, save_record, suggest_keywords
from schema import Procedure
from verifier import verify_procedure

REVIEWABLE = ("needs_attention", "pending_review")  # the ones that need attention come first
KNOWN_STATUSES = {"pending_review", "needs_attention", "approved", "rejected"}


def pending(data_dir: Path | None = None) -> list[tuple[Path, dict]]:
    items = [(path, record) for path, record in load_records(data_dir) if record.get("status") in REVIEWABLE]
    items.sort(key=lambda item: (REVIEWABLE.index(item[1]["status"]), str(item[1].get("fetched_at", ""))))
    return items


def page_text_of(path: Path) -> str:
    text_file = path.with_suffix(".txt")
    return text_file.read_text(encoding="utf-8") if text_file.exists() else ""


def check(path: Path, record: dict) -> tuple[Procedure | None, list[str]]:
    """Validate the procedure again (the reviewer may have edited it) and rerun the page checks."""
    try:
        procedure = Procedure.model_validate(record["procedure"])
    except ValidationError as error:
        return None, [f"The procedure is no longer valid: {error}"]
    return procedure, verify_procedure(procedure, page_text_of(path))


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def approve(path: Path, reviewer: str, keywords: list[str], notes: str = "", accept_warnings: bool = False) -> tuple[bool, list[str]]:
    """Approve a record. Returns (done, problems). Warnings must be accepted explicitly."""
    record = json.loads(path.read_text(encoding="utf-8"))
    procedure, warnings = check(path, record)
    if procedure is None:
        return False, warnings
    keywords = [word.strip() for word in keywords if word.strip()]
    if not keywords and procedure.title:
        keywords = [procedure.title]
    if not keywords:
        return False, ["Give at least one keyword: without keywords no question can reach this record."]
    if warnings and not accept_warnings:
        return False, warnings

    record.update(
        status=knowledge.APPROVED,
        procedure=procedure.model_dump(),
        keywords=keywords,
        reviewed_by=reviewer,
        reviewed_at=_now(),
        review_notes=notes,
        accepted_warnings=warnings,
    )
    save_record(path, record)
    return True, []


def reject(path: Path, reviewer: str, notes: str = "") -> None:
    record = json.loads(path.read_text(encoding="utf-8"))
    record.update(status="rejected", reviewed_by=reviewer, reviewed_at=_now(), review_notes=notes)
    save_record(path, record)


def check_all(data_dir: Path | None = None) -> list[str]:
    """Health check of the whole knowledge folder. Returns the problems found (empty = healthy).

    Besides broken files it catches the dangerous case: an approved record edited by hand
    after its review, so that it no longer matches its page.
    """
    folder = data_dir or knowledge.DATA_DIR
    problems: list[str] = []
    for path in sorted(folder.glob("*.json")):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            problems.append(f"{path.name}: cannot be read as JSON ({error})")
            continue
        if not isinstance(record, dict) or not isinstance(record.get("procedure"), dict):
            problems.append(f"{path.name}: this is not a procedure record")
            continue
        status = record.get("status")
        if status not in KNOWN_STATUSES:
            problems.append(f"{path.name}: unknown status {status!r}")
        procedure, warnings = check(path, record)
        if procedure is None:
            problems.append(f"{path.name}: {warnings[0]}")
            continue
        if status != knowledge.APPROVED:
            continue
        for field in ("keywords", "reviewed_by", "reviewed_at"):
            if not record.get(field):
                problems.append(f"{path.name}: approved, but '{field}' is missing")
        if not path.with_suffix(".txt").exists():
            problems.append(f"{path.name}: approved, but its page text file (.txt) is missing")
            continue
        for note in record.get("community_notes") or []:
            if not isinstance(note, dict) or not note.get("text") or not note.get("approved_by"):
                problems.append(f"{path.name}: a user note has no text or no reviewer name")
        accepted = set(record.get("accepted_warnings") or [])
        for warning in warnings:
            if warning not in accepted:
                problems.append(f"{path.name}: changed after its review, new warning: {warning}")
    return problems


def review_loop(ask=input, show=print, data_dir: Path | None = None, reviewer: str | None = None) -> None:
    items = pending(data_dir)
    if not items:
        show("Nothing to review. Run main.py with a page URL (or /extract <url>) to create records.")
        return
    reviewer = reviewer or os.environ.get("MANWELICH_REVIEWER") or ask("Your name: ").strip() or "unknown"
    show(f"{len(items)} record(s) waiting for review.")

    for number, (path, _) in enumerate(items, start=1):
        while True:
            record = json.loads(path.read_text(encoding="utf-8"))  # reload: the file may have been edited
            procedure, warnings = check(path, record)
            show(f"\n===== {number} of {len(items)}  ({path.name}, status: {record.get('status')}) =====")
            show(format_record(record))
            for doc in (record["procedure"].get("required_documents") or []):
                if doc.get("source_quote"):
                    show(f'  quote for "{doc.get("name")}": {doc["source_quote"]}')
            show("Checks against the page: " + ("all passed" if not warnings else ""))
            for warning in warnings:
                show(f"  ! {warning}")
            show(f"Raw page text: {path.with_suffix('.txt')}")

            choice = ask("[a]pprove  [r]eject  [v]iew page text  [e]dit file  [s]kip  [q]uit > ").strip().lower()
            if choice == "q":
                return
            if choice == "s":
                break
            if choice == "v":
                show(page_text_of(path)[:3000] or "(no page text saved)")
            elif choice == "e":
                ask(f"Edit {path} in your editor, save it, then press Enter to reload... ")
            elif choice == "r":
                reject(path, reviewer, ask("Why reject? ").strip())
                show("Rejected.")
                break
            elif choice == "a":
                title = (record["procedure"] or {}).get("title")
                suggested = suggest_keywords(str(record.get("source_url", "")), page_text_of(path), title)
                show("Suggested keywords: " + (", ".join(suggested) or "(none)"))
                typed = ask("Keywords, comma separated (Enter = use the suggestion): ").strip()
                keywords = [word for word in typed.split(",")] if typed else suggested
                notes = ask("Notes (optional): ").strip()
                done, problems = approve(path, reviewer, keywords, notes)
                if not done and problems and ask("Type 'yes' to approve anyway, accepting the warnings above: ").strip().lower() == "yes":
                    done, problems = approve(path, reviewer, keywords, notes, accept_warnings=True)
                if done:
                    show("Approved. The agent can now answer from this record.")
                    break
                show("Not approved: " + "; ".join(problems))


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    try:
        from terminal_text import ArabicTerminal  # readable Arabic in the VS Code terminal
        sys.stdout = ArabicTerminal(sys.stdout)
    except ImportError:
        pass

    parser = argparse.ArgumentParser(description="Review extracted procedures.")
    parser.add_argument("--list", action="store_true", help="count the records by status")
    parser.add_argument("--check", action="store_true", help="health check of the knowledge folder")
    args = parser.parse_args()
    if args.check:
        problems = check_all()
        total = len(list(knowledge.DATA_DIR.glob("*.json")))
        for problem in problems:
            print(f"PROBLEM  {problem}")
        print(f"{total} record file(s) checked, {len(problems)} problem(s).")
        sys.exit(1 if problems else 0)
    if args.list:
        counts = Counter(record.get("status", "?") for _, record in load_records())
        for status, count in sorted(counts.items()):
            print(f"{status}: {count}")
        if not counts:
            print("No records yet.")
        return
    review_loop()


if __name__ == "__main__":
    main()
