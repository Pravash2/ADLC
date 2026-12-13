# Handoff: where the project stands (3 Dec 2026)

Read this first in a new Claude Code session, together with `claude.md` (project rules).

> **Update (3 Dec 2026):** all code moved into `v1/` (branch `restructure/v1-v2`). Paths below are
> relative to `v1/`, and `make ...` commands run from inside `v1/`. The rebuild happens in `v2/`;
> its step-by-step plan is `v2/index.html`. `docs/` stays at the root, shared by both.

## Branches
- `demo/harness-mock` (current): the full production-bug harness on mock LLM JSON + `learn/harness`.
- `docs/harness-spec`: spec + diagrams in `docs/harness/` (the PDF still shows the old Agent SDK + proxy design;
  current design keeps the agent loop and model calls on the host, sandbox has no network).
- `feat/admin-dashboard`: Next.js admin panel (apps/admin). Older Jira MCP spike: `services/demo` (`make demo`).
- No `origin` remote yet: create a private GitHub repo, then push. Never merge to main.

## Run it
- `make harness-demo`: full flow offline (ticket -> RCA -> Gate 1 -> fix, 2 attempts -> draft PR -> Gate 2).
- `make harness-run`, then the `approve SCRUM-101` / `merge SCRUM-101` CLI commands (see the harness README).
- `make harness-test`: 47 tests. `make learn-check PART=01`: check one learn part.
- Code: `services/orchestrator/orchestrator/harness/` (README inside), `services/agent-runner/agent_runner/`,
  fixtures in `fixtures/harness/`, settings in the `harness:` block of `adlc.yaml`.

## What is mocked today
- Model: JSON replay (`llm/mock.py`). Jira: `jira.json`. GitHub: PR as markdown + patch. Logs/Sentry: fixtures.
- Sandbox: `LocalSandbox` (temp copy). `docker_run_args()` exists and is tested, but nothing runs Docker yet.

## Next work (in order)
1. Pravash rebuilds the harness from scratch in `services/demo2` (checklist: Demo2 checklist doc, 17 steps).
2. `learn/harness` parts 01-08 (teaching mode: Pravash writes the TODOs, Claude reviews + quiz).
3. Real OpenAI/Anthropic adapters behind `llm/base.py: LLM` (learn part 08 first). Ask before adding deps.
4. Jira Data Center REST v2 adapter behind `ports.py: Tracker` (Trinet has no Jira MCP).
5. `DockerSandbox` with the same interface as `LocalSandbox`.

## Gotchas
- Uncommitted WIP of Pravash's (leave alone unless asked): learning-log, tracker.html, the `langfuse` line in
  pyproject.toml, api main.py, demo adminapi.py, uv.lock, telemetry/golden_evals files.
- `orchestrator/pii.py` is committed on `demo/harness-mock` because the harness redacts with it.
- `services/api` tests need Postgres (`infra/docker-compose.yml`, port 5433).
- `AdlcConfig` forbids unknown keys; demo2 should use its own `demo2.yaml`.

## Docs (claude.ai)
- Technical spec: https://claude.ai/artifact/UjQkkSL1971bdbdcGbimz4
- Demo build checklist: https://claude.ai/artifact/Q5Q4dUw7K5GsisGGzoqLad
- Demo2 checklist: https://claude.ai/artifact/MticctgWvog3BBY7U43MEc
