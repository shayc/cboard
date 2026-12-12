#!/usr/bin/env python3
"""Standalone, leak-free PR reviewer CLI for cboard-org/cboard.

Usage examples:
  # Review a local branch / commit range (requires GEMINI_API_KEY, ANTHROPIC_API_KEY, or OPENAI_API_KEY)
  python3 reviewer/review_pr.py --base origin/master --head HEAD --title "Fix TTS voices"

  # Review a GitHub PR read-only (fetches metadata via `gh`, NEVER posts comments)
  python3 reviewer/review_pr.py --pr 2246 --dry-run

  # Round 2+ delta-only follow-up review (after author pushes fixes)
  python3 reviewer/review_pr.py --base <base> --head <new_head> --delta-from prior_review.json --prev-head <old_head>

Zero third-party Python dependencies (Python 3.9+ stdlib only).
"""
import argparse
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(SCRIPT_DIR)
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from reviewer.context import build_pr_bundle, render_bundle_markdown, _git
from reviewer.prompts import (
    BASELINE_SCHEMA,
    BASELINE_COUNTEREXAMPLE_SCHEMA,
    POSTHOC_CLASSIFY_SCHEMA,
    POSTHOC_VERIFY_TRIAGE_SCHEMA,
    STRUCTURED_SCHEMA,
    build_baseline_prompt,
    build_delta_review_prompt,
    build_posthoc_classify_prompt,
    build_posthoc_verify_triage_prompt,
)

DEFAULT_MODELS = {
    "gemini": "gemini-2.5-flash",
    "anthropic": "claude-sonnet-4-20250514",
    "openai": "gpt-4.1-mini",
}


def load_config(config_path):
    if config_path and os.path.exists(config_path):
        with open(config_path, "r", encoding="utf-8") as f:
            return json.load(f)
    return {
        "mode": "baseline",
        "use_review_md": True,
        "posthoc_split_nits": True,
        "include_callers": False,
        "require_counterexample": False,
        "delta_review_after_round_1": True,
        "default_provider": "gemini",
        "default_model": DEFAULT_MODELS["gemini"],
    }


def _http_post_json(url, payload, headers, timeout=180):
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")[:1000]
        raise RuntimeError(f"HTTP {exc.code} from {url}: {err_body}") from exc


def _extract_json_text(text):
    text = text.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    return json.loads(text)


def call_llm(provider, model, prompt, schema):
    """Call Gemini, Anthropic, or OpenAI REST API and return parsed JSON matching `schema`."""
    if provider == "gemini":
        api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        if not api_key:
            raise RuntimeError("Set GEMINI_API_KEY (or pass --provider anthropic|openai or --dry-run).")
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
            f"?key={api_key}"
        )
        payload = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": 0.1,
                "responseMimeType": "application/json",
                "responseSchema": schema,
            },
        }
        resp = _http_post_json(url, payload, {"Content-Type": "application/json"})
        text = resp["candidates"][0]["content"]["parts"][0]["text"]
        return json.loads(text)

    if provider == "anthropic":
        api_key = os.environ.get("ANTHROPIC_API_KEY")
        if not api_key:
            raise RuntimeError("Set ANTHROPIC_API_KEY (or pass --provider gemini|openai or --dry-run).")
        url = "https://api.anthropic.com/v1/messages"
        payload = {
            "model": model,
            "max_tokens": 4096,
            "temperature": 0.1,
            "tools": [
                {
                    "name": "emit_review",
                    "description": "Emit structured PR review JSON.",
                    "input_schema": schema,
                }
            ],
            "tool_choice": {"type": "tool", "name": "emit_review"},
            "messages": [{"role": "user", "content": prompt}],
        }
        headers = {
            "Content-Type": "application/json",
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
        }
        resp = _http_post_json(url, payload, headers)
        for block in resp.get("content", []):
            if block.get("type") == "tool_use" and block.get("name") == "emit_review":
                return block["input"]
        raise RuntimeError(f"Anthropic response missing tool_use output: {str(resp)[:500]}")

    if provider == "openai":
        api_key = os.environ.get("OPENAI_API_KEY")
        if not api_key:
            raise RuntimeError("Set OPENAI_API_KEY (or pass --provider gemini|anthropic or --dry-run).")
        url = "https://api.openai.com/v1/chat/completions"
        sys_msg = (
            "You are a precise PR reviewer. Respond ONLY with a valid JSON object conforming "
            f"strictly to this JSON Schema:\n{json.dumps(schema)}"
        )
        payload = {
            "model": model,
            "temperature": 0.1,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": sys_msg},
                {"role": "user", "content": prompt},
            ],
        }
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        }
        resp = _http_post_json(url, payload, headers)
        text = resp["choices"][0]["message"]["content"]
        return _extract_json_text(text)

    raise ValueError(f"Unsupported provider: {provider}")


def fetch_pr_metadata(repo_slug, pr_number):
    """Read-only lookup of PR title, body, base/head SHAs via `gh` CLI (never writes/comments)."""
    cmd = [
        "gh", "pr", "view", str(pr_number),
        "--repo", repo_slug,
        "--json", "number,title,body,baseRefOid,headRefOid",
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"gh pr view failed: {res.stderr.strip()}")
    return json.loads(res.stdout)


def format_markdown(result):
    findings = result.get("findings", [])
    blocking = [
        f for f in findings
        if f.get("category", "bug") == "bug" and f.get("scope", "introduced_by_pr") == "introduced_by_pr"
    ]
    nits = [f for f in findings if f.get("category") == "nit" and f.get("scope", "introduced_by_pr") == "introduced_by_pr"]
    preexisting = [f for f in findings if f.get("scope") == "pre_existing"]

    lines = [
        f"# Cboard PR Review — {result.get('pr_title', '(untitled)')}",
        f"- **Mode:** `{result['review_mode']}` | **Provider/Model:** `{result['provider']}/{result['model']}`",
        f"- **Summary:** {len(blocking)} blocking bug(s), {len(nits)} non-blocking nit(s), {len(preexisting)} pre-existing note(s)",
        "",
    ]

    if not blocking:
        lines.append("## Blocking Findings\n\nNo blocking bugs found.\n")
    else:
        lines.append("## Blocking Findings\n")
        for idx, f in enumerate(blocking, 1):
            lines.append(f"### {idx}. [{f['severity'].upper()}] {f['title']}")
            lines.append(f"- **Location:** `{f['file']}` (`{f['line_hint']}`)")
            if f.get("failure_trace"):
                lines.append(f"- **Failure trace:** {f['failure_trace']}")
            lines.append(f"- **Root cause:** {f['explanation']}")
            lines.append(f"- **Suggested fix:** {f['suggested_fix']}\n")

    if nits:
        lines.append("## Non-Blocking Nits\n")
        for f in nits:
            lines.append(f"- **[{f['severity']}] `{f['file']}` ({f['line_hint']}):** {f['title']} — {f['explanation']}")
        lines.append("")

    if preexisting:
        lines.append("## Pre-Existing Issues (Not Introduced by This PR)\n")
        for f in preexisting:
            lines.append(f"- **[{f['severity']}] `{f['file']}` ({f['line_hint']}):** {f['title']} — {f['explanation']}")
        lines.append("")

    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="Run the eval-tuned Cboard PR reviewer (read-only).")
    parser.add_argument("--repo", default=REPO_ROOT, help="Path to local git repository (default: repo root)")
    parser.add_argument("--config", default=os.path.join(SCRIPT_DIR, "config.json"), help="Path to reviewer config.json")
    parser.add_argument("--review-md", default=os.path.join(REPO_ROOT, "REVIEW.md"), help="Path to REVIEW.md")
    parser.add_argument("--pr", type=int, help="Optional GitHub PR number (read-only metadata lookup via `gh`)")
    parser.add_argument("--gh-repo", default="cboard-org/cboard", help="GitHub repo slug for --pr lookup")
    parser.add_argument("--base", help="Base git ref/SHA (overrides --pr baseRefOid)")
    parser.add_argument("--head", help="Head git ref/SHA (overrides --pr headRefOid)")
    parser.add_argument("--title", default="", help="PR title")
    parser.add_argument("--body", default="", help="PR description/body")
    parser.add_argument("--delta-from", help="Path to prior Round N review JSON for Round N+1 delta-only review")
    parser.add_argument("--prev-head", help="Previous round git ref/SHA (required with --delta-from)")
    parser.add_argument("--provider", choices=["gemini", "anthropic", "openai"], help="LLM provider")
    parser.add_argument("--model", help="Override discovery and triage model ID (disables core escalation)")
    parser.add_argument("--no-escalate", action="store_true", help="Disable selective pro-tier escalation on core TTS/Sync files")
    parser.add_argument("--format", choices=["markdown", "json"], default="markdown", help="Output format")
    parser.add_argument("--out", help="Optional output file path")
    parser.add_argument("--dry-run", action="store_true", help="Build context and print prompt stats without calling an API")
    args = parser.parse_args()

    cfg = load_config(args.config)
    provider = args.provider or cfg.get("default_provider", "gemini")
    model = args.model or (cfg.get("default_model") if provider == cfg.get("default_provider") else DEFAULT_MODELS[provider])

    base_sha = args.base
    head_sha = args.head
    pr_title = args.title
    pr_body = args.body
    pr_number = args.pr

    if args.pr and (not base_sha or not head_sha or not pr_title):
        meta = fetch_pr_metadata(args.gh_repo, args.pr)
        base_sha = base_sha or meta["baseRefOid"]
        head_sha = head_sha or meta["headRefOid"]
        pr_title = pr_title or meta.get("title", "")
        pr_body = pr_body or meta.get("body", "")

    if not base_sha or not head_sha:
        parser.error("Provide --base and --head (or --pr <number>).")

    review_md = None
    if cfg.get("use_review_md", True) and os.path.exists(args.review_md):
        with open(args.review_md, "r", encoding="utf-8") as f:
            review_md = f.read()

    # Replace tool-specific instruction wording for standalone API mode
    def _standalone(prompt_str):
        return (
            prompt_str
            .replace("Do NOT call any tools other than `finish`.", "Respond strictly with JSON matching the schema.")
            .replace('Call `finish` with `{"findings": [...]}`.', 'Return ONLY valid JSON matching the schema.')
            .replace("Call `finish` with", "Return ONLY valid JSON with")
        )

    if args.delta_from:
        if not args.prev_head:
            parser.error("--prev-head is required when using --delta-from.")
        with open(args.delta_from, "r", encoding="utf-8") as f:
            prior = json.load(f)
        prior_blocking = [
            x for x in prior.get("findings", [])
            if x.get("category", "bug") == "bug" and x.get("scope", "introduced_by_pr") == "introduced_by_pr"
        ]
        rc_d, delta_diff = _git(args.repo, "diff", "--no-color", "-U4", args.prev_head, head_sha)
        if rc_d != 0:
            raise RuntimeError(f"git diff failed for {args.prev_head}..{head_sha}")
        bundle = build_pr_bundle(
            args.repo, base_sha, head_sha, pr_title, pr_body,
            pr_number=pr_number, include_callers=False,
        )
        prompt = _standalone(
            build_delta_review_prompt(
                prior_findings=prior_blocking,
                delta_diff=delta_diff[:16000],
                updated_files_md=f"```diff\n{bundle['diff'][:20000]}\n```",
                pr_title=pr_title,
                pr_body=pr_body,
                review_md=review_md,
            )
        )
        if args.dry_run:
            print(json.dumps({
                "dry_run": True,
                "review_mode": "delta",
                "provider": provider,
                "model": model,
                "prior_blocking_count": len(prior_blocking),
                "delta_diff_chars": len(delta_diff),
                "prompt_chars": len(prompt),
                "est_input_tokens": len(prompt) // 4,
            }, indent=2))
            return
        res = call_llm(provider, model, prompt, STRUCTURED_SCHEMA)
        result = {
            "pr_number": pr_number,
            "pr_title": pr_title,
            "base_sha": base_sha,
            "head_sha": head_sha,
            "review_mode": "delta",
            "provider": provider,
            "model": model,
            "findings": res.get("findings", []),
        }
    else:
        include_callers = bool(cfg.get("include_callers", False))
        require_ce = bool(cfg.get("require_inline_counterexample", cfg.get("require_counterexample", False)))
        posthoc_verify = bool(cfg.get("posthoc_verify_triage", True))
        posthoc_split = bool(cfg.get("posthoc_split_nits", False))
        core_paths = tuple(cfg.get("core_escalation_paths", ()))
        bundle = build_pr_bundle(
            args.repo, base_sha, head_sha, pr_title, pr_body,
            pr_number=pr_number, include_callers=include_callers,
        )
        is_core_pr = any(any(p in f for p in core_paths) for f in bundle.get("prod_files", []))
        discovery_model = model
        triage_model = args.model or cfg.get("triage_model_by_provider", {}).get(provider, model)
        escalated = False
        if not args.model and not args.no_escalate and cfg.get("core_escalation_enabled", True) and is_core_pr:
            esc = cfg.get("core_escalation_model_by_provider", {}).get(provider)
            if esc:
                discovery_model = esc
                escalated = True

        pr_md = render_bundle_markdown(bundle, include_callers=include_callers, include_pr_number=True)
        discovery_prompt = _standalone(
            build_baseline_prompt(
                pr_md,
                review_md=review_md,
                split_nits=False,
                require_counterexample=require_ce,
            )
        )
        discovery_schema = BASELINE_COUNTEREXAMPLE_SCHEMA if require_ce else BASELINE_SCHEMA

        if args.dry_run:
            print(json.dumps({
                "dry_run": True,
                "config_id": cfg.get("config_id", "custom"),
                "review_mode": "round1_full",
                "provider": provider,
                "discovery_model": discovery_model,
                "triage_model": triage_model,
                "core_escalated": escalated,
                "use_review_md": bool(review_md),
                "posthoc_verify_triage": posthoc_verify,
                "include_callers": include_callers,
                "prod_files": bundle["prod_files"],
                "skipped_files": bundle["skipped_files"],
                "prompt_chars": len(discovery_prompt),
                "est_input_tokens": len(discovery_prompt) // 4,
            }, indent=2))
            return

        res = call_llm(provider, discovery_model, discovery_prompt, discovery_schema)
        findings = list(res.get("findings", []))

        if posthoc_verify and findings:
            vp = _standalone(build_posthoc_verify_triage_prompt(pr_md, findings, review_md=review_md))
            vres = call_llm(provider, triage_model, vp, POSTHOC_VERIFY_TRIAGE_SCHEMA)
            by_idx = {d["finding_index"]: d for d in vres.get("decisions", [])}
            kept = []
            for i, f in enumerate(findings):
                dec = by_idx.get(i)
                if dec and not dec.get("keep", True):
                    continue
                if dec:
                    f["category"] = dec["category"]
                    f["scope"] = dec["scope"]
                    f["failure_trace"] = dec["failure_trace"]
                    f["triage_reason"] = dec["reason"]
                else:
                    f.setdefault("category", "bug")
                    f.setdefault("scope", "introduced_by_pr")
                kept.append(f)
            findings = kept
        elif posthoc_split and findings:
            triage_prompt = _standalone(build_posthoc_classify_prompt(pr_md, findings))
            triage_res = call_llm(provider, triage_model, triage_prompt, POSTHOC_CLASSIFY_SCHEMA)
            by_idx = {c["finding_index"]: c for c in triage_res.get("classifications", [])}
            for i, f in enumerate(findings):
                cls = by_idx.get(i)
                if cls:
                    f["category"] = cls["category"]
                    f["scope"] = cls["scope"]
                    f["triage_reason"] = cls["reason"]
                else:
                    f.setdefault("category", "bug")
                    f.setdefault("scope", "introduced_by_pr")

        result = {
            "pr_number": pr_number,
            "pr_title": pr_title,
            "base_sha": base_sha,
            "head_sha": head_sha,
            "review_mode": "round1_full",
            "provider": provider,
            "model": discovery_model,
            "triage_model": triage_model,
            "core_escalated": escalated,
            "findings": findings,
        }

    rendered = json.dumps(result, indent=2) if args.format == "json" else format_markdown(result)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(rendered + "\n")
    else:
        print(rendered)


if __name__ == "__main__":
    main()
