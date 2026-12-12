# Cboard PR Reviewer Eval Suite (`eval/`)

Reproducible benchmark, leak-free harness, contamination probes, judge-validation artifacts, and cached run outputs for evaluating PR reviewer configurations on `cboard-org/cboard`.

---

## 1. Ground-Truth Dataset (`eval/cases.json`)

- **79 PRs total:** **54 incidents** + **25 clean controls** (zero overlap, zero duplicate PRs; every `base_sha`, `head_sha`, and `expected_files` verified against local git history).
- **Incident severity distribution:**
  - `critical`: **24** (8 in 2026 post-cutoff; 16 in 2021–2025)
  - `major`: **20** (4 in 2026; 16 in 2021–2025; includes 2 draft GitHub security advisories `INC-37` / `INC-42`)
  - `minor`: **10** (3 in 2026; 7 in 2021–2025)
- **Incident provenance (all 7 GitHub sources mined across 32 `cboard-org` repos):**
  - Fix PRs (40), closed bug issues (18), hotfix releases (15), pre-merge maintainer review catches evaluated at the exact pre-fix commit (9), reverts (5), direct-push fixes (4), draft security advisories (2).
  - **Unit-test confirmation:** 9 incidents whose fix PR added pure-Jest unit tests were verified in a detached git worktree (`PASS` at fix commit, `FAIL` at introducing commit).
- **Clean controls (25 PRs):** 14 in 2026, 11 in 2023–2025 — merged production-code PRs never reverted or blamed by any subsequent fix. Median production diff size matches incidents closely (**106 lines** controls vs. **124 lines** incidents).

---

## 2. Recorded Harness & Context Parameters

Every parameter is fixed across runs unless explicitly varied as an ablation:

| Parameter                                | Value                                                                                                                                                                                                                                                 | File                                               |
| ---------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------- |
| Diff context lines                       | `-U4` (`--no-color`)                                                                                                                                                                                                                                  | `reviewer/context.py`                              |
| Total diff budget                        | `48,000` chars (`38,000` prod @ `14,000`/file, `8,000` tests @ `5,000`/file, `4,000` data JSON @ `3,000`/file)                                                                                                                                        | `reviewer/context.py`                              |
| Excluded diff paths                      | `package-lock.json`, `yarn.lock`, `*.snap`, `public/*`, `src/translations/*` (except `src/cboard.json`), binary media/WASM/ML assets                                                                                                                  | `reviewer/context.py`                              |
| Base-file context budget                 | `36,000` chars total (`10,000`/file; full file if ≤ 300 lines, otherwise top 60 lines + `±70`-line windows around changed hunks strictly at `base_sha`)                                                                                               | `reviewer/context.py`                              |
| Cross-file caller budget (when enabled)  | `12,000` chars total, up to 14 symbols, `git grep -n -C 2 -w <sym> <base_sha> -- src/` excluding PR files, tests, and `src/translations/`                                                                                                             | `reviewer/context.py`                              |
| Reviewer models                          | Discovery & Triage: `flash` (`gemini-2.5-flash` equivalent); Judge: `pro` (`gemini-2.5-pro` equivalent)                                                                                                                                               | `eval/wf_run_config.py`, `eval/wf_judge_config.py` |
| Standalone CLI temperature               | `0.1` (structured JSON schema output)                                                                                                                                                                                                                 | `reviewer/review_pr.py`                            |
| Token estimation & USD reference pricing | `len(text) // 4` chars/token; Gemini 2.5 Flash `$0.30` in / `$2.50` out per 1M tokens; Gemini 2.5 Pro `$1.25` in / `$10.00` out per 1M tokens                                                                                                         | `eval/score.py`                                    |
| Rounds-to-Pass simulation panel          | 15 PRs (`10` incidents: `INC-01,07,10,12,14,24,29,33,38,51` + `5` controls: `CTRL-02,07,12,13,17`), `max_rounds = 4`, intent drift rubric `0..3`                                                                                                      | `eval/wf_rounds_loop.py`                           |
| No-leakage isolation                     | Custom subagents (`pr-reviewer`, `eval-judge`, `pr-author`) run with `EnableWriteTools=false`, `EnableMCPTools=false`, `EnableSubagentTools=false` and receive ONLY rendered `base_sha` bundles (verified: `0` workspace tool calls in workflow logs) | `eval/wf_run_config.py`                            |
| `AGENTS.md` overlap stratification       | 4 incidents (`INC-01`, `INC-19`, `INC-34`, `INC-40`) overlap rules in repo-root `AGENTS.md`; all metrics are reported on BOTH the full 54-incident set and the strictly `AGENTS.md`-disjoint 50-incident subset (22 critical, 18 major, 10 minor)     | `eval/REPORT.md`                                   |

---

## 3. Files in `eval/`

| Path                             | Description                                                                                                                                                                          |
| -------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `eval/cases.json`                | 79 curated ground-truth PR cases (54 incidents + 25 controls) with SHAs, severities, expected files, root causes, and evidence                                                       |
| `eval/prepare_bundles.py`        | Rebuilds leak-free `base_sha` context bundles locally outside git                                                                                                                    |
| `eval/wf_run_config.py`          | Cached workflow runner supporting baseline, 3-lens+verifier, inline/post-hoc nit split, sibling hunt, `REVIEW.md`, callers, counterexamples, selective escalation, and anonymization |
| `eval/wf_judge_config.py`        | Pro-model LLM judge validating incident location+root-cause matching and control-PR finding quality                                                                                  |
| `eval/wf_rounds_loop.py`         | Simulated Author–Reviewer loop measuring pass rate, rounds-to-pass, intent drift, GT fix rate, regressions, and follow-up tokens (`full` vs. `delta`)                                |
| `eval/score.py`                  | Deterministic scorer computing recall by severity/era, control noise/precision, and estimated USD cost per PR                                                                        |
| `eval/hand_labels_baseline.json` | 54 blind hand labels on `cfg0_baseline` incidents (judge agreement: `54/54 = 100.0%`, κ = `1.000`)                                                                                   |
| `eval/hand_labels_controls.json` | 21 blind hand labels on `cfg6_triage_scope_fix` blocking control findings (judge 3-class agreement: `18/21 = 85.7%`, κ = `0.661`; FP agreement: `21/21 = 100.0%`)                    |
| `eval/cache/`                    | Cached per-case outputs, `_config.json` snapshots, judge verdicts, contamination probe outputs, and rounds-loop logs (with the historical Azure Speech key in `INC-42` redacted)     |
| `eval/REPORT.md`                 | Complete evaluation report, tuning log, contamination & judge-agreement analysis, cost breakdown, blind spots, and final rollout recommendation                                      |

---

## 4. Reproducing Scores & Bundles

```bash
# 1. Recompute the full scoreboard from cached eval runs (deterministic, zero API calls)
python3 eval/score.py

# 2. Rebuild leak-free PR bundles from local git history (stored outside git)
python3 eval/prepare_bundles.py --out-dir /tmp/cboard-review-eval-bundles

# 3. Verify standalone CLI on any historical case without spending API credits
python3 reviewer/review_pr.py --base <base_sha> --head <head_sha> --title "<title>" --dry-run
```
