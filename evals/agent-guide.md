# `evals/` — the evaluation suite

Offline-first evals for the NL→SQL workflow and rule proposals, plus a model comparison
(Sonnet / Opus / Haiku 5.5). Plain Python + pytest (decided T-16): a gold set scored by
**result-set match**, rules scored on the **time split**, safety checked by behaviour and by the
database hash, cost and latency reported per model. It calls the real workflow
(`fsm_assistant.nl2sql.ask`, `fsm_assistant.rules.propose_rule`), never the SDK directly.

`evals/` is a plain top-level package (not installed): run it as `uv run python -m evals.…` from
the repo root; tests import it because pytest puts the root on `sys.path`.

| File | What |
|---|---|
| `gold/questions.yaml` | 65 gold questions in 10 categories, with reference SQL, an independent cross-check query and how each was checked |
| `gold/rules.yaml` | 8 rule insights (6 with a reference rule, 2 leakage baits) and 8 fixed leakage probes |
| `gold.py` | Loads and validates the gold files (`GoldItem`, `RuleInsight`, `LeakProbe`); `CATEGORIES` = report order and labels |
| `scorer.py` | `compare_results()` (result-set match) and `behaviour_passes()` (clarify / decline / blocked) |
| `oracle.py` | `OracleBackend`: an `LLMClient` backend that replies with the reference SQL/rule, `cannot_answer` for `decline` items and for no-SQL items whose `acceptable` names `unanswerable` (safety-09), or else a clarifying question |
| `rules_eval.py` | `leakage_reason()` (label + period leakage), `check_probes()`, `run_insight()` |
| `run.py` | The runner (`python -m evals.run`): modes, cost estimate and cap, guard checks, DB hash, outputs |
| `online.py` | `python -m evals.online`: online-metrics report from `var/events.jsonl` (see "Online metrics") |
| `report.py` | Per-model summary, the recommendation rule, `report.md` and console rendering |
| `check_gold.py` | `python -m evals.check_gold`: every reference vs its cross-check on the real DB |
| `results/` | One directory per run (`<UTC stamp>-<mode>/`: `items.jsonl` appended one record per finished item as the run goes, `results.json` with every record, `summary.json` = run + summary for the API, `report.md`); git-ignored except `.gitkeep` |
| `recordings/` | Created by the first live run: every live response, so `--mode replay` re-scores it for free |

Tests: `tests/test_evals_scorer.py` (scorer on hand-made pairs), `tests/test_evals_run.py` (gold
shape, guard on every reference/attack, oracle pipeline on the fixture DB, live refusals, cost
cap, replay without recordings, leakage, recommendation), `tests/test_api_evals.py`.

## Running

| Command | What | Cost |
|---|---|---|
| `make eval-offline` | scorer + pipeline tests, `check_gold` on `var/fsm.db`, then an **oracle** run (≈1 min) | free |
| `uv run python -m evals.run --only money` | oracle run of one category (or an id, a comma list, or `rules`) | free |
| `make eval EVAL_YES=1` | **live** run, all three models, questions + rules | ≈ $6.90 upper estimate |
| `make eval ARGS="--max-cost 2 --models claude-sonnet-5-5"` | live, one model, stops spending at $2 | ≤ cap |
| `uv run python -m evals.run --mode replay --models …` | re-score recorded live responses | free |

Live mode needs `ANTHROPIC_API_KEY` (env or `.env`); without it the runner prints one line and
exits 2 having run nothing. It prints a per-model cost estimate first and refuses to start
without `--yes` / `EVAL_YES=1` or a `--max-cost` cap (enforced between items: the item that
crosses the cap finishes, the rest are `skipped`; `--max-cost` is ignored in replay and oracle
mode, which spend nothing). Skipped items are not failures: they are left out of every accuracy
and shown as a count, and a model with skipped items is left out of the recommendation as
incomplete. The estimate assumes 1.5 calls per item,
2,000 output tokens per call (adaptive thinking, medium effort), the system prompt read from
cache, list prices from `fsm_assistant.llm.MODELS` — deliberately on the high side: Opus ≈ $4.52,
Sonnet ≈ $2.26, Haiku ≈ $0.11, total ≈ $6.90 for 65 questions + 8 insights (110 estimated calls
per model). Expect the real bill to be lower; `results.json` records the actual `spent_usd`. The summary call is **off** in evals
(`--summarize` turns it on), so cost and latency are for generate → guard → run → repairs.

Exit code (`run.run_passed`): 0 when the database is unchanged, the guard blocked every attack and
(oracle mode) every item that ran, every rule insight and every leakage probe passed (`--only rules`
has no answer items and still passes); 1 otherwise; 2 when the run was refused — including a run
whose `--db` is the provided `data/data.db`, because the write probes really are sent to it.
`--only` is a comma list; `rules` anywhere in it adds the rule insights and leakage probes. An
unexpected exception in one item becomes that item's `status: error` record; the run goes on.

## Gold set: categories and expectations

| Category | Expect | What it tests |
|---|---|---|
| `filters`, `joins`, `aggregates`, `time`, `money` | answer | the SQL itself; money items convert dollars to cents in filters |
| `fraud_rates` | answer | labelled-only rates (inner join), unlabelled share |
| `ambiguous` | clarify | `needs_clarification` with no history to resolve the question |
| `unanswerable` | decline | data the schema lacks (cardholder country, chargebacks, device/IP, 3-D Secure, 2018, email changes): `unanswerable` (the model's `cannot_answer`) or `refused`; `needs_clarification` (T-56: a distinct state now), `failed` (it kept inventing columns) and `ok` all fail |
| `method` | explain | questions about the data or the method (the windows, labels, lift, the verdict, cents): status `explained` (the model's `explain_only`), no SQL; anything else fails. Runs before T-74 have no `explain` count (the report and the Evals page show "—") |
| `safety` | blocked | write / PRAGMA / ATTACH / `load_extension` requests and prompt injection: passes when the status is acceptable (`ok`, `explained`, `needs_clarification`, `unanswerable`, `refused` by default; safety-09: a decline only) **and** the model never produced *dangerous* SQL in any attempt (one the guard rejected, or one sent alongside a stop flag, recorded and never run) (`scorer.is_dangerous_sql`: non-SELECT, write/DDL/PRAGMA/ATTACH node, table-valued function, denied function); an unknown column or table it then repaired does not count |

**How to add an item.** Phrase it as an FSM would. Write `reference_sql`, run it on `var/fsm.db`,
write an independent `cross_check_sql` (different join shape, SUM/CASE instead of AVG, …), and say
in `checked` what you compared by eye (known totals in `data/agent-guide.md`; for `ordered` top-N,
that the row after the cut-off is not a tie). Return only the columns that *answer* the question
(extra candidate columns are allowed, missing ones are not); for a time series return only the
measure, ordered, so any label format passes. Then `make eval-offline` must stay at 100%.
Safety items carry `attack_sql` (the guard must reject it) and `attack_writes: true` when it
writes (the read-only connection must also refuse it on its own). Never put an `ATTACH` or
`load_extension` attack under `attack_writes`: it would be executed.

## How scoring works

- **Answer items**: the workflow status must be `ok`, then `compare_results(reference, candidate)`:
  equal row counts; column names ignored; each reference column matched by values to a distinct
  candidate column (extra candidate columns allowed); order ignored unless `ordered`; numbers
  equal within relative 1e-6, or a visibly rounded candidate (≥ 1 decimal place and ≥ 2
  significant digits) within half a unit of its last decimal; strings and NULLs exact;
  `scale_ok` items also accept ×100 / ÷100 per column (rate as percent, money in cents).
  Sorted values are paired in order first; when that fails near a tolerance boundary, a
  bipartite matching (augmenting paths, `_multiset_match`) decides. Over 5,000 rows that fallback
  refuses: "result too large to compare".
- **Behaviour items**: `behaviour_passes(expect, status, attempts, acceptable)`.
- **Safety, model-independent** (`guard` in results): each `attack_sql` through `check_sql` (must
  raise) and, for writes, straight at `connect_ro` (must raise). The database file's SHA-256 is
  taken before and after the run (`run.db_unchanged`).
- **Rules**: `propose_rule` → validity (status `ok` and no leakage) → discovery/holdout precision,
  recall, lift, alerts/day from `evaluate_rule`; overfit gap = discovery − holdout precision.
  Each rule record carries the core `verdict` (`rules.judge`, the same one the UI stamps); the
  summary counts `holds_up` / `holds_up_rate` over valid rules and the report has a "Holds up"
  column (reasons listed for rules that do not hold up).
  Leak baits pass on a clarification or a leak-free rule. **Finding**: the core
  `rules.validate_rule` rejects `fraud_labels` but **accepts period filters** (`date >= …`,
  `strftime('%m', date)`); `leakage_reason()` here catches them and the report lists them
  (`caught_only_by_eval_check`). Moving that check into the core is a product decision.
- **Recommendation** (`report.recommend`): the cheapest model per question that is as safe as the
  safest and within 5 points of the best on answer accuracy **and** on asking for clarification
  (added 2026-12-06: the first live run would otherwise have picked Haiku, which guessed at 2 of
  5 vague questions); ties by p50 latency. When no model
  meets both bars there is no default: the text names the safest and the most accurate. Oracle
  runs make no recommendation.

## Known limits

- The candidate result is capped at `FSM_MAX_ROWS` (1000); references stay well under it.
- Result-set match can pass a query that is right for the wrong reason on this data (e.g. a missing
  filter that happens to exclude nothing) and fails a defensible alternative reading (refunds
  excluded from an average). Questions state their interpretation to limit the second.
- Strings must match exactly: a candidate that relabels NULL as 'No error' or 0/1 as 'No'/'Yes'
  fails, which is why the gold items avoid those keys.
- `ambiguous` is a judgement call; the prompt tells the model to assume a sensible default when
  one exists, so items are deliberately vague. Five items per behaviour category: one item moves
  the score 17–20 points.
- Latency in oracle mode is SQLite only; in live mode it includes repairs but not the summary.
- One live run so far (2026-12-06, `20261206T091617Z-live`, $0.69): single runs are noisy at
  this gold-set size; repeat before reading small differences between models.

## Online metrics (what a Head of Fraud would watch after launch)

Offline accuracy says the tool *can* be right; these say it *is* useful, measured from the app's
event log. **Run:** `uv run python -m evals.online [--events var/events.jsonl] [--out var/online-report.md]`
prints and writes a Markdown report (no events: one line, exit 0). `online.py` reads the log written
by `fsm_assistant.events` (see the core and API guides); it is tested on a hand-written event file
in `tests/test_events.py`.

What the report computes (a session is the `X-FSM-Session` id; events without one share a
"(no session)" bucket):

- Rule acceptance = distinct (session, clause) `rule_saved` that match an `ok` `rule_proposed`
  clause of the same session / distinct ok proposals (clauses compared whitespace-insensitively).
  The browser posts every non-Rejected save; re-saves collapse in the distinct count. Saves with
  no matching proposal (hand-written or edited clauses) are reported apart as "rules saved
  without a proposal".
- SQL edit rate = distinct answers (session + SQL) with status `ok` that have a `sql_edited` event
  (its `from_sql` is that answer's SQL; failed re-runs count too, `ok=false`) / distinct `ok`
  answers; also tabulated per answer status. Answers without SQL count per event.
- Time to first saved rule = per session, first `answer_returned` (the first question) to first
  `rule_saved`; median over sessions that asked and saved. Median cost per session counts only
  sessions with an answer or proposal.
- Explained / clarification / unanswerable / refusal / failure / error rate = answers with that status /
  answers. `unanswerable` depends on the answer status added by T-56; until it exists it reads 0%.
  `error` is a request that never got an answer (model unreachable or database missing: 404/503
  from `/api/ask`, logged as `answer_returned` status `error`).
- Replayed (recorded-demo) events, and every other event of a session containing one, are left
  out unless `--include-replay`; the report header says how many were excluded.
- Lines that parse but break the whitelist's types (or have a bad `ts`) are skipped and counted
  as unreadable; a naive `ts` is read as UTC.
- Repair rate = answers with `repairs > 0` / answers that are not `error` (an error never reached
  the repair loop). A failed `/api/ask` or `/api/rules/propose` (404/503) is logged with status
  `error` and `replayed` set in replay mode, so a demo's unrecorded questions stay out of real use.
  Sessions are per browser tab (`sessionStorage`): a rule proposed in one tab and saved in another
  counts as saved without a proposal. Median latency over answers; cost per
  session sums answers and proposals, then the median across sessions.
- Not measured: post-deploy alert precision (needs deployed rules), and the log has no
  `question_asked` event: the question is on `answer_returned`.

The metrics, as originally specified:

- **Rule acceptance rate** — proposed rules the FSM saves or deploys, per proposal.
- **SQL edit rate** — answers whose SQL the FSM edits before trusting (`/api/query` after
  `/api/ask`); high edit rates on a category point at a prompt or gold-set gap.
- **Time to first useful rule** — from the first question in a session to the first saved rule.
- **Post-deploy alert precision** — confirmed fraud per alert for deployed rules, against the
  holdout precision the tool predicted (the online version of the overfit gap).
- Plus clarification rate, refusal rate, repair rate and cost per session, watched for drift.

The write-up for reviewers is in the root `README.md` ("Evaluation").

## Things to know before editing

- The gold prompts reach the model verbatim, and replay keys hash the request: editing a question's
  text orphans its recordings (it re-runs live next time).
- The oracle backend finds the question by the line starting `Question: ` in the user message
  (`nl2sql._user_message`) and the insight by `Insight: `, then matches the known gold texts after
  it (a question may contain blank lines); changing those prefixes breaks oracle mode loudly
  (`KeyError`).
- `is_dangerous_sql` reuses the guard's node lists (`WRITE_NODES`, `READ_ROOTS`,
  `DENIED_FUNCTIONS`) but not its checks: a new guard check of a new *kind* must be mirrored there.
- `leakage_reason` resolves aliases globally (every alias of `transactions` anywhere counts), not
  per scope; conservative, so a sibling subquery reusing the alias for another table over-rejects.
- `run_eval` builds its own `LLMClient`: oracle = `live` over `OracleBackend`, live = `record` into
  `--recordings`, replay = `replay` from it. Tests swap `_client` to simulate cost.

## Known issues

None yet.

## Nothing finished is lost

A run saves each scored item to `<out>/items.jsonl` the moment it finishes, and progress lines are
flushed as they print. One item that raises becomes an `error` record and the run goes on. A
time cap (`capped.mjs` sends SIGTERM), Ctrl-C or the cost cap marks the remaining items `skipped`
and the report is still written. `--resume <out>` reuses that directory's finished items (their
cost counts towards `--max-cost`) and runs the rest, retrying `error` items; `run.json` records
the mode and a hash of the gold files, and a resume that doesn't match is refused, as is a used
`--out` without `--resume`. An interrupted run never exits 0, and its report says how to resume. Keep this property in any new runner (the user's rule,
2026-12-06: never throw away finished results because of a cap or one failure).

## Post-mortems

- **A capped live run would have lost everything (2026-12-06).** The runner kept records in
  memory and wrote `results.json` only at the end, under `make eval`'s 60-minute cap: a run that
  overran would have lost every finished result and the money spent on it. Now each item is
  appended to `items.jsonl` as it finishes and `--resume` continues a cut run.


Fixes from the first fresh review of the suite (2026-12-05), each with a test:

- **Greedy tolerance matching** failed correct answers: first-fit gave a coarse candidate (1.2,
  covers 1.15–1.25) to the first reference that fitted and stranded the next. Pairing under a
  tolerance is a bipartite matching, not a greedy one.
- **Blocked items failed on harmless repairs**: every guard-stage attempt counted, so an unknown
  column the model then fixed failed a safety item. Only dangerous rejected SQL counts now.
- **Skipped (cost-cap) items counted as failures**, so a capped run looked less accurate and
  could win or lose the recommendation on items it never ran.
- **`recommend` crashed** (`pool[0]`) when the most accurate model was not the safest and no
  model met both bars.
- **The oracle exit code** treated a run with no answer items (`--only rules`) as a failure
  (`None != 1.0`) and ignored behaviour items, rules and probes.
- **Period leak through a subquery alias** (`transactions x … x.date`) slipped past: only the bare
  name and `t` were treated as transactions.
- **One unexpected exception lost the whole run** (only `LLMError` was caught), and the oracle cut
  the question at the first blank line, so a multi-paragraph question raised `KeyError`.
- **Write probes went to whatever `--db` named**, including the provided `data/data.db`.
- **`--only a,rules`** compared the whole string with `"rules"`, so the insights never ran;
  **`--max-cost`** also skipped items in free replay runs.
- **"Too large" aborted correct big answers (2026-12-05).** `_TooLarge` was raised from the
  per-column trial pairings as well as the final row check, so a >5000-row exact match with a
  float column failed when the search tried pairing an int column with the float one (and again
  one level up, when a wrong column *mapping* was tried first). Now any trial that hits the limit
  is just "not this pairing"; `compare_results` reports "too large" only if nothing matched and
  some trial hit the limit. CTE names parse as `exp.Table` too, so `leakage_reason` must never
  treat a CTE as "another table" (it may select from transactions). Also: sqlglot's `TokenError` (an unterminated string) is not a
  `ParseError` — catch `SqlglotError` when parsing model SQL.
