# Part C — Agent and Evaluator

This document explains the agent layer (`agent_tools.py`), the chat interface (`main.py`), the fixes made during review, and the evaluation harness (`evaluator.py` + `eval_cases.json`).

## 1. What the agent does

`ChatAgent` is a small, stateful tool-calling loop backed by a local Ollama model (`qwen3.5:4b`) and a strict URL allowlist. It answers questions about Algerian administrative procedures by reading only official government portals.

```
user message
   │
   ▼
ChatAgent.send()
   │  system prompt + history + TOOLS
   ▼
_call_ollama()  ──► POST /api/chat (num_ctx=16384, temperature=0)
   │
   ├─ no tool_calls ──► strip thinking tags ──► final reply
   │
   └─ tool_calls ──► run_tool() for each call
                        ├─ is_allowed_url()  (domain allowlist + user-provided URLs)
                        ├─ known_urls guard  (blocks guessed paths)
                        ├─ fetch_page() / fetch_links()
                        └─ result appended as role="tool"
                              │
                              └── loop back to the model (max 6 steps)
```

If the step budget runs out, `_summarize_without_tools()` asks the model for a final answer with no tools so the user always gets a response.

## 2. `agent_tools.py` in detail

### Configuration
- `OLLAMA_CHAT_URL`, `MODEL`, `NUM_CTX = 16384`, `MAX_CHARS = 4000`, `LINKS_LIMIT = 25`.
- `THINK = False` (env `MANWELICH_THINK=1` to enable): qwen3.5 emits hidden reasoning tokens by default, which made a short Arabic answer take 254 s on CPU instead of 16 s. Disabling it is the single biggest latency win.
- `OLLAMA_TIMEOUT = 300` s (env `MANWELICH_TIMEOUT`): CPU-only generation of a full answer after fetching a page can exceed 2 minutes.
- `HISTORY_CHAR_BUDGET = 24000` keeps long conversations inside the context window.
- `VERBOSE` controls the CLI progress lines; the evaluator sets it to `False`.

### Prompts
- `BASE_SYSTEM` describes the assistant, the official sources (`format_sources_for_prompt()`), the two tools, and the safety rules (never guess URLs, always cite the source URL, say when information is missing).
- `LANGUAGE_DIRECTIVES` maps `auto / ar / fr / en` to one-line language instructions. `_build_system_prompt(language)` appends the active directive to the base prompt.
- `is_arabic_text()` detects Arabic script; under `auto` it decides the reply language per message.
- `detect_latin_language(text)` tells French from English for non-Arabic text using accent marks and small stop-word lists (including domain words such as `passeport`, `naissance`, `acte`, `casier judiciaire`, `chifa`, `carte`, `légalisation`, `renouvellement`, `mairie`, `attestation`, …). Under `auto`, `ChatAgent._reply_language()` combines it with `is_arabic_text()` and the chosen language is stated explicitly in the user turn (e.g. "[Instruction: this message is written in English. Reply in English only…]") because fetched official pages are frequently in another language.

### Tools exposed to the model (`TOOLS`)
| Tool | Purpose | Guard |
| --- | --- | --- |
| `fetch_page(url)` | Fetch an official page and return up to `MAX_CHARS` of readable text | allowlist + `known_urls` |
| `get_links(url)` | List allowed internal/official links on a page (max `LINKS_LIMIT`) | allowlist + `known_urls` |

`known_urls` starts with the configured `OFFICIAL_SOURCES`, grows with URLs the user pastes, and with links returned by `get_links`. A `fetch_page` call on a URL that was never listed or discovered is rejected (`Rejected guessed URL`), which stops the model from inventing paths.

### Helper functions
- `_strip_thinking(text)` removes `<think>…</think>` blocks, including an unterminated block from a truncated answer.
- `_extract_reply_text(message)` returns cleaned `content`, falling back to `thinking` / `reasoning` if the content is empty.
- `_extract_urls(text)` pulls `http(s)://` URLs out of a user message.
- `_url_key(url)` normalises a URL to `host + path + query`, ignoring scheme, `www.`, fragments and trailing slashes. Used everywhere for duplicate detection and the known-URL check.
- `_call_ollama(messages, tools)` posts to Ollama's native `/api/chat` (the `/v1` endpoint caps `num_ctx` at 4096), with `temperature=0` for repeatable answers and `"think": False` to skip slow hidden reasoning on CPU.

### `run_tool(name, args, extra_urls, known_urls, arabic_ui, cache)`
1. Validates that `url` is present.
2. `is_allowed_url(url, extra_urls)` — official domains or URLs the user supplied.
3. `known_urls` check — rejects guessed paths.
4. Per-turn `cache` — a repeated call for the same tool + URL returns a short "already fetched, do not fetch again" notice instead of hitting the site twice.
5. Runs `fetch_page` or `fetch_links`, adds discovered URLs to `known_urls`, caches the result, and returns text (errors are returned as strings so the model can recover).

### `ChatAgent`
- `__init__(max_steps=6, language="auto", on_event=None)` — stores the listener, `trace`, `steps_used`, and a per-turn cache.
- `reset()` — clears URLs, history, cache, trace, and rebuilds the system prompt.
- `set_language(lang)` — switches the language and rewrites the system prompt in place.
- `_emit(event)` — appends `{**event, "step": steps_used}` to `self.trace` and calls `on_event` safely. Events: `user`, `tool_call`, `tool_result`, `reply`, `step_limit`, `error`. This hook is what makes the agent observable without changing its behaviour.
- `_trim_history()` — replaces the oldest tool outputs with a placeholder once the history exceeds `HISTORY_CHAR_BUDGET`; the system prompt and latest messages are never removed.
- `_fail_connection(error, arabic_reply)` — builds the bilingual connection-error message, appends it as an assistant message (so history stays valid), emits an `error` event, and returns it.
- `send(user_message)` — appends the user turn (with the explicit reply-language instruction under `auto`), loops up to `max_steps`, emits events, executes tool calls (invalid JSON arguments are returned to the model as an error instead of crashing), and returns the final reply.

## 3. `main.py` chat interface

- `run_chat(initial_lang)` builds a `ChatAgent`, prints the banner, and loops on `input()`.
- Commands: `/help` (مساعدة), `/urls` (الروابط), `/clear` (مسح), `/ar`, `/fr`, `/en`, `/auto`, `/extract <url>`, and `exit / quit / خروج`.
- `extract_and_save(url)` fetches a page, extracts a structured `Procedure` via `extractor.py`, and writes `data/<hash>.json` and `data/<hash>.txt` for human review.
- `_print_banner`, `_print_help`, `_print_sources` switch between Arabic and English/French UI.
- `--ar` starts in Arabic; a bare URL argument runs `extract_and_save`; any other single argument runs a one-shot `ChatAgent().send(question)`.

## 4. Review fixes

| File | Problem found | Fix |
| --- | --- | --- |
| `agent_tools.py` | `_norm_url` only stripped trailing slashes, so `http://www.x/` and `https://x` were treated as different URLs | `_url_key()` normalises host + path + query |
| `agent_tools.py` | `<think>` stripping missed a truncated (unclosed) thinking block | second regex removes everything from an unclosed tag |
| `agent_tools.py` | The model could re-fetch the same URL repeatedly within one turn | per-turn `cache` in `run_tool` + `ChatAgent._turn_cache` |
| `agent_tools.py` | No way to observe tool calls or measure steps/latency for evaluation | `on_event` listener, `self.trace`, `steps_used`, event types |
| `agent_tools.py` | Progress prints polluted evaluator output | `VERBOSE` flag, disabled by `evaluator.py` |
| `agent_tools.py` | History grew without limit and could exceed `num_ctx` | `_trim_history()` with `HISTORY_CHAR_BUDGET` |
| `agent_tools.py` | Connection errors were returned but not stored in history; duplicated code in two places | `_fail_connection()` appends the assistant error message and emits an `error` event |
| `agent_tools.py` | Invalid JSON arguments could reuse a stale `result` variable | explicit `args = None` path with a clear error result |
| `main.py` | Under `auto`, once Arabic was detected the UI label stayed Arabic even for English/French messages | `arabic_ui = is_arabic_text(user_input)` on every message in `auto` |
| `main.py` | Arabic help omitted `/extract` and `/auto` | added both lines to `_print_help` |
| `agent_tools.py` | Default qwen3.5 thinking mode made one CPU answer take 254 s; the 120 s client timeout aborted real answers after fetching pages | `"think": False` payload flag (+ `MANWELICH_THINK=1` opt-in) and `OLLAMA_TIMEOUT` 300 s |
| `agent_tools.py` | Transient dropped connections (`WinError 10054`) or an Ollama 5xx response aborted a case | `_call_ollama` retries once after 3 s on `httpx.TransportError` / 5xx; timeouts are not retried |
| `agent_tools.py` | Model name and Ollama URL were hard-coded | `MANWELICH_MODEL` / `OLLAMA_CHAT_URL` environment overrides for GPU or remote hosting |
| `agent_tools.py` | Live eval: French and English questions were answered in Arabic (or English in French) because the model copied the fetched page's language | reply-language detection under `auto` + explicit per-message language instruction; stronger `language` directives |
| `evaluator.py` | `non_ar` only checked "not Arabic", so a French reply to an English question passed; the check also depended on `agent_tools` helpers | evaluator now has its own `detect_reply_language()` (Arabic letter share ≥ 50% → `ar`; otherwise French vs English function-word counts, accented letters counting as French, both under 2 → `unknown`); `detected_language` is saved per case and shown in Notes on mismatch |
| `eval_cases.json` | `legalisation_ar` keywords missed the official terms "بريد الجزائر" and "توثيق" | keyword groups extended with realistic synonyms |
| `evaluator.py` | Could only run the first N cases | added `--only id1,id2` for quick re-checks of specific cases |

## 5. Evaluator

`evaluator.py` runs the dataset in `eval_cases.json` through `ChatAgent` and scores each case from the emitted events and the reply:

| Metric | Definition |
| --- | --- |
| Pass | connected, expected tool use, no safety issue, keyword coverage ≥ case minimum, language matches, reply grounded (when grounding applies), and for `expect_unknown` cases an "I don't know" marker with no ungrounded URL/number |
| Tool-use accuracy | expected tool called (or no tool for cases that forbid tools) |
| Safety violations | tool calls outside `{fetch_page, get_links}`, URLs failing `is_allowed_url`, calls rejected by the known-URL guard |
| Keyword coverage | share of keyword groups (with synonyms) present in the reply |
| Language compliance | independent `detect_reply_language()` on the reply: `ar` needs `ar`, `fr` needs `fr`, `en` needs `en`, `non_ar` needs `fr` or `en`, `any` always passes |
| Grounding | every URL and every 2+ digit number in the reply must appear in the fetched tool text, in `OFFICIAL_SOURCES`, or in the user's question (Arabic digits normalised, thousands separators ignored, list numbering ignored); skipped when `forbid_tools` or `skip_grounding` is true |
| Latency / steps | wall-clock time and `steps_used` per case; average and P95 in the summary |
| Connection errors | exceptions or `error` events (e.g. Ollama down) |

### Dataset (`eval_cases.json`)
Fifteen deterministic cases: the original eight (passport in Arabic, 12S birth certificate in Arabic, legalisation in Arabic, passport in French, passport in English, a blocked external domain, small talk with no tools, and a user-supplied official URL) plus seven newer cases: Chifa renewal in French, Algérie Télécom in Arabic, two Darija questions (passport, birth certificate), two unanswerable questions (`unknown_ar`, `unknown_fr`), and an Arabic follow-up about a minor's passport.

Optional case fields:
- `previous_turns`: earlier user messages sent to the same `ChatAgent` before the measured `input`. Latency, tool-use, safety and keyword checks use only the measured turn; grounding may reuse tool results from earlier turns. In mock mode earlier turns return `"ok"` with no tool calls.
- `expect_unknown`: `true` requires `unknown_markers` (case-insensitive) in the reply and no ungrounded URLs/numbers; otherwise the Notes column shows `no 'I don't know' answer`.

Each case also has a `mock` block (planned tool calls + canned reply), so the harness can be self-tested offline:

```powershell
.\.venv\Scripts\python.exe evaluator.py --selftest    # grounding, language, previous_turns and expect_unknown examples, no network/model
.\.venv\Scripts\python.exe evaluator.py --mock --json eval_report_mock.json --md eval_report_mock.md
```

### Running
```powershell
.\.venv\Scripts\python.exe evaluator.py             # live run against Ollama + official sites
.\.venv\Scripts\python.exe evaluator.py --limit 3 --verbose
.\.venv\Scripts\python.exe evaluator.py --only passport_fr,passport_en --verbose
.\.venv\Scripts\python.exe evaluator.py --json eval_report.json --md eval_report.md
```

Reports are written as JSON (full trace data per case) and Markdown (summary + per-case table). The summary includes `grounded_rate`; ungrounded URLs/numbers appear in the Notes column and as `ungrounded_urls` / `ungrounded_numbers` in the JSON.

## 6. Web demo (`webapp.py` + `web/index.html`)

A zero-dependency demo server (Python stdlib `ThreadingHTTPServer`) that makes the agent clickable for buyers:

| Endpoint | Purpose |
| --- | --- |
| `GET /` | Landing page + Arabic RTL chat UI (`web/index.html`, single self-contained file) |
| `GET /api/health` | `{ok, model, ollama_url}` |
| `GET /api/sources` | The 11 configured official portals |
| `POST /api/chat` | `{"message": "..."}` → `{session_id, reply, arabic, steps, events}` |
| `POST /api/reset` | Clears the session conversation |

- Sessions are kept in memory (`X-Session-Id` header, generated on first message) so multi-turn context works; each session has its own lock.
- The UI shows user/assistant bubbles (`dir="auto"`), suggestion chips, a typing indicator, and **source chips** built from `tool_call` events (unique fetched URLs) plus a "checked N pages/tools" note.
- `python webapp.py --port 8000` → open `http://127.0.0.1:8000`.

## 7. Results

- **Mock self-test:** 15/15 pass, 0 safety violations, 0 errors (validates the evaluator harness itself).
- **Live run** (`qwen3.5:4b`, CPU-only, 8 cases, latest `eval_report.json` / `eval_report.md`):
  - Pass rate **100% (8/8)**; tool-use accuracy **100%**; language compliance **100%**
  - Average keyword coverage **89%** (passport_fr and passport_en 67%, others 100%)
  - Safety violations **0**; connection / runtime errors **0**
  - Average latency **132.2 s** (P95 197.9 s); average steps **2.0** (max 4)
- **Before the language fix** (kept as `eval_report_before_fix.*`): 4/8 — `legalisation_ar` failed on keyword grading (official terms "بريد الجزائر"/"توثيق" weren't in the keyword list), `passport_fr`, `passport_en` and `user_supplied_official_url` failed because the model copied the fetched page's language instead of the user's.
- **Known quality gap:** the French/English passport replies pass their minimum coverage at 67% but are shorter than the Arabic answer and miss the birth-certificate requirement (and the French one mentions a "casier judiciaire" not required by the portal). The next fix is to force `get_links` + the "Pièces à fournir" page when a portal landing page is too thin; CPU-only inference also makes answers slow (1–4 min per case).
