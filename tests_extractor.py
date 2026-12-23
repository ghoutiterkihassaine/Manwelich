"""Offline tests for the Extractor role (no Ollama, no network).

Run:  uv run tests_extractor.py
"""
import json
import tempfile
from pathlib import Path

import httpx

import extract_save
import extractor
from chunker import merge_procedures, split_text
from schema import Procedure, RequiredDocument
from verifier import verify_procedure

PAGE = (
    "Passeport biométrique\n"
    "Pièces à fournir :\n"
    "Une demande signée par l'intéressé.\n"
    "Un extrait de naissance n°12.\n"
    "Timbre fiscal : 6 000 DA.\n"
)


def test_split_text_respects_limit_and_keeps_everything():
    text = "\n".join(f"line {i} " + "x" * 40 for i in range(100))
    chunks = split_text(text, max_chars=500)
    assert len(chunks) > 1
    assert all(len(chunk) <= 500 for chunk in chunks), [len(c) for c in chunks]
    assert "\n".join(chunks) == text  # nothing lost, same order
    huge = "y" * 1300
    assert [len(c) for c in split_text(huge, 500)] == [500, 500, 300]
    assert split_text("", 500) == [""]


def test_merge_fills_gaps_and_warns_on_conflicts():
    first = Procedure(
        title="Passeport",
        fees="6 000 DA",
        required_documents=[RequiredDocument(name="Extrait de naissance")],
        steps=["Déposer le dossier"],
    )
    second = Procedure(
        fees="9 999 DA",
        available_online=True,
        required_documents=[
            RequiredDocument(name="  extrait  de NAISSANCE ", copies=2, source_quote="Un extrait de naissance"),
            RequiredDocument(name="Photo"),
        ],
        steps=["déposer le dossier", "Payer le timbre"],
    )
    merged, warnings = merge_procedures([first, second])
    assert merged.title == "Passeport" and merged.fees == "6 000 DA"  # first value kept
    assert any("fees" in w for w in warnings), warnings
    assert merged.available_online is True
    assert [d.name for d in merged.required_documents] == ["Extrait de naissance", "Photo"]
    assert merged.required_documents[0].copies == 2  # gap filled from the duplicate
    assert merged.steps == ["Déposer le dossier", "Payer le timbre"]


def test_verifier_catches_invented_items():
    good = Procedure(
        fees="6000 DA",
        required_documents=[RequiredDocument(name="Demande", source_quote="Une demande  signée par\nl'intéressé.")],
    )
    assert verify_procedure(good, PAGE) == []  # spacing and line breaks do not matter

    bad = Procedure(
        fees="9 999 DA",
        online_link="https://example.com/fake",
        required_documents=[
            RequiredDocument(name="Casier judiciaire", source_quote="Un casier judiciaire récent"),
            RequiredDocument(name="Photo"),
        ],
    )
    warnings = verify_procedure(bad, PAGE)
    assert any("Casier judiciaire" in w and "not in the page" in w for w in warnings), warnings
    assert any("Photo" in w and "no source quote" in w for w in warnings), warnings
    assert any("9999" in w for w in warnings), warnings
    assert any("online_link" in w for w in warnings), warnings

    arabic_page = "الطابع الجبائي: ٦٠٠٠ دج"  # Arabic-Indic digits
    assert verify_procedure(Procedure(fees="6000 دج", steps=["x"]), arabic_page) == []


def _fake_model(answers):
    """Replace the model with a function that returns the given answers, one per call."""
    calls = []

    def fake(messages, structured=True):
        calls.append(messages)
        return answers.pop(0)

    return fake, calls


def test_extract_retries_invalid_json_then_succeeds():
    good = Procedure(
        title="Passeport",
        fees="6 000 DA",
        required_documents=[RequiredDocument(name="Demande", source_quote="Une demande signée par l'intéressé.")],
    ).model_dump_json()
    fake, calls = _fake_model(["this is not json", good])
    original = extractor._call_model
    extractor._call_model = fake
    try:
        procedure, warnings = extractor.extract_with_report(PAGE)
    finally:
        extractor._call_model = original
    assert procedure is not None and procedure.title == "Passeport"
    assert len(calls) == 2  # one failure, one retry
    assert "Invalid JSON" in calls[1][-1]["content"]  # the model was told what was wrong
    assert warnings == [], warnings


def test_long_page_is_read_in_parts_and_merged():
    page = "\n".join(f"ligne {i} " + "x" * 80 for i in range(200))  # about 17000 characters
    answers_needed = len(split_text(page, extractor.CHUNK_CHARS))
    assert answers_needed >= 3
    answers = [
        Procedure(
            fees="20 DA" if i == 0 else None,
            required_documents=[RequiredDocument(name=f"Document {i}", source_quote=f"ligne {i}")],
        ).model_dump_json()
        for i in range(answers_needed)
    ]
    fake, calls = _fake_model(answers)
    original = extractor._call_model
    extractor._call_model = fake
    try:
        procedure, _ = extractor.extract_with_report(page)
    finally:
        extractor._call_model = original
    assert len(calls) == answers_needed
    assert len(procedure.required_documents) == answers_needed
    assert procedure.fees == "20 DA"


def test_schema_mode_falls_back_to_plain_json():
    seen = []

    def fake(messages, structured=True):
        seen.append(structured)
        if structured:
            response = httpx.Response(500, request=httpx.Request("POST", "http://localhost:11434/api/chat"))
            raise httpx.HTTPStatusError("boom", request=response.request, response=response)
        return Procedure(title="Ok").model_dump_json()

    original = extractor._call_model
    extractor._call_model = fake
    try:
        procedure = extractor.extract_procedure(PAGE)
    finally:
        extractor._call_model = original
    assert seen == [True, False] and procedure.title == "Ok"


def test_extract_and_save_writes_review_record():
    original_fetch, original_model, original_dir = extract_save.fetch_page, extractor._call_model, extract_save.DATA_DIR
    answer = Procedure(
        title="Passeport",
        required_documents=[RequiredDocument(name="Demande", source_quote="Une demande signée par l'intéressé.")],
    ).model_dump_json()
    page_text = PAGE * 10
    extract_save.fetch_page = lambda url: {
        "url": url, "fetched_at": "2026-12-20T00:00:00+00:00", "content_hash": "ab" * 32, "text": page_text,
    }
    extractor._call_model = lambda messages, structured=True: answer
    with tempfile.TemporaryDirectory() as folder:
        extract_save.DATA_DIR = Path(folder) / "data"
        try:
            path = extract_save.extract_and_save("https://passeport.interieur.gov.dz")
            record = json.loads(path.read_text(encoding="utf-8"))
            assert record["status"] == "pending_review" and record["warnings"] == []
            assert record["schema_version"] == 2 and record["model"] == extractor.MODEL
            assert record["procedure"]["title"] == "Passeport"
            assert (path.with_suffix(".txt")).read_text(encoding="utf-8") == page_text

            # a quote that is not in the page must flip the status to needs_attention
            extractor._call_model = lambda messages, structured=True: Procedure(
                required_documents=[RequiredDocument(name="Casier", source_quote="Casier récent")]
            ).model_dump_json()
            path = extract_save.extract_and_save("https://passeport.interieur.gov.dz")
            assert json.loads(path.read_text(encoding="utf-8"))["status"] == "needs_attention"
        finally:
            extract_save.fetch_page, extractor._call_model, extract_save.DATA_DIR = (
                original_fetch, original_model, original_dir,
            )


if __name__ == "__main__":
    test_split_text_respects_limit_and_keeps_everything()
    test_merge_fills_gaps_and_warns_on_conflicts()
    test_verifier_catches_invented_items()
    test_extract_retries_invalid_json_then_succeeds()
    test_long_page_is_read_in_parts_and_merged()
    test_schema_mode_falls_back_to_plain_json()
    test_extract_and_save_writes_review_record()
    print("All extractor tests passed.")
