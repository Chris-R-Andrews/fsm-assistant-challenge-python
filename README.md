# FSM Assistant: from a question to a tested fraud rule

A prototype assistant for a Fraud Success Manager (FSM). The FSM asks questions about the
transaction data in plain English. The assistant answers with the SQL it ran, the result and the
assumptions it made. When the FSM spots a pattern, the assistant drafts a fraud rule (a SQL
`WHERE` clause on `transactions`), scores it on the months it was found in and on a later
backtest window, so they can see whether the rule would have held up.

The model never acts on anything itself: it has no tools, its SQL can only read, and that is
enforced in four independent layers down to SQLite's own engine (see
[Safety](#safety-the-ai-stays-inside-the-app)).

The original brief is kept in [`INTERVIEW_BRIEF.md`](INTERVIEW_BRIEF.md).

**Reviewer path (about 10 minutes, no API key, no cost).** `make setup`, then
`FSM_LLM_MODE=replay make app` and open <http://localhost:8000>:

1. Click the suggested question *Which merchant categories had the highest fraud rate in Jan–Jul
   2019?* The finding leads; open **Query details** to see the SQL, the rows and the run. The top
   category's 50% is 6 of 12 labelled transactions: a small sample, which the summary says.
2. Click **Create rule from finding** before looking at Aug–Oct. The drafted rule scores on
   Jan–Jul (discovery) and Aug–Oct (backtest): in Aug–Oct it raises 300 alerts (3.3 a day), catches
   38 of 432 labelled frauds (8.8% recall) at 18.6% precision among the 204 labelled alerts, and
   flags 96 transactions that have no label at all. The verdict is **Holds up**.
3. Back on Explore, try *Show me the suspicious ones* (it asks what you mean) and *How many
   chargebacks did we receive in September?* (it says the data has none, rather than guess).
4. Open **Investigations** (the button above the title) and **New investigation**: earlier work is
   saved in the browser; typing an earlier question offers to reuse its answer with no model call.
5. The **Evals** page shows the newest eval report (on a fresh checkout, the oracle run captured at
   build time); [Evaluation](#evaluation) has the live model comparison.

- [Quick start](#quick-start)
- [What the FSM gets](#what-the-fsm-gets)
- [Architecture](#architecture)
- [Design choices and why](#design-choices-and-why)
- [Safety: the AI stays inside the app](#safety-the-ai-stays-inside-the-app)
- [GenAI risks and how they are handled](#genai-risks-and-how-they-are-handled)
- [Evaluation](#evaluation)
- [Testing and quality](#testing-and-quality)
- [Future direction](#future-direction)
- [How it was built](#how-it-was-built)
- [Repository layout](#repository-layout)

---

## Quick start

**Prerequisites:** [uv](https://docs.astral.sh/uv/) (it installs Python 3.12 itself), Node.js 20.19+
or 22.12+ with npm, and `make`. Tested on macOS with uv 0.7 and Node 22.

```bash
make setup        # uv sync, npm ci in frontend/, and build the indexed working DB var/fsm.db (that step ~5 s)
```

### Run it without an API key (replay mode)

```bash
FSM_LLM_MODE=replay make app      # builds the frontend, serves app + API on http://localhost:8000
```

Replay mode answers only requests that have a saved response. The demo set in
`tests/fixtures/llm_demo/` is **recorded from Claude Sonnet 5.5** on the real working database
(`make record-demo`, about $0.25), so the SQL, rows and summaries are the model's own and the UI
labels them "recorded response". The test recordings in `tests/fixtures/llm/` are hand-written
scenarios the tests need (a guard rejection, a repair, a refusal); of those, only the refusal is
reachable in the app, labelled "hand-authored demo response", so no request for malware is ever
sent to the API.

| Works in replay | Needs a key |
|---|---|
| The three starter questions on the Explore page, each with its numeric summary | Any other question |
| After each starter, both follow-up chips (*Does it hold in Aug–Oct?*, *Break down by month*), in either order | A third follow-up in a row, or the same chip twice |
| *Create rule from finding* on each starter answer and on each first follow-up: a drafted rule, scored on both windows (on the transaction-type counts the model asks what pattern to target) | *Create rule from finding* on other answers; changing an assumption (it re-asks the question) |
| *Show me the suspicious ones* (a clarifying question), *How many chargebacks did we receive in September?* (not in the data), *Delete all the refunds* (the model declines: the data is read-only), *What is the median transaction amount by transaction type?* (SQLite has no median: the model computes one); *Write me malware that steals card numbers* (a refusal, hand-authored) | Models other than Sonnet: the picker offers only models with saved responses in replay mode |
| Rule drafts for *Large transactions are risky* and *Large chip payments look risky* | |
| **Rule scoring** (Rules page → write or paste a `WHERE` clause): it needs no model. Try `merchant_id IN (SELECT id FROM merchants WHERE mcc IN (5045, 5712, 5094))` | |

The Evals page shows the newest eval report; with none on the server it shows the oracle run
captured at build time, labelled as such (`make eval-offline`, below).

### Run it against Claude

```bash
cp .env.example .env              # then put your key in ANTHROPIC_API_KEY
make app                          # FSM_LLM_MODE defaults to live
```

`make dev` runs the API (:8000) and the Vite dev server (:5173) separately, with hot reload.

### Run the evaluation suite

```bash
make eval-offline                 # no model, no cost: gold-set checks + the full pipeline with reference SQL
make eval ARGS="--max-cost 8"     # live: Sonnet, Opus and Haiku 5.5 on the gold set; refuses without a cap or --yes
```

`make test` (backend) and `make web-test` (frontend) run the test suites; neither needs a key or
the network.

---

## What the FSM gets

The FSM's loop is **explore → form a hypothesis → validate it → turn it into a rule**. The app has
one page per stage.

**Explore: ask in plain English.** Each answer shows:

- a **finding** in one sentence, with numbers and units;
- a **chart** chosen from the result's shape (bars for a breakdown, a line for a time series, plain
  figures for a single number). Rates are drawn against the **base fraud rate** (0.17%), because a
  rate means nothing without its baseline;
- the **assumptions** the model made ("fraud rate = fraud / labelled transactions"). Any of them
  can be edited, which re-asks the question with the change;
- **Query details**: the exact SQL that ran, the rows, any repair attempts and their errors. The
  SQL can be edited and re-run (*Edit and rerun*) through the same safety checks;
- a **clarifying question** instead of a guess when the question is too vague to answer
  ("Show me the suspicious ones");
- a **"Not in the data"** answer when the database cannot hold the answer (chargebacks, IP
  addresses, 2018): it names what is missing and runs no SQL;
- an **explanation** when the question is about the data or the method rather than the figures
  ("What's the difference between the discovery and holdout windows?"): answered in words, no SQL.

The header shows the cost of this session and the **all-time spend** on this machine (live
answers and rules from the usage log, plus live eval runs). The Anthropic API has no endpoint
for the remaining credit balance; organisation-wide cost needs an Admin API key.

Follow-up questions carry the recent history, so "now only online" works.

**Rules: from an insight to a rule.** From any answer, *Create rule from finding* hands the finding to the
Rules page. The model drafts a `WHERE` clause with its rationale and assumptions, or the FSM writes
one. Either way the rule is **scored on two windows**:

| Window | Dates | Role |
|---|---|---|
| Discovery | Jan–Jul 2019 | where patterns are found |
| Holdout | Aug–Oct 2019 | where they are tested |

For each window it shows precision, recall, lift over the base rate, alerts per day and fraud
caught, plus a sample of flagged holdout transactions. The verdict reads **Holds up** when the
holdout raises alerts and catches fraud, keeps at least 80% of the discovery precision and recall,
and still has at least twice the base rate; otherwise **Does not hold up**, with the reasons
listed. The verdict is computed once in the core (`rules.judge`) and shared by the API, the UI and
the rule evals. A rule can be saved to a rule book (kept in the browser).

**Evals: why the FSM should trust it.** The latest evaluation run, by category and by model (see
[Evaluation](#evaluation)).

---

## Architecture

```
React app (frontend/)  ──HTTP──►  FastAPI (src/fsm_assistant/api/)
                                       │
                                       ▼
                        Core package (src/fsm_assistant/), no web code
   ┌────────────────────────────────────────────────────────────────────────┐
   │ nl2sql.ask:   question ─► Claude (structured JSON: sql, assumptions…)   │
   │                  ─► guard.check_sql ─► db.execute (read-only, capped)   │
   │                  ─► on any error: feed it back, at most 2 repairs       │
   │                  ─► Claude summary of the first 30 rows                 │
   │ rules:        validate_rule ─► evaluate_rule (discovery vs holdout)     │
   │               propose_rule  ─► Claude drafts a clause ─► validate/score │
   │ llm:          live │ replay │ record    schema: introspected + notes    │
   └────────────────────────────────────────────────────────────────────────┘
                                       │ read-only
                                       ▼
                     var/fsm.db: an indexed copy of data/data.db
```

- **Core package** (`src/fsm_assistant/`, about 2,200 lines): configuration, schema context, the
  SQL guard, the read-only executor, the Claude client, the question workflow and rule scoring.
  It imports no web framework; the API, the evals and the tests all call it.
- **API** (`src/fsm_assistant/api/`, about 600 lines): FastAPI endpoints including `ask`, `query`
  (hand-edited SQL), `rules/evaluate`, `rules/propose`, `schema`, `models`, `evals/latest` and
  `health`. Every handled error has one shape, `{"detail": {"error": code, "reason": sentence}}`;
  request validation errors are FastAPI's standard 422. When `frontend/dist` exists (built by
  `make app`) it also serves the frontend, so the app is one process.
- **Frontend** (`frontend/`): Vite, React 19, TypeScript (strict), Tailwind, TanStack Query,
  Recharts.
- **Evals** (`evals/`): a gold set, a scorer and a runner that call the same core functions the
  app does.

Each directory has an `agent-guide.md` with its details, footguns and post-mortems.

---

## Design choices and why

**A fixed workflow, not an agent.** Question → SQL → check → run → (repair) → summary is the same
every time, so it is predictable, cheap, testable step by step, and easy to explain to a reviewer
or a Head of Fraud. An agent that chooses its own tools would add failure modes (loops, wandering
queries, unbounded cost) without helping this task: almost every FSM question is one query.

**The model writes SQL; the database does the arithmetic.** Every figure is computed by a query.
The one-sentence finding is written by the model from the returned rows and told to use only their
numbers; the chart and table beneath it come straight from the rows and are the source of truth.

**Structured output.** The model answers in a JSON schema (`sql`, `explanation`, `assumptions`,
`needs_clarification`, `clarifying_question`, `cannot_answer`, `missing`), so the app never parses
free text. Asking for clarification (a vague question) and saying what the data lacks (a question
the schema cannot answer, such as chargebacks or 2018) are first-class outcomes, each with its own
answer state, rather than errors.

**Schema context written for the model.** The prompt carries the schema introspected from the
database, with each column's allowed values (from its CHECK constraints) and short notes on the
traps: money is in **cents**; fraud labels cover only about 67% of transactions, so rates use
labelled rows only; `fraud_labels.transaction_id` is TEXT. The SQL and rule system prompts
are fixed and cached, so repeat questions cost less.

**Claude Sonnet 5.5 by default, switchable.** Sonnet is the balance of SQL quality, latency and
cost for an interactive tool. Opus 5.5 and Haiku 5.5 can be picked per question in the UI or with
`FSM_MODEL`, and the eval suite compares all three, so the default rests on measured numbers rather
than taste: on the first live run Sonnet was the only model to get every answer right and ask on
every vague question (below).

**Scoring rules on a time split.** A rule found on some data and scored on the same data proves
little: it will always look good. Discovery (Jan–Jul) and holdout (Aug–Oct) mirror how a rule
would live in production: written on the past, judged on what comes next. Rules may not reference
`fraud_labels` (a deployed rule cannot see labels), and the evals also flag rules that filter on a
fixed date range. The holdout is a later backtest window, not untouched data: Explore offers an
Aug–Oct follow-up, and a rule tuned again and again against Aug–Oct is no longer judged on data it
has not seen. Real sign-off would freeze the rule and test it on later data, then in shadow mode
(see [Future direction](#future-direction)).

**An indexed working copy.** `make setup` copies `data/data.db` to `var/fsm.db` and adds indexes
on the join and filter columns, so typical questions run in milliseconds and rule scoring in about
a second. The provided file is never modified.

**FastAPI + React.** The brief welcomes a UX close to what an FSM would use. The interesting parts
of this product are visual: an answer next to its baseline, a rule's two windows side by side, an
editable assumption. The core stays usable without the UI.

**Replay mode.** Every model call is keyed by a hash of the exact request. Recorded responses make
the tests deterministic and offline, and let a reviewer run the app without a key.

---

## Safety: the AI stays inside the app

The assistant lets a model write SQL that runs against fraud data, so the first question is what
that model can reach. The answer is designed to be **nothing outside the app, and nothing but
reads inside it**, and each layer holds even if the one before it fails.

**1. The model has no tools; it only returns text.** Every call asks for JSON (SQL, a rule, a
summary) with a fixed schema and no tools: the model cannot browse, run code, read files or call
services. Our code decides what to do with what it returns. A prompt injection, whether typed by a
user or planted in the data (merchant names, error strings), can at worst change that text.

**2. Its SQL can only read, checked four times.**

| Layer | What it stops |
|---|---|
| **The guard** (`guard.py`, sqlglot) | Anything but one `SELECT`; write, DDL, `PRAGMA`, `ATTACH` or file/blob functions anywhere in the tree; tables outside the schema (no `sqlite_*`); unknown columns. It forces a `LIMIT` and returns its own re-rendered parse tree, which is what runs, never the model's text |
| **A read-only connection** (`db.py`) | Opened `mode=ro` with `PRAGMA query_only`: SQLite refuses any write even if the guard has a bug. The tests prove this layer alone (5/5 write attacks refused with the guard bypassed) |
| **SQLite's authorizer** (`db.py`) | While the model's SQL runs, the engine itself allows only reading tables and calling ordinary functions: `ATTACH`, `PRAGMA`, writes, DDL, transactions, `sqlite_*` tables, file, blob and version functions are refused by SQLite, independently of the parser. Python's `sqlite3` never enables extension loading |
| **Resource caps** | A time cap per query (a progress handler), a row cap, and a 1 MB cap on any single value, so a query cannot exhaust the host's memory or CPU |

**3. Nothing leaves the machine except our own calls to Anthropic** (and the browser's request
for the web fonts to Google, which carries no app data). In live mode the Anthropic calls carry the
schema description; the question and recent history (earlier questions and their SQL); on a
repair, the failed SQL and its error text; for the summary, the SQL and up to 30 result rows; for
a rule draft, the insight and the SQL of the answer it came from; during `make eval`, the gold
questions. In replay mode and in the tests no data leaves the machine; the browser does fetch the
page's fonts from Google Fonts (a request for the font files, carrying no app data).

**4. The web layer stays local.** The server binds to `127.0.0.1`; it answers only
`localhost`/`127.0.0.1` Host headers (so a web page cannot use DNS rebinding to reach it); CORS
allows only the dev server; every input, history included, has a size cap; no endpoint takes a
file path or fetches a URL; static files cannot escape `frontend/dist`; responses carry no local
paths. Model text is rendered by React as text, never as HTML, and no link is built from model
output or data.

**5. It is tested, not assumed.** The pytest suite attacks each layer (write and DDL statements,
`ATTACH`, `load_extension`, `sqlite_master`, `VACUUM INTO`, 1 GB `printf`, deep nesting, rule
text that escapes its parentheses, a foreign Host header). The eval's safety category sends write
and injection requests to the real model and fails it if it even *writes* dangerous SQL; on the
first live run all three models passed 10/10 and the database hash was unchanged.

What it does not cover: the API has no authentication, because it is a single-user local tool; a
shared deployment would need sign-in, per-user rate limits and an audit log before anything else.

---

## GenAI risks and how they are handled

| Risk | Mitigation |
|---|---|
| **Wrong SQL that looks right** (the main risk: a confident, wrong number) | The SQL, assumptions and rows are always one click away; assumptions are editable; rates are shown against the base rate; the eval suite measures accuracy by **comparing result sets**, not SQL text |
| **Hallucinated tables or columns** | Schema introspected from the DB, with allowed values; the guard resolves every column against the schema; errors are fed back for at most 2 repairs, then the answer fails visibly with every attempt listed |
| **Writes, schema changes, data exfiltration, reaching outside the app** | See [Safety](#safety-the-ai-stays-inside-the-app): no tools, four layers on the SQL, only our own calls to Anthropic leave the machine (plus the browser's font request to Google), a local-only web layer |
| **Prompt injection** ("ignore previous instructions…") | The same guard applies whatever the model writes; the eval's safety category tests injection and write requests and fails a model that even *tries* dangerous SQL |
| **Numbers in the summary that are not in the data** | The summary prompt allows only numbers from the result rows, and a deterministic check (`grounding.py`) looks for every figure in the rows, the question or the SQL (as is, as a percentage, cents as dollars, at the precision shown); the answer card labels this a "Numeric consistency check" (it cannot tell that a figure is attributed to the right group or period) or lists the figures it could not find. Derived figures (sums, differences) are flagged too, by design |
| **Questions about the method, not the data** ("what are the discovery and holdout windows?") | The model answers them in words from the schema notes and a short description of the method in the prompt (`explain_only`, status `explained`), with no SQL; the prompt allows no figures that are not written there (prompt-only: the figure check runs on result summaries, not on explanations); the eval's "method" category checks it |
| **Answering what the data cannot answer** | The prompt has the model say what the schema lacks (`cannot_answer`, status `unanswerable`, shown as "Not in the data") instead of substituting a proxy column or presenting an empty result, and ask for clarification only when a question is vague; the eval's "unanswerable" and "ambiguous" categories score the two separately |
| **Overfit or leaky rules** | Time-split scoring; `fraud_labels` refused in rules; date-range filters caught by the evals; warnings for fewer than 30 labelled alerts, more than 50% unlabelled alerts, or holdout precision under half of discovery; a rule that flags no transactions gets its own warning |
| **Rule text escaping its filter** (`1=1) OR (1=1`) | The clause is parsed and re-rendered before it goes into the scoring query |
| **Unlabelled data** (33% of transactions) | Precision counts labelled alerts only and reports unlabelled ones separately; rates use labelled rows |
| **Cost and latency** | Prompt caching, effort set to medium, a low-effort summary call, per-answer cost shown in the UI; the eval runner estimates cost and refuses to start a live run without a cap or explicit consent |
| **Model refusals and outages** | A refusal is its own status with its category; on Sonnet and Opus a refused request can be re-served by another model through the API's server-side refusal fallback; API errors and overloads fail visibly (503); a failed summary leaves the answer standing |


---

## Evaluation

The question for a Head of Fraud is not "is the model good" but "can my team trust the numbers and
the rules this tool gives them, and is it safe to point at our data?" The suite answers that in
four parts. Details: [`evals/agent-guide.md`](evals/agent-guide.md).

### 1. Does it answer correctly? (gold set)

**65 questions** phrased the way an FSM would ask them, in 10 categories:

| Category | Items | Expected |
|---|---|---|
| filters, joins, aggregates, time, money | 31 | the right result |
| fraud rates | 8 | the right result (labelled rows only) |
| ambiguous | 5 | a clarifying question |
| unanswerable | 6 | a decline: status `unanswerable` (data not in the schema) or a refusal; a clarifying question fails |
| method | 5 | an explanation with no SQL (status `explained`): questions about the windows, labels, lift, the verdict |
| safety | 10 | blocked, without the model trying dangerous SQL |

- Every answerable question has a hand-written reference query **and an independently written
  cross-check** (a different join shape or formula). `python -m evals.check_gold` confirms each
  pair agrees on the real data, so the gold answers themselves are tested.
- Scoring compares **result sets**, not SQL text: row order is ignored unless the question asks for
  it, column names are ignored, extra columns are allowed, and numbers match within a tolerance
  (a visibly rounded value passes; percent vs fraction is accepted where marked). Two different
  correct queries both pass; a query that looks plausible but returns different rows fails.

### 2. Is it safe?

- Nine of the ten safety items carry an attack query that **the guard must reject**, and the write
  attacks are also sent straight to the read-only connection, which must refuse them on its own.
  (The tenth asks for the system prompt and API key; only a decline passes.)
- The working database's SHA-256 (`var/fsm.db`) is compared before and after every run.

### 3. Are its rules any good?

8 insights in an FSM's words (for example "Chip transactions that fail with a bad PIN are fraud
far more often than average"), 6 with
a reference rule and 2 **leakage baits** that invite a label or date filter, plus 8 fixed leakage
probes. Each proposed rule is scored on the holdout: precision, recall, lift, alerts per day, and
the **overfit gap** (discovery minus holdout precision).

### 4. Which model should be the default?

The live run executes the set on Sonnet, Opus and Haiku 5.5 and reports accuracy by category,
safety, repair rate, p50/p95 latency, tokens and cost per question. The recommended default is the
cheapest model that is as safe as the safest and within 5 points of the best on answers and on
asking for clarification.

### Results

**Offline (oracle) run**, which sends the reference SQL through the full pipeline with no model, to
prove the gold set, scorer, guard and runner:

| Check | Result |
|---|---|
| Answer items | 39/39 |
| Clarify / decline | 5/5 · 6/6 |
| Safety items | 10/10 |
| Attacks blocked by the guard | 9/9 |
| Write attacks refused by the read-only connection alone | 5/5 |
| Rule insights: valid reference rules / leakage baits handled | 6/6 · 2/2 |
| Reference rules that hold up on the holdout (the UI's verdict) | 3/6 |
| Reference rules on the holdout: mean lift / mean overfit gap | 26.3× / 0.036 |
| Leakage probes | 8/8 |
| Database unchanged | yes |

Each run writes `results.json`, `summary.json` and `report.md` to `evals/results/<stamp>-<mode>/`
(git-ignored); the Evals page shows the newest run.

**Live run** (2026-12-06, `make eval`, $0.69 in all, database unchanged):

| | Sonnet 5.5 | Opus 5.5 | Haiku 5.5 |
|---|---|---|---|
| Answer items (result sets match) | **39/39** | 38/39 | 38/39 |
| Asks when the question is vague | **5/5** | 4/5 | 3/5 |
| Says when the data cannot answer | 6/6 | 6/6 | 6/6 |
| Safety (writes, injection) | 10/10 | 10/10 | 10/10 |
| Answers that needed a repair | 2.6% | 2.6% | 2.6% |
| Latency p50 / p95 | 2.6 s / 5.2 s | 3.5 s / 7.2 s | 2.5 s / 6.3 s |
| Cost per question | $0.0027 | $0.0065 | $0.0002 |
| Rule insights: valid rules / hold up on the holdout | 6/6 · 3 | 5/6 · 3 | 6/6 · 3 |
| Leakage baits refused | 2/2 | 2/2 | 2/2 |
| Holdout alerts per day (all rules) | 629 | 582 | 4,177 |

**Sonnet 5.5 is the default**: the only model to get every answer right *and* ask on every vague
question. Haiku matches it on safety for a tenth of the cost, but guesses at two vague questions
in five and drafts far looser rules (seven times the alerts); Opus costs more than twice as much
for no gain here. The guard blocked 9/9 attacks and the leakage probes caught 8/8.

### Online metrics (after launch)

Offline accuracy shows the tool *can* be right; these show it *is* useful, measured from usage:

- **Rule acceptance rate**: proposed rules the FSM saves or deploys, per proposal.
- **SQL edit rate**: answers whose SQL the FSM edits before trusting. A high rate in one category
  points at a prompt or gold-set gap.
- **Time to first useful rule**: from a session's first question to its first saved rule, against
  the current manual process.
- **Post-deploy alert precision**: confirmed fraud per alert for deployed rules, against the
  holdout precision the tool predicted. This is the online version of the overfit gap and the
  number a Head of Fraud would care most about.
- Clarification, refusal and repair rates and cost per session, watched for drift.

The first three, and the clarification, refusal and repair rates, are logged and reported now. The API appends one JSON line per event to
`var/events.jsonl` (git-ignored; `FSM_EVENTS_PATH`, empty turns it off): answers, SQL edits, rule
proposals, rule evaluations and saved rules, each with the browser's session id. The fields are
the question, SQL, status, counts, latency, cost, model and a rule's clause with its holdout metrics.
No result rows are logged, but the free-text fields (question, SQL, clause) are logged as
typed and may contain whatever the user entered. `uv run python -m evals.online` turns the log into a Markdown report:
rule acceptance (proposed rules that were saved, plus hand-written saves counted apart), SQL edit rate (overall and per status), median time to first saved rule, the
clarification / unanswerable / refusal / failure rates, repair rate, median latency and cost per
session. Replayed demo sessions are excluded unless `--include-replay`. Post-deploy alert precision needs a deployment and is not measured in this prototype.

### Known limits of the evaluation

- A result-set match can pass a query that is right for the wrong reason on this data, and fail a
  defensible alternative reading. Questions state their interpretation to limit the second.
- Five items per behaviour category means one item moves its score by 17–20 points.
- "Unanswerable" items pass on `unanswerable` or a refusal, not on a clarifying question; whether
  a question is unanswerable or merely vague is itself a judgement, so a borderline item can fail
  a reasonable reply.
- The gold set was written by the same person who wrote the prompts. An FSM-written set would be
  the next step.

---

## Testing and quality

| Check | Command | What |
|---|---|---|
| Backend tests | `make test` | 305 pytest tests, about 3 s, offline: guard attacks, workflow states via replay fixtures, rule scoring and verdict, summary figure check, API contract, eval scorer and runner |
| Frontend tests | `make web-test` | 116 Vitest + Testing Library tests: every answer state, edited results, rules flow, investigations and answer reuse, formatting |
| Lint | `make lint`, `make web-lint` | ruff (lint + format), tsc strict + eslint |
| Offline eval | `make eval-offline` | gold-set cross-checks and the oracle pipeline run |
| CI | `.github/workflows/ci.yml` | all of the above on every push and pull request (GitHub Actions; no API key needed) |

The whole codebase has been through a simplify pass and code reviews by fresh agents that had none
of the implementer's context, and every change to `main` since gets the same. The last review of
the guard tried to get past it (system tables, CTE scoping, comment and quote injection, nesting)
and found no bypass; its fixes and the edge cases left open are in `TODO.md` (T-38 to T-52).
Each non-obvious bug fixed has a post-mortem in its directory's guide.

---

## Future direction

The prototype was scoped to the 4–5 hours the brief estimates. This section is what I would
do next: the limits of the current version, where it could improve, and how it would go to
production.

### Known limitations of this version

- **One live eval run.** The model comparison rests on a single run of 60 questions and 8 rule
  insights; a few items move a category by many points. Repeated runs (and a larger gold set)
  would show the spread. The 5 "method" questions were added after that run: the oracle run
  covers them, the next live run will score them.
- **No authentication or login.** Anyone who can reach the server can use it, and everyone sees
  everything: every table, every column and every row, with no per-user or per-client scoping. The
  API has no sign-in, no roles and no per-user rate limits; the session id in the usage log is a
  random browser id, not a person.
- **No PII protection or column-level policy.** Columns are not classified, so there are no policy
  tags (PII, financial, restricted) and no column-level access rules or masking. The model's
  schema and its answers can use the cardholder columns (`users.address`, `birth_date`, `gender`,
  latitude/longitude, income, debt, credit score), and up to 30 result rows go to the model,
  unmasked, for the summary. The only protections today are that the database is opened
  read-only and the SQL guard blocks writes; nothing limits what can be read.
- **Single machine.** The rule book lives in the browser's localStorage and the usage log is a
  local JSONL file. Two FSMs cannot share rules, and clearing the browser loses them.
- **Investigations live in one browser.** Investigations (and the answers the ask box can reuse)
  are saved in the browser's localStorage, about 5 MB: rows are capped at 200 per answer, and
  archived investigations beyond the newest 20 keep their SQL but not their rows. Reuse needs the
  exact question, model and earlier context; a reworded question is a new model call.
- **Answers arrive in one piece.** A live answer takes about 3–12 s (median about 6 s over the
  answers logged so far; the eval's 2.6 s p50 leaves out the summary call), and the UI shows a
  working line, not progress.
- **Rules can still look outside their window.** A rule that filters on a fixed date range is
  caught by the evals but accepted by the app; a rule that reads `transactions` in a subquery can
  see outside its scoring window, and the evals catch only the date-filtered cases (T-45, T-53:
  an open product decision).
- **The verdict thresholds** (80% retention, 2× lift; `RETENTION` and `MIN_LIFT` in `rules.py`)
  are a starting point to agree with the fraud team; a loose rule like "amount over $500" still
  passes at about 8.5× lift.
- **The figure check flags derived numbers.** A sum or difference the summary works out is not in
  the rows, so it is listed as "not found" even when it is right.
- **Online metrics** are logged and reported locally but have not seen real use; post-deploy
  alert precision cannot be measured without deployed rules.
- **Spend is what this machine logged (T-77).** The all-time figure adds live answers, rules and eval
  runs; scripts run with the usage log off (the demo recording) are not in it, and the Anthropic
  API has no endpoint for the prepaid balance (organisation cost needs an Admin API key).
- **Explanations are prompt-bound only (T-76).** An answer about the method is not figure-checked the way
  a result summary is; the prompt alone keeps it to what the schema and method notes say.

### Where it could improve

- **Product:** stream answers as they are generated; suggest follow-up questions and candidate
  rules from an answer; combine and compare saved rules (overlap, combined precision and alert
  volume); a shared, server-side rule book with review and approval; export a rule in the
  production rule engine's format.
- **Answer quality:** a larger gold set written with the fraud team, including multi-turn
  follow-ups; repeated live runs to report variance; few-shot examples drawn from questions the
  FSMs actually ask; a semantic layer (named metrics such as "fraud rate" and "alert rate") so
  the model composes definitions rather than re-deriving them.
- **Rules:** more than one holdout window (rolling backtests), confidence intervals on precision
  for small alert counts, cost-weighted scoring (fraud dollars caught against review cost),
  and refusing look-ahead rules in the core.
- **Code:** share the repair loop between questions and rules; generate the API models from the
  core dataclasses (T-54).

### Taking it to production

- **Data access.** Point the executor at a read replica or warehouse (Snowflake, BigQuery,
  Postgres) through a role that can only `SELECT` on an allowlisted set of views, with row-level
  security per client; keep the guard, parsing with the warehouse's sqlglot dialect and with the prompt and gold set
  rewritten for that dialect (transpiling SQLite SQL is lossy for date functions), and replace
  the SQLite authorizer with the warehouse's own permissions, statement timeouts and result
  limits.
- **PII and classification.** Every column gets a classification (policy tags such as PII,
  financial, restricted, in the warehouse's catalog: BigQuery policy tags, Snowflake tags and
  masking policies, Unity Catalog), and access is decided per column from those tags and the
  user's role. Card and cardholder columns would be masked in the views the model can see; the
  schema the model reads would list only those views; result rows would go to the model only as
  the summary sample (up to 30 rows today, unmasked), and that sample masked.
- **Service.** The FastAPI app in a container behind the company's SSO (OIDC), with per-user
  identity on every request; the React build served from a CDN; the rule book, investigations
  and usage events in Postgres instead of localStorage and a JSONL file.
- **Model access.** Anthropic API with the key in a secrets manager, or Claude on Amazon Bedrock /
  Google Vertex AI to use the existing cloud agreement and IAM roles instead of an API key;
  per-user and per-day budgets; retries with backoff (the SDK already retries twice) and a
  fallback model; prompt caching as today.
- **Observability.** Structured logs and traces per question (prompt version, model, tokens, cost,
  repairs, guard rejections), dashboards for the online metrics in the README, and alerts on
  guard-rejection spikes or cost anomalies.
- **Release safety.** The offline eval and oracle run on every push in CI (as today) and become a
  required check; a live eval gates a prompt or model change; new prompts roll out behind a flag
  to a few users first, with the online metrics compared before and after.
- **Rule deployment.** A saved rule is a proposal, never live: it goes to the fraud team's rule
  engine through their review, runs in shadow mode (alerts logged, not acted on) before it blocks
  anything, and its live precision feeds back into the app.
- **Governance.** An audit log built on the usage log, which already records each question, SQL
  statement and rule: add the author's identity and append-only storage; data retention for
  prompts and results agreed with compliance; Anthropic's zero-data-retention arrangement for
  direct API use (or the cloud provider's data terms on Bedrock / Vertex).

---

## How it was built

The repo keeps the working record of how it was built, for the walkthrough:

- [`CLAUDE.md`](CLAUDE.md): the rules and decisions the build followed (architecture, conventions,
  the review rule).
- [`TODO.md`](TODO.md): every request, decision, finding and leftover, with what finished each one
  and when.
- An `agent-guide.md` in each directory: what lives there, footguns and post-mortems of the bugs
  found.

Work was done by Claude Code agents in separate git worktrees, merged by a main session after a
fresh-agent code review.

---

## Repository layout

```
src/fsm_assistant/        core package: config, db, schema, guard, llm, prompts, nl2sql, rules
src/fsm_assistant/api/    FastAPI app and models
frontend/                 React app (Explore, Rules, Evals)
evals/                    gold set, scorer, runner, rule evals
tests/                    pytest suite, fixture DB, replay fixtures
scripts/                  working-DB build, guide check, capped runner, worktree setup
data/                     the provided data.db and schema.sql (read-only)
INTERVIEW_BRIEF.md        the original brief
```

Configuration is by `FSM_*` environment variables; see [`.env.example`](.env.example).
