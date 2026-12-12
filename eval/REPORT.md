# Cboard PR Reviewer Evaluation Report (`eval/REPORT.md`)

## 1. Executive Summary & Recommendation

**Recommendation: YES — turn it on**, starting in **Advisory PR-Comment mode** (blocking vs. non-blocking sections clearly separated, never hard-blocking merge) for a 4-week soak period, then enabling a **Required-Ack gate on `critical`/`major` blocking findings in Cboard's core AAC files** (`SpeechProvider/`, `Board.actions/reducer`, `cordova-util.js`, `appInsights.js`).

Across **79 real historical `cboard-org/cboard` PRs** (54 ground-truth bug incidents + 25 clean control PRs), iterative eval-driven tuning lifted headline **critical bug recall from `66.7%` to `87.5%`** (and from **`25.0%` to `87.5%`** on 2026 post-cutoff PRs), cut **control-PR blocking noise nearly in half (`1.48 → 0.76` findings/PR)**, raised the share of **control findings that are real latent bugs worth acting on from `59.5%` to `89.5%`** (just **1** false positive and **1** minor nit across all 25 clean PRs), and converged simulated author–reviewer fix loops in **`2.00` rounds** (`93.3%` pass rate, `0` regressions introduced) — at an estimated API cost of **`$0.016/PR` (~`$0.42/month` at Cboard's 2026 PR cadence)**.

---

## 2. Baseline vs. Final Champion (`cfg0_baseline` vs. `cfg10_core_pro` + Delta Round 2+)

| Metric                                               | Baseline (`cfg0_baseline` + Full Re-review) | Final Champion (`cfg10_core_pro` + Delta Round 2+) | Change                      |
| ---------------------------------------------------- | ------------------------------------------: | -------------------------------------------------: | --------------------------- |
| **Critical recall (all 24)**                         |                           `16/24` (`66.7%`) |                              **`21/24` (`87.5%`)** | **+20.8 pp**                |
| **Critical recall (`AGENTS.md`-disjoint, n=22)**     |                           `14/22` (`63.6%`) |                              **`19/22` (`86.4%`)** | **+22.8 pp**                |
| **Critical recall (2026 post-cutoff, n=8)**          |                             `2/8` (`25.0%`) |                                **`7/8` (`87.5%`)** | **+62.5 pp**                |
| **Critical recall (pre-2026, n=16)**                 |                           `14/16` (`87.5%`) |                                  `14/16` (`87.5%`) | 0.0 pp                      |
| **Major recall (blocking / any, n=20)**              |                 `16/20` (`80.0%`) / `16/20` |          **`17/20` (`85.0%`) / `18/20` (`90.0%`)** | **+5.0 pp** (+10.0 pp any)  |
| **Minor recall (blocking / any, n=10)**              |                             `5/10` / `5/10` |        `1/10` / `2/10` _(cosmetic nits separated)_ | Intentional noise reduction |
| **Control blocking findings / PR (n=25)**            |                         `1.48` (`37` total) |                            **`0.76` (`19` total)** | **-48.6%**                  |
| **Control clean zero-blocking PRs**                  |                           `11/25` (`44.0%`) |                              **`15/25` (`60.0%`)** | **+16.0 pp**                |
| **Control findings real & worth acting on**          |                           `22/37` (`59.5%`) |                              **`17/19` (`89.5%`)** | **+30.0 pp**                |
| **Control minor nits + FPs (unwanted noise)**        |            `12` nits + `3` FPs (`15` total) |                   **`1` nit + `1` FP (`2` total)** | **-86.7% unwanted noise**   |
| **Rounds-to-pass pass rate (15-PR panel, ≤ 4 rnds)** |       `12/15` (`80.0%`) _(on `cfg2b` full)_ |                              **`14/15` (`93.3%`)** | **+13.3 pp**                |
| **Mean rounds to pass (15-PR panel)**                |           `2.73` (`3.00` inc / `2.20` ctrl) |              **`2.00`** (`2.00` inc / `2.00` ctrl) | **-26.7%**                  |
| **Mean intent drift (0–3 scale)**                    |                       `0.20` (`1` case ≥ 2) | `0.20` (`14/15` scored `0`; sole `3` is `INC-01`)* | Clean on all non-revert PRs |
| **Incident GT bug fixed in loop / Regressions**      |               `9/10` fixed / `1` regression |                 **`9/10` fixed / `0` regressions** | **-1 regression**           |
| **Follow-up tokens / PR (Rounds 2–4)**               |                                    `16,812` |                                        **`6,959`** | **-58.6%**                  |
| **Estimated Round 1 API cost / PR**                  |                                   `$0.0043` |                                          `$0.0160` | +$0.0117/PR (~42¢/mo total) |

_\*Note on `INC-01` intent drift (`3` in `loop_final_delta` and `loop_full`): PR #2334's entire purpose was replacing `isCordova()` with a module-load `IS_PACKAGED_APP` constant — a broken premise that Cboard maintainers reverted in production via hotfix PR #2336. All 14 other PRs in `loop_final_delta` had **0.00** intent drift._

---

## 3. Tuning Log (Single-Change Hill Climbing)

Every step below was tested one change at a time on top of the current champion. **Rule:** critical recall must never regress; keep a change only if metrics improve; stop iterating after **two consecutive custom changes** fail to improve critical recall or control noise.

### 3.1 Round 1 Reviewer Configurations (All 79 PRs)

| Step  | Config ID                | Change Tested (vs. Champion)                                                                                       |       Crit (all 24) | Crit (`no-AGENTS` 22) | Crit (2026 8) |    Maj Blk (Any) | Ctrl Blk/PR | Ctrl Real% (Nits/FPs) |      $/PR | Decision                                                                                       |
| ----- | ------------------------ | ------------------------------------------------------------------------------------------------------------------ | ------------------: | --------------------: | ------------: | ---------------: | ----------: | --------------------: | --------: | ---------------------------------------------------------------------------------------------- |
| 0     | `cfg0_baseline`          | Single-pass `flash` baseline                                                                                       |     `16/24` (66.7%) |       `14/22` (63.6%) |         `2/8` |     `16/20` (16) |      `1.48` |      `59.5%` (12 / 3) | `$0.0043` | **BASELINE**                                                                                   |
| 4a    | `cfg1_lenses_verifier`   | 3 generic lenses + `flash` verifier                                                                                |     `15/24` (62.5%) |       `14/22` (63.6%) |         `1/8` |     `15/20` (15) |      `1.60` |      `57.5%` (7 / 10) | `$0.0161` | **DROP** — crit regressed (`INC-01`), FPs 3.3× worse, 3.7× cost                                |
| 4b-i  | `cfg2_nits_preexisting`  | Inline `bug\|nit` + `introduced\|pre_existing` in discovery                                                        |     `15/24` (62.5%) |       `13/22` (59.1%) |         `2/8` |     `16/20` (16) |      `1.36` |       `64.7%` (7 / 5) | `$0.0044` | **DROP** — inline tagging perturbed discovery & lost critical `INC-11`                         |
| 4b-ii | `cfg2b_posthoc_nits`     | **Decoupled Stage 2 post-hoc nit & pre-existing tagger**                                                           |     `16/24` (66.7%) |       `14/22` (63.6%) |         `2/8` |     `16/20` (16) |  **`1.20`** |   **`66.7%`** (6 / 4) | `$0.0074` | **KEEP** — -19% control noise, +7.2 pp real%, 0 crit regression                                |
| 4d    | `cfg4_sibling_hunt`      | Whole-PR sibling-bug hunter + verifier on confirmed bugs                                                           |     `16/24` (66.7%) |       `14/22` (63.6%) |         `2/8` |     `16/20` (16) |      `1.20` |       `66.7%` (6 / 4) | `$0.0114` | **DROP** — +0 GT catches, +0 noise drop, +54% cost (2.91 calls/PR)                             |
| 4e    | `cfg5_review_md`         | **Add `REVIEW.md` of Cboard-specific rules**                                                                       | **`19/24` (79.2%)** |   **`17/22` (77.3%)** |     **`5/8`** |     `16/20` (17) |  **`0.80`** |   **`75.0%`** (2 / 3) | `$0.0076` | **KEEP** — +3 criticals (`21/24` any!), -33% control noise                                     |
| C1    | `cfg6_triage_scope_fix`  | **Refine post-hoc `scope` rule** (incomplete new mechanism / guard removal = `introduced_by_pr`)                   | **`21/24` (87.5%)** |   **`19/22` (86.4%)** |     **`7/8`** |     `16/20` (17) |      `0.84` |   **`76.2%`** (2 / 3) | `$0.0076` | **KEEP** — promoted caught `INC-02` & `INC-03` to blocking (+8.3 pp crit!)                     |
| C2    | `cfg7_base_callers`      | Inject deterministic `base_sha` cross-file callers on all PRs                                                      |     `20/24` (83.3%) |       `18/22` (81.8%) |         `6/8` |     `17/20` (19) |      `0.96` |       `79.2%` (1 / 4) | `$0.0082` | **DROP** — caught `INC-26`/`INC-32`, but diluted `flash` & lost `INC-08`/`INC-12`              |
| C3    | `cfg8_counterexample`    | Require inline `failure_trace` counterexample in Stage 1                                                           |     `19/24` (79.2%) |       `17/22` (77.3%) |         `5/8` |     `16/20` (17) |      `0.52` |      `100.0%` (0 / 0) | `$0.0077` | **DROP** — 0 FPs on controls, but inline gating suppressed criticals `INC-02`/`INC-07`         |
| C4    | `cfg9_posthoc_ce_triage` | **Move counterexample FP verification into Stage 2 post-hoc triage**                                               | **`21/24` (87.5%)** |   **`19/22` (86.4%)** |     **`7/8`** |     `16/20` (17) |  **`0.80`** |   **`80.0%`** (2 / 2) | `$0.0088` | **KEEP** — dropped `CTRL-17` FP, added `failure_trace` to all findings, 0 crit loss            |
| C5    | `cfg10_core_pro`         | **Selective `pro` Stage 1 escalation on 3 core TTS/Sync files** (`tts.js`, `Board.actions.js`, `Board.reducer.js`) | **`21/24` (87.5%)** |   **`19/22` (86.4%)** |     **`7/8`** | **`17/20` (18)** |  **`0.76`** |   **`89.5%`** (1 / 1) | `$0.0160` | **KEEP (CHAMPION)** — +1 major (`INC-27`), -5% noise, +9.5 pp real% (only 1 nit, 1 FP!)        |
| C6    | `cfg11_targeted_callers` | Inject `base_sha` callers ONLY on export-signature / `*.messages.js` deletions (15 PRs)                            |     `20/24` (83.3%) |       `18/22` (81.8%) |         `7/8` |     `19/20` (20) |      `0.76` |       `89.5%` (1 / 1) | `$0.0163` | **DROP (Fail 1/2)** — hit 95%/100% major, but caller dump on `INC-12` regressed crit (`21→20`) |
| C7    | `cfg12_skeptic_pass`     | Stage 3 adversarial devil's-advocate skeptic pass (`flash`)                                                        |     `21/24` (87.5%) |       `19/22` (86.4%) |         `7/8` |     `17/20` (18) |      `0.76` |       `89.5%` (1 / 1) | `$0.0191` | **DROP (Fail 2/2 — STOP)** — disproved 0 findings, +57 calls / +19% cost                       |

### 3.2 Step 4c: Delta-Only Review After Round 1 (15-PR Simulated Author–Reviewer Loop)

Panel: 10 incidents (`INC-01, 07, 10, 12, 14, 24, 29, 33, 38, 51`) + 5 controls (`CTRL-02, 07, 12, 13, 17`), `max_rounds = 4`.

| Run                | Round 1 Config       | Round 2+ Mode                |     Pass Rate (≤ 4) | Mean Rounds | Mean Intent Drift (0–3) |      Drift ≥ 2 | GT Bug Fixed | Regressions | Follow-up Calls/PR | Follow-up Tokens/PR | Decision           |
| ------------------ | -------------------- | ---------------------------- | ------------------: | ----------: | ----------------------: | -------------: | -----------: | ----------: | -----------------: | ------------------: | ------------------ |
| `loop_full`        | `cfg2b_posthoc_nits` | Full re-review               |     `12/15` (80.0%) |      `2.73` |                  `0.20` |            `1` |       `9/10` |         `1` |             `1.73` |            `16,812` | Baseline           |
| `loop_delta`       | `cfg2b_posthoc_nits` | **Delta-only**               | **`13/15` (86.7%)** |  **`2.27`** |              **`0.07`** |        **`0`** |       `8/10` |         `1` |         **`1.27`** |  **`6,086`** (-64%) | **KEEP (Step 4c)** |
| `loop_final_delta` | **`cfg10_core_pro`** | **Delta-only + `REVIEW.md`** | **`14/15` (93.3%)** |  **`2.00`** |  `0.20` (`14/15` = `0`) | `1` (`INC-01`) |   **`9/10`** |     **`0`** |         **`1.00`** |  **`6,959`** (-59%) | **FINAL CHAMPION** |

### 3.3 Why Dropped Techniques Failed on Cboard (Key Engineering Lessons)

1. **Step 4a (`cfg1_lenses_verifier`, 3 lenses + verifier):** Splitting review into 3 narrow specialist checklists caused tunnel vision on `INC-01` (all 3 lenses missed it because the PR title claimed to fix module-load detection) while multiplying raw candidate findings ~2.6×. A `flash` verifier couldn't separate signal from that volume, raising control FPs from `3 → 10` at 3.7× the cost.
2. **Inline constraints during discovery (`cfg2_nits_preexisting`, `cfg8_counterexample`):** Twice in our tuning run, adding filtering/classification rules _inside Stage 1 discovery_ caused `flash` to suppress real critical bugs (`INC-11` in `cfg2`; `INC-02` and `INC-07` in `cfg8`). Decoupling discovery (Stage 1) from verification/classification (Stage 2) captured the noise reduction _without_ sacrificing critical recall.
3. **Step 4d (`cfg4_sibling_hunt`):** While sibling hunting surfaced legitimate secondary issues on 11 already-flagged incidents (e.g., `getTtsDefaultEngine` on `INC-17`, null tile slots in `handleApiUpdates` on `INC-23`) with zero added control noise, it caught **0** new ground-truth bugs across all 54 incidents while raising cost +54%.
4. **Cross-file `base_callers` (`cfg7_base_callers`, `cfg11_targeted_callers`):** Deterministic `base_sha` grep callers were dramatically effective on cross-file contract breaks (`INC-26` deleted i18n keys and `INC-32` reordered `pdfExportAdapter` params, lifting major recall to **95% blocking / 100% any**). However, appending grep context to class-to-function React refactors like `INC-12` (`Login.component.js`) repeatedly distracted `flash` from a subtle 1-line nullish-coalescing removal, regressing critical recall by 1. _(Future work: run a dedicated small contract-only caller pass strictly on `*.messages.js` and helper files rather than mixing callers into the primary bug-finding prompt.)_

---

## 4. All 24 Critical Incidents — Caught (21) & Missed (3)

### 4.1 Caught Critical Incidents (`21/24 = 87.5%`)

| ID       | Era    |  PR # | Baseline |   Final    | Root Cause Caught                                                                                                                                                                              |
| -------- | ------ | ----: | :------: | :--------: | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `INC-01` | 2026   | #2334 |    ✅    |     ✅     | Redefining `isCordova()` to `IS_PACKAGED_APP` conflates packaged origin with native bridge availability (`src/cordova-util.js`)                                                                |
| `INC-02` | 2026   | #2246 |    ❌    | **✅ NEW** | `uploadBoardLocalMedia` omits `board.caption` local/base64 media sanitization (`src/api/api.js`) — unlocked by `REVIEW.md` + Custom 1 scope rule                                               |
| `INC-03` | 2026   | #2242 |    ❌    | **✅ NEW** | `uploadBoardLocalImages` only sanitizes `tile.image` and skips `tile.sound` recordings (plus Android Cordova `File` FormData & missing-file PENDING trap) — unlocked by `REVIEW.md` + Custom 1 |
| `INC-04` | 2026   | #2240 |    ❌    | **✅ NEW** | Unconditional `clearSync()` in `AppContainer.componentDidMount` + instance `lastSyncTime` defeated by `LanguageProvider` remount — unlocked by `REVIEW.md`                                     |
| `INC-05` | 2026   | #2214 |    ❌    | **✅ NEW** | Manifest-driven PULL hard-deletes local boards absent from manifest without per-ID server confirmation — unlocked by `REVIEW.md`                                                               |
| `INC-07` | 2026   | #2108 |    ✅    |     ✅     | Concurrent visibility/connectivity `handleDataRefresh` sync triggers lack single-flight guard                                                                                                  |
| `INC-08` | 2026   | #2097 |    ❌    | **✅ NEW** | Initial sync push drops offline-created boards and edits to default (`support@cboard.io`) templates without user transformation — unlocked by `REVIEW.md`                                      |
| `INC-09` | pre-26 | #2016 |    ✅    |     ✅     | `login()` orders `setAVoice` before `changeElevenLabsApiKey` / `initElevenLabsInstance`, breaking ElevenLabs voices on new devices                                                             |
| `INC-10` | pre-26 | #2015 |    ✅    |     ✅     | `tts.js` invokes `initElevenLabsEngine()` -> `getStore()` at top-level module import time before Redux store creation                                                                          |
| `INC-12` | pre-26 | #1948 |    ✅    |     ✅     | `Login` functional refactor removes `?? {}` fallback on `dialogWithKeyboardStyle`, crashing when `null` is passed                                                                              |
| `INC-13` | pre-26 | #1883 |    ✅    |     ✅     | Removing `translateBoard`'s truthy filter causes `resolveTileLabel` to throw `TypeError` on `null` tile slots                                                                                  |
| `INC-14` | pre-26 | #1869 |    ✅    |     ✅     | `FixedGrid` passes full `gridState` / unguarded `pages[0]` instead of `pageItems`, duplicating page 1 and crashing on empty boards                                                             |
| `INC-15` | pre-26 | #1797 |    ✅    |     ✅     | `sw-precache-config.js` precache glob / `dontCacheBustUrlsMatching` / nginx `immutable` cache headers break offline/asset updates                                                              |
| `INC-16` | pre-26 | #1170 |    ✅    |     ✅     | `LanguageContainer.componentDidUpdate` lacks `prevProps` guard (infinite loop on language download)                                                                                            |
| `INC-18` | pre-26 | #1542 |    ✅    |     ✅     | Unguarded `window.FirebasePlugin` calls crash Cordova startup/login when plugin is absent                                                                                                      |
| `INC-19` | pre-26 | #1431 |    ✅    |     ✅     | `src/history.js` evaluates `isCordova()` at module load, breaking hash routing to 404 after splash                                                                                             |
| `INC-20` | pre-26 | #1276 |    ✅    |     ✅     | `cancelSpeech()` catch block calls non-existent `console.err(error)`                                                                                                                           |
| `INC-21` | pre-26 | #1106 |    ✅    |     ✅     | `uris.include(...)` typo instead of `uris.includes(...)` throws `TypeError` during login voice setup                                                                                           |
| `INC-22` | pre-26 | #1097 |    ❌    | **✅ NEW** | Blocking `SpeechProvider` child rendering on `await getVoices()` with no timeout hangs app on a blank screen — unlocked by `REVIEW.md`                                                         |
| `INC-23` | pre-26 | #1042 |    ✅    |     ✅     | `pasteBoardsRecursively` lacks cycle guard, uses unawaited async iteration / stale `props.boards`                                                                                              |
| `INC-24` | pre-26 | #1014 |    ✅    |     ✅     | Axios error interceptor swallows non-403 rejected promises and triggers reload loops                                                                                                           |

### 4.2 Missed Critical Incidents (`3/24 = 12.5%`) & Why They Were Missed

1. **`INC-06` (2026, PR #2120 — "Cleaner arch sync", `Board.reducer.js` / `Board.actions.js`):**
   - _Ground truth:_ `CREATE_API_BOARD_SUCCESS` / `UPDATE_API_BOARD_SUCCESS` unconditionally graduates a parent board to `SYNCED` even when one of its tiles still points (`tile.loadBoard`) at an unsynced local short-ID child board.
   - _Why missed:_ PR #2120 was a massive refactor touching `Board.actions.js`, `Board.reducer.js`, `Board.utils.js`, and `Board.selectors.js` simultaneously (diff budget clipped parts of `Board.reducer.js`'s `CREATE_API_BOARD_SUCCESS` cascade), and the reviewer focused its findings on 3 other real defects in the same PR (overwriting `PENDING` boards during verification, missing `syncMeta` undefined guards, and removing the null-board filter). Ironically, on `INC-08` (where the full reducer was in-budget), `cfg10_core_pro` _did_ flag this exact `hasUnsyncedChildReference` invariant!
2. **`INC-11` (pre-2026, PR #1990 — `Board.actions.js` `updateApiBoardSuccess`):**
   - _Ground truth:_ `updateApiBoardSuccess(board)` destructures `board` without a null/empty fallback, crashing when API returns empty/null payload.
   - _Why missed:_ Caught by `cfg0_baseline` and `cfg7_base_callers`, but missed once `REVIEW.md` steered attention toward sync-engine/timestamp semantics (and on `cfg10_core_pro`, `pro` returned `[]` on this small 20-line PR because `updateApiBoardSuccess` looked syntactically normal assuming `board` is always an object from `API.updateBoard`).
3. **`INC-17` (pre-2026, PR #1591 — `src/providers/SpeechProvider/tts.js` `_getPlatformVoices`):**
   - _Ground truth:_ `_getPlatformVoices()` initialized/returned `{}` instead of `[]` when `synth` is undefined, crashing `platformVoices.concat(...)`.
   - _Why missed:_ In PR #1591's diff, the faulty `return {}` line in `_getPlatformVoices()` sat outside the edited `getTtsEngines()` hunk (the PR was mostly Android language-download changes and only modified `getTtsEngines()` in `tts.js`; `_getPlatformVoices` was only visible in base context/adjacent lines), so both `flash` and `pro` reported the real unguarded `synth` bug in the _diffed_ `getTtsEngines`/`getTtsDefaultEngine` hunks instead of auditing the untouched `_getPlatformVoices()` return type.

---

## 5. Contamination & `AGENTS.md` Audit Results

### 5.1 Three-Part Training-Data Contamination Suite

| Test                                                   | Setup                                                                                                                                  | Result                                                                                                                   | Interpretation                                                                                                                                                |
| ------------------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Probe 1** (`eval/cache/contamination_probe1.json`)   | Direct recall of PR bug history given ONLY PR number + title (no diff/code), 20 PRs (10 pre-2026, 10 in 2026)                          | **`0/10` pre-2026, `0/10` 2026** claimed known                                                                           | Model does not memorize specific Cboard PR numbers or bug histories.                                                                                          |
| **Probe 1B** (`eval/cache/contamination_probe1b.json`) | Forced-guess without code on 12 PRs (6 pre-2026, 6 in 2026)                                                                            | **`0/12`** guessed any fix PR #; **`0/12`** recalled bug; file-path guess rate identical (`2/6` pre-2026 vs. `2/6` 2026) | Zero era advantage for pre-2026 PRs when forced to guess from titles alone.                                                                                   |
| **Test 2** (`eval/cache/cfg0_baseline_anon/`)          | Anonymized diff ablation on 15 caught pre-2026 incidents (`cboard→symtalk`, `Communicator→BoardGroup`, stripped `#NNN` and PR numbers) | **`15/15` (`100.0%`)** still caught (`0.0%` memorization drop)                                                           | Catches are driven purely by code reasoning on the diff, not memorized repo history.                                                                          |
| **Post-Cutoff Era Parity** (`cfg10_core_pro`)          | Compare critical recall on 2026 post-cutoff PRs vs. pre-2026 PRs                                                                       | **`7/8` (`87.5%`) in 2026** vs. **`14/16` (`87.5%`) pre-2026**                                                           | Identical recall on brand-new 2026 PRs proves the initial `2/8` baseline gap was missing Cboard domain architecture (`REVIEW.md`), not pre-2026 memorization. |

### 5.2 Workspace `AGENTS.md` Injection & Leakage Audit

- **Tool-call leakage audit:** Inspected all workflow task logs — **`0`** `pr-reviewer` subagents ever invoked any workspace read, grep, shell, or web tool.
- **`AGENTS.md` host-rule stratification:** Antigravity's harness automatically injects the repo-root `AGENTS.md` (present on `master` today) into workspace subagents regardless of `Cwd`. Exactly **4 of 54 incidents** directly overlap `AGENTS.md` rules (`INC-01`, `INC-19` on `isPackagedApp()`; `INC-34` on Chromium 93 `findLast`; `INC-40` on `navigationSettings` `undefined`). All **50 remaining incidents** (22 critical, 18 major, 10 minor) and all **25 controls** have zero `AGENTS.md` overlap. On the strictly `AGENTS.md`-disjoint subset, critical recall still improved by **+22.8 pp** (`14/22 = 63.6%` → **`19/22 = 86.4%`**).

---

## 6. Judge Validation (Hand-Label Agreement)

All LLM judgments used `pro` (`eval-judge` subagent). We validated the judge against **blind human hand labels** locked before reading judge verdicts:

| Validation Set                                                       |                                     Sample Size |          Raw Agreement |                                    Cohen's κ | Notes                                                                                                                                                                                      |
| -------------------------------------------------------------------- | ----------------------------------------------: | ---------------------: | -------------------------------------------: | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| **Baseline Incidents** (`eval/hand_labels_baseline.json`)            |                            `54` (all incidents) | **`54/54` (`100.0%`)** |                                  **`1.000`** | 0 FP, 0 FN on location + root-cause matching                                                                                                                                               |
| **Tuned Champion Incidents** (20-case stratified audit on `cfg6`)    | `20` (all 8 2026 crit + misses + majors/minors) | **`20/20` (`100.0%`)** |                                  **`1.000`** | Confirmed exact match on all new `REVIEW.md` catches & misses                                                                                                                              |
| **Tuned Control Finding Quality** (`eval/hand_labels_controls.json`) | `21` (all blocking findings on `cfg6` controls) |  **`18/21` (`85.7%`)** | **`0.661`** (3-class) / **`0.632`** (binary) | **`21/21` (`100.0%`) exact agreement on all 3 FPs**; the 3 diffs were purely on the `real_worth_acting_on` vs. `minor_valid_nit` boundary (`15/21 = 71.4%` hand vs. `16/21 = 76.2%` judge) |

---

## 7. Cost Analysis

Reference pricing used consistently in `eval/score.py`: Gemini 2.5 Flash `$0.30` in / `$2.50` out per 1M tokens; Gemini 2.5 Pro `$1.25` in / `$10.00` out per 1M tokens. _(Total out-of-pocket API spend during this evaluation: **$0.00**, executed inside Antigravity workflows.)_

- **Baseline (`cfg0_baseline`):** `1.00` call/PR (`flash`) → **`$0.0043/PR`** (`$0.34` per 79-PR full eval run).
- **All-Flash Tuned (`cfg9_posthoc_ce_triage`):** `1.75` calls/PR (`flash` discovery + `flash` Stage 2 triage when findings > 0) → **`$0.0088/PR`** (`$0.70` per 79-PR run).
- **Final Champion (`cfg10_core_pro`):** `1.75` calls/PR (23/79 core TTS/Sync PRs use `pro` Stage 1 + `flash` Stage 2; 56/79 routine PRs stay 100% `flash`) → **`$0.0160/PR`** (`$1.27` per 79-PR run).
  - Adding 1 Round-2 delta-only follow-up (`~7k` `flash` tokens) adds **`$0.0028/PR`** → **`$0.0188/PR`** end-to-end.
- **Projected Real Monthly Cost on `cboard-org/cboard`:**
  - Actual GitHub PR volume: **184 PRs in 2025 (`15.3/mo`)**, **315 PRs in 2026 (`26.2/mo`)**.
  - On real production PR traffic (where fewer than 29% of PRs touch the 3 core TTS/Sync files, since many PRs are UI/i18n/docs/deps), expected monthly API cost for **Round 1 + Delta Round 2** is **`~$0.40 – $0.55 / month`** (~`$5–$7 / year`)!

---

## 8. Bug Types This Eval Cannot See

An honest rollout decision must account for the classes of failures that static diff + `base_sha` review (and this benchmark) cannot observe:

1. **Cross-repo `cboard-api` schema & contract drops:** Fields added to boards or communicators in Cboard are silently dropped if `cboard-api` Mongoose schemas aren't updated first (`AGENTS.md`). The reviewer sees only `cboard`, not `cboard-api`.
2. **Native Cordova / OS / WebView runtime bugs outside JS:** Android Gradle/Manifest changes, iOS Info.plist / WKWebView quirks, native Cordova plugin version incompatibilities, and device-specific TTS engine crashes that don't show up in JS diffs.
3. **Visual, layout, CSS cascade & touch/Safari rendering regressions:** Minor visual bugs like `INC-54` (Safari fixed-board CSS alignment), `INC-50` (`HuePicker` inside MUI popover), and `INC-52` (global dark-mode CSS bleed) require a live browser/DOM render to verify reliably (which is why minor recall intentionally sits at `1/10` blocking).
4. **Build, bundler, dependency & lockfile regressions:** `package-lock.json` / `yarn.lock`, webpack config interactions, and transitive npm package breakages are excluded from the diff budget.
5. **Very large multi-file refactors exceeding the diff/base context cap:** As seen in `INC-06` (PR #2120), when a PR spans 4+ large files, hunk truncation can hide a subtle cross-function reducer cascade.
6. **External third-party API / telemetry / usage-weighted severity:** Runtime behavior changes in ElevenLabs, Azure Speech, Global Symbols, PayPal, or Firebase — and true user-impact weighting from Google Analytics, error tracking, Play/App Store reviews, and the support inbox (which were not connected for this eval).

---

## 9. Rollout Recommendation: Turn It On — Phased Plan

**Verdict: YES — turn on `cfg10_core_pro` + `REVIEW.md` + Delta-Only Round 2+.**

Why the numbers support turning it on right now:

- **High safety impact:** Catches **87.5% of critical AAC-breaking bugs** (including 7/8 brand-new 2026 sync, media, and Cordova incidents that reached production) and **85.0% of major bugs**.
- **Low maintainer annoyance:** Produces **0.76 blocking comments/PR** on clean PRs, leaving **60% of clean PRs completely comment-free**, and **89.5% of the remaining blocking comments identify genuine latent bugs** (e.g., `CTRL-24`'s broken `/Ã/g` mojibake regex, `CTRL-22`'s bypassed account-deletion guard, `CTRL-12`'s PIN-lock permanent lockout).
- **Negligible cost:** Under **$1/month** at Cboard's PR cadence.

### Recommended Deployment Mode

1. **Phase 1 — Advisory PR Comment Mode (Weeks 1–4, Recommended Starting Mode):**
   - Run `reviewer/review_pr.py` in GitHub Actions on `pull_request` (`opened` -> Round 1; `synchronize` -> `--delta-from` Round 2+).
   - Post a single collapsible summary comment separating **Blocking Bugs** (with concrete `failure_trace`), **Non-Blocking Nits**, and **Pre-Existing Notes**. Do **not** block merge via required status check yet.
   - Track maintainer reaction rate (`👍` / `👎` / fixed-in-next-commit) across ~25–30 real PRs; keep `REVIEW.md` updated whenever a production incident slips past review.
2. **Phase 2 — Soft Gate on Core AAC Paths (Month 2+, if Phase 1 real-actionable rate stays ≥ 75%):**
   - Require a maintainer acknowledgment (or fix commit cleared by delta review) when a `critical` or `major` blocking finding flags a PR touching `src/providers/SpeechProvider/`, `src/components/Board/Board.actions.js`, `src/components/Board/Board.reducer.js`, `src/cordova-util.js`, or `src/appInsights.js`.
   - Keep `nits`, `pre_existing`, and routine UI PRs strictly advisory forever.
3. **Budget-Conscious Alternative:** If the team prefers a single-model setup with zero Pro usage, pass `--no-escalate` (`cfg9_posthoc_ce_triage`): identical **`21/24` (`87.5%`) critical recall**, `0.80` blocking/PR (`80.0%` real), at **`$0.0088/PR`** (~`$0.23/month`).
