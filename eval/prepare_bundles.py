#!/usr/bin/env python3
"""Rebuild leak-free PR context bundles for all 79 cases in eval/cases.json.

Each bundle reads ONLY:
  - PR title and body (from eval/cases.json or GitHub metadata)
  - git diff base_sha..head_sha
  - modified production files and cross-file callers strictly at base_sha

Bundles are written outside git (default: /tmp/cboard-review-eval-bundles) so raw
historical diffs (including historical secrets such as GHSA-j5fq-5fp9-mq4x in PR #952)
are never committed to the repository.
"""
import argparse
import json
import os
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO_ROOT)

from reviewer.context import build_pr_bundle


def main():
    parser = argparse.ArgumentParser(description="Build cached leak-free PR bundles from eval/cases.json.")
    parser.add_argument("--repo", default=REPO_ROOT, help="Path to local cboard git repository")
    parser.add_argument("--cases", default=os.path.join(REPO_ROOT, "eval/cases.json"), help="Path to cases.json")
    parser.add_argument(
        "--out-dir",
        default="/tmp/cboard-review-eval-bundles",
        help="Output directory for JSON bundles (keep outside git)",
    )
    parser.add_argument("--no-callers", action="store_true", help="Skip base_sha caller grep")
    args = parser.parse_args()

    os.makedirs(args.out_dir, exist_ok=True)
    ds = json.load(open(args.cases, encoding="utf-8"))
    all_cases = ds["incidents"] + ds["controls"]

    ok = 0
    for c in all_cases:
        cid = c["id"]
        bundle = build_pr_bundle(
            repo_path=args.repo,
            base_sha=c["base_sha"],
            head_sha=c["head_sha"],
            pr_title=c.get("pr_title", ""),
            pr_body=c.get("pr_body", ""),
            pr_number=c["pr_number"],
            include_callers=not args.no_callers,
        )
        with open(os.path.join(args.out_dir, f"{cid}.json"), "w", encoding="utf-8") as f:
            json.dump(bundle, f, indent=2)
        ok += 1
    print(f"Built {ok}/{len(all_cases)} leak-free PR bundles in {args.out_dir}")


if __name__ == "__main__":
    main()
