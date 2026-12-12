#!/usr/bin/env python3
"""Leak-free PR context extractor for Cboard PR reviewer and eval harness.

Reads ONLY:
  - PR title and body
  - git diff base_sha..head_sha
  - repository files strictly at base_sha (never HEAD, never git history)
"""
import os
import re
import subprocess

SKIP_DIFF_PATTERNS = (
    re.compile(r"(^|/)package-lock\.json$"),
    re.compile(r"(^|/)yarn\.lock$"),
    re.compile(r"\.snap$"),
    re.compile(r"^public/"),
    re.compile(r"^src/translations/(?!src/cboard\.json$)"),
    re.compile(r"\.(png|jpg|jpeg|gif|svg|ico|woff|woff2|ttf|eot|mp3|ogg|wav|wasm|task|tflite|bin|zip)$", re.I),
)

LARGE_DATA_JSON_RE = re.compile(r"^src/api/.*\.json$|^src/translations/src/cboard\.json$")
TEST_FILE_RE = re.compile(r"(\.test\.|\.spec\.|__tests__|^tests/)", re.I)


def _git(repo_path, *args):
    res = subprocess.run(
        ["git", "-C", repo_path, *args],
        capture_output=True,
        text=True,
        errors="replace",
    )
    return res.returncode, res.stdout


def should_skip_diff(path):
    return any(p.search(path) for p in SKIP_DIFF_PATTERNS)


def extract_diff_files(repo_path, base_sha, head_sha):
    """Return list of (status, path) for files changed between base_sha and head_sha."""
    rc, out = _git(repo_path, "diff", "--name-status", base_sha, head_sha)
    if rc != 0:
        raise RuntimeError(f"git diff --name-status failed for {base_sha}..{head_sha}")
    items = []
    for ln in out.splitlines():
        parts = ln.split("\t")
        if len(parts) >= 2:
            status = parts[0]
            path = parts[-1]
            items.append((status, path))
    return items


def _truncate_text(text, max_chars, note="... [truncated] ..."):
    if len(text) <= max_chars:
        return text
    half = max_chars // 2
    return text[:half] + f"\n{note}\n" + text[-half:]


def extract_filtered_diff(repo_path, base_sha, head_sha, max_total_chars=48000):
    """Build filtered unified diff prioritizing production source files."""
    changed = extract_diff_files(repo_path, base_sha, head_sha)
    prod_paths = []
    test_paths = []
    data_paths = []
    skipped_paths = []

    for status, path in changed:
        if should_skip_diff(path):
            skipped_paths.append(path)
        elif LARGE_DATA_JSON_RE.search(path):
            data_paths.append(path)
        elif TEST_FILE_RE.search(path):
            test_paths.append(path)
        else:
            prod_paths.append(path)

    sections = []
    used_chars = 0

    def add_group(paths, per_file_cap, group_budget):
        nonlocal used_chars
        g_used = 0
        for p in paths:
            if used_chars >= max_total_chars or g_used >= group_budget:
                skipped_paths.append(f"{p} (budget)")
                continue
            rc, diff = _git(repo_path, "diff", "--no-color", "-U4", base_sha, head_sha, "--", p)
            if rc != 0 or not diff.strip():
                continue
            rem = min(per_file_cap, max_total_chars - used_chars, group_budget - g_used)
            chunk = _truncate_text(diff, rem, note=f"... [diff truncated for {p}] ...")
            sections.append(chunk)
            used_chars += len(chunk)
            g_used += len(chunk)

    # Production files get top priority
    add_group(prod_paths, per_file_cap=14000, group_budget=38000)
    add_group(test_paths, per_file_cap=5000, group_budget=8000)
    add_group(data_paths, per_file_cap=3000, group_budget=4000)

    return {
        "diff": "\n".join(sections),
        "prod_files": prod_paths,
        "test_files": test_paths,
        "data_files": data_paths,
        "skipped_files": skipped_paths,
    }


def _extract_changed_line_windows(diff_text, file_content, context_lines=70):
    """For very large base files, extract windows around changed hunks + file header/imports."""
    lines = file_content.splitlines()
    total = len(lines)
    if total <= 300:
        return "\n".join(f"{i+1}: {ln}" for i, ln in enumerate(lines))

    # Always include top 60 lines (imports, constants, propTypes)
    ranges = [(1, min(60, total))]
    for m in re.finditer(r"@@ -(\d+)(?:,(\d+))? \+", diff_text):
        s = int(m.group(1))
        c = int(m.group(2)) if m.group(2) is not None else 1
        ranges.append((max(1, s - context_lines), min(total, s + c + context_lines)))
    # Merge overlapping ranges
    ranges.sort()
    merged = []
    for s, e in ranges:
        if merged and s <= merged[-1][1] + 5:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e))
        else:
            merged.append((s, e))

    out = []
    for s, e in merged:
        if out:
            out.append(f"... [lines omitted up to L{s}] ...")
        for idx in range(s, e + 1):
            out.append(f"{idx}: {lines[idx - 1]}")
    return "\n".join(out)


def extract_base_files(repo_path, base_sha, head_sha, prod_files, max_total_chars=36000):
    """Read modified production files strictly from base_sha (with line numbers)."""
    base_files = {}
    used = 0
    for p in prod_files:
        if used >= max_total_chars:
            break
        rc, content = _git(repo_path, "show", f"{base_sha}:{p}")
        if rc != 0 or not content:
            continue
        _, fdiff = _git(repo_path, "diff", "--no-color", "-U0", base_sha, head_sha, "--", p)
        windowed = _extract_changed_line_windows(fdiff, content)
        cap = min(10000, max_total_chars - used)
        snippet = _truncate_text(windowed, cap, note=f"... [base file {p} truncated] ...")
        base_files[p] = snippet
        used += len(snippet)
    return base_files


def extract_base_callers(repo_path, base_sha, diff_text, prod_files, max_total_chars=12000):
    """Strictly at base_sha, find cross-file callers/consumers of modified/deleted symbols."""
    # Find exported functions/consts, method names, and message keys changed in the diff
    symbols = []
    seen = set()

    def add_sym(s):
        if s and len(s) >= 4 and s not in seen and s not in {
            "default", "return", "const", "function", "export", "import", "props", "state",
            "render", "componentDidMount", "componentDidUpdate", "componentWillUnmount",
            "constructor", "propTypes", "defaultProps", "styles", "messages", "true", "false",
        }:
            seen.add(s)
            symbols.append(s)

    for ln in diff_text.splitlines():
        if ln.startswith("+++") or ln.startswith("---"):
            continue
        is_change = ln.startswith("+") or ln.startswith("-")
        body = ln[1:] if (is_change or ln.startswith(" ")) else ln
        # Check exported symbols on changed or surrounding context lines
        m_exp = re.search(
            r"export\s+(?:async\s+)?(?:function|const|let|var|class)\s+([A-Za-z_$][A-Za-z0-9_$]*)",
            body,
        )
        if m_exp:
            add_sym(m_exp.group(1))
        if ln.startswith("-"):
            for pat in (
                r"^\s*([a-zA-Z_$][a-zA-Z0-9_$]*)\s*:\s*\{",
                r"^\s*([a-zA-Z_$][a-zA-Z0-9_$]*)\s*=\s*(?:async\s+)?\(",
            ):
                m = re.search(pat, body)
                if m:
                    add_sym(m.group(1))
    for m in re.finditer(r"@@ .* @@\s*(?:export\s+)?(?:async\s+)?(?:function|const|class)?\s*([A-Za-z_$][A-Za-z0-9_$]*)", diff_text):
        add_sym(m.group(1))

    prod_set = set(prod_files)
    callers = {}
    used = 0
    for sym in symbols[:14]:
        if used >= max_total_chars:
            break
        rc, out = _git(repo_path, "grep", "-n", "-C", "2", "-w", sym, base_sha, "--", "src/")
        if rc != 0 or not out.strip():
            continue
        # Keep only matches in OTHER files (not already in prod_files)
        other_lines = []
        for ln in out.splitlines():
            if ln == "--":
                if other_lines and other_lines[-1] != "--":
                    other_lines.append("--")
                continue
            # Format: <base_sha>:path:line:code or <base_sha>:path-line-code
            prefix = f"{base_sha}:"
            body = ln[len(prefix):] if ln.startswith(prefix) else ln
            m_p = re.match(r"([^:\-]+)[:\-](\d+)[:\-](.*)$", body)
            if not m_p:
                continue
            fpath = m_p.group(1)
            if fpath in prod_set or TEST_FILE_RE.search(fpath) or fpath.startswith("src/translations/"):
                continue
            other_lines.append(body[:160])
        if other_lines:
            block = "\n".join(other_lines[:30])
            if used + len(block) > max_total_chars:
                block = block[: max_total_chars - used]
            callers[sym] = block
            used += len(block)
    return callers


def build_pr_bundle(repo_path, base_sha, head_sha, pr_title, pr_body, pr_number=None, include_callers=True):
    """Build complete, leak-free PR context bundle strictly from base_sha + diff."""
    diff_info = extract_filtered_diff(repo_path, base_sha, head_sha)
    base_files = extract_base_files(repo_path, base_sha, head_sha, diff_info["prod_files"])
    base_callers = (
        extract_base_callers(repo_path, base_sha, diff_info["diff"], diff_info["prod_files"])
        if include_callers
        else {}
    )
    # Package.json summary at base_sha (dependencies/engines only, tiny & helpful for e.g. Chromium/React/deps)
    rc_pkg, pkg_txt = _git(repo_path, "show", f"{base_sha}:package.json")
    pkg_summary = pkg_txt[:2500] if rc_pkg == 0 else ""

    return {
        "pr_number": pr_number,
        "pr_title": pr_title or "",
        "pr_body": (pr_body or "")[:4000],
        "base_sha": base_sha,
        "head_sha": head_sha,
        "prod_files": diff_info["prod_files"],
        "test_files": diff_info["test_files"],
        "skipped_files": diff_info["skipped_files"],
        "diff": diff_info["diff"],
        "base_files": base_files,
        "base_callers": base_callers,
        "package_json_head": pkg_summary,
    }


def has_signature_or_msg_deletion(bundle_or_diff):
    """True iff diff deletes a *.messages.js key OR modifies an export declaration / its parameter list."""
    diff = bundle_or_diff["diff"] if isinstance(bundle_or_diff, dict) else bundle_or_diff
    in_msg = False
    after_export_sig = 0
    for ln in diff.splitlines():
        if ln.startswith("diff --git "):
            in_msg = ".messages.js" in ln
            after_export_sig = 0
            continue
        if ln.startswith("---") or ln.startswith("+++") or ln.startswith("@@"):
            after_export_sig = 0
            continue
        is_del = ln.startswith("-")
        body = ln[1:] if ln[:1] in ("+", "-", " ") else ln
        if re.search(r"^\s*export\s+(?:async\s+)?(?:function|const|class)\s+[A-Za-z_$][A-Za-z0-9_$]*", body):
            if is_del:
                return True
            if "(" in body and ")" not in body:
                after_export_sig = 6
        elif after_export_sig > 0:
            if is_del:
                return True
            if ")" in body:
                after_export_sig = 0
            else:
                after_export_sig -= 1
        if in_msg and is_del and re.search(r"^\s*[a-zA-Z_$][a-zA-Z0-9_$]*\s*:\s*\{", body):
            return True
    return False


def render_bundle_markdown(bundle, include_callers=False, include_pr_number=True):
    """Render a PR bundle into a clean prompt string for the reviewer LLM."""
    parts = []
    if include_pr_number and bundle.get("pr_number"):
        parts.append(f"# Pull Request #{bundle['pr_number']}: {bundle['pr_title']}")
    else:
        parts.append(f"# Pull Request: {bundle['pr_title']}")
    if bundle.get("pr_body"):
        parts.append(f"## PR Description\n{bundle['pr_body']}")
    parts.append(
        "## Changed Files\n"
        f"- Production: {', '.join(bundle['prod_files']) or '(none)'}\n"
        f"- Tests: {', '.join(bundle['test_files']) or '(none)'}\n"
        f"- Skipped (generated/lockfile/assets): {', '.join(bundle['skipped_files'][:15]) or '(none)'}"
    )
    parts.append(f"## Unified Diff (base -> head)\n```diff\n{bundle['diff']}\n```")
    if bundle.get("base_files"):
        parts.append("## Base Commit File Context (BEFORE this PR)")
        for path, txt in bundle["base_files"].items():
            parts.append(f"### `{path}` (at base commit)\n```\n{txt}\n```")
    if include_callers and bundle.get("base_callers"):
        parts.append("## Cross-File Callers / Consumers at Base Commit")
        for sym, snippet in bundle["base_callers"].items():
            parts.append(f"### References to `{sym}` (outside PR files, at base commit)\n```\n{snippet}\n```")
    return "\n\n".join(parts)
