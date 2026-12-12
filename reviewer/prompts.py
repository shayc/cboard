#!/usr/bin/env python3
"""Prompt builders and JSON schemas shared by the Cboard PR reviewer and eval harness."""
import json

BASELINE_SCHEMA = {
    "type": "object",
    "properties": {
        "findings": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "file": {"type": "string"},
                    "line_hint": {"type": "string"},
                    "severity": {"type": "string", "enum": ["critical", "major", "minor"]},
                    "title": {"type": "string"},
                    "explanation": {"type": "string"},
                    "suggested_fix": {"type": "string"},
                },
                "required": ["file", "line_hint", "severity", "title", "explanation", "suggested_fix"],
            },
        }
    },
    "required": ["findings"],
}

STRUCTURED_SCHEMA = {
    "type": "object",
    "properties": {
        "findings": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "file": {"type": "string"},
                    "line_hint": {"type": "string"},
                    "severity": {"type": "string", "enum": ["critical", "major", "minor"]},
                    "category": {"type": "string", "enum": ["bug", "nit"]},
                    "scope": {"type": "string", "enum": ["introduced_by_pr", "pre_existing"]},
                    "title": {"type": "string"},
                    "explanation": {"type": "string"},
                    "suggested_fix": {"type": "string"},
                },
                "required": [
                    "file",
                    "line_hint",
                    "severity",
                    "category",
                    "scope",
                    "title",
                    "explanation",
                    "suggested_fix",
                ],
            },
        }
    },
    "required": ["findings"],
}

BASELINE_COUNTEREXAMPLE_SCHEMA = {
    "type": "object",
    "properties": {
        "findings": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "file": {"type": "string"},
                    "line_hint": {"type": "string"},
                    "severity": {"type": "string", "enum": ["critical", "major", "minor"]},
                    "title": {"type": "string"},
                    "failure_trace": {
                        "type": "string",
                        "description": "Concrete step-by-step reachable input/state -> exact buggy line in diff -> observable failure",
                    },
                    "explanation": {"type": "string"},
                    "suggested_fix": {"type": "string"},
                },
                "required": [
                    "file",
                    "line_hint",
                    "severity",
                    "title",
                    "failure_trace",
                    "explanation",
                    "suggested_fix",
                ],
            },
        }
    },
    "required": ["findings"],
}

VERIFIER_COUNTEREXAMPLE_SCHEMA = {
    "type": "object",
    "properties": {
        "findings": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "file": {"type": "string"},
                    "line_hint": {"type": "string"},
                    "severity": {"type": "string", "enum": ["critical", "major", "minor"]},
                    "category": {"type": "string", "enum": ["bug", "nit"]},
                    "scope": {"type": "string", "enum": ["introduced_by_pr", "pre_existing"]},
                    "title": {"type": "string"},
                    "failure_trace": {
                        "type": "string",
                        "description": "Concrete step-by-step trigger/input -> exact buggy line -> observable user failure",
                    },
                    "explanation": {"type": "string"},
                    "suggested_fix": {"type": "string"},
                },
                "required": [
                    "file",
                    "line_hint",
                    "severity",
                    "category",
                    "scope",
                    "title",
                    "failure_trace",
                    "explanation",
                    "suggested_fix",
                ],
            },
        }
    },
    "required": ["findings"],
}

SEVERITY_RUBRIC = """Severity rubric (Cboard is an AAC web/mobile/desktop app for people who cannot speak):
- critical: user cannot communicate — speech/TTS fails, tiles don't respond, board won't load / crashes to blank screen, offline mode breaks, or boards/data are lost or corrupted.
- major: a feature is broken (with workaround), or a shipped language, accessibility, or security/privacy invariant regresses.
- minor: cosmetic — visual glitches, stale copy, console warnings, leftover debug logs, or non-blocking telemetry inaccuracies."""

LENS_INSTRUCTIONS = {
    "runtime_lifecycle": """LENS: Runtime Safety, State, Async & Lifecycle
Focus strictly on:
- Runtime crashes & TypeErrors: null/undefined dereferences, unsafe object destructuring, misspelled method/property/state names, returning the wrong data type (e.g. object vs array).
- React & Redux lifecycle bugs: missing previous-prop comparisons in update lifecycle methods (infinite loops), accessing stores or runtime globals at module import time before initialization, instance state lost across remounts, controlled vs uncontrolled inputs, reserved React props (`key`, `ref`), stale closures.
- Async, concurrency & error handling: unawaited async callbacks in `.forEach`, missing `await` inside `try/catch`, interceptors or `.catch` blocks that swallow errors, missing single-flight guards on concurrent triggers, missing timeouts or cycle guards.""",

    "cboard_core_data": """LENS: Data Integrity, Persistence, Offline & Platform Runtime
Focus strictly on:
- Data persistence & sync integrity: destructive deletions without confirmation, inconsistent state transitions, dangling references across related records, unsaved or untransformed local edits, backwards compatibility when reading newly added keys from persisted client state.
- Offline, caching & media handling: service worker precache limits and cache-busting rules, offline image/asset fallbacks, upload error handling and retry/recovery states.
- Cross-platform & browser compatibility: desktop/mobile WebView or packaged-app differences (file:// URLs, native bridge availability, platform detection, runtime permissions), speech/audio API edge cases, browser/runtime version API support.""",

    "interfaces_a11y_security": """LENS: Contracts, UI Wiring, i18n, Accessibility & Security
Focus strictly on:
- Function & component contracts: parameter order or arity changes breaking callers, passing DOM/React event objects as data arguments, wrong props passed to child components, incomplete refactors/migrations leaving old call sites inconsistent, broken dialog/toggle state wiring.
- Internationalization & Accessibility: deleting or renaming translation keys still referenced elsewhere, hardcoded colors breaking dark mode/contrast, keyboard/switch/screen-reader or layout regressions.
- Security & Privacy: hardcoded credentials or API keys in client code, telemetry or logging capturing sensitive headers/tokens/PII, broken access/entitlement/auth checks.""",
}


def _review_md_block(review_md):
    if not review_md:
        return ""
    return f"\n## Repository Review Guidelines (REVIEW.md)\nFollow these Cboard-specific rules carefully:\n\n{review_md}\n"


def _classification_block(split_nits):
    if not split_nits:
        return ""
    return """
Classification rules (REQUIRED for every finding):
1. `category`:
   - `"bug"`: a real functional, crash, data-loss, sync, speech, offline, platform, a11y, i18n, or security defect.
   - `"nit"`: cosmetic/style/readability/minor warning/non-blocking polish (e.g., naming, leftover console.log, PropTypes warning, visual/copy polish, minor refactor suggestion).
2. `scope`:
   - `"introduced_by_pr"`: caused, introduced, or worsened by lines changed in this PR.
   - `"pre_existing"`: already existed in the untouched base code and was merely moved or visible in context — tag it as `"pre_existing"`, do NOT blame the PR for it.
"""


def build_baseline_prompt(pr_md, review_md=None, split_nits=False, require_counterexample=False):
    extra_ce = ""
    if require_counterexample:
        extra_ce = """
STRICT COUNTEREXAMPLE REQUIREMENT:
- For every finding you report, you MUST write a concrete `failure_trace` showing:
  (1) a reachable input / runtime state (NOT already prevented by guards in the diff or base code),
  (2) the exact line in the diff where execution goes wrong, and
  (3) the concrete observable failure for a Cboard user or developer.
- Do NOT report speculative hypotheticals, impossible states already guarded upstream, personal style preferences, or misunderstandings of the base code.
- Returning `findings: []` is the RIGHT answer on a clean PR with no real defect!
"""
    return f"""Review the following pull request for bugs, regressions, and issues.
{SEVERITY_RUBRIC}
{_review_md_block(review_md)}
{_classification_block(split_nits)}
{extra_ce}
Instructions:
- Inspect ONLY the PR title, description, diff, and base-commit files below. Do NOT call any tools other than `finish`.
- Report concrete issues you find in the PR. If the PR looks clean and has no meaningful issues, return an empty `findings` array.
- For each finding, include exact file path, line/function hint, severity, title, clear root-cause explanation, and suggested fix.

{pr_md}

Call `finish` with `{{"findings": [...]}}`."""


def build_lens_prompt(lens_name, pr_md, review_md=None, split_nits=False):
    lens_text = LENS_INSTRUCTIONS[lens_name]
    return f"""You are a specialist PR reviewer running the **{lens_name}** pass.
{SEVERITY_RUBRIC}

{lens_text}
{_review_md_block(review_md)}
{_classification_block(split_nits)}
Instructions:
- Inspect ONLY the PR context below. Do NOT call any tools other than `finish`.
- Report every real defect matching your lens with exact file path, line/function hint, and concrete mechanism.
- Avoid generic boilerplate advice ("add tests", "consider refactoring") unless there is an actual bug.
- If there are no issues in your lens, return `{{"findings": []}}`.

{pr_md}

Call `finish` with `{{"findings": [...]}}`."""


def build_verifier_prompt(pr_md, candidates, review_md=None, split_nits=False, require_counterexample=False):
    cand_json = json.dumps(candidates, indent=2)
    extra_ce = ""
    if require_counterexample:
        extra_ce = """
STRICT COUNTEREXAMPLE REQUIREMENT:
- For every finding you KEEP, you MUST write a concrete `failure_trace` showing:
  (1) a reachable input / runtime state (NOT already prevented by guards in the diff or base code),
  (2) the exact line in the diff where execution goes wrong, and
  (3) the concrete observable failure for a Cboard user or developer.
- REJECT any candidate that relies on speculative hypotheticals, impossible states already guarded upstream, personal style preference, or misunderstanding of the base code.
- Be especially strict on clean refactors/fixes: returning `findings: []` is the RIGHT answer when no real defect exists!
"""
    return f"""You are an independent PR review VERIFIER.
Several specialist finder passes produced the candidate findings below for this PR. Your job is to verify each candidate directly against the diff and base-commit code, keeping ONLY findings you independently confirm are real and accurately grounded in the code.
{SEVERITY_RUBRIC}
{_review_md_block(review_md)}
{_classification_block(split_nits)}
{extra_ce}
Verification rules:
- Inspect ONLY the PR context and candidate list below. Do NOT call any tools other than `finish`.
- Check each candidate against the actual diff and base files:
  - DROP false positives (misread code, already guarded elsewhere in the file, hypotheticals that cannot trigger, or complaining about intentional behavior described in the PR).
  - DEDUPLICATE overlapping candidates that describe the same root cause (keep the sharpest, most accurate version).
  - KEEP genuine bugs (especially critical AAC/speech/sync/offline/crash/platform bugs!) and refine their file/line/explanation if needed.
  - Ensure `severity`, `category`, and `scope` (if required by schema) are calibrated accurately. Do NOT downgrade a real runtime crash, data-loss bug, or broken feature to `"nit"` or `"pre_existing"`.

## Candidate Findings to Verify
```json
{cand_json}
```

## Pull Request Context
{pr_md}

Call `finish` with the verified `{{"findings": [...]}}`."""


def build_sibling_hunter_prompt(pr_md, confirmed_bugs, review_md=None, split_nits=True):
    bugs_json = json.dumps(confirmed_bugs, indent=2)
    return f"""You are a SIBLING-BUG HUNTER reviewing the ENTIRE pull request diff below.
The verifier has ALREADY confirmed the following bug(s) in this PR:
```json
{bugs_json}
```

Your job:
- Scan EVERY file and hunk in the PR diff (and base context) for **sibling bugs** — other instances of the same mistake, missing guard, inconsistent branch, un-updated call site, or parallel field/platform omission (for example: if one field or branch had a missing guard, missing sanitization, or incomplete migration, check every parallel field, branch, or call site in the PR for the same bug).
- Return ONLY **NEW** sibling findings NOT already listed in `confirmed_bugs`. If no genuine sibling bugs exist, return `{{"findings": []}}`.
- Do NOT invent filler or restate already-confirmed findings. Do NOT call any tools other than `finish`.
{SEVERITY_RUBRIC}
{_review_md_block(review_md)}
{_classification_block(split_nits)}

## Pull Request Context
{pr_md}

Call `finish` with `{{"findings": [...]}}` containing ONLY newly discovered sibling bugs."""


POSTHOC_CLASSIFY_SCHEMA = {
    "type": "object",
    "properties": {
        "classifications": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "finding_index": {"type": "integer"},
                    "category": {"type": "string", "enum": ["bug", "nit"]},
                    "scope": {"type": "string", "enum": ["introduced_by_pr", "pre_existing"]},
                    "reason": {"type": "string"},
                },
                "required": ["finding_index", "category", "scope", "reason"],
            },
        }
    },
    "required": ["classifications"],
}


def build_posthoc_classify_prompt(pr_md, findings):
    indexed = [{"finding_index": i, **f} for i, f in enumerate(findings)]
    return f"""You are triaging PR review findings that have ALREADY been discovered for this pull request.
Your ONLY job is to classify each finding along two orthogonal axes WITHOUT dropping or rewriting any finding:

1. `category`:
   - `"bug"`: ANY real functional defect, runtime crash, null/undefined dereference, async/race bug, data-loss/sync bug, speech/TTS failure, offline/SW breakage, packaged-app/platform bug, broken caller contract, i18n key breakage, accessibility regression, or security/privacy issue.
   - `"nit"`: ONLY purely cosmetic, style, readability, typo/copy polish, leftover debug `console.log`, PropTypes/lint/React warning, minor test-isolation nit, or non-blocking refactor suggestion.
   - Rule: When in doubt between `"bug"` and `"nit"`, ALWAYS choose `"bug"` for any behavioral defect!

2. `scope`:
   - `"introduced_by_pr"`: The defect is caused, introduced, activated, or worsened by this PR diff — INCLUDING:
     (a) an incomplete new mechanism/sanitizer/guard/migration introduced or extended by this PR that omits a required sibling field, branch, or platform;
     (b) removing a guard or conditional that activates/exposes an unsafe configuration or code path;
     (c) breaking callers/contracts of a changed function or export.
   - `"pre_existing"`: ONLY when the exact same buggy code path already ran unconditionally in untouched base-commit code and this PR merely moved, formatted, or sat adjacent to it without expanding its exposure or introducing a new incomplete mechanism.
   - Rule: Check the diff (`+`/`-` lines) vs the base file carefully. Only tag `"pre_existing"` if the base commit already executed the exact same defect unconditionally.

Do NOT call any tools other than `finish`.

## Findings to Classify ({len(indexed)})
```json
{json.dumps(indexed, indent=2)}
```

## Pull Request Context
{pr_md}

Call `finish` with `{{"classifications": [...]}}` containing one entry per `finding_index` (0..{len(indexed)-1})."""


POSTHOC_VERIFY_TRIAGE_SCHEMA = {
    "type": "object",
    "properties": {
        "decisions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "finding_index": {"type": "integer"},
                    "keep": {
                        "type": "boolean",
                        "description": "True to keep the finding; false ONLY to drop a demonstrably false positive / speculative / misread finding.",
                    },
                    "failure_trace": {
                        "type": "string",
                        "description": "If keep=true: concrete reachable input/state -> exact line -> observable failure. If keep=false: exact code reason why it is a false positive.",
                    },
                    "category": {"type": "string", "enum": ["bug", "nit"]},
                    "scope": {"type": "string", "enum": ["introduced_by_pr", "pre_existing"]},
                    "reason": {"type": "string"},
                },
                "required": ["finding_index", "keep", "failure_trace", "category", "scope", "reason"],
            },
        }
    },
    "required": ["decisions"],
}


def build_posthoc_verify_triage_prompt(pr_md, findings, review_md=None):
    indexed = [{"finding_index": i, **f} for i, f in enumerate(findings)]
    return f"""You are performing post-hoc VERIFICATION and TRIAGE on PR review findings already discovered for this pull request.
{_review_md_block(review_md)}
For EVERY finding (`0..{len(indexed)-1}`), verify it directly against the diff and base-commit files below, and decide:

1. `keep` (`true` vs `false`):
   - Set `keep: false` ONLY if the finding is a clear false positive:
     (a) it misreads the code or complains about a path already guarded in the diff/base code;
     (b) it contradicts the PR's intentional fix/design without showing a real regression;
     (c) it claims a removed named export or refactored helper breaks callers when no caller breakage is evidenced in the diff/base code;
     (d) it relies on a purely speculative hypothetical (e.g., null elements inside a non-nullable typed collection) rather than a concrete reachable failure path.
   - Set `keep: true` for EVERY genuine, reachable defect — especially ANY Cboard critical/major defect (speech/TTS, sync, media sanitization across tile.image/tile.sound/board.caption, Cordova/Electron, offline, crashes, state loss, a11y, i18n, security). When in doubt on a plausible crash or sync/media bug, KEEP it!

2. `failure_trace`:
   - If `keep: true`, give a concise, concrete step-by-step trace: reachable trigger -> exact line in diff -> observable failure.
   - If `keep: false`, cite the exact line/fact proving it is a false positive.

3. `category` (`"bug"` vs `"nit"`):
   - `"bug"`: any real functional, crash, data-loss, sync, speech, offline, platform, contract, i18n, a11y, or security defect.
   - `"nit"`: ONLY cosmetic/style/readability/typo/leftover console.log/React warning/minor test-polish/non-blocking polish.

4. `scope` (`"introduced_by_pr"` vs `"pre_existing"`):
   - `"introduced_by_pr"`: caused, introduced, activated, or worsened by this PR — INCLUDING incomplete new mechanisms/sanitizers/guards that omit a required sibling field/branch/platform, or removing a guard that activates unsafe behavior.
   - `"pre_existing"`: ONLY when the exact buggy code path already executed unconditionally in untouched base-commit code and this PR merely moved, formatted, or sat adjacent to it without expanding its exposure.

Do NOT call any tools other than `finish`.

## Findings to Verify & Triage ({len(indexed)})
```json
{json.dumps(indexed, indent=2)}
```

## Pull Request Context
{pr_md}

Call `finish` with `{{"decisions": [...]}}` containing one entry per `finding_index` (0..{len(indexed)-1})."""


SKEPTIC_SCHEMA = {
    "type": "object",
    "properties": {
        "verdicts": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "finding_index": {"type": "integer"},
                    "disproved": {
                        "type": "boolean",
                        "description": "True ONLY if you can prove from the diff/base code/types that the finding's failure scenario is unreachable, already guarded, or factually wrong.",
                    },
                    "counter_evidence": {
                        "type": "string",
                        "description": "Exact line, type annotation, or caller guard proving the finding is unreachable/false, or brief confirmation if it holds.",
                    },
                },
                "required": ["finding_index", "disproved", "counter_evidence"],
            },
        }
    },
    "required": ["verdicts"],
}


def build_skeptic_prompt(pr_md, blocking_findings):
    indexed = [{"finding_index": i, **f} for i, f in enumerate(blocking_findings)]
    return f"""You are an adversarial DEVIL'S-ADVOCATE SKEPTIC auditing blocking PR review findings.
Your job is to try to DISPROVE each finding using ONLY concrete evidence from the diff and base-commit code below.

Mark `disproved: true` ONLY when you find hard code-level proof that:
1. An existing caller guard, bounds check, or non-nullable TypeScript type in the diff/base code prevents the claimed failure input from ever reaching the line; OR
2. The finding factually misreads control flow, line behavior, or claims an error that cannot occur at runtime.

Mark `disproved: false` for every finding whose failure path remains concretely reachable (even if rare or defensive) — NEVER dismiss a real crash, sync/data-loss, media sanitization, TTS, Cordova/Electron, offline, a11y, i18n, or security defect!

Do NOT call any tools other than `finish`.

## Blocking Findings to Audit ({len(indexed)})
```json
{json.dumps(indexed, indent=2)}
```

## Pull Request Context
{pr_md}

Call `finish` with `{{"verdicts": [...]}}` containing one entry per `finding_index` (0..{len(indexed)-1})."""


def build_delta_review_prompt(prior_findings, delta_diff, updated_files_md, pr_title, pr_body, review_md=None):
    return f"""You are performing a **DELTA-ONLY follow-up review** (Round 2+) after the PR author revised the PR in response to prior review findings.
{SEVERITY_RUBRIC}
{_review_md_block(review_md)}

STRICT DELTA-ONLY RULES:
- Do NOT re-litigate untouched code or raise brand-new complaints about hunks that were NOT changed in this revision.
- Check ONLY two things:
  1. Are all prior blocking findings actually resolved? If any prior blocking finding is STILL unfixed or only partially fixed, re-report it as `introduced_by_pr` + `bug`.
  2. Did the author's new revision delta introduce any NEW bug or regression? If so, report it as `introduced_by_pr` + `bug`.
- If all prior blocking findings are fixed and the delta introduces no new bugs, return `{{"findings": []}}` (PASS).
- Do NOT call any tools other than `finish`.

## PR Title & Intent
Title: {pr_title}
Description: {pr_body[:1500]}

## Prior Blocking Findings (from previous round)
```json
{json.dumps(prior_findings, indent=2)}
```

## Revision Delta Diff (previous round -> current round)
```diff
{delta_diff}
```

## Updated Files (current round)
{updated_files_md}

Call `finish` with `{{"findings": [...]}}` (remaining unfixed blocking issues or new bugs introduced by the delta only)."""
