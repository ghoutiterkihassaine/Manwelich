# knowledge/ — the team's verified procedures

Each procedure is two files with the same name:

- `<id>.json`: the record (what the AI extracted, the checks, the review)
- `<id>.txt`: the raw text of the official page it came from, kept so a reviewer can compare

## Status of a record

| Status | Meaning | Used to answer users? |
|---|---|---|
| `pending_review` | Extracted, waiting for a human | No |
| `needs_attention` | Extracted, and the automatic checks found something suspicious. Review first | No |
| `approved` | A human compared it with the official page | **Yes** |
| `rejected` | A human decided it is wrong | No |

## Workflow (one branch per procedure)

1. **B (Extractor)** creates a branch, extracts the page, commits and pushes:
   `git checkout -b knowledge/passport`, then `uv run main.py` and `/extract <url>`, then
   `git add knowledge`, `git commit -m "Extract: passport page"`, `git push -u origin knowledge/passport`.
2. **A (Collector)** gets the branch: `git fetch`, `git checkout knowledge/passport`, then runs `uv run review.py`,
   approves or rejects, runs `uv run review.py --check`, then `git add knowledge`, `git commit -m "Approve: passport"`, `git push`.
3. Open a pull request. The diff shows exactly what was approved and by whom. Merge it.
4. Everyone runs `git pull` on `main`: every agent now answers from the new record.

## Rules

- Never edit an approved record by hand. To change it, set its status back to `pending_review`, review it again.
- Always run `uv run review.py --check` before opening a pull request. It must say `0 problem(s)`.
- Do not delete `.txt` files: an approved record is checked against its page text.
