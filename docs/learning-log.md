# Learning log

What I built, the key concept, and one mistake, per stage.

## Stage 0: Python setup (2026-11-15)
- Built: uv project (`pyproject.toml`, `.venv`, `.python-version`), ruff and pytest config, repo layout, and `slugify` in `learn/stage0/`.
- Key concept: `pyproject.toml` is `package.json`. Without it, `uv run` falls back to the system Python instead of the project venv.
- `re.sub(pattern, replacement, string)` has no `/…/g` literal and no flags. Python strings have chainable methods like JS (`.lower().strip()`).
- Mistake: carried JS regex syntax into Python and swapped the `re.sub` argument order. Also used `""` instead of `"-"` as the replacement.
- Quiz skipped by choice.

## Stage 1: Postgres, SQLAlchemy, Alembic, FastAPI CRUD (2026-11-16)
- Built: async SQLAlchemy 2.0 models (`Org`, `WorkItem`), an Alembic migration, and four work-item routes (create, get, list, update) with 13 passing tests.
- Key concepts: one `AsyncSession` per request via `Depends()`; every query filters by `org_id`; `session.add` writes nothing until `commit`; autogenerate is only a draft, so read the migration.
- Learned: `str_enum` gives varchar + CHECK (SQLAlchemy needs `create_constraint=True`); `PATCH` uses `model_dump(exclude_unset=True)`; a failed commit needs `rollback()`.
- Mistakes: pasted the PATCH loop into `get` instead of `update` (undefined `body`), forgot the `status` filter in `list`, and ran Python without `PYTHONPATH`/the right folder.
- Quiz: 2/3 plus one half-answer. Gaps: why 404 beats 403 (no leak that the id exists), and why `refresh` is needed (`expire_on_commit=False`, server-generated values are not loaded).

## Day 4: the other six tables (2026-11-17)
- Built: `users`, `agents`, `runs`, `artifacts`, `approvals`, `events` as SQLAlchemy models, one Alembic migration (round trip checked), and 11 DB-rule tests. Claude wrote the models on request ("just write it"), so this is review practice, not writing practice.
- Key concepts: functional unique index (`lower(email)`), partial unique index (`postgresql_where`), JSONB columns, `ondelete="CASCADE"` vs no cascade on audit tables, `Identity()` bigint ids.
- Learned: NULLs never clash in a Postgres unique constraint; `alembic check` shows drift between models and DB.
- Mistake: none from the code this time; the process slip was a half-finished test helper I left behind (Claude's).
- Quiz not taken yet.

## Day 5: LangGraph basics + the fake-node orchestrator (2026-11-21)
- Built: four practice graphs in `learn/stage2/` (draft/review loop, retry with `give_up`, triage with fan-out/fan-in) and the real fake-node graph in `services/orchestrator/` (plan → spec_gate → build → test → pr, with a retry loop and `max_attempts`), 5 passing tests.
- Key concepts: state is a `TypedDict`, nodes return only changed keys, a reducer (`Annotated[list[str], operator.add]`) appends instead of overwriting, conditional edges choose the next node, a loop is a conditional edge pointing backwards, `route` as a closure inside `build_graph`. State holds what other nodes or the router need, nothing else (no sessions, secrets, big blobs).
- Learned: LangGraph fails silently on a wrong state key or a wrong node name from `route`, so tests assert on the final state; check success before the attempt limit.
- Mistakes: key typo (`approve` vs `approved`), `{state:[title]}` in an f-string (colon = format spec), `==` instead of `=`, `kind = "add"` instead of `"feature"`, and a duplicate `build_graph` left under the real one.
- Quiz: answers given by Claude on request, not answered by me; re-ask in a few days.

## Day 6: spec gate with interrupt() + Postgres checkpointer (2026-11-22)
- Built: `spec_gate` with `interrupt()` (approve continues to build, anything else ends the run), `build_graph(max_attempts, checkpointer)`, and `open_checkpointer()` (psycopg URL + `setup()` + yielded saver) in `services/orchestrator/`. 12 orchestrator tests, 36 total, including a pause-then-resume test that uses two separate savers to simulate a server restart.
- Key concepts: checkpointer saves state per thread id (`work_items.graph_thread_id`); `interrupt()` pauses and `Command(resume=...)` continues; the node restarts from its first line on resume, so side effects go after `interrupt()`; `snapshot.next == ("spec_gate",)` means waiting, not approved; `@asynccontextmanager` + nested `async with` closes the connection after the caller's block.
- Learned: the saver's `checkpoint*` tables are not in our models, so Alembic autogenerate wants to drop them; `include_object` in `env.py` ignores them. Postgres saver needs a plain `postgresql://` URL (psycopg), not `+asyncpg`.
- Mistakes: `langgraph.type` instead of `langgraph.types`, lowercase `any` instead of `Any`, left the old stub as a duplicate `build_graph`; also thought `snapshot.next` says whether it was approved.
- Quiz: about 1/3. Gaps: what `setup()` creates, that `yield` leaves the connection open (it closes when the inner `async with` ends), and why the restart test needs two savers.

## Day 7: MCP basics + adlc.yaml config (2026-11-23)
- Built: a tiny MCP example (`learn/stage3/`: a fake Jira server with one tool, and a client that lists tools and calls it over stdio), a Jira API token in `.env`, a Jira sandbox space `ADLC` (Kanban: To Do → Ready for agent → Spec review → In progress → Done), and the typed `adlc.yaml` loader (Pydantic models + `load_config`) with 10 tests. 46 tests in total.
- Key concepts: MCP = client/server protocol where servers expose tools with a JSON Schema and the client discovers (`list_tools`) then calls (`call_tool`); `mcp` v2 renamed things (`MCPServer`, one `Client`). Config as untrusted input: Pydantic models, a shared `Strict` base with `extra="forbid"` so typos fail, required vs default fields, `Decimal` for money, `yaml.safe_load` (never plain load).
- Learned: `extra="forbid"` applies per model, so every nested block must inherit it; a failed tool call sets `is_error` instead of raising; keep secrets in `.env`, settings in `adlc.yaml`.
- Mistakes: misspelled `max_attemps` (caught by tests and mypy); left duplicate imports and old TODOs; an error test can pass for the wrong reason.
- Quiz: about 1.5/3. Gaps: why the max-attempts test passed with a typo (error tests should match the reason), required vs default field behaviour, and exactly what `safe_load` refuses.

## Stage 7a: Langfuse Telemetry & Cost Accounting (2026-11-23)
- Built: `services/orchestrator/orchestrator/telemetry.py` with multi-model token rate cards (Claude 3.5 Sonnet, Haiku, GPT-4o, GPT-5-nano), cached token discount calculations with exact `Decimal` precision, step spans, auto-redacted trace metadata, and database update dictionary mapper for `runs` and `work_items.total_cost_usd`.
- Key concepts: Tracing every pipeline step as individual spans; graceful in-memory fallback when Langfuse API credentials are unset; per-run token cost aggregation.

## Stage 7b: PII Redaction Layer (2026-11-23)
- Built: `services/orchestrator/orchestrator/pii.py` with regex sanitization for Indian Aadhaar numbers, PAN cards, phone numbers, email addresses, credit cards, API secrets, and sensitive legal case litigant party names.
- Key concepts: Preserving statutory citations (e.g. BNSS Section 528, CrPC 482, IPC 302, Article 21) while masking sensitive citizen identities and credentials; recursive sanitization for JSON payloads and telemetry metadata.

## Stage 8: Golden Legal QA Regression Suite (2026-11-23)
- Built: `fixtures/golden_evals.json` (10 landmark statutory cases covering BNSS/BNS/BSA 2023 correspondence) and `services/orchestrator/orchestrator/golden_evals.py` evaluator with citation exactness scoring, negative constraint checks (forbidden obsolete references), legal doctrine principle validation, and Markdown report generator.
- Key concepts: Automated guardrails against legal citation hallucinations; computing citation accuracy and regressions; generating audit reports matching `ArtifactKind.eval_report`.

## v2 D1.1: installable package, steps 0.1–0.2 (2026-12-05)
- Built: `v2/` as a real package (`src/adlc/`, `uv_build`), with ruff, strict mypy, pytest and a smoke test; `learn/d1_1/` example run by me. Claude wrote the config.
- Key concept: `[build-system]` makes the project installable; `uv sync` installs it editable, so no `pythonpath` tricks. Plain `python3` does not see the project's `.venv`.
- Learned: `uv_build` derives the module folder from the project name (`hello-adlc` → `src/hello_adlc/`) unless `module-name` says otherwise (hit in Claude's example).
- Mistake: none recorded. Quiz skipped.
- Step 0.3: `docker/test.Dockerfile` runs the same checks in `python:3.12-slim` with the locked dependencies (also passes with `--network none`).
- Step 0.4: Postgres 16 in Docker (project `adlc-v2`, localhost:5434, own volume, healthcheck). Password only in the gitignored `v2/.env`; `$$` in compose means a literal `$` for the container shell.
- Step 0.5: I typed `core/config.py` (from a given solution): Pydantic models over `config/adlc.yaml` with a `Strict` base, `Decimal` money, a `model_validator` and `yaml.safe_load`. 8 tests pass.
- Learned: Pydantic ignores unknown keys unless `extra="forbid"`; ruff's `I001` wants one sorted third-party import block.
- Mistake: used `Self` without importing it, and put `import yaml` in its own block below `pydantic`.
- Step 0.6: `core/settings.py` (pydantic-settings) reads `v2/.env`; `SecretStr` masks values in repr and dumps. Claude wrote it. 11 tests pass.
- Step 1.1: `core/models.py` (ticket, triage, evidence, root cause, attempt, PR), pasted by me; 34 tests pass. A computed `passed` property beats a field the agent fills in; `frozen` is shallow. Quiz: answers given on request.
- Step 1.2: `db/tables.py` (8 tables, from v1 plus harness artifact kinds and an `rca` gate) and `scripts/gen_er.py`, which builds `er-diagram.html` from the real code.
- Step 1.3: Alembic (async template, `migrations/env.py` ignoring checkpoint and store tables) and migration 0001 for the eight tables; upgrade, downgrade and upgrade round trip clean. Mistake: `ruff check --fix` removed an "unused" import that registered the tables, so `alembic check` wanted to drop everything; import `Base` from `adlc.db.tables` instead.

## v2 review quiz after steps 0.1 to 1.3 (2026-12-06)
- Four batches of five questions, about 9 of 20. Strong: secrets and masking, who owns the two gates, why "passed" is computed by code, `Decimal` for money.
- Gaps: what a migration gives (history, repeatable, undo), which table gets a row at which point (work item, then runs, then artifacts, approvals; events is an append-only log), why Alembic ignores LangGraph's tables, what the brief is (scope and success measures, not code standards), why run mode (0.8) waits for the graph (2.3).
- Mistake from the work itself: `ruff check --fix` removed an import that registered the tables, so `alembic check` wanted to drop everything. Import `Base` from `adlc.db.tables`.
- Next: step 1.4 repositories, which builds on the table gaps above.

## v2 D1.2: repositories, step 1.4 (2026-12-06)
- Built: `db/repos.py` (cancel work item, add event, get artifact, add approval) with integration tests against a real `adlc_test` Postgres, rebuilt per test. 41 tests pass; the D1.2 card (1.1 to 1.4) is done.
- Key concepts: every query filters by `org_id`; flush, never commit (the caller owns the transaction); `begin_nested()` savepoint so one failed insert does not poison the session; no update or delete function for events, which keeps them append-only.
- Mistake: pasted `add_approval`'s body into `add_event` (function names look alike), which ruff and mypy caught as undefined names.

## v2 D1.3: LLM types and the mock, step 2.1 (2026-12-06)
- Built: `llm/types.py` (Usage, ToolSpec, ToolCall, Message, StepResult, JsonResult), `llm/base.py` (the `LLM` Protocol) and `llm/mock.py` (replays `<key>.json` scripts), with 8 unit tests. All green; ruff and mypy strict clean.
- Key concepts: a `Protocol` is structural typing, like a TS interface with no `implements`; one cursor per key; check first, then move the cursor, so a failed call never uses up an answer; the mock refuses tools that were not offered.
- Mistake: I asked for the core logic to be written for me instead of writing the two TODOs myself, so the cursor and tool-check logic still needs a second pass from my own hands. Quiz: answers given on request.

## v2 D1.3: cost, budget and deadlines, step 2.2 (2026-12-08)
- Built: `core/cost.py` (`cost_of`, `worst_case`, `Budget` with check, charge and a save/load as strings, `Deadline` with a swappable clock) and 9 unit tests. The plan's check passes: 1M of each token on Sonnet prices = $14.60.
- Key concepts: money is `Decimal` and YAML prices are quoted so they never pass through a float; `check` uses a worst-case guess before the call, `charge` records the real cost after; exactly at the cap is allowed (`>`, not `>=`); a fake clock means no sleeping in tests.
- Mistake: in `cost_of` I wrote `usage.output * usage.output` instead of `prices.output`, a copy-paste slip that only a value test (the $14.60 one) catches. Quiz: about 1.5 of 3; missed that the deadline is wall-clock time, not a count of calls.

## v2 D1.3: graph with stub nodes and both gates, step 2.3 (2026-12-08)
- Built: `graph/state.py` (State TypedDict, Deps, EXITS) and `graph/build.py` (stub nodes, router `go`, run mode in `post_rca`, `interrupt()` at both gates) with 5 tests on `InMemorySaver`. The plan's check passes: stops at gate_rca, resume moves to gate_merge, reject ends at exit. An `rca_only` run posts the RCA and never reaches fix, so step 0.8 is proven too.
- Key concepts: `interrupt()` pauses and saves state, and on resume the waiting node re-runs from the top, so posting and waiting must be separate nodes; a router returns the next node name or "exit"; Gate 2 only records a merge, it never merges. Follow-up for step 2.5: a shared `GateAnswer` model instead of the "approve" and "merged" strings.
- Mistakes: `post_rca` compared the whole triage dict to "rca_only" instead of asking `cfg.mode_for(service)`; `gate_merge` checked "approve" instead of "merged" and returned the text "answer" instead of the variable. Quiz: about 2.3 of 3; the split-node reason (re-run on resume) was the gap.

## v2 D1.3: Postgres checkpointer, step 2.4 (2026-12-08)
- Built: `graph/checkpoint.py` (`psycopg_url`, `open_saver`) and an integration test: the graph pauses at Gate 1, the connection closes (a "restart"), a new connection and a new graph resume to the end without re-running `claim`. 65 tests pass; `alembic check` stays clean because Alembic ignores the checkpoint tables.
- Key concepts: a checkpointer saves state after every node, `thread_id` (the ticket key) picks the run, `setup()` creates the tables and is safe to repeat, `@asynccontextmanager` for open-and-close, LangGraph's saver uses psycopg so the `+asyncpg` part of our URL must go, and `render_as_string(hide_password=False)` or the password becomes `***`.
- Mistakes: wrote `raise` instead of `return` in `psycopg_url`, `yield` with nothing instead of `yield saver`, and skipped `await saver.setup()`. Quiz: about 2 of 3 with one skipped; the gap was that psycopg is a different driver, not "no driver".

## v2 D1.3: CLI, step 2.5 (2026-12-08)
- Built: `GateAnswer` (one typed model for what a human sends at a gate), `graph/runner.py` (start, resume, view), `cli.py` with `adlc run|approve|reject|merge|close|status`, and the `adlc` command via `[project.scripts]`. 71 tests pass. `pause` and `unpause` wait for step 3.3, where the poller they stop is built.
- Key concepts: each command is its own process and the run waits in Postgres between them (`thread_id` = ticket key); argparse sub-commands and exit codes (0 fine, 1 nonsense command, 2 bad arguments); validate a `GateAnswer` BEFORE resume, because LangGraph stores a bad resume value and replays it, which wedges the run; a guard compares `gate_waiting` (where the run is) with `decision_for` (which gate the command answers).
- Mistakes: pasted `GateAnswer` into `settings.py` (with a stray `name: type` line) instead of `models.py`; put the `adlc` script line in the practice `learn/d1_1/pyproject.toml` instead of the real one; left an import on its own line. Quiz: about 2.3 of 3; I missed that the bad answer gets saved and replayed.

## v2 D1.3: idempotent side effects, step 2.6 (2026-12-08)
- Built: `ports.py` (Tracker), `fakes.py`, `graph/effects.py` (`make_key`, `once`), `db/effect_log.py` (the done list in the `events` table through `dedupe_key`), `post_rca` posting its comment and label through `once`, and the CLI using the Postgres done list with a console tracker. 79 tests pass, including a crash followed by a real restart that still leaves exactly one RCA comment. D1.3 (steps 2.1 to 2.6) is complete.
- Key concepts: a resumed node re-runs from its first line, so every outside write goes through `once`; the order is check, do, record, so a failed action never counts as done; the done list must live in Postgres to survive a restart; the unique `(org_id, dedupe_key)` is the safety net; one gap remains between "do" and "record", closed later with a marker in the ticket comment.
- Mistakes: put the class name `ConsoleTracker` into the `GATE_COMMANDS` tuple as a string, and added `dedupe_key` to `add_event` without passing it into `Event(...)`, which only the restart test caught. Quiz: about 1 of 3; the order of check, do, record needs a second look.

## v2 D2.1: Tracker port and file tracker, step 3.1 (2026-12-08)
- Built: the `Tracker` port (with a smaller `TicketWriter` the graph uses today), `LabelChange`, `adapters/tracker/file.py` (a fake Jira in one JSON file with an atomic save and a label history), a three-ticket fixture `fixtures/scenarios/coverage-keyerror/scenario.json`, and 7 tests. 86 tests pass.
- Key concepts: a port with swappable adapters, one test suite every adapter must pass (the Jira adapter in 3.4 will reuse it), atomic write (temp file then `os.replace`, so a crash never leaves a half file), idempotent `add_label`, and label history that records who acted, which the guard in 3.2 needs.
- Mistakes: `self._load` without parentheses and `.status` on a dict in `search_ready`; a list compared to a string in `add_label`; `self.save` with no underscore; in `remove_label` set labels to `None` and forgot `_save`. Quiz: about 2 of 3; the atomic-write reason was the gap.

## v2 D2.2: Tracker guard, step 3.2 (2026-12-08)
- Built: `guards/tracker_guard.py` (`TrackerGuard`, `GuardError`) wrapping a tracker, and 6 tests. 92 tests pass.
- Key concepts: one door for all ticket writes; re-read the ticket before every write so removing the `adlc-agent` label is a kill switch; only this run's ticket (every method takes a `key` to compare, and the guard looks like a tracker so it can stand in for one); project prefix check at creation; comment length cap; a tiny check-to-write gap (time-of-check to time-of-use) remains, so the guard reduces risk but cannot remove it.
- Mistakes: the error message was missing the `f` prefix, so it printed `{key}` as plain text; the test's `match=` caught it. Quiz: about 2.5 of 3; I missed the second reason for passing `key`.

## v2 D2.3: Claim, intake poller, kill switch, step 3.3 (2026-12-08)
- Built: `core/intake.py` (`can_claim`: paused, day cap, max active runs), the `claim` node (label and comment through `once`), `graph/poller.py` (`poll_once`), `db/lock.py` (`runner_lock`, a Postgres advisory lock), `db/intake_state.py` (busy runs, today's spend and the pause flag, all read from events), `graph/lifecycle.py` (run events around start and resume), `adlc pause|unpause` and `adlc serve`. 123 tests pass.
- Key concepts: an advisory lock belongs to a connection, so a crash frees it, but with a pool you must unlock yourself; state found by reading an append-only event log; a run parked at a gate is not busy; read the numbers again for every ticket and `break` on a global "no"; the intake switches (pause, day cap) stop new claims and never kill runs already going. Known gap: a crash mid-run leaves a run looking busy, fixed in 3.5.
- Mistakes: `if paused == True:` (ruff E712, a bool is already true or false); the claim node made two older tests fail because they assumed `post_rca` was the only writer, so `FakeTracker` now fails a label by name. Quiz: about 0.5 of 3; the lock and the parked-run reasoning need a second look.

## v2 D2.4: Jira Data Center adapter, step 3.4 (2026-12-08)
- Built: `adapters/tracker/jira_dc.py` (`JiraDCTracker`, REST v2, PAT as Bearer, httpx async), a stateful fake Jira (`tests/fakes_jira.py`), one contract suite run against both the file tracker and Jira, 8 Jira-only tests, `JIRA_URL` and `JIRA_PAT` settings, and `adlc serve` choosing Jira when no `--tickets` file is given. `httpx` moved from dev to main dependencies. 144 tests pass. Not yet tried against a real Jira.
- Key concepts: a second adapter behind the same port; one contract test suite for every adapter; `httpx.MockTransport` swaps the network for a function; `raise_for_status` so a 401 never looks like an empty result; Jira moves status by transition id (ask which ids are possible, then post one); label history comes from the changelog with the author.
- Mistakes: none of your own this step, I wrote the code (you asked me to). Quiz: skipped.

## v2 D2.5: Restart recovery, step 3.5 (2026-12-08)
- Built: `graph/recovery.py` (`plan_recovery` with four cases, and `recover`), `runner.carry_on` and `lifecycle.carry_on_tracked`, `IntakeState.busy_tickets`, and `serve` recovering cut-off runs before it polls. 153 tests pass, including a real "kill the run, serve again" test with exactly one RCA comment and one claim comment afterwards.
- Key concepts: the checkpoint is the job card, so `ainvoke(None)` carries on from the last saved node; the node that was cut off runs again from its first line, which is safe only because of `once`; runs left looking busy (latest event started or resumed) are the orphans, and holding the runner lock means no one else is working on them; four cases by checkpoint (restart, continue, mark parked, mark finished).
- Mistakes: none of your own this step, I wrote the code (you asked me to). Two honest limits: a run that fails while the runner is alive keeps its slot until the next restart, and money spent in the cut-off node is not counted. Quiz: skipped.

## v2 D2.6: Jira webhook, step 3.6 (2026-12-08)
- Built: `webhook.py` (a FastAPI receiver at `/webhooks/jira` with an HMAC signature check), `db/webhooks.py` (`record_webhook`: one event per delivery), `db/wake.py` (a Postgres LISTEN/NOTIFY doorbell), a `serve` loop that sleeps up to 60 s but wakes at once on a ring, and `adlc webhook`. 170 tests pass, including "the same webhook delivered twice is processed once". Not yet tried against a real Jira.
- Key concepts: a webhook is only a nudge, the runner re-reads the ticket from Jira, so a forged payload can at worst cause an early poll; the unique `(org_id, dedupe_key)` makes a retry harmless; `NOTIFY` is delivered only on commit, so a rolled-back event never wakes anyone; clear the wake flag BEFORE polling so a ring during a poll is kept and one ring does not become a busy loop; polling stays the fallback.
- Mistakes: none of your own this step, I wrote the code (you asked me to). My own slip: my first tests passed even with `wake.clear()` removed, and breaking the code on a scratch copy showed it, so I added a test for the busy-loop case. Assumption to confirm with Trinet: the `X-Hub-Signature` header. Quiz: skipped.

## v2 D3.1: Redact and defang, step 4.1 (2026-12-09)
- Built: the `privacy/` package: `redact.py` (`find_spans` with a US pattern table, `merge_spans`, `redact_text`, `redact_data`), `defang.py` (`defang`, `SYSTEM_RULE`) and `safe.py` (`safe_for_model`: redact first, then wrap). 243 tests pass, including one fixture with every kind of PII and secret that leaves no trace.
- Key concepts: a capture group means only that part is sensitive; merge overlapping marks, because dropping one leaks the tail of the other; replace from the last mark to the first so positions do not move; `match` for structural pattern matching; fail closed (raise `TypeError` on a type we cannot look inside); neutralize our tag in any spelling plus a random id from `secrets`; the attacker's words stay visible, only boxed in as data. Known limit: regex cannot find person names (Presidio upgrade needs OK). `safe_for_model` is not wired in yet; 4.2 and 4.3 call it.
- Mistakes: no code mistake from you this step. The four red tests in piece 1 were my fault: the chat display hid my fake keys as dots, so the lesson is to build fake secrets from pieces in tests. Quiz: about 1.5 of 3; missed that dropping an overlap leaks the tail, and why we replace from the end.

## v2 D3.2: Triage node, step 4.2 (2026-12-09)
- Built: triage in four pieces: the policy `triage_exit`, the prompt `build_triage_request`, the real node (check budget, call, charge, validate, decide), and an exit that posts the reason and the `adlc-exit` label once. A prompt bug now gets its RCA and stops as `rca_only`. Four recorded scenarios (code bug, not-a-code-bug, native-crash, prompt-bug) and 281 tests pass.
- Key concepts: the model reports facts and our code decides what to do; check the budget before and charge after, even for a bad answer; validate the model's JSON with a strict Pydantic model; redact before cutting so half an email cannot leak; the ticket goes only in the wrapped user message, never in the system prompt; wrap outside writes in `once`; mock models replay recorded answers. Known limit: not yet seen with a real model (comes with Bedrock).
- Mistakes: no code mistake from you this step; your `triage_exit` and prompt function were right the first time. One slip in my own work: import order failed lint, so use `ruff check --select I --fix`. Quiz: about 2.5 of 3; missed that without `once` the human sees duplicate "stopped here" comments and labels.

## v2 D3.3: Evidence pack, step 4.3 (2026-12-09)
- Built: the evidence pack in four pieces: `in_app_frames` and `select_logs` (window, dedupe, rank, limit), the git readers with three parsers (`parse_log`, `parse_blame`, `cut_window`), the builder (`build_evidence_pack` and `clean_pack`), and the real evidence node with `resolve_base_sha`. Needs-info and evidence-failed exits post a reason on the ticket. 414 tests pass, including real temp git repos.
- Key concepts: pin everything to one commit (`base_sha`, the release's commit, never `main`); redact free text only and never identifiers (about 1 in 600 shas looks like a card number); outside names never reach git as options (`--` before file names, hex-only shas, version-like release names, no branch names); split on `"\n"`, not `splitlines()`; stop reading blame at the code line; a pure parser plus a thin runner; a fake `History` for fast tests; sources behind ports so Sentry and Elastic plug in later (4.5, 4.6). Known limits: the pack sits in the state until 4.4 moves it to artifacts; no real Sentry or Elastic yet; where the assistant's deployed sha comes from is open.
- Mistakes: a missing import twice (`timedelta` in piece 1, `UTC` in piece 2), each fixed after one run; no logic mistakes in your code. Quiz: not answered (hints and full answers given, to review: pinned commit, redact text not ids, untrusted release names).

## v2 D3.4: Events, sources and duplicates, steps 4.4 to 4.7 (2026-12-09)
- Built: 4.4 a `Recorder` (memory and Postgres) and a `@traced` decorator: one event per finished node with model, tokens and USD, run cost totals, and big blobs as redacted artifacts, so the state keeps only an artifact id (under 3 KB). 4.5 the Elastic log source (read-only `_search`, field allowlist, ±15 min, top 50, redacted). 4.6 the Sentry error source (allowlisted fields only, last 20 breadcrumbs, minified frames give `needs_info` naming the release). 4.7 the duplicate check (error signature, `find_active`, exit `duplicate`). 546 tests pass; mutation checks kill every real mutant.
- Key concepts: a decorator with `functools.wraps` wrapping an async node; record an event only when a node finishes (a crash or gate pause writes nothing); ports with a memory and a Postgres adapter tested by one shared contract; allowlist the fields you copy, never blocklist; sources failing is a clean exit, not a crash (logs are optional evidence); signature ignores line numbers because they move each release; regex for card numbers must not match inside ids. Known limits: adapters tested on recorded responses only, not wired to real Sentry or Elastic (no tokens yet); open PRs from outside the harness are not checked (phase 6).
- Mistakes: none from you this stretch, as I wrote these steps. Mine: a mutation script looked clean only because zsh does not split an unquoted variable, so use `${=T}`; and one mutation hit the wrong function until I made the pattern specific. Quiz: not taken yet (ideas: why record on success only; why state keeps only ids; why allowlist, not blocklist).

## v2 D4.1: Agent loop, step 5.1 (2026-12-09)
- Built: `agent/loop.py` with `run_loop`: check deadline and budget, call `llm.step`, charge, append the assistant turn, run each tool call, repeat; it stops as `done`, `max_steps`, `budget` or `deadline` and returns a `LoopResult` instead of raising. Helpers (mine): `Tool` protocol, `run_tool` (errors become `"error: ..."` text), `sent_chars`. 22 tests; 568 pass in all.
- Key concepts: the loop is a while-loop around the model call; check the budget before (worst case) and charge after (real cost); work on a copy of the history; the assistant turn goes in before its tool results because each result points at a `tool_call_id` in it; a failing tool is text for the model, not an exception; the caller, not the loop, decides what a stop means.
- Mistakes: you imported `Budget` and `Deadline` twice and left the imports unsorted (fixed with `ruff check --select I --fix`); the loop logic was right first time. Quiz: about 2.3 of 3; missed that tool results need their matching assistant request, not just a log.

## v2 D4.2: Read-only RCA tools, step 5.2 (2026-12-09)
- Built: `rca/safe.py` (yours: `safe_path`, `parse_grep`, `window_lines`) and `rca/tools.py` (mine): `search_code`, `read_file`, `git_log`, `git_blame`, `query_logs`, all pinned to the release's `base_sha`; plus a `LogSearch` port with fixture and Elastic `search`. `git grep` instead of ripgrep (no real `rg` binary on the Mac, nothing new to install). 649 tests pass.
- Key concepts: the model picks every argument, so each is checked; no shell, `-e` before the pattern and `--` before paths close git's own option parser too; paths stay inside the repo (no `..`, `/`, `-`, `:`); caps with a "more cut" note (50 hits, 300 lines, 20 commits, 100 log lines); tool errors are `error: ...` text; output is redacted and wrapped as untrusted (prompt injection, not script execution); no author names in git output; search the release commit, not the moving branch.
- Mistakes: none in your three functions (right first time, tests green on the first run). Quiz: about 1.7 of 3; did not know why `-e` and `--` are needed with no shell, and described the wrapper as stopping a script rather than stopping the model obeying text in the code. Known limit: Elastic `search` has no recorded-response test yet.

## v2 D4.3: Symbol tools with Serena, step 5.3 (2026-12-09)
- Built: `rca/symbol_format.py` (`format_symbols`, `format_references`, written by me on your "please do it") and `rca/symbols.py`: `serena_backend` (a temporary detached `git worktree` at `base_sha`, Serena over MCP stdio, everything removed in a `finally`), an allowlist backend (only `find_symbol` and `find_referencing_symbols`), and the `find_symbol` and `find_references` tools. New dependency `mcp>=2.3.0` (your OK with "Serena"). 25 + 17 unit tests with a fake MCP server, plus a gated real-Serena test; 690 tests pass.
- Key concepts: MCP client over stdio (a local process you talk to, like axios to a local server); a language server finds real definitions and uses, unlike text search; Serena reads disk, not git, so give it a checkout of the release commit; Serena has write and shell tools, so allowlist the two read tools at the wire (defense in depth); Serena counts lines from 0, show +1; an error inside `async with` arrives wrapped in `ExceptionGroup`, unwrap it; clean up the process and the worktree even when the block raises.
- Mistakes: none from you this step (I wrote it). Mine: I first assumed Serena's default interface listed its tools (it shows 3 until `--agent-interface tools`), and my process check missed that macOS shows `/var` where git says `/private/var`. Quiz: not answered (full answers given: why a worktree at the release commit, why allow only two tools, why symbol references beat text search).

## v2 D4.4: Grounding, step 5.4 (2026-12-09)
- Built: `rca/grounding.py`: `ground_rca` (yours) drops claims whose file does not exist, whose line is past the end, or whose quote is not in the evidence, and sets confidence to low under two kept claims; plus mine: `file_line_counts` (lines at the release commit, plain files only), `ground_from_repo`, `apply_grounding`. `rca/answer.py`: `parse_rca` and `validated_rca` (yours): strict `RootCause` validation, a markdown fence allowed, one retry carrying the exact error. 77 new tests; 768 pass in all.
- Key concepts: the model reports, our code checks (it will say "yes I am sure" to its own invention); count lines at `base_sha`, never the moving branch; reasons for dropped claims are exact strings; confidence is only ever lowered; compare quotes after collapsing whitespace, against the redacted text the model saw; a symlink is a tiny file holding its target name, so check the git mode; one retry only (cost, no endless loop, fail clearly); catch only `RcaParseError`, so a budget stop from the retry passes through.
- Mistakes: you pasted `ValidationError` into `grounding.py` instead of `answer.py` (lint flagged it as unused, and your first "done" showed the stub still in place); the logic itself was right first time. Quiz: about 2 of 3; answered the cost-and-loop reason for one retry only after I gave it.

## v2 D4.5: RCA node, context layout and prompt modules, steps 5.5 to 5.7 (2026-12-09)
- Built: `rca/run.py` (`settle_rca` parses with one retry, grounds, keeps what passes; `rca_exit` picks budget, rca_failed, low_confidence or Gate 1) and `graph/rca_node.py`, the real `root_cause` node (loop, retry paid from the budget, rca and transcript artifacts, a low-confidence RCA posted before exit). `agent/context.py`: evidence pack as the cache point, compaction at 60k tokens, 80k call limit, 4k output. `rca/prompt.py`: base prompt plus an optional config module, version logged on the run. 841 tests pass.
- Key concepts: only grounded content is shown to people; the cached prefix must stay byte-identical, so compaction touches only later turns; file contents are never kept in history (a read at a fixed commit can always be repeated); a retry is a paid model call, so `BudgetExceeded` must pass through; pass decisions as functions (`retry`, `ground`) so the logic tests need no model; with no module the prompt is the base prompt byte for byte.
- Mistakes: you did not answer the quiz this time and asked for the answers, so no score. Found in passing (my side): `post_rca` used the label `rca-ready` while config says `adlc-rca-ready`, fixed with the three tests that had copied it.

## v2 D5.1: Gate 1 decision and approver, step 6.1 (2026-12-10)
- Built: `why_not` (yours) refuses an unnamed or unlisted approver; `gate_rca` (yours) records the decision after `interrupt()`; plus mine: `Recorder.approval` in memory and Postgres (first decision per run and gate wins), the approver check in `adlc approve` / `reject` (now need `--by`). 866 tests pass.
- Key concepts: on resume a node runs again from its first line, so side effects go after `interrupt()`; check who is answering before anything is sent into a paused graph, because the answer is saved and replayed; a Python function with no `return` gives `None`; an error shows where a bad value is used (`trace.py`), not where it was made (`gate_rca`); an empty list is false in Python, true in JS.
- Mistakes: forgot the `Decision, Gate` import (`NameError` only when the line ran); pasting over the TODO also removed both `return` lines (`mypy` would have said "Missing return statement"). Quiz: about 2 of 3; the `None` from a missing return was the miss.

## v2 D5.2: Approve on Jira, step 6.2 (2026-12-10)
- Built: `read_decision` and `label_refusal` (yours), pure functions over the ticket's label history; plus mine: `gate_poller.py` (resume on a valid label, remove and answer a refused one, take used labels off), `serve` checks the gates every poll, `adlc-rca-approved` / `adlc-rca-rejected` and `bot_user` in config. 898 tests pass.
- Key concepts: the label history says who and when, the label alone does not; only changes after `adlc-rca-ready` answer this RCA; labels fail closed (anyone with Jira can add one; empty approver list approves nothing, the bot never can); a "no" beats a "yes"; remove a refused label so a real approver can add it and it is not refused on every poll; `enumerate`, slicing, `dict.pop(key, None)`; test `is None`, because index 0 is false in Python.
- Mistakes: none in the code, both functions passed first time. You did not answer the quiz and asked for the answers, so no score.

## v2 D5.3: Notify approvers and gate timeout, step 6.3 (2026-12-10)
- Built (mine, you reviewed): the RCA comment mentions the approvers (`[~name]`), `open_pr` notes them as reviewers, and a run waiting at either gate more than `gate_timeout_days` (14) is resumed with `stale=True` and exits `stale_gate` with one comment. 911 tests pass.
- Key concepts: a paused graph moves only when resumed, so a comment alone would leave it waiting forever and repeat every poll; read the answer before checking the age, so a "yes" given on day 2 survives a runner that was off until day 20; a refused label is not an answer; nobody decided, so nothing goes into `approvals`; pass the clock in, so tests need no waiting.
- Mistakes: quiz about 1.5 of 3: did not see why labels are read before the age, and half of why the graph must be resumed.

## v2 D5.4: Revise with a hint, step 6.4 (2026-12-10)
- Built: `find_hint` and the revise branch of `gate_rca` (yours); plus mine: the loop back from Gate 1 to `root_cause`, the hint sent to the agent redacted and wrapped, `adlc-rca-revise` label handling and `adlc revise`, comment history on both tracker adapters. 937 tests pass.
- Key concepts: a graph loop needs a limit (one revision, a second is a rejection); state stays until overwritten, so `revise` must be reset or an approval loops again; a revision is not a decision, so it takes no `approvals` row (one per run and gate); remove labels before resuming a revise (the new RCA adds "ready" again), after for an approve; redact before saving to state; only the bot's RCA comment marks where hints start.
- Mistakes: none in the code, both passed first time. Quiz not attempted (asked for the answers). Editor still reformats at a narrower width than the project's 100.

## v2 D5.5: Code drift check, step 6.5 (2026-12-10)
- Built: `line_still_there` and `drift_verdict` (yours); plus mine: the git side of `rca/drift.py` and the `drift_check` node between Gate 1 and the fix, with the `code_moved` exit. 965 tests pass. Phase 6 is complete.
- Key concepts: the RCA is about the release, the fix lands on `main`; compare the line's text, not its number; check just before the fix because approval can take days; `or` stops early, which protects `old[item.file]` from `KeyError`.
- Mistakes: added a second `grounding` import instead of editing the first (lint F811). Section 6 revision: 10 questions still open.

## v2 D6.1: Sandbox design, step 7.1 (2026-12-10)
- Decided: the Claude Agent SDK runs inside Docker (fix stage only), behind a proxy that holds the key. See `docs/decisions/0002-v2-sandbox.md`.
- Key concepts: the container is the security boundary, not the tool list; the box has no key and no internet; trade-off against our own loop is a proxy to build, a fake model endpoint for tests, and Claude only.

## v2 D6.2: Local sandbox, step 7.2 (2026-12-10)
- Built: `LocalSandbox.run` and the `local_sandbox` context manager (yours); plus mine: the `Sandbox` Protocol, git baseline and diff, 18 tests, a script to try it on a real repo. 983 tests pass.
- Key concepts: `try` starts right after creating the thing to clean up; argument list with no shell; pass your own `env` so tokens do not leak; a copy protects the repo, not your computer (commands still run as you, with network).
- Mistakes: pasted the final `return` twice (lint and mypy did not flag the unreachable line). Quiz: questions 2 and 3 right, 1 skipped.

## v2 D6.3: Sandbox image, step 7.3 (2026-12-10)
- Built (mine): `adlc-sandbox-fixtures` (Python 3.12, git, ripgrep, pytest, ruff, claude-agent-sdk 0.2.190), pinned base and hashed packages, ID pinned in `adlc.yaml`. Locked-down checks pass with no network. 994 tests pass.
- Key concepts: install at build time, not run time; pin by digest because tags move; the build context is only `docker/`, so no `.env` can get in; non-root, read-only, no network.
- Not done yet: the images for the two real services (their repos are not on this machine).

## v2 D6.4: Docker sandbox, step 7.4 (2026-12-10)
- Built (mine, on request): `docker_run_args`, `DockerSandbox.run`, `docker_sandbox`; helpers to clone one commit, copy files in and out, and diff on the host. 1028 tests pass.
- Key concepts: killing `docker exec` does not stop the process, so `timeout` runs inside the box; no `.git` in the box, so nothing there can hide a change; files coming out are untrusted (`tarfile` "data" filter); remove box and volume in `finally`.
- Quiz not answered yet (3 questions).

## v2 D6.5: Model gateway, step 7.5 (2026-12-10)
- Built: the gateway between the box and the model; `refusal` and `forward_headers` (mine, on request), plus the server, cost counting and tests. 1055 tests pass.
- Key concepts: the box has an internal network only; the key lives in the gateway, never in the box; allow list, not block list; check the worst-case cost before sending, because money spent cannot be taken back.
- Quiz: 2 and 3 right; on 1, said we check the cap but missed why it must be before the call.

## v2 D6.6: Fix tools, agent, guards and checks, steps 7.6 to 7.11 except 7.9 (2026-12-10)
- Built (mine, on request): tool rules with a PreToolUse hook, the fix brief and SDK runner, diff guard and secret scan, retry loop, baseline and fail-to-pass checks. 7.9 (gitleaks) waits for an OK to install it.
- Key concepts: no shell, only two fixed buttons; the box's report is not proof, so the host checks the diff and runs the tests in new boxes; a good test must fail without the fix; graph state is saved to the database, so a secret must never enter it.
- Proven end to end in Docker with a pretend model: attempt 1 fails, attempt 2 passes. No real model or real service repo yet.

## v2 D6.7: gitleaks, step 7.9 (2026-12-10)
- Built (mine): gitleaks 8.30.1 installed into `v2/.tools/` by a script with a pinned checksum, and run on the lines each patch adds. Phase 7 is complete. 1165 tests pass.
- Key concepts: pin a downloaded tool by checksum; fail closed (a broken scanner is an error, not "clean"); do not let the code being checked switch the check off (`gitleaks:allow`).

## v2 D7: Phases 8 to 11, the code part (2026-12-10)
- Built (Claude wrote it, on request): draft PRs and Gate 2, Claude and OpenAI adapters, memory, retention, health, tracing, eval runner, dashboard API, free demo, end-to-end tests. 1301 tests pass.
- Key concepts: one `wiring.py` builds the parts so CLI, runner and API cannot drift (like one composition root in Node); LangGraph's Store remembers across runs, the checkpointer within one run; only a merged fix becomes memory.
- Mistake found by running it, not by tests: the dashboard showed a raw email and the Metrics page invented 6% from `value || 0.06` (use `??`, zero is a real value).
- Still open: live model run (9.1), Langfuse images (9.2), real eval cases (9.6), rehearsals and sign-off (11.0, 11.2, 11.3). No quiz yet.

## v2: one fix step for many languages (toolchains)
- Built: `fix/toolchains.py`, a Node sandbox image for the mobile app, and `toolchain:` per service.
- Key concept: `typing.Protocol` is a TypeScript `interface`. A class matches by having the methods, with no `implements`.
- Lesson: tests that borrowed the real config broke when it changed. A test should set the fields it relies on.
