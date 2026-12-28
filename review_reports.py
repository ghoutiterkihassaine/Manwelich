"""Human review of user reports. Nothing a user writes reaches the knowledge base without this step.

    uv run review_reports.py

For each new report you see what the user wrote, the question and answer it is about, and the
verified record behind that answer. Then you decide:

  [n] publish a note   The user report is added to the record as a "Reported by users" note.
                       The agent mentions it separately and says it is NOT official.
  [t] send to re-check The record goes back to review (status pending_review) because the
                       official page may have changed. Until it is approved again, the agent
                       reads the live official page instead.
  [x] reject           The report is wrong, unclear or abusive.
  [s] skip, [q] quit

Never copy what a user says into the procedure itself: only the official page can change that.

Owner: B (Extractor), operated by A (Collector).
"""
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import knowledge
import reports
from knowledge import format_record, save_record

MAX_NOTE = 300


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def publish_note(report_path: Path, record_path: Path, text: str, reviewer: str) -> None:
    """Add a user note (shown as NOT official) to an approved record and close the report."""
    text = " ".join(text.split())[:MAX_NOTE]
    if not text:
        raise ValueError("The note is empty.")
    report = json.loads(report_path.read_text(encoding="utf-8"))
    record = json.loads(record_path.read_text(encoding="utf-8"))
    notes = list(record.get("community_notes") or [])
    notes.append({"text": text, "report_id": report["id"], "approved_by": reviewer, "approved_at": _now()})
    record["community_notes"] = notes
    save_record(record_path, record)
    reports.update_report(report_path, "published_note", reviewer, note=text)


def send_to_recheck(report_path: Path, record_path: Path, reviewer: str, reason: str = "") -> None:
    """Put an approved record back in the review queue and close the report."""
    report = json.loads(report_path.read_text(encoding="utf-8"))
    record = json.loads(record_path.read_text(encoding="utf-8"))
    record.update(status="pending_review", recheck_reason=reason or report.get("message", ""), recheck_report_id=report["id"])
    save_record(record_path, record)
    reports.update_report(report_path, "sent_to_recheck", reviewer, note=reason)


def reject_report(report_path: Path, reviewer: str, reason: str = "") -> None:
    reports.update_report(report_path, "rejected", reviewer, note=reason)


def review_loop(ask=input, show=print, reports_dir: Path | None = None, data_dir: Path | None = None,
                reviewer: str | None = None) -> None:
    items = reports.list_reports("new", reports_dir)
    if not items:
        show("No new reports.")
        return
    reviewer = reviewer or os.environ.get("MANWELICH_REVIEWER") or ask("Your name: ").strip() or "unknown"
    show(f"{len(items)} new report(s).")

    for number, (path, report) in enumerate(items, start=1):
        found = knowledge.find_approved(report["source_url"], data_dir) if report.get("source_url") else None
        show(f"\n===== Report {number} of {len(items)}  ({report['id']}, language: {report.get('language') or '?'}) =====")
        show(f"The user wrote: {report['message']}")
        if report.get("question"):
            show(f"About the question: {report['question']}")
        if report.get("answer"):
            show(f"The app answered:   {report['answer'][:600]}")
        if found:
            show("\nThe verified record behind that answer:\n" + format_record(found[1]))
            options = "[n] publish a note  [t] send to re-check  [x] reject  [s] skip  [q] quit > "
        else:
            show("\nNo verified record is linked to this report (the answer came from a live page). "
                 "Extract and review that page first (main.py, /extract <url>), then come back.")
            options = "[x] reject  [s] skip  [q] quit > "

        while True:
            choice = ask(options).strip().lower()
            if choice == "q":
                return
            if choice == "s":
                break
            if choice == "x":
                reject_report(path, reviewer, ask("Why reject? ").strip())
                show("Rejected.")
                break
            if choice == "n" and found:
                text = ask(f"Note text, one short sentence, as the user should read it (Enter = '{report['message'][:80]}'): ").strip()
                try:
                    publish_note(path, found[0], text or report["message"], reviewer)
                except ValueError as error:
                    show(f"Not published: {error}")
                    continue
                show("Published as a user note.")
                break
            if choice == "t" and found:
                send_to_recheck(path, found[0], reviewer, ask("Why should it be re-checked? ").strip())
                show("The record is back in the review queue (run review.py).")
                break


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    try:
        from terminal_text import ArabicTerminal  # readable Arabic in the VS Code terminal
        sys.stdout = ArabicTerminal(sys.stdout)
    except ImportError:
        pass
    review_loop()


if __name__ == "__main__":
    main()
