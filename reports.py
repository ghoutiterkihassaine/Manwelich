"""User reports: a citizen says "this answer is wrong" or "you also need ...".

A report is NEVER applied by itself. It waits in the reports/ folder until a human decides
(review_reports.py). Reports must contain no personal data: the app asks users not to write
any, and scrub() removes e-mail addresses and phone-like numbers before saving.

Owner: B (Extractor).
"""
import json
import os
import re
import secrets
from datetime import datetime, timezone
from pathlib import Path

# Reports come from the public, so they stay on the server (git ignores reports/).
REPORTS_DIR = Path(os.environ.get("MANWELICH_REPORTS_DIR") or Path(__file__).resolve().parent / "reports")
MIN_MESSAGE = 5
LIMITS = {"message": 600, "question": 600, "answer": 1500, "source_url": 300}
LANGUAGES = {"ar", "fr", "en"}
STATUSES = {"new", "published_note", "sent_to_recheck", "rejected"}

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_LONG_NUMBER = re.compile(r"(?<!\d)(?:\+?\d[\s.\-]?){8,}(?!\d)")  # 8 digits or more: a phone or ID number


def scrub(text: str) -> str:
    """Remove e-mail addresses and phone-like numbers (also written with Arabic digits)."""
    return _LONG_NUMBER.sub("[removed]", _EMAIL.sub("[removed]", text))


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _write(path: Path, report: dict) -> None:
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def save_report(message: str, question: str = "", answer: str = "", source_url: str = "",
                language: str = "", reports_dir: Path | None = None) -> dict:
    """Store one report with status "new". Raises ValueError if the message is too short."""
    message = scrub(message.strip())[: LIMITS["message"]]
    if len(message) < MIN_MESSAGE:
        raise ValueError("The message is too short.")
    source_url = source_url.strip()[: LIMITS["source_url"]]
    if not source_url.startswith(("http://", "https://")):
        source_url = ""

    report = {
        "id": _now().strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(3),
        "created_at": _now().isoformat(),
        "status": "new",
        "message": message,
        "question": scrub(question.strip())[: LIMITS["question"]],
        "answer": scrub(answer.strip())[: LIMITS["answer"]],
        "source_url": source_url,
        "language": language if language in LANGUAGES else "",
    }
    folder = reports_dir or REPORTS_DIR
    folder.mkdir(parents=True, exist_ok=True)
    _write(folder / f"{report['id']}.json", report)
    return report


def list_reports(status: str | None = None, reports_dir: Path | None = None) -> list[tuple[Path, dict]]:
    """Reports as (path, report), oldest first. Unreadable files are skipped."""
    folder = reports_dir or REPORTS_DIR
    found = []
    for path in sorted(folder.glob("*.json")):
        try:
            report = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(report, dict) and report.get("id") and (status is None or report.get("status") == status):
            found.append((path, report))
    found.sort(key=lambda item: str(item[1].get("created_at", "")))
    return found


def update_report(path: Path, status: str, reviewer: str, note: str = "") -> dict:
    """Close a report: record the decision, who took it and when."""
    if status not in STATUSES:
        raise ValueError(f"Unknown status: {status}")
    report = json.loads(path.read_text(encoding="utf-8"))
    report.update(status=status, handled_by=reviewer, handled_at=_now().isoformat(), handling_note=note)
    _write(path, report)
    return report
