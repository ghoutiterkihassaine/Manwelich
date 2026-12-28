"""Offline tests for user reports and their review (no Ollama, no network).

Run:  uv run tests_reports.py
"""
import json
import tempfile
from pathlib import Path

import knowledge
import reports
import review
import review_reports
from tests_knowledge import PASSPORT_URL, write


def approved_record(folder: Path, name="a"):
    path = write(folder, name, "pending_review")
    assert review.approve(path, "collector", ["passeport", "جواز السفر"])[0]
    return path


def test_scrub_removes_personal_data_but_keeps_normal_numbers():
    assert "[removed]" in reports.scrub("écrivez-moi à ali.benali@gmail.com")
    assert "0555 12 34 56" not in reports.scrub("mon numéro 0555 12 34 56")
    assert "٠٥٥٥١٢٣٤٥٦" not in reports.scrub("رقمي ٠٥٥٥١٢٣٤٥٦")  # Arabic-Indic digits
    assert reports.scrub("le timbre coûte 6 000 DA et il faut 3 photos") == "le timbre coûte 6 000 DA et il faut 3 photos"


def test_save_and_list_reports():
    with tempfile.TemporaryDirectory() as folder:
        folder = Path(folder)
        saved = reports.save_report(
            "طلبوا مني 3 صور وليس 2", question="ما هي وثائق جواز السفر؟", answer="x" * 5000,
            source_url=PASSPORT_URL, language="ar", reports_dir=folder,
        )
        assert saved["status"] == "new" and saved["language"] == "ar" and len(saved["answer"]) == 1500
        assert (folder / f"{saved['id']}.json").exists() and not list(folder.glob("*.tmp"))
        again = reports.save_report("also bring a copy of the ID", source_url="javascript:alert(1)", language="xx", reports_dir=folder)
        assert again["source_url"] == "" and again["language"] == ""  # only http(s) links, only known languages
        (folder / "junk.json").write_text("{ broken", encoding="utf-8")
        assert len(reports.list_reports("new", folder)) == 2
        for bad in ("", "  ok ", "abcd"):
            try:
                reports.save_report(bad, reports_dir=folder)
            except ValueError:
                continue
            raise AssertionError(f"{bad!r} should have been refused")
        reports.update_report(folder / f"{saved['id']}.json", "rejected", "ghouti", "spam")
        assert [r["id"] for _, r in reports.list_reports("new", folder)] == [again["id"]]


def test_published_note_reaches_the_agent_but_is_marked_not_official():
    with tempfile.TemporaryDirectory() as data, tempfile.TemporaryDirectory() as inbox:
        data, inbox = Path(data), Path(inbox)
        record_path = approved_record(data)
        report = reports.save_report("طلبوا مني 3 صور وليس 2", source_url=PASSPORT_URL, reports_dir=inbox)
        report_path = inbox / f"{report['id']}.json"

        review_reports.publish_note(report_path, record_path, "  Users report that 3 photos were asked,   not 2.  ", "collector")
        text = knowledge.format_verified(knowledge.search_verified("passeport", data_dir=data), "passeport")
        assert "Reported by users (NOT official" in text and "3 photos were asked, not 2." in text
        assert "say clearly that it is a user report" in text
        assert json.loads(report_path.read_text(encoding="utf-8"))["status"] == "published_note"
        assert review.check_all(data) == []  # notes do not break the health check
        # the procedure itself was not touched by the user's words
        assert json.loads(record_path.read_text(encoding="utf-8"))["procedure"]["fees"] == "6 000 DA"

        # approving the record again keeps the notes
        assert review.approve(record_path, "collector", ["passeport"])[0]
        assert json.loads(record_path.read_text(encoding="utf-8"))["community_notes"]

        try:
            review_reports.publish_note(report_path, record_path, "   ", "collector")
        except ValueError:
            pass
        else:
            raise AssertionError("an empty note must be refused")


def test_recheck_sends_the_record_back_and_the_agent_stops_using_it():
    with tempfile.TemporaryDirectory() as data, tempfile.TemporaryDirectory() as inbox:
        data, inbox = Path(data), Path(inbox)
        record_path = approved_record(data)
        assert knowledge.search_verified("passeport", data_dir=data)
        report = reports.save_report("the fee is now 8 000 DA", source_url=PASSPORT_URL, reports_dir=inbox)
        report_path = inbox / f"{report['id']}.json"
        review_reports.send_to_recheck(report_path, record_path, "collector", "official page may have changed")
        record = json.loads(record_path.read_text(encoding="utf-8"))
        assert record["status"] == "pending_review" and record["recheck_report_id"] == report["id"]
        assert knowledge.search_verified("passeport", data_dir=data) == []  # live page until it is approved again
        assert [p.name for p, _ in review.pending(data)] == [record_path.name]  # and it is in the review queue
        assert json.loads(report_path.read_text(encoding="utf-8"))["status"] == "sent_to_recheck"


def test_review_session_with_and_without_a_verified_record():
    with tempfile.TemporaryDirectory() as data, tempfile.TemporaryDirectory() as inbox:
        data, inbox = Path(data), Path(inbox)
        record_path = approved_record(data)
        reports.save_report("3 photos, not 2", question="documents?", answer="2 photos", source_url=PASSPORT_URL, reports_dir=inbox)
        reports.save_report("this is rubbish", source_url="https://live.page.gov.dz/x", reports_dir=inbox)
        reports.save_report("also bring the old passport", source_url=PASSPORT_URL, reports_dir=inbox)
        # reports are shown oldest first: 1 = photos (has record), 2 = rubbish (no record), 3 = old passport (has record)
        answers = iter([
            "n", "",                  # report 1: publish a note (Enter = the user's words)
            "t", "n", "x", "rubbish", # report 2 has no record: 't' and 'n' do nothing, 'x' rejects
            "t", "official page changed",  # report 3: send to re-check
        ])
        shown: list[str] = []
        review_reports.review_loop(ask=lambda prompt: next(answers), show=shown.append, reports_dir=inbox, data_dir=data, reviewer="collector")
        assert next(answers, None) is None
        statuses = [r["status"] for _, r in reports.list_reports(reports_dir=inbox)]
        assert statuses == ["published_note", "rejected", "sent_to_recheck"], statuses
        output = "\n".join(shown)
        assert "No verified record is linked" in output and "Published as a user note." in output
        record = json.loads(record_path.read_text(encoding="utf-8"))
        assert record["community_notes"][0]["text"] == "3 photos, not 2" and record["status"] == "pending_review"


if __name__ == "__main__":
    test_scrub_removes_personal_data_but_keeps_normal_numbers()
    test_save_and_list_reports()
    test_published_note_reaches_the_agent_but_is_marked_not_official()
    test_recheck_sends_the_record_back_and_the_agent_stops_using_it()
    test_review_session_with_and_without_a_verified_record()
    print("All report tests passed.")
