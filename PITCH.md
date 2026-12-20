# Manwelich — One-pager (sales & pilot pitch)

## Problem
Every Algerian administrative step (passport, 12S birth certificate, Chifa card, casier judiciaire, legalisation…) means scattered information across several government portals, unclear document lists, and repeated trips to the town hall or cybercafé. Citizens waste hours, and offices answer the same questions every day.

## Solution
**Manwelich** is an AI assistant that answers administrative-procedure questions in **Arabic, French or English**, using only **official government portals**, and **cites the source**.

- **Trusted by design** — only allowlisted official domains; guessed URLs are rejected; answers link to the fetched pages.
- **Multilingual** — automatically replies in the language of the question (Arabic RTL, French, English).
- **Runs locally** — Ollama + open model (`qwen3.5:4b`): low running cost, data stays on our servers / on-premise.
- **Measurable** — built-in evaluator scores tool use, URL-allowlist safety, language compliance, keyword coverage, latency and errors.

## What exists today (demo-ready)
| Component | Status |
| --- | --- |
| Tool-calling agent (`agent_tools.py`, 2 tools + URL guards, per-turn cache, step limit 6) | Done |
| Terminal chat with `/ar /fr /en /auto /extract /urls /help` (`main.py`) | Done |
| Web demo: landing page + RTL chat UI + source chips (`webapp.py`, `web/index.html`) | Done |
| Demo script for recordings/pitches (`DEMO.md`) | Done |
| Evaluation harness + 8-case dataset, JSON/Markdown reports (`evaluator.py`) | Done |
| Structured page extraction to reviewable JSON (`extractor.py`, `schema.py`) | Done |
| Official-portal catalog (`sources.py`) | 11 portals configured |

## Customers
1. **Citizens (B2C)** — web / WhatsApp / Telegram chat.
2. **B2B offices** — cybercafés, translation & notary offices, schools' admin desks, law firms, call centres.
3. **Public/private partners** — white-label assistant for portals or community apps (API).

## Business model (proposal)
| Offer | Price (indicative) |
| --- | --- |
| B2C freemium | free basic answers; premium ~200–400 DZD/month, or per-procedure guide |
| B2B seat / office | 5,000–20,000 DZD/month per office, WhatsApp + dashboard |
| API / white-label | setup fee + monthly licence |
| Hosted vs on-premise | on-premise option using the local Ollama setup |

## Go-to-market
- Demo video (Arabic + French): ask a question → see the answer + source chips.
- 10 pilot offices/cybercafés in 1–2 wilayas; collect real questions and success rate.
- Publish real evaluation numbers (pass rate, safety violations = 0, average latency).
- Partnerships: local IT integrators, delivery/administrative-services companies.

## Roadmap (next 30–60 days)
1. Rerun live evaluation with Ollama up; publish report.
2. WhatsApp/Telegram bot channel (biggest reach).
3. Curated, human-reviewed procedure database used as a fast cache in front of the web fetch.
4. Accounts, billing (CIB/Edahabia/BaridiMob), admin dashboard.
5. Legal: team IP assignment, terms, privacy policy, clear "not an official government service" disclaimer.

## Before public hosting (technical safety checklist)

- **SSRF guard:** today a user-supplied URL is allowed by host name and `fetcher.py` follows redirects/meta-refresh. Before exposing the agent on the internet, block private/loopback IPs and non-HTML hosts, validate every redirect target against the allowlist, cap response size, and rate-limit `/api/chat`.
- **Sessions:** the demo keeps sessions in memory (lost on restart, unbounded growth). Use a real store with expiry for production.
- **Abuse/cost:** add per-IP limits and logging; keep model access server-side.

## Sales / handover package (for IP sale route)
- Clean repository with README, architecture doc (`PART_C_AGENT_AND_EVALUATOR.md`), pitch and demo UI.
- Evaluation dataset + reports showing safety and quality numbers.
- Setup guide (Ollama + model), configuration for portal list.
- Starter handover checklist (IP assignment, licence, domain, brand).

> Manwelich is an informational assistant. It is not affiliated with the Algerian government and does not replace the competent administration.
