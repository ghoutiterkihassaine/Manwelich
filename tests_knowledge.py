"""Offline tests for the knowledge base and the review tool (no Ollama, no network).

Run:  uv run tests_knowledge.py
"""
import json
import os
import tempfile
from datetime import date
from pathlib import Path

import knowledge
import review
from schema import Procedure, RequiredDocument

PASSPORT_URL = "https://passeport.interieur.gov.dz/Ar/Informations/Pieces_a_Fournir"
PAGE = "Passeport biométrique\nUne demande signée par l'intéressé.\nTimbre fiscal : 6 000 DA.\n"


def make_procedure(title="Passeport biométrique", quote="Une demande signée par l'intéressé.", fees="6 000 DA") -> dict:
    return Procedure(
        title=title,
        administration="Ministère de l'Intérieur",
        fees=fees,
        required_documents=[
            RequiredDocument(name="Demande", original_or_copy="original", copies=2, notes="signée", source_quote=quote)
        ],
        steps=["Déposer le dossier", "Payer le timbre"],
        special_cases=["Mineur : présence d'un parent"],
    ).model_dump()


def write(folder: Path, name: str, status: str, url=PASSPORT_URL, keywords=None, reviewed_at=None, procedure=None, text=PAGE):
    record = {
        "schema_version": 2, "source_url": url, "fetched_at": "2026-12-01T10:00:00+00:00",
        "content_hash": name, "status": status, "warnings": [], "procedure": procedure or make_procedure(),
    }
    if keywords is not None:
        record["keywords"] = keywords
    if reviewed_at:
        record["reviewed_at"] = reviewed_at
    (folder / f"{name}.json").write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
    (folder / f"{name}.txt").write_text(text, encoding="utf-8")
    return folder / f"{name}.json"


def test_only_approved_records_are_used_and_broken_files_are_ignored():
    with tempfile.TemporaryDirectory() as folder:
        folder = Path(folder)
        write(folder, "a", "approved", keywords=["جواز السفر", "passeport"], reviewed_at="2026-12-10T00:00:00+00:00")
        write(folder, "b", "pending_review", url="https://x.gov.dz/b", keywords=["passeport"])
        write(folder, "c", "needs_attention", url="https://x.gov.dz/c", keywords=["passeport"])
        write(folder, "d", "rejected", url="https://x.gov.dz/d", keywords=["passeport"])
        (folder / "broken.json").write_text("{ not json", encoding="utf-8")
        (folder / "list.json").write_text("[1, 2]", encoding="utf-8")
        found = knowledge.search_verified("Quels documents pour un passeport ?", data_dir=folder)
        assert [record["content_hash"] for record in found] == ["a"], found


def test_questions_in_any_language_reach_the_record_and_others_do_not():
    with tempfile.TemporaryDirectory() as folder:
        folder = Path(folder)
        write(folder, "a", "approved", keywords=["جواز السفر", "passeport", "passport"], reviewed_at="2026-12-10T00:00:00+00:00")
        for question in ("ما هي الوثائق المطلوبة للحصول على جواز السفر؟", "Mon PASSEPORT est perdu", "How do I renew my passport?"):
            assert len(knowledge.search_verified(question, data_dir=folder)) == 1, question
        assert knowledge.search_verified("Comment payer mes impôts ?", data_dir=folder) == []
        assert knowledge.search_verified("", data_dir=folder) == []


def test_latest_review_of_the_same_page_wins_and_title_is_the_fallback_keyword():
    with tempfile.TemporaryDirectory() as folder:
        folder = Path(folder)
        write(folder, "old", "approved", keywords=["passeport"], reviewed_at="2026-06-01T00:00:00+00:00",
              procedure=make_procedure(fees="5 000 DA"))
        write(folder, "new", "approved", keywords=["passeport"], reviewed_at="2026-12-01T00:00:00+00:00",
              procedure=make_procedure(fees="6 000 DA"))
        found = knowledge.search_verified("passeport", data_dir=folder)
        assert len(found) == 1 and found[0]["procedure"]["fees"] == "6 000 DA"

        write(folder, "t", "approved", url="https://x.gov.dz/t", reviewed_at="2026-12-01T00:00:00+00:00",
              procedure=make_procedure(title="Carte Chifa"))  # no keywords saved: the title is used
        assert [r["content_hash"] for r in knowledge.search_verified("renouveler carte chifa", data_dir=folder)] == ["t"]


def test_format_record_says_what_is_unknown_and_warns_when_old():
    record = {
        "source_url": PASSPORT_URL, "fetched_at": "2026-12-01T10:00:00+00:00",
        "reviewed_at": "2026-12-10T08:00:00+00:00", "procedure": make_procedure(fees=None),
    }
    text = knowledge.format_record(record, today=date(2026, 12, 24))
    assert "Passeport biométrique" in text and PASSPORT_URL in text
    assert "Reviewed by the team on: 2026-12-10" in text
    assert "- Demande (original; 2 copies; signée)" in text
    assert "Fees: (not stated)" in text  # unknown stays visibly unknown
    assert "Available online: (not stated)" in text
    assert "1. Déposer le dossier" in text and "Mineur" in text
    assert "WARNING" not in text
    assert "WARNING: this record was verified 380 days ago" in knowledge.format_record(record, today=date(2027, 12, 25))

    none = knowledge.format_verified([], "horse riding")
    assert "find_official_source" in none and "not been reviewed" in none
    some = knowledge.format_verified([record], "passport")
    assert "RULES: answer ONLY from the record" in some


def test_suggest_keywords_uses_the_catalog_and_the_page():
    words = knowledge.suggest_keywords(PASSPORT_URL, "Pièces à fournir pour le passeport biométrique", "Passeport")
    assert "passeport" in words and "biometrique" in words and "Passeport" in words
    assert "جواز" not in words  # not in this page
    assert knowledge.suggest_keywords("https://unknown.example.org/x", "texte", None) == []


def test_approve_and_reject_rules():
    with tempfile.TemporaryDirectory() as folder:
        folder = Path(folder)
        good = write(folder, "g", "pending_review")
        ok, problems = review.approve(good, "ghouti", ["passeport", " جواز السفر "], "checked by hand")
        record = json.loads(good.read_text(encoding="utf-8"))
        assert ok and problems == []
        assert record["status"] == "approved" and record["reviewed_by"] == "ghouti"
        assert record["keywords"] == ["passeport", "جواز السفر"] and record["review_notes"] == "checked by hand"
        assert record["reviewed_at"] and record["accepted_warnings"] == []

        # an invented quote: refused until the reviewer accepts the warning explicitly
        bad = write(folder, "b", "needs_attention", procedure=make_procedure(quote="Un casier judiciaire récent"))
        ok, problems = review.approve(bad, "ghouti", ["passeport"])
        assert not ok and any("not in the page" in p for p in problems)
        assert json.loads(bad.read_text(encoding="utf-8"))["status"] == "needs_attention"  # untouched
        ok, _ = review.approve(bad, "ghouti", ["passeport"], accept_warnings=True)
        assert ok and json.loads(bad.read_text(encoding="utf-8"))["accepted_warnings"]

        # hand-edited JSON that broke the structure is refused
        broken = write(folder, "x", "pending_review")
        data = json.loads(broken.read_text(encoding="utf-8"))
        data["procedure"]["required_documents"] = "oops"
        broken.write_text(json.dumps(data), encoding="utf-8")
        ok, problems = review.approve(broken, "ghouti", ["passeport"])
        assert not ok and "no longer valid" in problems[0]

        # no keywords and no title: nothing could ever reach this record
        untitled = write(folder, "u", "pending_review", procedure=make_procedure(title=None))
        ok, problems = review.approve(untitled, "ghouti", ["  "])
        assert not ok and "keyword" in problems[0]

        review.reject(write(folder, "r", "pending_review"), "ghouti", "wrong page")
        rejected = json.loads((folder / "r.json").read_text(encoding="utf-8"))
        assert rejected["status"] == "rejected" and rejected["review_notes"] == "wrong page"


def test_records_live_in_the_shared_knowledge_folder():
    if not os.environ.get("MANWELICH_KNOWLEDGE_DIR"):
        assert knowledge.DATA_DIR.name == "knowledge"


def test_health_check_catches_broken_and_tampered_records():
    with tempfile.TemporaryDirectory() as folder:
        folder = Path(folder)
        good = write(folder, "g", "pending_review")
        assert review.approve(good, "ghouti", ["passeport"])[0]
        write(folder, "p", "pending_review", url="https://x.gov.dz/p")
        assert review.check_all(folder) == []  # a healthy folder

        # 1) a file that is not JSON, 2) an unknown status
        (folder / "junk.json").write_text("{ not json", encoding="utf-8")
        write(folder, "s", "approvd", url="https://x.gov.dz/s")
        problems = "\n".join(review.check_all(folder))
        assert "junk.json" in problems and "unknown status" in problems
        (folder / "junk.json").unlink()
        (folder / "s.json").unlink()

        # 3) an approved record edited by hand after its review: its fee is no longer on the page
        record = json.loads(good.read_text(encoding="utf-8"))
        record["procedure"]["fees"] = "9 999 DA"
        good.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
        assert any("changed after its review" in p and "9999" in p for p in review.check_all(folder))

        # 4) an approved record without keywords or reviewer
        record["procedure"]["fees"] = "6 000 DA"
        record["keywords"], record["reviewed_by"] = [], ""
        good.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
        problems = "\n".join(review.check_all(folder))
        assert "'keywords' is missing" in problems and "'reviewed_by' is missing" in problems

        # 5) warnings that the reviewer accepted on purpose are not a problem
        bad = write(folder, "b", "needs_attention", url="https://x.gov.dz/b", procedure=make_procedure(quote="Un casier récent"))
        assert review.approve(bad, "ghouti", ["passeport"], accept_warnings=True)[0]
        assert not any(p.startswith("b.json") for p in review.check_all(folder))


def test_review_session_end_to_end():
    with tempfile.TemporaryDirectory() as folder:
        folder = Path(folder)
        write(folder, "1clean", "pending_review")
        write(folder, "2warn", "needs_attention", url="https://x.gov.dz/w",
              procedure=make_procedure(title="Carte Chifa", quote="Une carte récente"))
        write(folder, "3bad", "pending_review", url="https://x.gov.dz/z", procedure=make_procedure(title="Autre"))
        assert [p.stem for p, _ in review.pending(folder)] == ["2warn", "1clean", "3bad"]  # needs_attention first

        answers = iter([
            "v", "a", "", "", "yes",   # record 1 (2warn): look at the page, approve with suggestions, accept the warning
            "a", "", "checked",        # record 2 (1clean): approve with the suggested keywords
            "r", "not a procedure",    # record 3 (3bad): reject
        ])
        shown: list[str] = []
        review.review_loop(ask=lambda prompt: next(answers), show=shown.append, data_dir=folder, reviewer="tester")
        assert next(answers, None) is None  # every scripted answer was used

        statuses = {path.stem: record["status"] for path, record in knowledge.load_records(folder)}
        assert statuses == {"2warn": "approved", "1clean": "approved", "3bad": "rejected"}, statuses
        output = "\n".join(shown)
        assert "! " in output and "Approved." in output and "Rejected." in output
        found = knowledge.search_verified("documents pour un passeport", data_dir=folder)
        assert [r["content_hash"] for r in found] == ["1clean"]


if __name__ == "__main__":
    test_only_approved_records_are_used_and_broken_files_are_ignored()
    test_questions_in_any_language_reach_the_record_and_others_do_not()
    test_latest_review_of_the_same_page_wins_and_title_is_the_fallback_keyword()
    test_format_record_says_what_is_unknown_and_warns_when_old()
    test_suggest_keywords_uses_the_catalog_and_the_page()
    test_approve_and_reject_rules()
    test_records_live_in_the_shared_knowledge_folder()
    test_health_check_catches_broken_and_tampered_records()
    test_review_session_end_to_end()
    print("All knowledge tests passed.")
