"""The team's verified knowledge: procedures that a human reviewed and approved.

Owner: B (Extractor). Only records whose status is "approved" are ever used to answer a user.
A record is one JSON file in knowledge/ written by extract_save.py and approved with review.py.
"""
import json
import os
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlparse

from catalog import CATALOG, score_keywords

# The shared folder that Git tracks: records and their page texts travel with the code, so every
# teammate gets them with `git pull`. MANWELICH_KNOWLEDGE_DIR can point somewhere else (a test folder, for example).
DATA_DIR = Path(os.environ.get("MANWELICH_KNOWLEDGE_DIR") or Path(__file__).resolve().parent / "knowledge")
APPROVED = "approved"
STALE_DAYS = 90  # after this many days the agent tells the user to double-check on the official site


def _site(url: str) -> tuple[str, str]:
    """(host without www, path without trailing slash), lower case."""
    parsed = urlparse(url.strip())
    return (parsed.hostname or "").lower().removeprefix("www."), parsed.path.rstrip("/").lower()


def _date_of(value) -> date | None:
    try:
        return datetime.fromisoformat(str(value)).date()
    except ValueError:
        return None


def _stamp(record: dict) -> str:
    return str(record.get("reviewed_at") or record.get("fetched_at") or "")


def load_records(data_dir: Path | None = None) -> list[tuple[Path, dict]]:
    """Every readable record in data/, as (path, record). Broken files are skipped, never crash."""
    folder = data_dir or DATA_DIR
    records = []
    for path in sorted(folder.glob("*.json")):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(record, dict) and isinstance(record.get("procedure"), dict):
            records.append((path, record))
    return records


def save_record(path: Path, record: dict) -> None:
    """Write a record safely: a crash in the middle cannot leave a half-written file."""
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def approved_records(data_dir: Path | None = None) -> list[dict]:
    """Approved records only. If one page was approved several times, the most recent review wins."""
    latest: dict[tuple[str, str], dict] = {}
    for _, record in load_records(data_dir):
        if record.get("status") != APPROVED:
            continue
        key = _site(str(record.get("source_url", "")))
        if key not in latest or _stamp(record) >= _stamp(latest[key]):
            latest[key] = record
    return list(latest.values())


def find_approved(source_url: str, data_dir: Path | None = None) -> tuple[Path, dict] | None:
    """The most recently reviewed approved record (path and content) of this official page, if any."""
    key = _site(source_url)
    best: tuple[Path, dict] | None = None
    for path, record in load_records(data_dir):
        if record.get("status") == APPROVED and _site(str(record.get("source_url", ""))) == key:
            if best is None or _stamp(record) >= _stamp(best[1]):
                best = (path, record)
    return best


def search_verified(query: str, limit: int = 2, data_dir: Path | None = None) -> list[dict]:
    """Approved records whose reviewer-chosen keywords match the question (best match first)."""
    scored = []
    for record in approved_records(data_dir):
        keywords = list(record.get("keywords") or [])
        title = record["procedure"].get("title")
        if not keywords and title:
            keywords = [title]
        score = score_keywords(keywords, query)
        if score:
            scored.append((score, _stamp(record), record))
    scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return [record for _, _, record in scored[:limit]]


def suggest_keywords(url: str, page_text: str, title: str | None = None, limit: int = 10) -> list[str]:
    """Keywords for a new record: catalog keywords of that site that really appear in the page."""
    host, path = _site(url)
    found: list[str] = []
    for entry in CATALOG:
        entry_host, entry_path = _site(entry["url"])
        if entry_host != host or not path.startswith(entry_path):
            continue
        for word in entry["keywords"]:
            if word not in found and score_keywords([word], page_text) > 0:
                found.append(word)
    found.sort(key=len, reverse=True)
    result = found[:limit]
    if title and title not in result:
        result.append(title)
    return result


def _or_unknown(value) -> str:
    return str(value) if value not in (None, "", []) else "(not stated)"


def format_record(record: dict, today: date | None = None) -> str:
    """A record as plain text: what the agent reads, and what the reviewer sees."""
    procedure = record["procedure"]
    today = today or date.today()
    verified_on = _date_of(record.get("reviewed_at"))
    read_on = _date_of(record.get("fetched_at"))

    lines = [
        f"VERIFIED RECORD: {procedure.get('title') or 'Untitled procedure'}",
        f"Administration: {_or_unknown(procedure.get('administration'))}",
        f"Source: {record.get('source_url')}",
        f"Official page read on: {read_on or 'unknown'}. Reviewed by the team on: {verified_on or 'not reviewed yet'}.",
    ]
    if verified_on and (today - verified_on).days > STALE_DAYS:
        lines.append(
            f"WARNING: this record was verified {(today - verified_on).days} days ago. "
            "Tell the user to double-check on the official site."
        )

    documents = procedure.get("required_documents") or []
    lines.append("Required documents:" if documents else "Required documents: (none listed)")
    for doc in documents:
        details = [doc.get("original_or_copy"), f"{doc['copies']} copies" if doc.get("copies") else None, doc.get("notes")]
        extra = "; ".join(str(item) for item in details if item)
        lines.append(f"- {doc.get('name')}" + (f" ({extra})" if extra else ""))

    lines.append(f"Who must be present: {_or_unknown(procedure.get('who_must_be_present'))}")
    lines.append(f"Fees: {_or_unknown(procedure.get('fees'))}")
    lines.append(f"Processing time: {_or_unknown(procedure.get('processing_time'))}")
    online = procedure.get("available_online")
    lines.append("Available online: " + {True: "yes", False: "no"}.get(online, "(not stated)")
                 + (f" - {procedure['online_link']}" if procedure.get("online_link") else ""))
    if procedure.get("steps"):
        lines.append("Steps:")
        lines += [f"{number}. {step}" for number, step in enumerate(procedure["steps"], start=1)]
    if procedure.get("special_cases"):
        lines.append("Special cases:")
        lines += [f"- {case}" for case in procedure["special_cases"]]
    notes = record.get("community_notes") or []
    if notes:
        lines.append("Reported by users (NOT official, not verified against the official site; always say so if you mention it):")
        lines += [f"- {note.get('text')}" for note in notes[-5:]]
    return "\n".join(lines)


def format_verified(records: list[dict], topic: str = "") -> str:
    """The text the model receives as the result of the lookup_verified_procedure tool."""
    if not records:
        return (
            f"No team-verified record for '{topic}'. Next: call find_official_source and read the live official "
            "page. Tell the user that this information comes from the live page and has not been reviewed by the team yet."
        )
    blocks = [format_record(record) for record in records]
    blocks.append(
        "RULES: answer ONLY from the record above. Anything marked (not stated) is unknown: say you do not know, "
        "never guess it. If you mention a user report, say clearly that it is a user report and not official "
        "information. Give the source URL and the date the team reviewed it."
    )
    return "\n\n".join(blocks)
