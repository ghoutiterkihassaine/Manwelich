# Manwelich · منويليتش

**مساعد الوثائق الإدارية الجزائرية** — An AI assistant that answers questions about Algerian administrative procedures (passport, 12S birth certificate, Chifa card, legalisation, casier judiciaire…) in Arabic, French or English, using **only official government portals**, with sources.

## Quick start

Requirements: Python 3.14 (venv in `.venv/`), [Ollama](https://ollama.com) running locally with the model `qwen3.5:4b`.

```powershell
# 1) Make sure Ollama is running and the model is installed
ollama list            # should list qwen3.5:4b

# 2) Interactive chat in the terminal
.\.venv\Scripts\python.exe main.py          # or: python main.py --ar
.\.venv\Scripts\python.exe main.py "ما هي الوثائق المطلوبة لجواز السفر؟"

# 3) Web demo (landing page + chat UI)
.\.venv\Scripts\python.exe webapp.py        # http://127.0.0.1:8000

# 4) Evaluator
.\.venv\Scripts\python.exe evaluator.py --mock        # offline self-test (instant)
.\.venv\Scripts\python.exe evaluator.py --json eval_report.json --md eval_report.md
```

The agent skips the model's hidden "thinking" phase (`think: false`) because on CPU it made answers ~15× slower; set `MANWELICH_THINK=1` if you want stronger/slower answers. `MANWELICH_TIMEOUT` (seconds, default 300) controls the Ollama request timeout. `MANWELICH_MODEL` and `OLLAMA_CHAT_URL` point the agent at another model or a remote Ollama/GPU host.

Inside the chat: `/help` (مساعدة), `/urls` (الروابط), `/clear` (مسح), `/ar` `/fr` `/en` `/auto`, `/extract <url>`, `exit` / `خروج`.

## Project structure

| Path | Role |
| --- | --- |
| `agent_tools.py` | Tool-calling agent: prompts, `TOOLS`, `run_tool`, `ChatAgent` loop, URL guards |
| `main.py` | Terminal chat interface, commands, `/extract` pipeline |
| `webapp.py` + `web/index.html` | Zero-dependency web demo: landing page + chat UI with source chips |
| `evaluator.py` + `eval_cases.json` | Deterministic evaluation harness (mock + live modes), JSON/Markdown reports |
| `sources.py` | Official portals list and `is_allowed_url` allowlist |
| `fetcher.py` | HTTP fetching of pages and links |
| `extractor.py` + `schema.py` | Structured `Procedure` extraction (JSON via Ollama) |
| `PART_C_AGENT_AND_EVALUATOR.md` | Detailed technical write-up of the agent + evaluator |
| `PITCH.md` | Product one-pager (problem, solution, market, model) |
| `DEMO.md` | 90-second demo recording script (English/French/Arabic voice-over) |
| `eval_report.md` / `eval_report.json` | Latest evaluation results |

## Safety model

- The agent can only read **official Algerian portals** listed in `sources.py` (plus URLs the user pastes).
- `get_links` discovers real paths; `run_tool` rejects guessed URLs that were never listed or discovered.
- Every answer can cite the fetched source URL; the web demo shows source chips under each reply.
- Demo disclaimer: Manwelich is not an official government service.
