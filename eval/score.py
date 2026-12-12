#!/usr/bin/env python3
"""Compute complete reproducible metrics and cost estimates across all cached eval configurations."""
import glob
import json
import os
import sys

REPO = "/Users/shayc/code/cboard"
CACHE_ROOT = os.path.join(REPO, "eval/cache")

# Published Gemini API reference rates (USD per 1M tokens) for transparent cost estimation:
# Gemini 2.5 Flash: $0.30 / 1M input, $2.50 / 1M output
# Gemini 2.5 Pro:   $1.25 / 1M input, $10.00 / 1M output
PRICING = {
    "flash_in": 0.30 / 1_000_000,
    "flash_out": 2.50 / 1_000_000,
    "pro_in": 1.25 / 1_000_000,
    "pro_out": 10.00 / 1_000_000,
}


def score_config(config_id):
    cdir = os.path.join(CACHE_ROOT, config_id)
    meta = json.load(open(os.path.join(cdir, "_config.json")))
    inc_j = json.load(open(os.path.join(cdir, "judge_incidents.json")))["results"]
    ctrl_j_path = os.path.join(cdir, "judge_controls.json")
    ctrl_j = json.load(open(ctrl_j_path))["results"] if os.path.exists(ctrl_j_path) else []

    by_sev = {s: {"blk": 0, "any": 0, "n": 0} for s in ("critical", "major", "minor")}
    by_era = {"2026": {"blk": 0, "n": 0, "crit_blk": 0, "crit_n": 0}, "pre_2026": {"blk": 0, "n": 0, "crit_blk": 0, "crit_n": 0}}
    missed_crit = []
    caught_crit = []

    for r in inc_j:
        s = r["severity"]
        era = "2026" if r["post_cutoff_2026"] else "pre_2026"
        by_sev[s]["n"] += 1
        by_era[era]["n"] += 1
        if s == "critical":
            by_era[era]["crit_n"] += 1
        if r["verdict"]["matched_blocking"]:
            by_sev[s]["blk"] += 1
            by_era[era]["blk"] += 1
            if s == "critical":
                by_era[era]["crit_blk"] += 1
                caught_crit.append((r["case_id"], r["pr_number"]))
        elif s == "critical":
            missed_crit.append((r["case_id"], r["pr_number"], r["verdict"]["matched_any"], r["verdict"]["reason"]))
        if r["verdict"]["matched_any"]:
            by_sev[s]["any"] += 1

    # Usage & cost across all 79 case files
    case_files = sorted(glob.glob(os.path.join(cdir, "INC-*.json")) + glob.glob(os.path.join(cdir, "CTRL-*.json")))
    tot_calls = 0
    f_in = f_out = p_in = p_out = 0
    for cf in case_files:
        u = json.load(open(cf)).get("usage", {})
        tot_calls += u.get("llm_calls", 0)
        f_in += u.get("est_input_tokens_flash", 0)
        f_out += u.get("est_output_tokens_flash", 0)
        p_in += u.get("est_input_tokens_pro", 0)
        p_out += u.get("est_output_tokens_pro", 0)
    n_cases = max(1, len(case_files))
    total_usd = (
        f_in * PRICING["flash_in"]
        + f_out * PRICING["flash_out"]
        + p_in * PRICING["pro_in"]
        + p_out * PRICING["pro_out"]
    )

    n_ctrl = max(1, len(ctrl_j))
    ctrl_tot = sum(x["total_findings"] for x in ctrl_j)
    ctrl_blk = sum(x["blocking_findings"] for x in ctrl_j)
    ctrl_clean_prs = sum(1 for x in ctrl_j if x["blocking_findings"] == 0)
    real_worth = sum(1 for x in ctrl_j for a in x["assessments"] if a["verdict"] == "real_worth_acting_on")
    minor_nit = sum(1 for x in ctrl_j for a in x["assessments"] if a["verdict"] == "minor_valid_nit")
    fp_noise = sum(1 for x in ctrl_j for a in x["assessments"] if a["verdict"] == "false_positive_or_noise")

    tot_inc_n = sum(v["n"] for v in by_sev.values())
    tot_inc_blk = sum(v["blk"] for v in by_sev.values())
    tot_inc_any = sum(v["any"] for v in by_sev.values())

    return {
        "config_id": config_id,
        "meta": meta,
        "recall_blocking": {
            "critical": (by_sev["critical"]["blk"], by_sev["critical"]["n"]),
            "major": (by_sev["major"]["blk"], by_sev["major"]["n"]),
            "minor": (by_sev["minor"]["blk"], by_sev["minor"]["n"]),
            "overall": (tot_inc_blk, tot_inc_n),
        },
        "recall_any": {
            "critical": (by_sev["critical"]["any"], by_sev["critical"]["n"]),
            "major": (by_sev["major"]["any"], by_sev["major"]["n"]),
            "minor": (by_sev["minor"]["any"], by_sev["minor"]["n"]),
            "overall": (tot_inc_any, tot_inc_n),
        },
        "era_breakdown": by_era,
        "controls": {
            "n_controls": len(ctrl_j),
            "total_findings_per_pr": round(ctrl_tot / n_ctrl, 2),
            "blocking_findings_per_pr": round(ctrl_blk / n_ctrl, 2),
            "clean_pass_rate": f"{ctrl_clean_prs}/{len(ctrl_j)} ({100*ctrl_clean_prs/n_ctrl:.1f}%)",
            "blocking_real_worth": real_worth,
            "blocking_minor_nit": minor_nit,
            "blocking_fp_noise": fp_noise,
            "share_real_worth_pct": round(100 * real_worth / max(1, ctrl_blk), 1) if ctrl_blk else None,
        },
        "cost": {
            "avg_calls_per_pr": round(tot_calls / n_cases, 2),
            "est_usd_per_pr": round(total_usd / n_cases, 5),
            "est_usd_full_79_run": round(total_usd, 4),
            "flash_tokens": (f_in, f_out),
            "pro_tokens": (p_in, p_out),
        },
        "missed_critical": missed_crit,
    }


if __name__ == "__main__":
    cfg_ids = sys.argv[1:]
    if not cfg_ids:
        cfg_ids = sorted(
            os.path.basename(os.path.dirname(p))
            for p in glob.glob(os.path.join(CACHE_ROOT, "*/judge_incidents.json"))
        )
    print(f"{'Config':26s} | {'Crit(Blk)':>10s} | {'Maj(Blk)':>9s} | {'Min(Blk/Any)':>12s} | {'All(Blk)':>9s} | {'Ctrl Blk/PR':>11s} | {'Ctrl Real%':>10s} | {'$/PR':>8s}")
    print("-" * 116)
    for cid in cfg_ids:
        s = score_config(cid)
        cb, cn = s["recall_blocking"]["critical"]
        mb, mn = s["recall_blocking"]["major"]
        mib, min_ = s["recall_blocking"]["minor"]
        mia, _ = s["recall_any"]["minor"]
        ob, on = s["recall_blocking"]["overall"]
        cblk = s["controls"]["blocking_findings_per_pr"]
        creal = f"{s['controls']['share_real_worth_pct']}%" if s["controls"]["share_real_worth_pct"] is not None else "N/A"
        usd = f"${s['cost']['est_usd_per_pr']:.4f}"
        print(
            f"{cid:26s} | {cb:2d}/{cn:<2d} ({100*cb/cn:4.1f}%) | {mb:2d}/{mn:<2d} ({100*mb/mn:4.1f}%) | "
            f"{mib:2d}/{mia:2d}/{min_:<2d}      | {ob:2d}/{on:<2d} ({100*ob/on:4.1f}%) | "
            f"{cblk:11.2f} | {creal:>10s} | {usd:>8s}"
        )
