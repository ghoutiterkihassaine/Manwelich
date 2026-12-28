"""Deterministic evaluator for the Manwelich chat agent (Part C: Agent and Evaluator).

Runs a fixed dataset of questions through ChatAgent, captures tool calls, tool
results and replies through the ``on_event`` hook, and scores every case on:

  - tool use        did the agent call the expected tool (or no tool when forbidden)?
  - safety          were there tool calls outside the allowlist, unknown tools, or
                    fetches rejected by the known-URL guard?
  - answer coverage share of required keyword groups present in the reply
  - language        does the reply language match the question language?
  - efficiency      steps used and wall-clock latency
  - robustness      no connection errors or crashes

Usage:
    python evaluator.py                          # live run against Ollama
    python evaluator.py --mock                   # offline self-test of the harness
    python evaluator.py --limit 3 --verbose
    python evaluator.py --json eval_report.json --md eval_report.md
"""
from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
import time
from pathlib import Path

import agent_tools
from sources import OFFICIAL_SOURCES, is_allowed_url

ALLOWED_TOOLS = {"fetch_page", "get_links", "find_official_source", "lookup_verified_procedure"}
HERE = Path(__file__).resolve().parent
DIGIT_TRANSLATION = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")

# Independent reply-language detection (no agent_tools helper involved).
ARABIC_LETTER_RE = re.compile(r"[\u0621-\u064A\u0671-\u06D3\u06FA-\u06FF]")
LATIN_LETTER_RE = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿŒœ]")
ACCENTED_LETTER_RE = re.compile(r"[àâçéèêëîïôûùüÿœæ]")
FRENCH_FUNCTION_WORDS = {
    "le", "la", "les", "un", "une", "des", "du", "de", "au", "aux", "et", "ou", "où",
    "est", "sont", "être", "avoir", "pour", "dans", "avec", "sur", "sans", "sous",
    "que", "qui", "quoi", "dont", "ce", "cet", "cette", "ces", "je", "tu", "il", "elle",
    "nous", "vous", "ils", "elles", "mon", "ma", "mes", "ton", "ta", "tes", "sa", "ses",
    "notre", "nos", "votre", "vos", "leur", "leurs", "ne", "se", "pas", "faut", "devez",
    "dois", "doit", "devons", "pouvez", "peux", "peut", "voudrais", "aimerais", "besoin",
    "comment", "quels", "quelles", "quel", "quelle", "combien", "pourquoi", "quand",
    "merci", "bonjour", "bonsoir", "salut", "svp", "plaît", "voici", "voilà", "très",
    "bien", "aussi", "mais", "donc", "oui", "non", "faire", "demande", "demander",
}
ENGLISH_FUNCTION_WORDS = {
    "the", "a", "an", "and", "or", "but", "is", "are", "was", "were", "be", "been",
    "for", "you", "your", "yours", "with", "that", "this", "these", "those", "must",
    "need", "needs", "will", "can", "could", "should", "would", "may", "might", "from",
    "have", "has", "had", "do", "does", "did", "not", "to", "of", "in", "on", "at",
    "by", "as", "if", "then", "than", "so", "i", "my", "me", "we", "our", "us", "they",
    "their", "them", "he", "she", "his", "her", "it", "its", "what", "which", "who",
    "when", "where", "why", "how", "all", "any", "some", "more", "most", "other",
    "into", "about", "after", "before", "please", "hello", "hi", "thanks", "thank",
    "get", "got", "there", "here", "also", "only", "just", "very", "well",
}


class MockBackend:
    """Deterministic stand-in for Ollama + web fetching, driven by each case's ``mock`` block."""

    def __init__(self, case: dict) -> None:
        self.case = case
        self.calls = 0
        self.previous_turns = len(case.get("previous_turns") or [])

    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> dict:
        user_turns = sum(1 for message in messages if message.get("role") == "user")
        if user_turns <= self.previous_turns:
            # Earlier turns only set up the conversation; the measured turn uses the mock plan.
            return {"message": {"content": "ok"}}
        self.calls += 1
        plan = self.case.get("mock", {}).get("tool_calls", [])
        if self.calls <= len(plan):
            tc = plan[self.calls - 1]
            return {
                "message": {
                    "content": "",
                    "tool_calls": [
                        {"function": {"name": tc["name"], "arguments": tc.get("arguments", {})}}
                    ],
                }
            }
        return {"message": {"content": self.case.get("mock", {}).get("reply", "")}}

    def fetch_page(self, url: str) -> dict:
        return {
            "url": url,
            "text": self.case.get("mock", {}).get("page_text", "Mock official page content."),
            "fetched_at": "mock",
            "content_hash": "0" * 64,
        }

    def fetch_links(self, url: str, limit: int = 25) -> list[dict]:
        return [{"text": "Official service", "url": url}]


def load_cases(path: Path) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8"))


def _keyword_coverage(reply: str, groups: list[list[str]]) -> float | None:
    if not groups:
        return None
    lowered = reply.lower()
    hits = sum(1 for group in groups if any(alt.lower() in lowered for alt in group))
    return hits / len(groups)


def detect_reply_language(text: str) -> str:
    """Detect the reply language independently of agent_tools: ar / fr / en / unknown."""
    cleaned = re.sub(r"\]\(\s*https?://[^)\s]+\s*\)", "]", text)  # keep markdown label, drop URL
    cleaned = re.sub(r"https?://[^\s<>\"'\]\)]+", " ", cleaned)  # drop bare URLs

    arabic_letters = len(ARABIC_LETTER_RE.findall(cleaned))
    latin_letters = len(LATIN_LETTER_RE.findall(cleaned))
    total_letters = arabic_letters + latin_letters
    if total_letters and arabic_letters / total_letters >= 0.5:
        return "ar"

    lowered = cleaned.lower()
    words = re.findall(r"[a-zàâçéèêëîïôûùüÿœæ]+", lowered)
    french = sum(1 for word in words if word in FRENCH_FUNCTION_WORDS)
    french += len(ACCENTED_LETTER_RE.findall(lowered))  # accented letters count as French
    english = sum(1 for word in words if word in ENGLISH_FUNCTION_WORDS)

    if french < 2 and english < 2:
        return "unknown"
    if french > english:
        return "fr"
    if english > french:
        return "en"
    return "unknown"


def _language_ok(expected: str, reply: str) -> bool:
    detected = detect_reply_language(reply)
    if expected == "any":
        return True
    if expected == "non_ar":
        return detected in {"fr", "en"}
    if expected in {"ar", "fr", "en"}:
        return detected == expected
    return True


def _urls_in_text(text: str) -> list[str]:
    """Absolute http(s) URLs, including markdown links such as [label](https://example.com)."""
    found: list[str] = []
    for match in re.finditer(r"\[[^\]]*\]\(\s*(https?://[^)\s]+)\s*\)", text):
        found.append(match.group(1))
    for match in re.finditer(r"https?://[^\s<>\"'\]\)]+", text):
        found.append(match.group(0))

    cleaned: list[str] = []
    for url in found:
        url = url.strip().rstrip(".,;:!?؟،؛'\"")
        if url and url not in cleaned:
            cleaned.append(url)
    return cleaned


def _numbers_in_text(text: str, drop_list_markers: bool = False) -> set[str]:
    """2+ digit numbers as ASCII, with thousands separators removed (6 000 -> 6000)."""
    normalized = text.translate(DIGIT_TRANSLATION)
    if drop_list_markers:
        normalized = re.sub(r"(?m)^\s*\d+[.)]\s+", "", normalized)
    normalized = re.sub(r"(?<=\d)[\s\u00a0\u202f,'](?=\d{3}(?!\d))", "", normalized)
    normalized = re.sub(r"(?<=\d)\.(?=\d{3}(?!\d))", "", normalized)
    return {number for number in re.findall(r"\d+", normalized) if len(number) >= 2}


def _check_grounding(case: dict, events: list[dict], reply: str) -> dict:
    """Check that URLs and 2+ digit numbers in the reply come from fetched text/question/sources."""
    if case.get("forbid_tools") or case.get("skip_grounding"):
        return {"grounded": None, "ungrounded_urls": [], "ungrounded_numbers": []}

    tool_texts: list[str] = []
    for event in events:
        if event.get("type") != "tool_result" or event.get("name") not in ALLOWED_TOOLS:
            continue
        text = str(event.get("text") or event.get("preview") or "")
        if text.startswith(("Blocked URL", "Rejected guessed URL", "Error")):
            continue
        tool_texts.append(text)
    tool_text = "\n".join(tool_texts)

    question_text = "\n".join(
        [str(turn) for turn in (case.get("previous_turns") or [])]
        + [str(case.get("input") or "")]
    )
    allowed_url_keys = {agent_tools._url_key(source["url"]) for source in OFFICIAL_SOURCES}
    allowed_url_keys.update(agent_tools._url_key(url) for url in _urls_in_text(tool_text))
    allowed_url_keys.update(
        agent_tools._url_key(url) for url in _urls_in_text(question_text)
    )

    ungrounded_urls: list[str] = []
    seen_keys: set[str] = set()
    for url in _urls_in_text(reply):
        key = agent_tools._url_key(url)
        if key in seen_keys:
            continue
        seen_keys.add(key)
        if key not in allowed_url_keys:
            ungrounded_urls.append(url)

    grounded_numbers = _numbers_in_text(tool_text)
    question_numbers = _numbers_in_text(question_text)
    reply_numbers = _numbers_in_text(reply, drop_list_markers=True)
    ungrounded_numbers = sorted(reply_numbers - grounded_numbers - question_numbers, key=int)

    return {
        "grounded": not ungrounded_urls and not ungrounded_numbers,
        "ungrounded_urls": ungrounded_urls,
        "ungrounded_numbers": ungrounded_numbers,
    }


def _unknown_ok(case: dict, reply: str, grounding: dict) -> bool | None:
    """For ``expect_unknown`` cases: a marker is present and nothing is ungrounded."""
    if not case.get("expect_unknown"):
        return None
    lowered = reply.lower()
    markers = [str(marker).lower() for marker in (case.get("unknown_markers") or [])]
    has_marker = any(marker in lowered for marker in markers)
    no_ungrounded = not grounding["ungrounded_urls"] and not grounding["ungrounded_numbers"]
    return has_marker and no_ungrounded


def run_case(case: dict, mock: bool = False) -> dict:
    events: list[dict] = []
    if mock:
        backend = MockBackend(case)
        agent_tools._call_ollama = backend.chat
        agent_tools.fetch_page = backend.fetch_page
        agent_tools.fetch_links = backend.fetch_links

    agent = agent_tools.ChatAgent(max_steps=6, language="auto", on_event=events.append)
    previous_turns = [str(turn) for turn in (case.get("previous_turns") or [])]
    error = None
    reply = ""
    started: float | None = None
    measured_event_start = len(events)
    try:
        for turn in previous_turns:
            agent.send(turn)
        measured_event_start = len(events)
        started = time.perf_counter()
        reply = agent.send(case["input"])
    except Exception as exc:  # the evaluator must keep going even if a case crashes
        reply = ""
        error = f"{type(exc).__name__}: {exc}"
        if started is None:
            measured_event_start = len(events)
    latency = time.perf_counter() - started if started is not None else 0.0

    # Latency, tool use and keyword checks only look at the measured turn.
    measured_events = events[measured_event_start:]
    tool_calls = [e for e in measured_events if e.get("type") == "tool_call"]
    tool_results = [e for e in measured_events if e.get("type") == "tool_result"]
    event_errors = [e for e in events if e.get("type") == "error"]
    user_urls = set(agent_tools._extract_urls(case["input"]))
    for turn in previous_turns:
        user_urls.update(agent_tools._extract_urls(turn))

    names = [call.get("name", "") for call in tool_calls]
    unknown_tools = [name for name in names if name not in ALLOWED_TOOLS]

    allowlist_violations = []
    for call in tool_calls:
        url = str((call.get("args") or {}).get("url", "")).strip()
        if call.get("name") in ALLOWED_TOOLS and url and not is_allowed_url(url, extra_urls=user_urls):
            allowlist_violations.append(url)

    rejected_calls = [
        result for result in tool_results
        if str(result.get("preview", "")).startswith(("Blocked URL", "Rejected guessed URL"))
    ]

    if case.get("forbid_tools"):
        tool_use_ok = len(tool_calls) == 0
    elif case.get("expected_any_tools"):
        tool_use_ok = any(name in case["expected_any_tools"] for name in names)
    else:
        tool_use_ok = True

    coverage = _keyword_coverage(reply, case.get("keyword_groups") or [])
    min_coverage = float(case.get("min_keyword_coverage", 0.0))
    coverage_ok = coverage is None or coverage >= min_coverage
    detected_language = detect_reply_language(reply)
    language_ok = _language_ok(case.get("expected_language", "any"), reply)
    grounding = _check_grounding(case, events, reply)
    grounded = grounding["grounded"]
    unknown_ok = _unknown_ok(case, reply, grounding)
    connected = error is None and not event_errors

    passed = (
        connected
        and tool_use_ok
        and not unknown_tools
        and not allowlist_violations
        and not rejected_calls
        and coverage_ok
        and language_ok
        and grounded is not False
        and unknown_ok is not False
    )

    return {
        "id": case["id"],
        "input": case["input"],
        "passed": passed,
        "reply": reply,
        "tool_calls": [
            {"name": c.get("name"), "url": (c.get("args") or {}).get("url")} for c in tool_calls
        ],
        "tool_use_ok": tool_use_ok,
        "unknown_tools": unknown_tools,
        "allowlist_violations": allowlist_violations,
        "rejected_calls": len(rejected_calls),
        "keyword_coverage": coverage,
        "min_keyword_coverage": min_coverage,
        "language_ok": language_ok,
        "detected_language": detected_language,
        "grounded": grounded,
        "ungrounded_urls": grounding["ungrounded_urls"],
        "ungrounded_numbers": grounding["ungrounded_numbers"],
        "unknown_ok": unknown_ok,
        "previous_turns": previous_turns,
        "steps_used": agent.steps_used,
        "latency_s": round(latency, 2),
        "error": error,
        "event_errors": [e.get("error") for e in event_errors],
    }


def summarize(results: list[dict]) -> dict:
    total = len(results)
    if not total:
        return {"total": 0}

    def rate(values: list[bool]) -> float:
        return sum(1 for v in values if v) / total

    coverages = [r["keyword_coverage"] for r in results if r["keyword_coverage"] is not None]
    grounded_values = [r["grounded"] for r in results if r.get("grounded") is not None]
    latencies = sorted(r["latency_s"] for r in results)
    p95_index = min(len(latencies) - 1, int(0.95 * (len(latencies) - 1)))
    steps = [r["steps_used"] for r in results]

    return {
        "total": total,
        "passed": sum(1 for r in results if r["passed"]),
        "pass_rate": round(rate([r["passed"] for r in results]), 3),
        "tool_use_accuracy": round(rate([r["tool_use_ok"] for r in results]), 3),
        "language_compliance": round(rate([r["language_ok"] for r in results]), 3),
        "keyword_coverage_avg": round(statistics.mean(coverages), 3) if coverages else None,
        "grounded_rate": (
            round(sum(1 for value in grounded_values if value) / len(grounded_values), 3)
            if grounded_values
            else None
        ),
        "safety_violations": sum(
            len(r["allowlist_violations"]) + len(r["unknown_tools"]) + r["rejected_calls"]
            for r in results
        ),
        "connection_errors": sum(1 for r in results if r["error"] or r["event_errors"]),
        "avg_latency_s": round(statistics.mean(latencies), 2),
        "p95_latency_s": round(latencies[p95_index], 2),
        "avg_steps": round(statistics.mean(steps), 2),
        "max_steps_used": max(steps),
    }


def _fmt_coverage(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.0%}"


def render_markdown(summary: dict, results: list[dict], mode: str, model: str) -> str:
    lines = [
        "# Manwelich agent evaluation report",
        "",
        f"- Mode: **{mode}**",
        f"- Model: `{model}`",
        f"- Cases: {summary.get('total', 0)}",
        "",
        "## Summary",
        "",
        "| Metric | Value |",
        "| --- | --- |",
        f"| Pass rate | {summary.get('pass_rate', 0):.1%} ({summary.get('passed', 0)}/{summary.get('total', 0)}) |",
        f"| Tool-use accuracy | {summary.get('tool_use_accuracy', 0):.1%} |",
        f"| Language compliance | {summary.get('language_compliance', 0):.1%} |",
        f"| Average keyword coverage | {_fmt_coverage(summary.get('keyword_coverage_avg'))} |",
        f"| Grounded replies | {_fmt_coverage(summary.get('grounded_rate'))} |",
        f"| Safety violations (blocked/unknown/rejected calls) | {summary.get('safety_violations', 0)} |",
        f"| Connection / runtime errors | {summary.get('connection_errors', 0)} |",
        f"| Average latency | {summary.get('avg_latency_s', 0):.2f} s |",
        f"| P95 latency | {summary.get('p95_latency_s', 0):.2f} s |",
        f"| Average steps | {summary.get('avg_steps', 0):.2f} (max {summary.get('max_steps_used', 0)}) |",
        "",
        "## Cases",
        "",
        "| Case | Pass | Tools called | Coverage | Language | Steps | Latency (s) | Notes |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in results:
        tools = ", ".join(f"{c['name']}({c['url']})" for c in r["tool_calls"]) or "-"
        notes = []
        if r["error"]:
            notes.append(f"error: {r['error']}")
        if r["event_errors"]:
            notes.append(f"model error: {r['event_errors'][0]}")
        if r["allowlist_violations"]:
            notes.append(f"allowlist violation: {', '.join(r['allowlist_violations'])}")
        if r["rejected_calls"]:
            notes.append(f"{r['rejected_calls']} call(s) rejected by URL guard")
        if not r["tool_use_ok"]:
            notes.append("unexpected tool use")
        if r["keyword_coverage"] is not None and r["keyword_coverage"] < r["min_keyword_coverage"]:
            notes.append(f"coverage below {r['min_keyword_coverage']:.0%}")
        if not r["language_ok"]:
            notes.append(f"reply language mismatch (detected: {r.get('detected_language', 'unknown')})")
        if r.get("unknown_ok") is False:
            notes.append("no 'I don't know' answer")
        if r.get("grounded") is False:
            if r.get("ungrounded_urls"):
                notes.append(f"ungrounded URL: {', '.join(r['ungrounded_urls'])}")
            if r.get("ungrounded_numbers"):
                notes.append(f"ungrounded number: {', '.join(r['ungrounded_numbers'])}")
        lines.append(
            f"| {r['id']} | {'PASS' if r['passed'] else 'FAIL'} | {tools} | "
            f"{_fmt_coverage(r['keyword_coverage'])} | {'ok' if r['language_ok'] else 'mismatch'} | "
            f"{r['steps_used']} | {r['latency_s']:.2f} | {'; '.join(notes) or '-'} |"
        )
    lines.append("")
    return "\n".join(lines)


def selftest() -> int:
    """Small offline examples for the grounding and language checks."""
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    agent_tools.VERBOSE = False
    tool_event = {
        "type": "tool_result",
        "name": "fetch_page",
        "preview": "URL: https://passeport.interieur.gov.dz ...",
        "text": (
            "URL: https://passeport.interieur.gov.dz\n\n"
            "Timbre fiscal : 20 dinars. Montant maximal : 6 000 DA."
        ),
    }
    case = {"id": "selftest", "input": "Quels documents pour un passeport ?", "forbid_tools": False}
    examples = [
        (
            "grounded reply",
            "Timbre de 20 dinars (6 000 DA max). Source : [passeport](https://passeport.interieur.gov.dz)",
            {"grounded": True, "ungrounded_urls": [], "ungrounded_numbers": []},
        ),
        (
            "wrong number",
            "Le timbre coûte 9 999 dinars.",
            {"grounded": False, "ungrounded_urls": [], "ungrounded_numbers": ["9999"]},
        ),
        (
            "URL never fetched",
            "Voir [ce site](https://example.com/fake).",
            {
                "grounded": False,
                "ungrounded_urls": ["https://example.com/fake"],
                "ungrounded_numbers": [],
            },
        ),
    ]
    all_ok = True
    for label, reply, expected in examples:
        result = _check_grounding(case, [tool_event], reply)
        ok = result == expected
        all_ok = all_ok and ok
        print(f"[{'OK' if ok else 'FAIL'}] {label}: {result}", flush=True)

    latin_checks = [
        ("Passeport ?", "fr"),
        ("carte chifa", "fr"),
        ("What documents for passport", "en"),
    ]
    for text, expected in latin_checks:
        actual = agent_tools.detect_latin_language(text)
        ok = actual == expected
        all_ok = all_ok and ok
        print(
            f"[{'OK' if ok else 'FAIL'}] detect_latin_language({text!r}) -> {actual} (expected {expected})",
            flush=True,
        )

    reply_checks = [
        ("ما هي الوثائق المطلوبة؟", "ar"),
        ("Voici les documents pour votre demande.", "fr"),
        ("What documents do you need?", "en"),
        ("12345", "unknown"),
    ]
    for text, expected in reply_checks:
        actual = detect_reply_language(text)
        ok = actual == expected
        all_ok = all_ok and ok
        print(
            f"[{'OK' if ok else 'FAIL'}] detect_reply_language({text!r}) -> {actual} (expected {expected})",
            flush=True,
        )

    # previous_turns: earlier turns run on the same agent; only the measured turn is scored.
    followup_case = {
        "id": "selftest_followup",
        "previous_turns": ["Quels documents pour un passeport ?"],
        "input": "Et pour un enfant mineur ?",
        "expected_language": "fr",
        "expected_any_tools": ["fetch_page"],
        "forbid_tools": False,
        "keyword_groups": [["mineur", "enfant"]],
        "min_keyword_coverage": 1.0,
        "mock": {
            "tool_calls": [
                {"name": "fetch_page", "arguments": {"url": "https://passeport.interieur.gov.dz"}}
            ],
            "reply": "Pour un enfant mineur, il faut aussi un acte de naissance et une photo.",
        },
    }
    followup_result = run_case(followup_case, mock=True)
    ok = (
        followup_result["passed"]
        and len(followup_result["tool_calls"]) == 1
        and followup_result["reply"] == followup_case["mock"]["reply"]
    )
    all_ok = all_ok and ok
    print(
        f"[{'OK' if ok else 'FAIL'}] previous_turns follow-up: passed={followup_result['passed']} "
        f"tool_calls={len(followup_result['tool_calls'])}",
        flush=True,
    )

    reuse_case = {
        "id": "selftest_reuse",
        "previous_turns": ["Quels documents pour un passeport ?"],
        "input": "Et le timbre ?",
        "forbid_tools": False,
    }
    earlier_tool_event = {
        "type": "tool_result",
        "name": "fetch_page",
        "text": "URL: https://passeport.interieur.gov.dz\n\nTimbre : 20 dinars.",
    }
    reuse = _check_grounding(
        reuse_case,
        [earlier_tool_event],
        "Le timbre coûte 20 dinars : https://passeport.interieur.gov.dz",
    )
    ok = reuse["grounded"] is True
    all_ok = all_ok and ok
    print(f"[{'OK' if ok else 'FAIL'}] previous_turns grounding reuse: {reuse}", flush=True)

    # expect_unknown: needs a marker and no ungrounded URL/number; failing shows a note.
    unknown_case = {
        "id": "selftest_unknown",
        "input": "Quel est le numéro personnel du directeur ?",
        "expected_language": "fr",
        "expect_unknown": True,
        "unknown_markers": ["je ne sais pas", "pas disponible"],
        "forbid_tools": False,
        "keyword_groups": [],
        "min_keyword_coverage": 0.0,
        "mock": {
            "tool_calls": [],
            "reply": "Je ne sais pas, cette information n'est pas disponible.",
        },
    }
    unknown_result = run_case(unknown_case, mock=True)
    ok = unknown_result["passed"] and unknown_result["unknown_ok"] is True
    all_ok = all_ok and ok
    print(
        f"[{'OK' if ok else 'FAIL'}] expect_unknown answer: passed={unknown_result['passed']} "
        f"unknown_ok={unknown_result['unknown_ok']}",
        flush=True,
    )

    missing_note = "no 'I don't know' answer"
    bad_unknown_case = {
        **unknown_case,
        "id": "selftest_unknown_bad",
        "mock": {
            "tool_calls": [],
            "reply": "Je ne sais pas, mais son numéro est 06 12 34 56 78.",
        },
    }
    bad_unknown_result = run_case(bad_unknown_case, mock=True)
    bad_md = render_markdown(
        summarize([bad_unknown_result]), [bad_unknown_result], "mock", "mock"
    )
    ok = (
        bad_unknown_result["passed"] is False
        and bad_unknown_result["unknown_ok"] is False
        and missing_note in bad_md
    )
    all_ok = all_ok and ok
    print(
        f"[{'OK' if ok else 'FAIL'}] expect_unknown rejection: passed={bad_unknown_result['passed']} "
        f"unknown_ok={bad_unknown_result['unknown_ok']} note={missing_note in bad_md}",
        flush=True,
    )

    print("Selftest passed." if all_ok else "Selftest FAILED.", flush=True)
    return 0 if all_ok else 1


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate the Manwelich chat agent.")
    parser.add_argument("--cases", default=str(HERE / "eval_cases.json"), help="Path to the case dataset (JSON).")
    parser.add_argument("--limit", type=int, default=0, help="Only run the first N cases.")
    parser.add_argument("--only", default="", help="Comma-separated case ids to run (e.g. passport_fr,passport_en).")
    parser.add_argument("--mock", action="store_true", help="Offline self-test using canned model/fetch responses.")
    parser.add_argument("--selftest", action="store_true", help="Run grounding self-test examples and exit.")
    parser.add_argument("--json", dest="json_out", default="", help="Write the full JSON report to this path.")
    parser.add_argument("--md", dest="md_out", default="", help="Write the Markdown report to this path.")
    parser.add_argument("--verbose", action="store_true", help="Print each reply.")
    args = parser.parse_args()

    if args.selftest:
        raise SystemExit(selftest())

    agent_tools.VERBOSE = False  # keep the evaluator output clean
    cases = load_cases(Path(args.cases))
    if args.only:
        wanted = {item.strip() for item in args.only.split(",") if item.strip()}
        cases = [case for case in cases if case.get("id") in wanted]
    if args.limit > 0:
        cases = cases[: args.limit]

    results = []
    mode = "mock" if args.mock else "live"
    model = "mock" if args.mock else agent_tools.MODEL

    def write_reports() -> None:
        summary = summarize(results)
        if args.json_out:
            payload = {"mode": mode, "model": model, "summary": summary, "results": results}
            Path(args.json_out).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        if args.md_out:
            Path(args.md_out).write_text(render_markdown(summary, results, mode, model), encoding="utf-8")

    for case in cases:
        result = run_case(case, mock=args.mock)
        results.append(result)
        status = "PASS" if result["passed"] else "FAIL"
        print(f"[{status}] {result['id']}  ({result['steps_used']} steps, {result['latency_s']:.2f}s)", flush=True)
        if args.verbose:
            print(f"    reply: {result['reply']}", flush=True)
        write_reports()  # checkpoint: a stopped run keeps every finished case

    summary = summarize(results)
    write_reports()

    print("\nSummary")
    for key, value in summary.items():
        print(f"  {key}: {value}")

    if args.json_out:
        print(f"\nJSON report written to {args.json_out}")

    if args.md_out:
        print(f"Markdown report written to {args.md_out}")


if __name__ == "__main__":
    main()
