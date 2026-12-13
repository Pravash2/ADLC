# ADLC Dashboard — rules for Claude

## About me

- Senior full-stack and mobile engineer: React, React Native, Node.js, GraphQL. Strong in JS/TS.
- I am using this project to learn Python and agentic AI deeply.
- Treat me as an experienced engineer who is new to Python idioms and LangGraph internals.
- Compare with JS/TS when it helps me understand.

## Read first, every session

- `docs/brief.md` — the full pilot brief. The source of truth for scope.
- `docs/data-model.md` — the table-by-table data model. The source of truth for schema and enums.
- `docs/learning-log.md` — what I have learned so far. Use it to judge my level.
- `docs/tracker.html` — the day-wise plan. It also holds "sell" and "pack" tasks (case study, demo, packaging) beyond the Phase 1 stages below.

## Hard rules

- Never merge to main, deploy, or touch production data.
- PocketCounsel production = Cloud Run, Upstash Redis, Firestore, production Qdrant. Never connect to them.
- Branches and PRs only.
- Ask me before adding any paid service or any new dependency.
- No secrets in code, prompts, logs or commits. Read them from `.env` (gitignored). Keep `.env.example` updated.
- Small steps. One stage at a time. Every stage ships with tests.

## Teaching mode (most important)

For every stage, follow these steps in order:

1. **Explain first.** The concept in 10 short bullets or fewer. Link the official docs page.
2. **Tiny example.** A standalone example (30 lines or fewer) in `learn/<stage>/` that I run myself.
3. **Split the work.** You write boilerplate, config and tests. I write the core logic.
   Leave `# TODO(pravash): <what to do> — hint: <hint>`. Give the hint, not the answer.
4. **Wait** for me to write it. Do not fill in my TODOs.
5. **Review my code** like a senior Python reviewer: bugs, edge cases, types, Pythonic style.
6. **Quiz.** 3 short questions. Give the answers only after I reply.
7. **Log.** Add 3–5 lines to `docs/learning-log.md`: what we built, the key concept, one mistake I made.

Other teaching rules:

- When I am stuck: small hint first, then a bigger hint, then the answer.
- If I say "just write it", write it, then explain each non-obvious line.
- Prefer small diffs. Never dump large code I did not ask for.
- When you use decorators, context managers, generators, async/await, or Pydantic vs dataclasses, say why in one line.

## Python standards

- Python 3.12. `uv` for env and dependencies.
- `ruff` for lint and format. `mypy` strict on `services/`.
- `pytest` + `pytest-asyncio`. Tests live next to each service in `tests/`.
- Type hints everywhere. Pydantic v2 models for all inputs and outputs.
- Async FastAPI. SQLAlchemy 2.0 style. Alembic for migrations.

## Build order (Phase 1)

| #   | Stage                                                                                                    | What I learn                                   |
| --- | -------------------------------------------------------------------------------------------------------- | ---------------------------------------------- |
| 0   | Python setup: uv, pyproject, ruff, pytest, folder layout                                                 | venv, packaging, imports vs npm                |
| 1   | Postgres in Docker, SQLAlchemy models, Alembic, FastAPI CRUD for `work_items`                            | ORM, migrations, dependency injection          |
| 2   | LangGraph with fake nodes: state, edges, Postgres checkpointer, `interrupt()` for the spec gate          | state machines, checkpoints, human-in-the-loop |
| 3   | Jira intake through MCP: find "Ready for agent" tickets, create work items                               | MCP client, tools, JSON schema                 |
| 4   | Plan agent: Claude writes spec + acceptance criteria; spec gate API                                      | prompting, structured output, tool calling     |
| 5   | Coding agent: Claude Agent SDK in a Docker sandbox; branch, run tests, retry with max steps and cost cap | agent loops, sandboxing, guardrails            |
| 6   | Open PR through GitHub MCP; merge gate only records approval                                             | least privilege, branch protection             |
| 7   | Langfuse: trace every step with tokens and cost; redact PII                                              | observability, cost accounting                 |
| 8   | Golden legal-question evals in the Test stage                                                            | evals (Ragas / DeepEval)                       |
| 9   | Next.js admin panel: board, work item, approve/reject                                                    | I know React — go faster here                  |

## Repo layout

Two versions side by side. Run each one's commands from inside its own folder.

```
docs/                    shared by v1 and v2: data-model.md, learning-log.md, tracker.html, harness/, decisions/
v1/                      the first build (frozen reference; keep its tests green)
  apps/admin/              Next.js admin panel
  services/api/            FastAPI + SQLAlchemy + Alembic
  services/orchestrator/   LangGraph graph, nodes, MCP clients, tracing; harness/ = the bug harness
  services/agent-runner/   sandbox for the coding agent
  services/demo/           older live-Jira demo (make demo)
  infra/                   docker-compose (Postgres on 5433)
  learn/                   my small practice examples, one folder per stage
  fixtures/, demo/         harness scenarios, the buggy demo repo
  Makefile, adlc.yaml, pyproject.toml, .env
v2/                      the rebuild from scratch; plan and checklist in v2/index.html
  apps/admin/              copy of the v1 admin panel (optional for approvals)
```

## Data model (Postgres)

Follow `docs/data-model.md`. Tables: `orgs`, `users`, `work_items`, `agents`, `runs`, `artifacts`, `approvals` (with `run_id`), `events`.

- UUID primary keys (`gen_random_uuid()`), and `org_id` on every table except `orgs`. Every query filters by `org_id`.
- Enums are varchar + CHECK (`str_enum` helper in `v1/services/api/app/db.py`), not native Postgres enums.
- Money is `numeric`, never float. Time columns are `timestamptz`.
- No hard delete of work items from the API. Cancel with `status = cancelled`; `events` is append-only.
