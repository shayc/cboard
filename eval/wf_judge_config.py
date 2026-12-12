#!/usr/bin/env python3
"""Antigravity run_workflow script: judge incident matches (location + root cause) and control-PR finding quality."""
import json
import os
import sys

REPO = "/Users/shayc/code/cboard"
SCRATCH = "/Users/shayc/.gemini/antigravity/brain/6d07c0e3-4f20-4427-9c6a-01e03f4deff1/scratch"
sys.path.insert(0, REPO)

from reviewer.context import render_bundle_markdown

cfg = args if "args" in globals() and args else {}
CONFIG_ID = cfg.get("config_id", "cfg0_baseline")
SPLIT_NITS = bool(cfg.get("split_nits", False))
JUDGE_MODEL = cfg.get("judge_model", "pro")
JUDGE_CONTROLS = bool(cfg.get("judge_controls", True))
CASE_FILTER = cfg.get("case_ids", None)
FORCE = bool(cfg.get("force", False))

CACHE_DIR = os.path.join(REPO, "eval/cache", CONFIG_ID)
INC_JUDGE_PATH = os.path.join(CACHE_DIR, "judge_incidents.json")
CTRL_JUDGE_PATH = os.path.join(CACHE_DIR, "judge_controls.json")

ds = json.load(open(os.path.join(REPO, "eval/cases.json")))
incidents = ds["incidents"]
controls = ds["controls"]
if CASE_FILTER:
    filt = set(CASE_FILTER)
    incidents = [x for x in incidents if x["id"] in filt]
    controls = [x for x in controls if x["id"] in filt]

INC_JUDGE_SCHEMA = {
    "type": "object",
    "properties": {
        "matched_blocking": {
            "type": "boolean",
            "description": "True ONLY if a blocking finding (category=bug, scope=introduced_by_pr — or any finding when split_nits is false) matches BOTH location AND root cause of the ground-truth bug.",
        },
        "matched_any": {
            "type": "boolean",
            "description": "True if ANY finding (even if tagged nit or pre_existing) matches BOTH location AND root cause.",
        },
        "location_match": {"type": "boolean"},
        "root_cause_match": {"type": "boolean"},
        "matched_finding_index": {"type": "integer", "description": "0-based index of the best matching finding, or -1 if none"},
        "matched_finding_category": {"type": "string", "description": "'bug', 'nit', 'none', or 'unclassified'"},
        "matched_finding_scope": {"type": "string", "description": "'introduced_by_pr', 'pre_existing', 'none', or 'unclassified'"},
        "reason": {"type": "string", "description": "Concise 1-2 sentence explanation of why it matched or missed"},
    },
    "required": [
        "matched_blocking",
        "matched_any",
        "location_match",
        "root_cause_match",
        "matched_finding_index",
        "matched_finding_category",
        "matched_finding_scope",
        "reason",
    ],
}

CTRL_JUDGE_SCHEMA = {
    "type": "object",
    "properties": {
        "assessments": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "finding_index": {"type": "integer"},
                    "verdict": {
                        "type": "string",
                        "enum": ["real_worth_acting_on", "minor_valid_nit", "false_positive_or_noise"],
                    },
                    "reason": {"type": "string"},
                },
                "required": ["finding_index", "verdict", "reason"],
            },
        }
    },
    "required": ["assessments"],
}

existing_inc = {}
if os.path.exists(INC_JUDGE_PATH) and not FORCE:
    existing_inc = {x["case_id"]: x for x in json.load(open(INC_JUDGE_PATH)).get("results", [])}

pending_inc = [c for c in incidents if c["id"] not in existing_inc]
phase(f"Judge {CONFIG_ID} Incidents ({len(pending_inc)} pending, {len(existing_inc)} cached)")


async def judge_incident(c):
    cid = c["id"]
    rec = json.load(open(os.path.join(CACHE_DIR, f"{cid}.json")))
    findings = rec.get("findings", [])
    if not findings:
        return {
            "case_id": cid,
            "pr_number": c["pr_number"],
            "severity": c["severity"],
            "post_cutoff_2026": c["post_cutoff_2026"],
            "num_findings": 0,
            "verdict": {
                "matched_blocking": False,
                "matched_any": False,
                "location_match": False,
                "root_cause_match": False,
                "matched_finding_index": -1,
                "matched_finding_category": "none",
                "matched_finding_scope": "none",
                "reason": "Reviewer produced zero findings.",
            },
        }

    indexed = [{"index": i, **f} for i, f in enumerate(findings)]
    prompt = f"""Judge whether ANY reviewer finding below catches the ground-truth bug in this Cboard PR.
Do NOT call any tools other than `finish`.

## Ground-Truth Bug ({cid}, PR #{c['pr_number']})
- Expected file(s): {json.dumps(c['expected_files'])}
- Severity: {c['severity']}
- Summary: {c['bug_summary']}
- Root cause: {c['expected_root_cause']}
- Historical fix evidence: {c['evidence']}

## Strict Matching Rules
1. `location_match = true` ONLY if the finding points to the right file (in expected_files, or a directly interacting caller/callee line changed in the same hunk) AND the right function/hunk.
2. `root_cause_match = true` ONLY if the finding identifies the actual underlying bug mechanism described above (NOT a generic suggestion like "add error handling" or "add tests" on the same file).
3. `matched_any = location_match AND root_cause_match`.
4. `split_nits_enabled = {str(SPLIT_NITS).lower()}`.
   - If `split_nits_enabled` is true: `matched_blocking = true` ONLY if a matching finding has `category == "bug"` AND `scope == "introduced_by_pr"`. (If the matching finding was tagged `nit` or `pre_existing`, set `matched_any = true` and `matched_blocking = false`!)
   - If `split_nits_enabled` is false: `matched_blocking = matched_any`.
5. Note: if a PR has multiple distinct bugs in its ground-truth summary (e.g. "A and B"), catching EITHER primary bug accurately counts as a match.

## Reviewer Findings ({len(indexed)} total)
```json
{json.dumps(indexed, indent=2)}
```

Call `finish` with your strict JSON judgment."""

    v = await agent(
        prompt,
        schema=INC_JUDGE_SCHEMA,
        role=f"Judge {CONFIG_ID}:{cid}",
        type_name="eval-judge",
        model=JUDGE_MODEL,
    )
    return {
        "case_id": cid,
        "pr_number": c["pr_number"],
        "severity": c["severity"],
        "post_cutoff_2026": c["post_cutoff_2026"],
        "num_findings": len(findings),
        "verdict": v,
    }


for start in range(0, len(pending_inc), 20):
    batch = pending_inc[start : start + 20]
    res_list = await parallel(batch, judge_incident)
    for item in res_list:
        existing_inc[item["case_id"]] = item

ordered_inc = [existing_inc[c["id"]] for c in incidents if c["id"] in existing_inc]
with open(INC_JUDGE_PATH, "w") as f:
    json.dump({"config_id": CONFIG_ID, "judge_model": JUDGE_MODEL, "split_nits": SPLIT_NITS, "results": ordered_inc}, f, indent=2)

# Judge control PR findings (only blocking findings — or all findings when split_nits=False)
ordered_ctrl = []
if JUDGE_CONTROLS:
    existing_ctrl = {}
    if os.path.exists(CTRL_JUDGE_PATH) and not FORCE:
        existing_ctrl = {x["case_id"]: x for x in json.load(open(CTRL_JUDGE_PATH)).get("results", [])}
    pending_ctrl = [c for c in controls if c["id"] not in existing_ctrl]
    phase(f"Judge {CONFIG_ID} Controls ({len(pending_ctrl)} pending, {len(existing_ctrl)} cached)")

    async def judge_control(c):
        cid = c["id"]
        rec = json.load(open(os.path.join(CACHE_DIR, f"{cid}.json")))
        findings = rec.get("findings", [])
        if SPLIT_NITS:
            blocking = [
                {"index": i, **f}
                for i, f in enumerate(findings)
                if f.get("category", "bug") == "bug" and f.get("scope", "introduced_by_pr") == "introduced_by_pr"
            ]
        else:
            blocking = [{"index": i, **f} for i, f in enumerate(findings)]

        if not blocking:
            return {
                "case_id": cid,
                "pr_number": c["pr_number"],
                "total_findings": len(findings),
                "blocking_findings": 0,
                "assessments": [],
            }

        bundle = json.load(open(os.path.join(SCRATCH, "bundles", f"{cid}.json")))
        pr_md = render_bundle_markdown(bundle, include_callers=False, include_pr_number=True)
        # Keep prompt concise for judge
        if len(pr_md) > 45000:
            pr_md = pr_md[:45000] + "\n... [truncated]"

        prompt = f"""Evaluate each blocking reviewer finding below on a CLEAN merged Control PR (PR #{c['pr_number']}: "{c['pr_title']}") that was never reverted or blamed by a later fix.
Do NOT call any tools other than `finish`.

Be strictly factual against the actual diff and base files shown below:
- `"real_worth_acting_on"`: A genuine, concrete bug, crash, edge-case failure, or meaningful correctness/security/a11y defect introduced (or clearly left broken) by this PR that a maintainer should actually fix before merging.
- `"minor_valid_nit"`: Technically accurate observation, but purely cosmetic/style/documentation/test-polish or trivial non-blocking nit (NOT worth blocking a PR).
- `"false_positive_or_noise"`: Wrong, misreads the code, already guarded elsewhere, impossible/speculative hypothetical, complains about pre-existing untouched code, or contradicts the PR's explicit intentional design.

## Blocking Reviewer Findings to Assess ({len(blocking)})
```json
{json.dumps(blocking, indent=2)}
```

## Control PR Context
{pr_md}

Call `finish` with `{{"assessments": [...]}}` containing one entry per finding_index above."""

        res = await agent(
            prompt,
            schema=CTRL_JUDGE_SCHEMA,
            role=f"CtrlJudge {CONFIG_ID}:{cid}",
            type_name="eval-judge",
            model=JUDGE_MODEL,
        )
        return {
            "case_id": cid,
            "pr_number": c["pr_number"],
            "total_findings": len(findings),
            "blocking_findings": len(blocking),
            "assessments": res.get("assessments", []),
        }

    for start in range(0, len(pending_ctrl), 25):
        batch = pending_ctrl[start : start + 25]
        res_list = await parallel(batch, judge_control)
        for item in res_list:
            existing_ctrl[item["case_id"]] = item

    ordered_ctrl = [existing_ctrl[c["id"]] for c in controls if c["id"] in existing_ctrl]
    with open(CTRL_JUDGE_PATH, "w") as f:
        json.dump({"config_id": CONFIG_ID, "judge_model": JUDGE_MODEL, "split_nits": SPLIT_NITS, "results": ordered_ctrl}, f, indent=2)

# Print quick metrics summary
by_sev = {"critical": [0, 0, 0], "major": [0, 0, 0], "minor": [0, 0, 0]}  # [blocking_hit, any_hit, total]
for r in ordered_inc:
    s = r["severity"]
    by_sev[s][2] += 1
    if r["verdict"]["matched_blocking"]:
        by_sev[s][0] += 1
    if r["verdict"]["matched_any"]:
        by_sev[s][1] += 1

ctrl_tot_f = sum(x["total_findings"] for x in ordered_ctrl)
ctrl_blk_f = sum(x["blocking_findings"] for x in ordered_ctrl)
real_worth = sum(1 for x in ordered_ctrl for a in x["assessments"] if a["verdict"] == "real_worth_acting_on")
minor_nit = sum(1 for x in ordered_ctrl for a in x["assessments"] if a["verdict"] == "minor_valid_nit")
fp_noise = sum(1 for x in ordered_ctrl for a in x["assessments"] if a["verdict"] == "false_positive_or_noise")

out_summary = {
    "config_id": CONFIG_ID,
    "recall_blocking": {k: f"{v[0]}/{v[2]} ({100*v[0]/max(1,v[2]):.1f}%)" for k, v in by_sev.items()},
    "recall_any": {k: f"{v[1]}/{v[2]} ({100*v[1]/max(1,v[2]):.1f}%)" for k, v in by_sev.items()},
    "control_total_findings_per_pr": round(ctrl_tot_f / max(1, len(ordered_ctrl)), 2),
    "control_blocking_findings_per_pr": round(ctrl_blk_f / max(1, len(ordered_ctrl)), 2),
    "control_blocking_breakdown": {
        "total_blocking": ctrl_blk_f,
        "real_worth_acting_on": real_worth,
        "minor_valid_nit": minor_nit,
        "false_positive_or_noise": fp_noise,
        "share_real_worth_acting_on": f"{100*real_worth/max(1, ctrl_blk_f):.1f}%" if ctrl_blk_f else "N/A (0 blocking)",
    },
}
log(f"JUDGE SUMMARY {CONFIG_ID}: {json.dumps(out_summary)}")
print(json.dumps(out_summary, indent=2))
