# Cboard PR Reviewer (`reviewer/`)

An eval-driven, leak-free PR reviewer for `cboard-org/cboard`, tuned on 54 historical Cboard incidents and 25 clean control PRs.

> **Read-only by design:** `reviewer/review_pr.py` never pushes branches and never posts comments to GitHub. It prints structured Markdown or JSON locally (or to a file via `--out`), making it safe for shadow-mode trials, local pre-PR checks, and advisory CI workflows.

## Architecture

1. **Leak-free context extraction (`reviewer/context.py`)**
   - Reads ONLY: PR title, PR description, filtered unified diff (`base..head`, skipping lockfiles, Crowdin output translations, snapshots, and `public/` assets), and modified production files strictly at `base_sha`.
2. **Round 1 — Two-Stage Discovery + Post-Hoc Counterexample Triage (`reviewer/prompts.py`, `reviewer/review_pr.py`, `reviewer/config.json`)**
   - **Stage 1 (Discovery):** Single-pass review grounded in [REVIEW.md](../REVIEW.md) using the Cboard AAC severity rubric (`critical`, `major`, `minor`). Runs on `gemini-2.5-flash` by default and selectively escalates to `gemini-2.5-pro` when a PR touches Cboard's 3 core TTS/sync engine files (`src/providers/SpeechProvider/tts.js`, `src/components/Board/Board.actions.js`, `src/components/Board/Board.reducer.js`) — disable with `--no-escalate`. Keeping discovery free of inline classification/counterexample constraints avoids suppressing borderline critical bugs.
   - **Stage 2 (Post-Hoc Counterexample Verification & Triage — runs on `flash` only when Stage 1 returns ≥ 1 finding):** Verifies each candidate against the diff/base code, drops demonstrable false positives (e.g., speculative unused-export complaints), attaches a concrete step-by-step `failure_trace`, and classifies:
     - `category`: `bug` vs. `nit`
     - `scope`: `introduced_by_pr` (including incomplete new mechanisms and removed guards) vs. `pre_existing`
   - Only `category == "bug"` AND `scope == "introduced_by_pr"` are surfaced as **Blocking Findings**; nits and pre-existing issues are separated into dedicated non-blocking sections.
3. **Round 2+ — Delta-Only Follow-up Review (`--delta-from`)**
   - After the author pushes fixes, Round 2+ inspects ONLY (a) whether prior blocking findings are resolved and (b) whether the new revision delta introduced a regression. It never re-litigates untouched hunks.

## Requirements

- Python 3.9+ (zero third-party Python dependencies — standard library only)
- `git` in `PATH`
- Optional: `gh` CLI (only if using `--pr <number>` for read-only PR metadata lookup)
- One API key environment variable for your chosen provider:
  - `GEMINI_API_KEY` (default, `gemini-2.5-flash`)
  - `ANTHROPIC_API_KEY` (`--provider anthropic`)
  - `OPENAI_API_KEY` (`--provider openai`)

## Quick Start

### 1. Dry run (no API call)

Verify context extraction, file filtering, and token budget before making any API call:

```bash
python3 reviewer/review_pr.py \
  --base origin/master \
  --head HEAD \
  --title "Fix board sync deletion confirmation" \
  --dry-run
```

### 2. Review a local branch (Round 1)

```bash
export GEMINI_API_KEY="your-key"

python3 reviewer/review_pr.py \
  --base origin/master \
  --head HEAD \
  --title "Your PR title" \
  --body "Short summary of what changed and why" \
  --format markdown
```

Save structured JSON output for Round 2 delta review:

```bash
python3 reviewer/review_pr.py \
  --base origin/master \
  --head HEAD \
  --title "Your PR title" \
  --format json \
  --out /tmp/review_r1.json
```

### 3. Review a GitHub PR read-only (never posts to GitHub)

```bash
python3 reviewer/review_pr.py --pr 2246 --gh-repo cboard-org/cboard
```

_(Requires the PR's `baseRefOid` and `headRefOid` commits to be fetched in your local git repo.)_

### 4. Round 2+ Delta-Only Follow-Up Review

After pushing fix commits on top of `<old_head_sha>`:

```bash
python3 reviewer/review_pr.py \
  --base origin/master \
  --head HEAD \
  --prev-head <old_head_sha> \
  --delta-from /tmp/review_r1.json \
  --title "Your PR title"
```

### 5. Switching Providers / Models

```bash
# Anthropic
ANTHROPIC_API_KEY=... python3 reviewer/review_pr.py --base origin/master --head HEAD --provider anthropic

# OpenAI
OPENAI_API_KEY=... python3 reviewer/review_pr.py --base origin/master --head HEAD --provider openai

# Override model explicitly
GEMINI_API_KEY=... python3 reviewer/review_pr.py --base origin/master --head HEAD --model gemini-2.5-pro
```

## Files

| File                    | Role                                                                               |
| ----------------------- | ---------------------------------------------------------------------------------- |
| `reviewer/config.json`  | Final winning configuration parameters selected by the eval harness                |
| `reviewer/review_pr.py` | Standalone CLI supporting Gemini, Anthropic, and OpenAI (Round 1 + Delta Round 2+) |
| `reviewer/context.py`   | Deterministic, leak-free git diff & `base_sha` context builder                     |
| `reviewer/prompts.py`   | Prompt templates and JSON schemas shared between the CLI and `eval/`               |
| `../REVIEW.md`          | Cboard-specific AAC, sync, TTS, Cordova/Electron, and privacy rules                |
