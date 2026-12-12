#!/usr/bin/env python3
"""Antigravity run_workflow script: execute any reviewer configuration across eval/cases.json with per-case caching."""
import hashlib
import json
import os
import re
import sys

REPO = "/Users/shayc/code/cboard"
SCRATCH = "/Users/shayc/.gemini/antigravity/brain/6d07c0e3-4f20-4427-9c6a-01e03f4deff1/scratch"
sys.path.insert(0, REPO)

from reviewer.context import render_bundle_markdown, has_signature_or_msg_deletion
from reviewer.prompts import (
    BASELINE_SCHEMA,
    BASELINE_COUNTEREXAMPLE_SCHEMA,
    STRUCTURED_SCHEMA,
    VERIFIER_COUNTEREXAMPLE_SCHEMA,
    POSTHOC_CLASSIFY_SCHEMA,
    POSTHOC_VERIFY_TRIAGE_SCHEMA,
    SKEPTIC_SCHEMA,
    LENS_INSTRUCTIONS,
    build_baseline_prompt,
    build_lens_prompt,
    build_verifier_prompt,
    build_sibling_hunter_prompt,
    build_posthoc_classify_prompt,
    build_posthoc_verify_triage_prompt,
    build_skeptic_prompt,
)

# High-risk core AAC files (for optional selective model escalation)
HIGH_RISK_PATTERNS = (
    "src/providers/SpeechProvider/",
    "src/components/Board/Board.actions.js",
    "src/components/Board/Board.reducer.js",
    "src/components/Board/Board.container.js",
    "src/components/FixedGrid/",
    "src/cordova-util.js",
    "src/history.js",
    "sw-precache-config.js",
    "src/api/api.js",
    "src/appInsights.js",
    "src/constants.js",
    "src/reducers.js",
    "src/components/Account/Login/Login.actions.js",
    "src/components/App/App.container.js",
)

cfg = args if "args" in globals() and args else {}
CONFIG_ID = cfg.get("config_id", "cfg0_baseline")
MODE = cfg.get("mode", "baseline")  # "baseline" | "lenses_verifier"
SPLIT_NITS = bool(cfg.get("split_nits", False))
POSTHOC_SPLIT_NITS = bool(cfg.get("posthoc_split_nits", False))
POSTHOC_VERIFY_TRIAGE = bool(cfg.get("posthoc_verify_triage", False))
SKEPTIC_PASS = bool(cfg.get("skeptic_pass", False))
SEED_FROM_CONFIG = cfg.get("seed_from_config", None)
RECLASSIFY_SEED = bool(cfg.get("reclassify_seed", False))
SIBLING_HUNT = bool(cfg.get("sibling_hunt", False))
USE_REVIEW_MD = bool(cfg.get("use_review_md", False))
INCLUDE_CALLERS = cfg.get("include_callers", False)  # False | True | "targeted"
REQUIRE_COUNTEREXAMPLE = bool(cfg.get("require_counterexample", False))
MODEL = cfg.get("model", "flash")
ESCALATE_RISK_MODEL = cfg.get("escalate_risk_model", None)  # e.g. "pro"
ACTIVE_RISK_PATTERNS = tuple(cfg.get("high_risk_patterns", HIGH_RISK_PATTERNS))
ANONYMIZE = bool(cfg.get("anonymize", False))
CASE_FILTER = cfg.get("case_ids", None)  # optional list of case IDs
BATCH_SIZE = int(cfg.get("batch_size", 20))
FORCE = bool(cfg.get("force", False))

CACHE_DIR = os.path.join(REPO, "eval/cache", CONFIG_ID)
os.makedirs(CACHE_DIR, exist_ok=True)

review_md_text = None
if USE_REVIEW_MD:
    rm_path = os.path.join(REPO, "REVIEW.md")
    review_md_text = open(rm_path).read()

ds = json.load(open(os.path.join(REPO, "eval/cases.json")))
all_cases = ds["incidents"] + ds["controls"]
if CASE_FILTER:
    filt = set(CASE_FILTER)
    all_cases = [c for c in all_cases if c["id"] in filt]


def anonymize_text(text):
    """Strip Cboard identifiers/PR references for contamination ablation while preserving code semantics."""
    replacements = [
        (r"\bcboard-org/cboard\b", "aac-org/symtalk"),
        (r"\bCboard\b", "SymTalk"),
        (r"\bcboard\b", "symtalk"),
        (r"\bCBOARD\b", "SYMTALK"),
        (r"\bsupport@cboard\.io\b", "default@symtalk.example"),
        (r"\bcboard\.io\b", "symtalk.example"),
        (r"\bCommunicator\b", "BoardGroup"),
        (r"\bcommunicator\b", "boardGroup"),
        (r"#\d{3,4}\b", "#NNN"),
    ]
    out = text
    for pat, rep in replacements:
        out = re.sub(pat, rep, out)
    return out


def is_high_risk(bundle):
    files = bundle.get("prod_files") or []
    return any(any(p in f for p in ACTIVE_RISK_PATTERNS) for f in files)


def load_bundle(case_id):
    return json.load(open(os.path.join(SCRATCH, "bundles", f"{case_id}.json")))


def est_tokens(text):
    return max(1, len(text) // 4)


# Record config metadata for full reproducibility
config_meta = {
    "config_id": CONFIG_ID,
    "mode": MODE,
    "split_nits": SPLIT_NITS,
    "posthoc_split_nits": POSTHOC_SPLIT_NITS,
    "posthoc_verify_triage": POSTHOC_VERIFY_TRIAGE,
    "skeptic_pass": SKEPTIC_PASS,
    "seed_from_config": SEED_FROM_CONFIG,
    "sibling_hunt": SIBLING_HUNT,
    "use_review_md": USE_REVIEW_MD,
    "review_md_sha256": hashlib.sha256(review_md_text.encode()).hexdigest()[:16] if review_md_text else None,
    "include_callers": INCLUDE_CALLERS,
    "require_counterexample": REQUIRE_COUNTEREXAMPLE,
    "model": MODEL,
    "escalate_risk_model": ESCALATE_RISK_MODEL,
    "anonymize": ANONYMIZE,
    "total_cases": len(all_cases),
}
with open(os.path.join(CACHE_DIR, "_config.json"), "w") as f:
    json.dump(config_meta, f, indent=2)

pending = []
cached_count = 0
for c in all_cases:
    cpath = os.path.join(CACHE_DIR, f"{c['id']}.json")
    if os.path.exists(cpath) and not FORCE:
        cached_count += 1
    else:
        pending.append(c)

phase(f"Run {CONFIG_ID} ({len(pending)} pending, {cached_count} cached)")
log(f"Config: {json.dumps(config_meta)}")


async def review_one_case(c):
    cid = c["id"]
    bundle = load_bundle(cid)
    use_callers_here = (
        has_signature_or_msg_deletion(bundle) if INCLUDE_CALLERS == "targeted" else bool(INCLUDE_CALLERS)
    )
    pr_md = render_bundle_markdown(
        bundle,
        include_callers=use_callers_here,
        include_pr_number=not ANONYMIZE,
    )
    if ANONYMIZE:
        pr_md = anonymize_text(pr_md)

    high_risk = is_high_risk(bundle)
    verifier_model = ESCALATE_RISK_MODEL if (ESCALATE_RISK_MODEL and high_risk) else MODEL
    finder_model = MODEL
    schema = (
        (VERIFIER_COUNTEREXAMPLE_SCHEMA if SPLIT_NITS else BASELINE_COUNTEREXAMPLE_SCHEMA)
        if REQUIRE_COUNTEREXAMPLE
        else (STRUCTURED_SCHEMA if SPLIT_NITS else BASELINE_SCHEMA)
    )
    finder_schema = STRUCTURED_SCHEMA if SPLIT_NITS else BASELINE_SCHEMA

    usage = {
        "llm_calls": 0,
        "est_input_tokens_flash": 0,
        "est_output_tokens_flash": 0,
        "est_input_tokens_pro": 0,
        "est_output_tokens_pro": 0,
        "high_risk_escalated": bool(ESCALATE_RISK_MODEL and high_risk),
    }

    def track(mdl, prompt_str, result_obj):
        usage["llm_calls"] += 1
        inp = est_tokens(prompt_str)
        outp = est_tokens(json.dumps(result_obj))
        if mdl == "pro":
            usage["est_input_tokens_pro"] += inp
            usage["est_output_tokens_pro"] += outp
        else:
            usage["est_input_tokens_flash"] += inp
            usage["est_output_tokens_flash"] += outp

    trace = {}

    if SEED_FROM_CONFIG:
        seed_rec = json.load(open(os.path.join(REPO, "eval/cache", SEED_FROM_CONFIG, f"{cid}.json")))
        final_findings = [dict(f) for f in seed_rec.get("findings", [])]
        if RECLASSIFY_SEED:
            for f in final_findings:
                f.pop("category", None)
                f.pop("scope", None)
                f.pop("_triage_reason", None)
            # Recompute exact Step 1 discovery usage so Step 2 triage is not double-counted
            s1_prompt = build_baseline_prompt(
                pr_md,
                review_md=review_md_text,
                split_nits=SPLIT_NITS,
                require_counterexample=REQUIRE_COUNTEREXAMPLE,
            )
            s1_model = ESCALATE_RISK_MODEL if (ESCALATE_RISK_MODEL and high_risk) else finder_model
            track(s1_model, s1_prompt, {"findings": final_findings})
        else:
            for k in ("llm_calls", "est_input_tokens_flash", "est_output_tokens_flash", "est_input_tokens_pro", "est_output_tokens_pro"):
                usage[k] += seed_rec.get("usage", {}).get(k, 0)
            usage["high_risk_escalated"] = bool(seed_rec.get("usage", {}).get("high_risk_escalated", False))
        trace["seeded_from"] = SEED_FROM_CONFIG
    elif MODE == "baseline":
        active_model = ESCALATE_RISK_MODEL if (ESCALATE_RISK_MODEL and high_risk) else finder_model
        prompt = build_baseline_prompt(
            pr_md,
            review_md=review_md_text,
            split_nits=SPLIT_NITS,
            require_counterexample=REQUIRE_COUNTEREXAMPLE,
        )
        res = await agent(
            prompt,
            schema=schema,
            role=f"{CONFIG_ID}:{cid}",
            type_name="pr-reviewer",
            model=active_model,
        )
        track(active_model, prompt, res)
        final_findings = list(res.get("findings", []))

        if SIBLING_HUNT:
            confirmed_bugs = [
                f for f in final_findings
                if f.get("category", "bug") == "bug" and f.get("scope", "introduced_by_pr") == "introduced_by_pr"
            ]
            if confirmed_bugs:
                sp = build_sibling_hunter_prompt(
                    pr_md,
                    confirmed_bugs,
                    review_md=review_md_text,
                    split_nits=SPLIT_NITS,
                )
                sres = await agent(
                    sp,
                    schema=schema,
                    role=f"{CONFIG_ID}:{cid}:sibling",
                    type_name="pr-reviewer",
                    model=active_model,
                )
                track(active_model, sp, sres)
                sib_cands = sres.get("findings", [])
                trace["sibling_candidate_count"] = len(sib_cands)
                if sib_cands:
                    svp = build_verifier_prompt(
                        pr_md,
                        sib_cands,
                        review_md=review_md_text,
                        split_nits=SPLIT_NITS,
                        require_counterexample=REQUIRE_COUNTEREXAMPLE,
                    )
                    svres = await agent(
                        svp,
                        schema=schema,
                        role=f"{CONFIG_ID}:{cid}:sib_verify",
                        type_name="pr-reviewer",
                        model=active_model,
                    )
                    track(active_model, svp, svres)
                    sib_verified = svres.get("findings", [])
                    for sf in sib_verified:
                        sf["_source"] = "sibling_hunt"
                    trace["sibling_verified_count"] = len(sib_verified)
                    final_findings.extend(sib_verified)
    else:
        # Step 1: Parallel 3-lens finders
        lenses = list(LENS_INSTRUCTIONS.keys())

        async def run_lens(lens_name):
            p = build_lens_prompt(lens_name, pr_md, review_md=review_md_text, split_nits=SPLIT_NITS)
            r = await agent(
                p,
                schema=finder_schema,
                role=f"{CONFIG_ID}:{cid}:{lens_name[:8]}",
                type_name="pr-reviewer",
                model=finder_model,
            )
            track(finder_model, p, r)
            items = r.get("findings", [])
            for it in items:
                it["_lens"] = lens_name
            return items

        lens_results = await parallel(lenses, run_lens)
        candidates = [item for sub in lens_results for item in sub]
        trace["raw_candidate_count"] = len(candidates)

        # Step 2: Verifier keeps findings only on agreement
        if not candidates:
            verified_findings = []
        else:
            vp = build_verifier_prompt(
                pr_md,
                candidates,
                review_md=review_md_text,
                split_nits=SPLIT_NITS,
                require_counterexample=REQUIRE_COUNTEREXAMPLE,
            )
            vres = await agent(
                vp,
                schema=schema,
                role=f"{CONFIG_ID}:{cid}:verify",
                type_name="pr-reviewer",
                model=verifier_model,
            )
            track(verifier_model, vp, vres)
            verified_findings = vres.get("findings", [])

        trace["post_verifier_count"] = len(verified_findings)
        final_findings = list(verified_findings)

        # Step 3 (optional): Sibling hunt across the whole PR if >=1 confirmed bug
        if SIBLING_HUNT:
            confirmed_bugs = [
                f for f in verified_findings
                if f.get("category", "bug") == "bug" and f.get("scope", "introduced_by_pr") == "introduced_by_pr"
            ]
            if confirmed_bugs:
                sp = build_sibling_hunter_prompt(
                    pr_md,
                    confirmed_bugs,
                    review_md=review_md_text,
                    split_nits=SPLIT_NITS,
                )
                sres = await agent(
                    sp,
                    schema=finder_schema,
                    role=f"{CONFIG_ID}:{cid}:sibling",
                    type_name="pr-reviewer",
                    model=finder_model,
                )
                track(finder_model, sp, sres)
                sib_cands = sres.get("findings", [])
                trace["sibling_candidate_count"] = len(sib_cands)
                if sib_cands:
                    # Verify sibling candidates before keeping!
                    svp = build_verifier_prompt(
                        pr_md,
                        sib_cands,
                        review_md=review_md_text,
                        split_nits=SPLIT_NITS,
                        require_counterexample=REQUIRE_COUNTEREXAMPLE,
                    )
                    svres = await agent(
                        svp,
                        schema=schema,
                        role=f"{CONFIG_ID}:{cid}:sib_verify",
                        type_name="pr-reviewer",
                        model=verifier_model,
                    )
                    track(verifier_model, svp, svres)
                    sib_verified = svres.get("findings", [])
                    for sf in sib_verified:
                        sf["_source"] = "sibling_hunt"
                    trace["sibling_verified_count"] = len(sib_verified)
                    final_findings.extend(sib_verified)

    # Optional decoupled sibling hunt when seeded
    if SEED_FROM_CONFIG and SIBLING_HUNT:
        active_model = ESCALATE_RISK_MODEL if (ESCALATE_RISK_MODEL and high_risk) else finder_model
        confirmed_bugs = [
            f for f in final_findings
            if f.get("category", "bug") == "bug" and f.get("scope", "introduced_by_pr") == "introduced_by_pr"
        ]
        if confirmed_bugs:
            sp = build_sibling_hunter_prompt(
                pr_md,
                confirmed_bugs,
                review_md=review_md_text,
                split_nits=SPLIT_NITS,
            )
            sres = await agent(
                sp,
                schema=schema,
                role=f"{CONFIG_ID}:{cid}:sibling",
                type_name="pr-reviewer",
                model=active_model,
            )
            track(active_model, sp, sres)
            sib_cands = sres.get("findings", [])
            trace["sibling_candidate_count"] = len(sib_cands)
            if sib_cands:
                svp = build_verifier_prompt(
                    pr_md,
                    sib_cands,
                    review_md=review_md_text,
                    split_nits=SPLIT_NITS,
                    require_counterexample=REQUIRE_COUNTEREXAMPLE,
                )
                svres = await agent(
                    svp,
                    schema=schema,
                    role=f"{CONFIG_ID}:{cid}:sib_verify",
                    type_name="pr-reviewer",
                    model=active_model,
                )
                track(active_model, svp, svres)
                sib_verified = svres.get("findings", [])
                for sf in sib_verified:
                    sf["_source"] = "sibling_hunt"
                trace["sibling_verified_count"] = len(sib_verified)
                final_findings.extend(sib_verified)

    # Optional decoupled post-hoc counterexample verifier + nit/pre-existing triage
    if POSTHOC_VERIFY_TRIAGE and final_findings:
        vp = build_posthoc_verify_triage_prompt(pr_md, final_findings, review_md=review_md_text)
        vres = await agent(
            vp,
            schema=POSTHOC_VERIFY_TRIAGE_SCHEMA,
            role=f"{CONFIG_ID}:{cid}:vtriage",
            type_name="pr-reviewer",
            model=MODEL,
        )
        track(MODEL, vp, vres)
        by_idx = {d["finding_index"]: d for d in vres.get("decisions", [])}
        kept = []
        dropped = 0
        for i, f in enumerate(final_findings):
            dec = by_idx.get(i)
            if dec and not dec.get("keep", True):
                dropped += 1
                continue
            if dec:
                f["category"] = dec["category"]
                f["scope"] = dec["scope"]
                f["failure_trace"] = dec["failure_trace"]
                f["_triage_reason"] = dec["reason"]
            else:
                f.setdefault("category", "bug")
                f.setdefault("scope", "introduced_by_pr")
            kept.append(f)
        trace["posthoc_dropped_fps"] = dropped
        final_findings = kept
    # Optional decoupled post-hoc nit & pre-existing classifier (never suppresses discovery!)
    elif POSTHOC_SPLIT_NITS and final_findings:
        unclassified_indices = [
            i for i, f in enumerate(final_findings) if "category" not in f or "scope" not in f
        ]
        if unclassified_indices:
            to_classify = [final_findings[i] for i in unclassified_indices]
            cp = build_posthoc_classify_prompt(pr_md, to_classify)
            cres = await agent(
                cp,
                schema=POSTHOC_CLASSIFY_SCHEMA,
                role=f"{CONFIG_ID}:{cid}:triage",
                type_name="pr-reviewer",
                model=MODEL,
            )
            track(MODEL, cp, cres)
            by_idx = {c["finding_index"]: c for c in cres.get("classifications", [])}
            for local_i, orig_i in enumerate(unclassified_indices):
                cls = by_idx.get(local_i)
                if cls:
                    final_findings[orig_i]["category"] = cls["category"]
                    final_findings[orig_i]["scope"] = cls["scope"]
                    final_findings[orig_i]["_triage_reason"] = cls["reason"]
                else:
                    final_findings[orig_i].setdefault("category", "bug")
                    final_findings[orig_i].setdefault("scope", "introduced_by_pr")

    # Optional Stage 3 adversarial skeptic pass on blocking bugs
    if SKEPTIC_PASS and final_findings:
        blk_indices = [
            i for i, f in enumerate(final_findings)
            if f.get("category", "bug") == "bug" and f.get("scope", "introduced_by_pr") == "introduced_by_pr"
        ]
        if blk_indices:
            blk_list = [final_findings[i] for i in blk_indices]
            skp = build_skeptic_prompt(pr_md, blk_list)
            skres = await agent(
                skp,
                schema=SKEPTIC_SCHEMA,
                role=f"{CONFIG_ID}:{cid}:skeptic",
                type_name="pr-reviewer",
                model=MODEL,
            )
            track(MODEL, skp, skres)
            disproved_local = {v["finding_index"] for v in skres.get("verdicts", []) if v.get("disproved")}
            drop_orig = {blk_indices[li] for li in disproved_local if li < len(blk_indices)}
            trace["skeptic_dropped"] = len(drop_orig)
            final_findings = [f for i, f in enumerate(final_findings) if i not in drop_orig]

    record = {
        "case_id": cid,
        "pr_number": c["pr_number"],
        "kind": c["kind"],
        "severity": c.get("severity"),
        "config_id": CONFIG_ID,
        "findings": final_findings,
        "usage": usage,
        "trace": trace,
    }
    with open(os.path.join(CACHE_DIR, f"{cid}.json"), "w") as f:
        json.dump(record, f, indent=2)
    return cid, len(final_findings), usage["llm_calls"]


for start in range(0, len(pending), BATCH_SIZE):
    batch = pending[start : start + BATCH_SIZE]
    log(f"Running batch {start + 1}..{start + len(batch)} of {len(pending)}")
    batch_res = await parallel(batch, review_one_case)
    tot_f = sum(x[1] for x in batch_res)
    tot_calls = sum(x[2] for x in batch_res)
    log(f"  Batch complete: {len(batch)} cases, {tot_f} total findings, {tot_calls} LLM calls")

# Summarize from all cached files
all_records = []
for c in all_cases:
    p = os.path.join(CACHE_DIR, f"{c['id']}.json")
    if os.path.exists(p):
        all_records.append(json.load(open(p)))

inc_recs = [r for r in all_records if r["kind"] == "incident"]
ctrl_recs = [r for r in all_records if r["kind"] == "control"]

def blocking_count(r):
    if SPLIT_NITS or POSTHOC_SPLIT_NITS or POSTHOC_VERIFY_TRIAGE:
        return sum(
            1 for f in r["findings"]
            if f.get("category", "bug") == "bug" and f.get("scope", "introduced_by_pr") == "introduced_by_pr"
        )
    return len(r["findings"])

summary = {
    "config_id": CONFIG_ID,
    "completed_cases": len(all_records),
    "incidents_with_findings": sum(1 for r in inc_recs if blocking_count(r) > 0),
    "avg_findings_per_incident": round(sum(len(r["findings"]) for r in inc_recs) / max(1, len(inc_recs)), 2),
    "avg_total_findings_per_control": round(sum(len(r["findings"]) for r in ctrl_recs) / max(1, len(ctrl_recs)), 2),
    "avg_blocking_findings_per_control": round(sum(blocking_count(r) for r in ctrl_recs) / max(1, len(ctrl_recs)), 2),
    "total_llm_calls": sum(r["usage"]["llm_calls"] for r in all_records),
}
log(f"DONE {CONFIG_ID}: {json.dumps(summary)}")
print(json.dumps(summary, indent=2))
