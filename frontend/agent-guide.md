# `frontend/` — the React app

Vite + React 19 + TypeScript (strict) + Tailwind 3 + TanStack Query + Recharts + React Router.
Implements design direction **B "Casebook"** (boards in the exploration project:
`BExplore`, `BStates`, `BRules`, `BEvals`): one centred 820 px reading column, hairline rules, no
cards. The canonical design (as built) is kept by the main session in `design/`, not here.

Run: `make dev` (API + web), or `make api` and `make web` separately; web is
<http://localhost:5173>, `/api` is proxied to `:8000` (`vite.config.ts`). `FSM_LLM_MODE=replay`
gives a keyless demo (only questions with a saved replay response answer; see `tests/agent-guide.md`).
One-command run: `make app` builds `dist/` and the API serves it with the API at <http://localhost:8000>
(`FSM_LLM_MODE=replay make app` for a keyless demo). Checks: `make web-lint` (tsc + eslint),
`make web-test` (vitest), `make web-build`.

## Structure

| Path | What |
|---|---|
| `src/api/types.ts`, `client.ts` | Types mirroring `src/fsm_assistant/api/models.py`; `api.*` fetch client; every request carries `X-FSM-Session` (a UUID in `sessionStorage`, `fsm.session.v1`; omitted if storage is blocked); `api.query(sql, fromSql)` sends the answer's SQL so the server logs an edit; `api.logRuleSaved` posts the `rule_saved` usage event (fire-and-forget, errors swallowed); `ApiError {status, code, reason}` normalises `{"detail": {"error", "reason"}}` and FastAPI 422s; `errorReason(e)` is the message to show for any failed request |
| `src/lib/investigations.ts` | Investigation store (T-73) in `localStorage` `fsm.investigations.v1` (`{investigations, currentId}`): types (`Entry`, `Investigation`, `Reused`), `saveStore`/`loadStore` (done answers only, rows capped at 200, empty ones never saved, write errors swallowed), `titleFrom`, `historyOf`, and the T-79 reuse rule (`findReusable`, `suggest`) |
| `src/lib/session.tsx` | `SessionProvider`: all investigations + the current one (saved after every change), `ask()` (`allowReuse`, `history` override), `reuse`, `suggest`, new/open/archive/rename, notice strip, model choice, session cost of the current one; `useModels()` (the one `GET /api/models` query) and `useModelLabel` |
| `src/lib/chart.ts` | `planChart`: which hero visual a result gets (figures / bars / line / table); `ChartData`, `labelOf` shared by `HeroChart` and `LineChartView`; `ratePoints` (rate → percent points) is used by `HeroChart`'s bars only. The base-rate label uses `fmtPoints` like the bar labels, so it matches them (2 decimals below 1%, 1 above) |
| `src/lib/text.ts` | `findingOf` (summary else explanation), `keyPhrase` highlight heuristic, `deriveChoices` (clarification options), `suggestRephrase`, `capitalize` |
| `src/lib/verdict.ts` | `judge`: the API's verdict (`evaluation.verdict`) plus the headline sentence; never re-judges. `windowOf(windows, name)` for any discovery/holdout lookup |
| `src/lib/rulebook.ts` | Rule book in `localStorage` (`fsm.rulebook.v1`) |
| `src/lib/sql.tsx`, `format.ts` | SQL highlighter; number/window formatting (`fmtPct`/`fmtPoints`, `fmtLift` "4×", `fmtPerDay`, `plural(n, 'row')`, `humanize` for column names, `windowLabel` "Jan–Jul", `windowLabelYear` "Jan–Jul 2019"). Format here, not inline in components |
| `src/lib/windows.ts` | `useWindows()`: scoring-window labels from `GET /api/schema` `windows`, with the standard split as loading/error fallback. Use it for any window text; never hard-code months |
| `src/lib/replay.ts`, `components/ReplayQuestions.tsx` | Questions with a saved replay response, from `GET /api/replay/questions` as clickable suggestions (replay banner, "Replay · not recorded" state) |
| `src/components/` | `Shell` (header: mode, session cost, all-time spend from `GET /api/spend`, invalidated after each answer and rule proposal, with its breakdown in the tooltip; replay banner), `AnswerCard` (every answer state + `EarlierEntry`), `HeroChart` (+ `LineChartView`, the only Recharts importer, lazy-loaded), `HowIGotThis`, `Assumptions`, `Composer` (combobox with "Asked before" suggestions), `InvestigationSwitcher` (the "Investigations · N" drop-down), `SlopeChart`, `DataTable`, `ui.tsx` (icons, button class strings, tabs) |
| `src/pages/` | `Explore`, `Rules`, `Evals` |
| `src/fixtures/` | API response fixtures (`raw/*.json` captured, `index.ts` re-exports + hand-written), `evals.ts` the captured oracle run (shown on the Evals page when the server has no report) and a test-only live report |
| `src/test/` | Vitest + Testing Library; `helpers.tsx` has `mockApi` (a fetch router over the fixtures), `renderApp` |
| `scripts/capture-fixtures.sh` | Re-captures `fixtures/raw/*.json` from a running API |

## How it maps to the API

- **Explore** → `POST /api/ask` with `{question, model, history}`; `history` is the last 5
  answered turns (`{question, sql}`, the rerun SQL if the user edited it). `summary` (fallback
  `explanation`) is the big finding; its first sentence is large, the rest secondary.
- **Answer states** come from `status` plus HTTP errors: `ok` (0 rows → the "0" state),
  `explained` (a question about the data or method: "About the data and method · no SQL run" and
  the explanation as the finding; no rule band), `needs_clarification`, `unanswerable` ("Not in the data · no SQL run" and the model's
  `missing` sentence; no reply box, no rule band), `failed` (guard/execute stage from `attempts[-1].stage`),
  `refused`; 503 `llm_unavailable`; 404 `no_recording`; anything else a generic sentence. The API
  answers in one response, so "working" is an indeterminate line; the attempts appear afterwards
  ("repaired on attempt 2 of 3") from `attempts[]`.
- **Hero chart**: one row → big figures; a time-named column with ≥ 3 rows → Recharts line; a
  label + a rate-named column → ranked bars (top three accent) with a dashed base-rate line; other
  label + number → ranked bars on a count column; else the table. The base rate is the overall
  labelled fraud rate, `base_rate` (a fraction) on the ask response: no extra request.
- **Assumptions** are the API's free-text strings; each is a button. Changing one re-asks via
  `/api/ask` with `"<question>\n\nAssumption change: instead of "old", use "new"."` (the earlier
  answer is already in `history`). `reaskQuestion`, `originalQuestion` and `questionTitle` in
  `Assumptions.tsx` own that format: read a question back through them, never with an inline `split`.
- **Query details**: SQL tab (copy; edit → `POST /api/query`, which replaces the shown rows and is
  marked "edited by you"), Table tab, Run details (model, attempts, time, cost, tokens).
- **Rules** → hand-off from Explore via router state `{insight, contextSql, fromQuestion,
  fromNumber}` → `POST /api/rules/propose` once per navigation; WHERE edit →
  `POST /api/rules/evaluate`. Every figure shown is from the evaluation, never from the model's text.
- **Verdict**: the stamp ("Holds up" / "Does not hold up") is the API's `evaluation.verdict`,
  judged in the core (`rules.judge`, thresholds there, T-64) so the UI and the rule evals agree;
  its `reasons` show as a quiet line under the stamp. `verdict.ts` only writes the headline. Warnings (e.g. "flags
  no transactions") come from the API too.
- **Figure check** (T-65): under the finding, a quiet line from the answer's `grounding`: "All
  figures match the query results" or "N figures not found in the results: …"; nothing when
  `grounding.checked` is false (no summary) or `grounding.figures` is 0 (nothing to check).
- **Rule book**: `localStorage` only — there is no save endpoint. Rows upsert on the WHERE clause. Every non-Rejected save also posts a `rule_saved` usage event (`POST /api/events`) from `useRuleBook().save`, for the online metrics; the report counts distinct (session, clause), so re-saves and delete-then-save do not inflate it. The session id falls back to a `Math.random` id where `crypto.randomUUID` is missing (plain http).
- **Evals** → `GET /api/evals/latest` (newest `evals/results/*/summary.json`). A run renders
  as a report: stamp by mode ("Oracle run · no model called" dashed plum; "Live run · date";
  "Replay of a live run · date"), the recommendation (or the oracle pipeline-check line) as the
  headline, a dot plot of accuracy by category (one mark per model, first model on top), model
  table (recommended row tinted), safety layers, rules on the time split. On 404 (no run) it shows
  the real oracle run captured in `fixtures/raw/evals_latest_oracle.json`, stamped "Captured
  oracle run · no model called" with a note to run `make eval-offline` / `make eval`; any other
  failure is an error state (`role="alert"`), never data. There are no invented numbers (T-61: the
  old "illustrative" board with Sonnet 85% etc. was removed). "Run eval" stays disabled: evals run from the command line.
  Fixtures: `raw/evals_latest_oracle.json` (captured from a real oracle run) and
  `evalsLatestLiveForTests` (hand-written, made-up numbers, tests only).

## Copy style

All user-visible text is professional, neutral and terse (T-31). Rules:

- Labels over sentences. No first or second person ("I read…", "Let's…", "Want me to…?"), no
  pleasantries, apologies, exclamation marks or emoji.
- Sentence case for labels and buttons; buttons start with a verb ("Run eval", "Copy SQL",
  "Create rule from finding", "Submit answer").
- State facts with numbers and units: "Blocked by safety check after 3 attempts", not "Sorry,
  that didn't work".
- Keep terminology consistent: discovery window (Jan–Jul 2019), holdout window (Aug–Oct 2019),
  precision, recall, lift, alerts, unlabelled, "Query details" (the disclosure under an answer).
- Model text (summary, explanation, assumptions, rationale) follows the same register; the
  prompts in `src/fsm_assistant/prompts.py` instruct it. Assumptions render as a list with the
  first letter capitalised for display only (the stored text is unchanged).
- API `reason` strings carry no filesystem paths or internal keys (`no_recording` is
  path-free; the key and path go to the server log).

## Design tokens

Tailwind theme (`tailwind.config.js`): paper `#F1F2EC`, ink `#17201C`, ink2 `#46514B`, ink3
`#5A655F`, rule `#D3D7CD`, accent `#0A6652` (deep `#074A3B`, tint `#DCEBE4`), well `#E6E9E0`, mute
`#87918A`, highlighter `#F3D35B` (**only** the key phrase and the "Fraud" label), plum `#8C2B4A`
(stopped states, the oracle and captured-run stamps, "Does not hold up"). Fonts: `font-serif` Newsreader
(headings, findings, big numbers), `font-sans` Public Sans, `font-mono` JetBrains Mono — loaded
from **Google Fonts** by a `<link>` in `index.html` (Newsreader with its optical-size axis, roman
and italic 400–600; Public Sans 400–700; JetBrains Mono 400/500). The user chose this over the
bundled `@fontsource` copies on 2026-12-06 (T-72): they render better. The cost is one request
to Google per page load, which the README's Safety section states.
SQL token classes `.kw .str .num .cm` are in `index.css`.

## Fixtures

`src/fixtures/raw/*.json` are **captured**: `FSM_LLM_MODE=replay` API against the real working DB
(`var/fsm.db`), so SQL and numbers are real, but the model responses behind them are the
recordings in `tests/fixtures/llm` (hand-authored) and, before 2026-12-06, the then
hand-authored demo set (the demo set is now recorded from Sonnet; re-capture to show it).
Hand-written in
`fixtures/index.ts`: `askRate` (the board's rate question, with a summary), `askNoRows`,
`askReasked`, `ruleFlagsNothing`, `errLlmUnavailable`, `proposalClarify`, `replayQuestions`, `healthLive`. Captured
2026-12-06 (T-55/T-56): `ask_happy` and `ask_repair_guard` carry the demo summaries; the other
captured answers have `summary: null` (test recordings only), so they show the explanation as the
finding; `models.json` lists only Sonnet (replay mode). The `grounding` and rule `verdict` /
`warnings` fields (T-64/T-65) were added to the captured files by running the core's
`check_grounding` / `judge` / warnings on their own rows and windows, exactly what the API now
returns; a re-capture reproduces them. `askRate`'s board summary quotes figures not in its rows
(the base rate, sums), so its grounding lists four. Re-capture: start
`FSM_LLM_MODE=replay make api`, run `bash frontend/scripts/capture-fixtures.sh`
(`FSM_API_URL=http://localhost:8020` for an API on another port), then re-run `make web-test`.
Tests never touch the network: `test/setup.ts` replaces `fetch` with a throwing stub and
`mockApi` routes `"METHOD /path"` to fixtures.

## Investigations (T-73) and reuse (T-79)

- An investigation is an Explore session, switched from the drop-down under the title (no page, no nav item); **archive only, never delete**. Saved in this browser only; a reload reopens the current one with its saved answers (no re-run). Storage keys: `fsm.investigations.v1` (investigations + current id), `fsm.rulebook.v1` (rules now carry optional `investigationId`/`investigationTitle`; the rule book row shows `From "<title>" →`; re-saving a rule keeps an existing link).
- Saved answers keep at most 200 rows (`SAVED_ROW_CAP`); `row_count` stays true. Archived investigations beyond the newest 20 (`KEEP_ARCHIVED_ROWS`) keep question, SQL and `row_count` but no rows (the write retries with none kept when the browser refuses). The UI does not yet say when rows shown come from a trimmed saved copy.
- **Saving and tabs:** `saveStore` merges with what is already stored (`mergeStored` / `mergeInvestigation`): investigations another tab saved are added; for the same investigation, entries merge by id and the copy with the newer entry `updatedAt` wins (a tie prefers the finished one), while the title and the archived flag each merge by their own stamp (`titleAt`, `archivedAt`). So every patch, replace, rerun, rename, archive and unarchive must set its stamp, or another tab reverts the change. Entry ids are unique random strings (`newEntryId`); `loadStore` migrates older stores (numeric ids, no stamps) to deterministic ids (`<investigation id>-m<old id>`, de-duplicated by index), so every load and every tab derives the same ids; never use random ids there or each load duplicates the answers. A patch that is empty, or touches only transient flags (`reused.again` / `againNote`, never saved), does not stamp; a local in-flight ask-again or re-run is kept when another tab's copy is merged. Test fixture `legacyInvestigation` is the old shape. The open investigation is merged, never replaced, on a `storage` event. Old archived rows are trimmed after merging. A refused write sets `saveFailed`: the meta line, the drop-down footer and the new-investigation strip say "Not saved: browser storage is full".
- **What counts as saved:** `isSaved` = at least one finished answer. An investigation with only failed/pending questions is not listed, not announced, and is dropped (`prune`) when left. Unknown ids (a rule linked to an investigation lost to quota) are ignored by `openInvestigation`; the rule book shows `From "<title>" (no longer saved)` as text.
- **"Ask the model again"** keeps the reused answer on screen until the fresh one is done, then replaces it in place (same id, position and start time) with the reused answer's model and original history.
  - The strip says "Asking the model…" meanwhile; on failure it shows "Ask again failed: <reason>" and the reused answer stays.
  - The button is disabled while any model call runs, while the entry's SQL re-run runs, and while a "Run edited SQL" request is in flight. SQL editing on the card is disabled while the ask-again runs.
  - If the entry's `rerun` changed since the ask started, the fresh answer is not applied: the strip says "Kept your edited SQL; ask again to replace it."
  - Asking unarchives the investigation at the start, never at completion. A failed or no-op ask-again does not bump `updatedAt`.
  - `HowIGotThis` is keyed on the answer's SQL, so a replaced answer does not keep an old editor draft.
- **One model call at a time**, in every investigation: `useSession().busy` is true while any entry is pending or asking again.
  - `ask()` returns early when busy (a reuse is exempt: it only runs SQL). The Composer, follow-up chips, assumption chips, the suggested-query button and the clarification options/reply are disabled too.
  - "Asked before" picks stay enabled (a reuse runs only SQL, other picks only fill the box), and Ask submits typed text that exactly matches a reusable answer even when busy (`canReuse`).
  - `api.ask` gives up after `ASK_TIMEOUT_MS` (1000 s) with "The model took too long; try again." and the spend query is invalidated, since the server may have billed. The number is derived from the backend's bound: `FSM_LLM_TIMEOUT_S` (default 120 s per request, 1 SDK retry) x at most 4 model calls x 2 tries + 3 queries x 10 s = 990 s. If either backend number changes, change `ASK_TIMEOUT_MS` with it.
  - A reuse re-run that finishes after the entry was replaced or its SQL edited does nothing.
- Each entry stores the `history` it was asked with. **Reuse rule:** same normalised question (`normQuestion`), model and identical history list, status `ok` or `explained`. Reuse is offered only from the Composer (suggestion pick, or Ask on exactly matching text); chips and clarification replies always call the model. A reused entry copies the saved result with zero usage and re-runs the SQL through `api.query` (not `rerun`, which means "edited by you"); "Ask the model again" repeats the question with the original entry's history.
- A follow-up's history includes every later answered turn, so a follow-up is practically reusable only as a first question in a fresh investigation, or where later turns have no SQL.
- An answer that finishes after switching away lands in the investigation it was asked in.
- Tests: `test/investigations.test.tsx`; seed saved data with `fixtures/investigations.ts` (`seedInvestigations`). The model `<select>` is also a `combobox` with `option`s: query the composer by label "Question" and scope options to the listbox.

## Things to know before editing

- Keep `src/api/types.ts` in step with `api/models.py`; the fixtures are typed against it.
- A new answer state or endpoint needs a fixture and a test in the same commit (global rule 6).
- `AnswerCard` and the session are keyed by entry id; only the newest entry is expanded, earlier
  ones are one-line `EarlierEntry` buttons that expand in place.
- `HeroChart` guesses rate columns by name (`rate|pct|percent|ratio|share|precision`) and treats
  values ≤ 1 as fractions, > 1 as percent points; a rate in percent points that happens to be ≤ 1
  is misread as a fraction. The key-phrase highlight is likewise a heuristic (first clause with a `%`).
- Recharts' `ResponsiveContainer` is 0×0 in jsdom; tests assert on the chart's `role="img"` label, not its SVG.
- The vite dev server proxies only `/api`, to `FSM_API_URL` (default `http://localhost:8000`); in
  production the API serves `dist/` (`make app`, see the API guide).
- **Code splitting**: pages are `React.lazy` routes (`App.tsx`, Suspense "Loading" fallback) and Recharts
  lives only in `LineChartView`, loaded on the first line chart. Do not import `recharts` anywhere
  else or it lands in the main chunk. Build 2026-12-05: 775 kB single chunk -> main 306 kB
  (97 kB gzip) + pages 9–27 kB + Recharts 413 kB (loaded only for line charts).
- Phone (375 px): the composer wraps (question box full width, model + Ask below); tables, SQL and
  the scorecard scroll inside their own box; the slope chart is an SVG scaled to the column. Page
  width never exceeds the viewport (checked in the browser pane on Explore and Rules).

## Known issues

- Replay mode answers only recorded requests: every starter, both follow-up chips after it (in
  either order) and "Create rule from finding" on a starter answer have demo recordings
  (`tests/fixtures/llm_demo`, see `tests/agent-guide.md`); the replay banner lists the recorded
  questions (`GET /api/replay/questions`). The model picker shows only the recorded models (Sonnet) in replay
  mode (`GET /api/models`). Follow-up chips show only once an answer is `ok`: they refer to it.
- `needs_clarification` choices are derived by parsing the model's question; when it does not
  enumerate options only the reply box shows.
- No separate phone design; below ~640 px columns stack and the layout holds (see above). The slope chart's
  labels shrink with it (about 9 px at 375 px).

## Post-mortems

- **2026-12-05 — small fraud rates rounded to look equal.** The hero bar list printed rates with
  one decimal, so 0.33% (Discover) and 0.19% (Visa) showed as "0.3%" and "0.2%", and three of four
  brands read "0.2%". Fraud rates in this data sit around 0.17%, so one decimal hides the signal.
  Fix: `pctDigits` in `lib/format.ts` (two decimals below 1%), used by `fmtPct` and the bar labels;
  covered by `lib.test.ts`. Format every percentage through `fmtPct` / `fmtPoints`, never
  `toFixed` inline.
- **Multi-paragraph questions lost text on re-ask (2026-12-05).** The re-ask format is "question,
  blank line, `Assumption change: …`", and the code read the question back by splitting on the
  first blank line (and titles on the first newline). The Composer allows Shift+Enter, so a
  question with its own blank line lost its second paragraph when an assumption changed.
  `originalQuestion` now strips only the `Assumption change:` suffix; `questionTitle` joins lines.
  Read the format back by its marker, never by splitting on whitespace.

### Edited results (review, 2026-12-06)

After **Edit and rerun**, the chart and rows show the edit, but the finding, the grounding line and
the rule handoff all come from the model's query. `AnswerCard` treats an entry as edited (`isEdited` in
`lib/investigations.ts`) when the rerun's SQL differs and its result differs too. That is decided
once, when the rerun runs (`resultChanged` → `Entry.rerunChanged`), because saved rows are capped
or dropped and cannot be compared later (older saves without the flag count as edited); the collapsed earlier entry then shows the edit's row count and
"· edited", and an edit with no rows says so: it labels the finding "Original interpretation", hides the
grounding line, and disables **Create rule from finding** (ask a follow-up to get a finding for the
edited query). The grounding line is worded as a "Numeric consistency check": it only finds each
figure somewhere in the rows, question or SQL, not that it is attributed to the right group.

