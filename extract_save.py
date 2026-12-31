"""Fetch one URL, extract a structured Procedure, check it, and save it for human review.

Owner: B (Extractor). main.py imports extract_and_save from here.
"""
import json
from datetime import datetime, timezone
from pathlib import Path

import extractor
import llm
from fetcher import fetch_page
from knowledge import DATA_DIR  # the data/ folder, always next to the code
from schema import SCHEMA_VERSION


def extract_and_save(url: str) -> Path | None:
    """Fetch one URL, extract a structured Procedure, and save it in the knowledge/ folder. Returns the JSON path."""
    print(f"Fetching {url}")
    llm.models_used.clear()
    try:
        page = fetch_page(url)
    except Exception as error:
        print(f"Failed to fetch {url}: {error}")
        return None

    print(f"Got {len(page['text'])} characters of text")
    if len(page["text"]) < 200:
        print("Very little text: this page probably loads its content with JavaScript.")
        print("We'll handle those later with Playwright. Try another page for now.")
        return None

    try:
        procedure, warnings = extractor.extract_with_report(page["text"])
    except Exception as error:
        print(f"Extraction error (is the AI model reachable? Ollama running, or GEMINI_API_KEY set): {error}")
        return None

    if procedure is None:
        print("Extraction failed after retries.")
        for warning in warnings:
            print(f"  ! {warning}")
        return None

    record = {
        "schema_version": SCHEMA_VERSION,
        "source_url": page["url"],
        "fetched_at": page["fetched_at"],
        "extracted_at": datetime.now(timezone.utc).isoformat(),
        "content_hash": page["content_hash"],
        "model": ", ".join(llm.models_used) or extractor.MODEL,  # the models that really answered
        "page_chars": len(page["text"]),
        # "needs_attention" = the checks found something suspicious: review these first
        "status": "needs_attention" if warnings else "pending_review",
        "warnings": warnings,
        "procedure": procedure.model_dump(),
    }

    DATA_DIR.mkdir(exist_ok=True)
    name = page["content_hash"][:12]
    json_path = DATA_DIR / f"{name}.json"
    json_path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    (DATA_DIR / f"{name}.txt").write_text(page["text"], encoding="utf-8")  # raw text, to compare while reviewing

    print(f"Saved {DATA_DIR.name}/{name}.json (and the raw page text in {DATA_DIR.name}/{name}.txt)")
    if warnings:
        print(f"{len(warnings)} warning(s) to check during review:")
        for warning in warnings:
            print(f"  ! {warning}")
    return json_path
