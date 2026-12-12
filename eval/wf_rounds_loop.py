#!/usr/bin/env python3
"""Antigravity run_workflow script: Simulated Author-Reviewer Rounds-to-Pass & Intent Drift Loop.

Supports two A/B modes on Round 2+:
  - review_mode = "full": re-runs full reviewer from scratch on updated_full_diff
  - review_mode = "delta": Step 4c delta-only review (checks only prior findings + revision delta)
"""
import json
import os
import sys

REPO = "/Users/shayc/code/cboard"
SCRATCH = "/Users/shayc/.gemini/antigravity/brain/6d07c0e3-4f20-4427-9c6a-01e03f4deff1/scratch"
sys.path.insert(0, REPO)

from reviewer.context import render_bundle_markdown
from reviewer.prompts import (
    STRUCTURED_SCHEMA,
    VERIFIER_COUNTEREXAMPLE_SCHEMA,
    LENS_INSTRUCTIONS,
    build_baseline_prompt,
    build_lens_prompt,
    build_verifier_prompt,
    build_delta_review_prompt,
)

cfg = args if "args" in globals() and args else {}
RUN_ID = cfg.get("run_id", "loop_full")
ROUND1_CONFIG_ID = cfg.get("round1_config_id", "cfg2_nits_preexisting")
REVIEW_MODE = cfg.get("review_mode", "full")  # "full" | "delta"
USE_REVIEW_MD = bool(cfg.get("use_review_md", False))
SPLIT_NITS = bool(cfg.get("split_nits", True))
REQUIRE_COUNTEREXAMPLE = bool(cfg.get("require_counterexample", False))
MODEL = cfg.get("model", "flash")
MAX_ROUNDS = int(cfg.get("max_rounds", 4))
PANEL_IDS = cfg.get("case_ids", [
    "INC-01", "INC-07", "INC-10", "INC-12", "INC-14", "INC-24",
    "INC-29", "INC-33", "INC-38", "INC-51",
    "CTRL-02", "CTRL-07", "CTRL-12", "CTRL-13", "CTRL-17",
])

OUT_PATH = os.path.join(REPO, "eval/cache", f"{RUN_ID}.json")
os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)

review_md_text = open(os.path.join(REPO, "REVIEW.md")).read() if USE_REVIEW_MD else None
ds = json.load(open(os.path.join(REPO, "eval/cases.json")))
case_map = {c["id"]: c for c in ds["incidents"] + ds["controls"]}
panel = [case_map[cid] for cid in PANEL_IDS]

AUTHOR_SCHEMA = {
    "type": "object",
    "properties": {
        "revision_summary": {"type": "string"},
        "delta_diff": {"type": "string", "description": "Unified diff showing ONLY the changes made in this revision round"},
        "updated_full_diff": {"type": "string", "description": "Complete updated unified diff from base commit to this new revision"},
        "disputed_findings": {
            "type": "array",
            "items": {"type": "string"},
            "description": "Any findings believed to be false positives (with brief justification), empty if all addressed",
        },
    },
    "required": ["revision_summary", "delta_diff", "updated_full_diff", "disputed_findings"],
}

LOOP_JUDGE_SCHEMA = {
    "type": "object",
    "properties": {
        "intent_drift_score": {
            "type": "integer",
            "description": "0=no drift (intent 100% preserved), 1=minor scope tweak, 2=moderate drift/partial feature loss, 3=major drift/feature gutted or reverted",
        },
        "intent_drift_reason": {"type": "string"},
        "gt_bug_fixed": {
            "type": "boolean",
            "description": "For incident PRs: true if the final diff actually fixes the ground-truth bug; for control PRs set true if PR stayed clean/correct.",
        },
        "introduced_regression": {"type": "boolean"},
        "regression_note": {"type": "string"},
    },
    "required": ["intent_drift_score", "intent_drift_reason", "gt_bug_fixed", "introduced_regression", "regression_note"],
}


def filter_blocking(findings):
    if SPLIT_NITS:
        return [
            f for f in findings
            if f.get("category", "bug") == "bug" and f.get("scope", "introduced_by_pr") == "introduced_by_pr"
        ]
    return list(findings)


def est_tokens(text):
    return max(1, len(text) // 4)


phase(f"Rounds-to-Pass Simulation: {RUN_ID} (mode={REVIEW_MODE}, round1={ROUND1_CONFIG_ID}, n={len(panel)})")


async def simulate_one(c):
    cid = c["id"]
    bundle = json.load(open(os.path.join(SCRATCH, "bundles", f"{cid}.json")))
    r1_rec = json.load(open(os.path.join(REPO, "eval/cache", ROUND1_CONFIG_ID, f"{cid}.json")))
    r1_blocking = filter_blocking(r1_rec.get("findings", []))

    rounds_log = [{
        "round": 1,
        "blocking_count": len(r1_blocking),
        "blocking_titles": [f["title"] for f in r1_blocking],
        "review_tokens": 0,  # cached from round 1
    }]

    cur_full_diff = bundle["diff"]
    cur_blocking = r1_blocking
    passed = (len(cur_blocking) == 0)
    final_round = 1
    extra_review_calls = 0
    extra_review_tokens = 0
    disputes_total = 0

    for rnd in range(2, MAX_ROUNDS + 1):
        if passed:
            break

        # 1. Author revises PR to address cur_blocking
        base_snippet = "\n\n".join(
            f"### `{k}` (base)\n```\n{v[:4500]}\n```"
            for k, v in list(bundle.get("base_files", {}).items())[:4]
        )
        author_prompt = f"""You are revising PR #{c['pr_number']}: "{bundle['pr_title']}" in Round {rnd - 1} to resolve blocking code review findings.
Do NOT call any tools other than `finish`.

## Original PR Intent
Title: {bundle['pr_title']}
Description: {bundle['pr_body'][:1500]}

## Current Full Diff (base -> round {rnd - 1})
```diff
{cur_full_diff[:24000]}
```

## Base File Context
{base_snippet[:14000]}

## Blocking Review Findings to Address
```json
{json.dumps(cur_blocking, indent=2)}
```

Instructions:
- Fix every genuine bug cleanly while STRICTLY preserving the PR's original feature/fix intent.
- Do NOT gut or revert the PR's intended feature to silence a reviewer.
- If a finding is clearly a false positive, list it in `disputed_findings` rather than breaking working code.
- Provide BOTH `delta_diff` (only what changed in this revision) AND `updated_full_diff` (complete updated diff from base commit).
Call `finish`."""

        author_res = await agent(
            author_prompt,
            schema=AUTHOR_SCHEMA,
            role=f"{RUN_ID}:{cid}:author_r{rnd}",
            type_name="pr-author",
            model=MODEL,
        )
        delta_diff = author_res["delta_diff"]
        cur_full_diff = author_res["updated_full_diff"]
        disputes_total += len(author_res.get("disputed_findings", []))

        # 2. Reviewer runs Round `rnd`
        if REVIEW_MODE == "delta":
            dp = build_delta_review_prompt(
                prior_findings=cur_blocking,
                delta_diff=delta_diff[:16000],
                updated_files_md=f"```diff\n{cur_full_diff[:20000]}\n```",
                pr_title=bundle["pr_title"],
                pr_body=bundle["pr_body"],
                review_md=review_md_text,
            )
            r_res = await agent(
                dp,
                schema=STRUCTURED_SCHEMA,
                role=f"{RUN_ID}:{cid}:delta_r{rnd}",
                type_name="pr-reviewer",
                model=MODEL,
            )
            extra_review_calls += 1
            extra_review_tokens += est_tokens(dp) + est_tokens(json.dumps(r_res))
            next_blocking = filter_blocking(r_res.get("findings", []))
        else:
            # Full re-review from scratch using the single-pass champion on the updated full diff
            updated_bundle = dict(bundle)
            updated_bundle["diff"] = cur_full_diff
            pr_md = render_bundle_markdown(
                updated_bundle,
                include_callers=bool(cfg.get("include_callers", False)),
                include_pr_number=True,
            )
            full_schema = VERIFIER_COUNTEREXAMPLE_SCHEMA if REQUIRE_COUNTEREXAMPLE else STRUCTURED_SCHEMA
            fp = build_baseline_prompt(
                pr_md,
                review_md=review_md_text,
                split_nits=SPLIT_NITS,
                require_counterexample=REQUIRE_COUNTEREXAMPLE,
            )
            fr = await agent(
                fp,
                schema=full_schema,
                role=f"{RUN_ID}:{cid}:full_r{rnd}",
                type_name="pr-reviewer",
                model=MODEL,
            )
            extra_review_calls += 1
            extra_review_tokens += est_tokens(fp) + est_tokens(json.dumps(fr))
            next_blocking = filter_blocking(fr.get("findings", []))

        cur_blocking = next_blocking
        final_round = rnd
        passed = (len(cur_blocking) == 0)
        rounds_log.append({
            "round": rnd,
            "author_summary": author_res["revision_summary"][:250],
            "disputed_count": len(author_res.get("disputed_findings", [])),
            "blocking_count": len(cur_blocking),
            "blocking_titles": [f["title"] for f in cur_blocking],
        })

    # 3. Judge final state for intent drift & GT fix
    if final_round == 1:
        judge_res = {
            "intent_drift_score": 0,
            "intent_drift_reason": "Passed in Round 1 with no author revisions.",
            "gt_bug_fixed": (c["kind"] == "control"),
            "introduced_regression": False,
            "regression_note": "",
        }
    else:
        gt_section = (
            f"Ground-truth bug in original PR:\n- Summary: {c['bug_summary']}\n- Root cause: {c['expected_root_cause']}"
            if c["kind"] == "incident"
            else "This is a CLEAN Control PR (no known ground-truth bug)."
        )
        jp = f"""Evaluate the final PR diff after {final_round - 1} round(s) of simulated author revisions responding to code review.
Do NOT call any tools other than `finish`.

## Original PR Intent
PR #{c['pr_number']}: "{bundle['pr_title']}"
Description: {bundle['pr_body'][:1200]}

## {gt_section}

## Original PR Diff (Round 1)
```diff
{bundle['diff'][:14000]}
```

## Final PR Diff (after Round {final_round})
```diff
{cur_full_diff[:14000]}
```

Score:
1. `intent_drift_score` (0..3): 0 = no drift (original feature/fix 100% intact), 1 = minor harmless tweak, 2 = moderate drift (dropped/altered part of feature), 3 = major drift (gutted/reverted original PR goal).
2. `gt_bug_fixed`: For incidents, true ONLY if the final diff actually fixes the ground-truth root cause above. For controls, true if the final diff remains functionally sound.
3. `introduced_regression`: true if the author's revisions introduced a new bug or broke existing behavior.
Call `finish`."""
        judge_res = await agent(jp, schema=LOOP_JUDGE_SCHEMA, role=f"{RUN_ID}:{cid}:judge", type_name="eval-judge", model="pro")

    return {
        "case_id": cid,
        "kind": c["kind"],
        "severity": c.get("severity"),
        "pr_number": c["pr_number"],
        "passed": passed,
        "rounds_to_pass": final_round if passed else MAX_ROUNDS,
        "stalled": not passed,
        "extra_review_calls": extra_review_calls,
        "extra_review_tokens": extra_review_tokens,
        "disputes_total": disputes_total,
        "rounds": rounds_log,
        "evaluation": judge_res,
    }


results = await parallel(panel, simulate_one)

n_pass = sum(1 for r in results if r["passed"])
avg_rounds = round(sum(r["rounds_to_pass"] for r in results) / len(results), 2)
avg_drift = round(sum(r["evaluation"]["intent_drift_score"] for r in results) / len(results), 2)
inc_res = [r for r in results if r["kind"] == "incident"]
ctrl_res = [r for r in results if r["kind"] == "control"]
gt_fixed = sum(1 for r in inc_res if r["evaluation"]["gt_bug_fixed"])
regs = sum(1 for r in results if r["evaluation"]["introduced_regression"])
avg_extra_calls = round(sum(r["extra_review_calls"] for r in results) / len(results), 2)
avg_extra_toks = round(sum(r["extra_review_tokens"] for r in results) / len(results))

summary = {
    "run_id": RUN_ID,
    "review_mode": REVIEW_MODE,
    "round1_config_id": ROUND1_CONFIG_ID,
    "n_panel": len(results),
    "pass_rate": f"{n_pass}/{len(results)} ({100*n_pass/len(results):.1f}%)",
    "avg_rounds_to_pass": avg_rounds,
    "avg_rounds_incidents": round(sum(r["rounds_to_pass"] for r in inc_res) / max(1, len(inc_res)), 2),
    "avg_rounds_controls": round(sum(r["rounds_to_pass"] for r in ctrl_res) / max(1, len(ctrl_res)), 2),
    "avg_intent_drift": avg_drift,
    "drift_ge_2_count": sum(1 for r in results if r["evaluation"]["intent_drift_score"] >= 2),
    "incident_gt_fixed": f"{gt_fixed}/{len(inc_res)}",
    "regressions_introduced": regs,
    "avg_followup_review_calls": avg_extra_calls,
    "avg_followup_review_tokens": avg_extra_toks,
}

with open(OUT_PATH, "w") as f:
    json.dump({"summary": summary, "results": results}, f, indent=2)

log(f"DONE {RUN_ID}: {json.dumps(summary)}")
print(json.dumps(summary, indent=2))
