# Trinet ADLC: production bug harness, technical spec

2 Dec 2026 · Pravash · Live doc: https://claude.ai/artifact/UjQkkSL1971bdbdcGbimz4 · Diagrams: `harness-diagrams.pdf`

The harness turns a triaged production bug in Jira into an approved root cause and then a tested **draft** pull request. It reads production evidence read-only, works on code only in a throwaway sandbox, and stops at two human gates. About 70% of the plumbing already exists in the repo; the main gaps are real evidence sources, a Data Center Jira adapter and a real coding agent.

## Where the repo stands

The demo graph in `services/demo/adlc_demo` already runs end to end on a sandbox Jira and repo. Going to production mostly means swapping in real adapters behind the ports that already exist.

| Part | Today (file) | For production |
| --- | --- | --- |
| Graph and gates | `graph.py`: intake → claim → evidence → root_cause → approval gate → fix → open_pr → merge gate, using `interrupt()` | Keep. Move the checkpointer from SQLite to Postgres |
| Ports | `ports.py`: `JiraBackend`, `EvidenceLoader`, `RootCauser`, `Fixer`, `PullRequests` | Keep. Every new adapter plugs in here |
| Jira | `jira_backend.py` over Atlassian Cloud MCP, `jira_guard.py` | Add a Data Center REST v2 adapter (PAT, Bearer). Keep the guard |
| Evidence | `evidence.py` reads `fixtures/errors/*.json` | Add Elasticsearch (read-only) and Sentry adapters, plus git history |
| Root cause | `rootcause.py`: one structured model call, grounding of file paths | Make it a tool-using agent with step and cost caps |
| Fix | `DocsFixer` writes `docs/rca/SCRUM-<n>.md` only | Real coding agent in `services/agent-runner` (empty today) |
| PR | `github_guard.py`: `adlc/` branch, draft PR only | Keep. Switch to a fine-grained token |
| Cost | `budget.py` (Decimal, cap) and `telemetry.py` (stale model names) | One cost module, priced from config, cache-aware |
| PII | `orchestrator/pii.py` exists | Call it before every model call. Today `rootcause.py` does not |
| Config | `config.py` hardcodes SCRUM; `adlc.yaml` says ADLC | One source: `adlc.yaml` |

Note: `from mcp_types import TextContent` and `result.is_error` are correct for mcp 2.x, which the repo pins (`mcp>=2.3.0`).

## Architecture

See `harness-diagrams.pdf`, page 1 (flow) and the architecture diagram in the live doc.

- Trinet systems: Jira Data Center (read + scoped write), Elasticsearch (read-only key), GitHub (draft PR only).
- Harness on a Trinet VM, no production credentials: LangGraph orchestrator → Evidence, RCA agent, Fix sandbox, Guards.
- Backing services: Claude API (redacted text only), Postgres (state, events, cost), Langfuse self-hosted (traces).

The orchestrator owns all state and all outside calls; the RCA agent and the coding agent only see what it hands them, and only the guards can write to Jira or GitHub.

## Run lifecycle

One run = one Jira bug = one LangGraph thread (`thread_id` = ticket key). Every stage writes an event row and its cost, and every stage can end the run cleanly.

| # | Stage | Input | Output | Clean exit |
| --- | --- | --- | --- | --- |
| 1 | Intake (poll every 60 s) | JQL: project, `adlc-agent` label, status Ready for agent | Ticket list | None found |
| 2 | Claim | Ticket | `adlc-picked` label, run row, Jira comment | Already claimed, or 2 runs active |
| 3 | Triage (Haiku) | Ticket text, error ID, service | Bug class, affected service, can-we-handle yes/no | Not a code bug → comment, hand back |
| 4 | Evidence | Triage result | Evidence pack: log lines, stack frames, recent commits, code snippets (PII redacted) | Not enough data → `needs-info` comment |
| 5 | Root cause (Sonnet, agentic) | Evidence pack + read-only code tools | `RootCause`: summary, 3–5 evidence items with file:line, ruled-out causes, fix plan, confidence | Low confidence → post RCA only, no fix |
| 6 | Gate 1: RCA approval | RCA comment on Jira | Approve or reject by a named human | Rejected → end |
| 7 | Fix (Claude Agent SDK in Docker) | Approved fix plan, clone at the release branch | Branch `adlc/<KEY>-<slug>`, diff, test output | 3 failed attempts or cap hit → `could-not-fix` |
| 8 | Validate | Diff | Tests green, lint green, diff guard and gitleaks pass | Guard fails → back to Fix (counts as an attempt) |
| 9 | Draft PR | Branch | Draft PR linked to the ticket, RCA in the body | GitHub refuses → end with the branch kept |
| 10 | Gate 2: merge | Human review on GitHub | The human merges; the agent only records it | Closed without merge → end |

The agent never merges, deploys or writes to production. QE and deployment stay with the existing Trinet release process.

## Root-cause harness

The RCA is a bounded agent loop: the model asks for evidence through read-only tools, and code checks every claim before it reaches Jira.

**Evidence pack (built before the model runs, cheap and deterministic)**

- Logs: Elasticsearch query by error ID or trace ID, ±15 min around first seen, top 50 lines, deduplicated.
- Stack: in-app frames only; vendor frames dropped.
- Code: the file around each frame (±40 lines), not whole files.
- Change history: `git log` of those files for the last 14 days and the last 3 deploy tags.
- Similar past bugs: pgvector search over closed RCAs (phase 2).
- Everything passes `pii.redact()` and `defang()` (untrusted text wrapped in tags) before any model sees it.

**RCA agent tools (all read-only)**

| Tool | What it does | Limit |
| --- | --- | --- |
| `search_code` | ripgrep over the clone | 50 hits |
| `find_symbol` / `find_references` | Serena (LSP) navigation | 20 results |
| `read_file` | A line range of one file | 300 lines a call |
| `query_logs` | Elasticsearch, fixed index pattern, read-only role | 100 lines, 24 h window |
| `git_blame` / `git_log` | Who changed this line and when | 20 commits |

**Caps per RCA:** 15 tool steps, $0.60, 10 minutes. Hit any one and the run posts what it has, marked low confidence.

**Grounding checks (code, not the model)**

1. Every file:line in the RCA must exist in the clone (the existing `ground_files()` extended to lines).
2. Every quoted log line must appear in the evidence pack.
3. Confidence is downgraded to low when fewer than 2 evidence items survive the checks.
4. Output must validate against the `RootCause` Pydantic model; one retry, then fail.

## Fix harness

The fix runs only after Gate 1, inside a throwaway Docker container that holds a clone and nothing else. Full Docker design: `harness-diagrams.pdf`, page 4.

**Sandbox**

- One container per attempt, built from the service's own CI image, so tests run the same way as in CI.
- Mounted: the clone volume only. No `.env`, no cloud credentials, no SSH keys, no `docker.sock`.
- Network: only an internal network whose single route is an egress proxy that allows the model API host and injects the API key. Packages are installed at image build, not in the run.
- CPU 2, memory 4 GB, 256 pids, wall clock 20 minutes. Destroyed at the end.

**Coding agent (Claude Agent SDK)**

- Input: the approved `RootCause` (fix plan + files_to_change), never the raw ticket text.
- Allowed tools: Read, Edit, Grep, Glob, and Bash limited to the test and lint commands from `adlc.yaml`.
- Writes a failing test first that reproduces the bug, then the fix.
- Runs only related tests: `jest --findRelatedTests` or `pytest-testmon`, then the full suite once at the end.
- Caps: 25 steps an attempt, 3 attempts, $1.40 for the fix stage.

**Diff guard (orchestrator side, before push)**

- Only files listed in `files_to_change` plus their tests; at most 10 files and 300 changed lines.
- Blocked paths: CI config, migrations, lockfiles, infra, secrets files.
- gitleaks scan on the diff.
- No deleted tests, no skipped tests added.

**PR**

- Branch `adlc/<KEY>-<slug>` from the release branch the ticket names. Pushed by the orchestrator, not the agent.
- Draft PR only. Body = RCA summary, evidence, test output, cost of the run.
- The token cannot merge, force-push or touch protected branches.

## Memory management

Four layers, each with its own store and size limit (diagram: `harness-diagrams.pdf`, page 3).

| Layer | What | Store | Limit / retention |
| --- | --- | --- | --- |
| L1 Context window | System prompt + tool schemas (cached 1 h), evidence pack (cached 5 min), agent turns, output | Model call only | ≤80k tokens a call; compaction at 60k of turns |
| L2 Run state | Typed LangGraph state: ticket, triage, evidence_ref, root_cause, attempts[], cost_usd, outcome | Postgres checkpoints (PostgresSaver), `thread_id` = ticket key | Pruned 30 days after the run ends |
| L3 Artifacts | Evidence pack JSON, RCA markdown, diffs, test logs, transcripts | `artifacts` table or disk, referenced by ID from state | 90 days, redacted only |
| L4 Long-term | Past RCAs + fixes (pgvector), service notes and runbooks | LangGraph PostgresStore, namespace (org, service) | Kept; written only after a Gate 2 merge |

- Stable prompt parts go first and growing parts last, so prompt caching bills the prefix at the cache-read price on every step.
- Tool results are capped at source; older tool results are replaced by 2-line summaries once turns pass 60k tokens.
- State holds IDs, not big blobs, so checkpoints stay small and a run can wait days at a gate.
- In the sandbox, each new fix attempt starts fresh with the fix plan + last failure summary, not the full old transcript. A repo `CLAUDE.md` in the clone gives build, test and style rules.
- Only human-approved outcomes become long-term memory, so wrong RCAs do not teach the agent.

## Tools: which one for which job

All are open source or already in the repo, except the model API. New items need approval before they are added (project rule).

| Job | Tool | Status | Cost |
| --- | --- | --- | --- |
| Orchestration, state, gates | LangGraph + Postgres checkpointer | In repo | Free |
| Ticket intake and updates | Jira Data Center REST v2 (PAT); Atlassian MCP for the Cloud demo | Cloud done, DC to build | Free |
| Logs | Elasticsearch, read-only API key | To build | Free (existing cluster) |
| Errors | Sentry API (if Trinet uses it) | Optional | Existing plan |
| Code search | ripgrep | New dependency (binary) | Free |
| Symbol navigation | Serena MCP (MIT, LSP based) | New dependency | Free |
| Triage model | Claude Haiku 5.5 | New | Pay per token |
| RCA and fix model | Claude Sonnet 5.5 | Backend written, not run live | Pay per token |
| Coding agent loop | Claude Agent SDK | New dependency | Model tokens only |
| Sandbox | Docker + docker-py, one container per attempt; gVisor optional | Docker in compose already | Free |
| Egress control | Proxy that allows only the model API host and holds the key | New | Free |
| Fast tests | pytest-testmon, `jest --findRelatedTests` | New dev dependency | Free |
| Secret scan | gitleaks | New dependency (binary) | Free |
| PII redaction | `orchestrator/pii.py` | In repo, not wired | Free |
| PRs | GitHub REST, fine-grained token | In repo | Free |
| Tracing and cost | Langfuse, self-hosted | In repo | Free (self-hosted) |
| Long-term memory | LangGraph PostgresStore + pgvector | Phase 2 | Free + small embedding cost |
| Run store | Postgres (`runs`, `events`, `artifacts`, `approvals`) | Schema in repo | Free |

Not needed: a hosted vector DB, a paid observability tool, a GitHub App, or Kubernetes for the pilot.

## Cost

A typical bug costs about $1.50 with prompt caching (about $7 without it), so 100 bugs a month is roughly $110–$160 in model spend. Caching is the biggest lever: each agent step re-sends the whole conversation, and cached tokens cost 1/20 of fresh ones. Infra is free if it runs on an existing Trinet VM; the hard cap is $2.05 a run (stage caps add to $2.00; the rest covers triage and retries) and $25 a day.

**Formula, per model call** (token counts come from the API response `usage`, never estimated):

```
cost = (T_in × P_in + T_cache_write × P_cache_write + T_cache_read × P_cache_read + T_out × P_out) / 1,000,000
```

T = tokens, P = USD per million tokens. Run cost = sum over every call; stored as `numeric` (Python `Decimal`), never float.

**Prices used** (USD per 1M tokens, as checked on 2 Dec 2026; confirm on https://docs.claude.com/en/docs/about-claude/pricing before the pilot):

| Model | Input | Cache write (5 min) | Cache read | Output | Used for |
| --- | --- | --- | --- | --- | --- |
| Haiku 5.5 | 0.10 | — | — | 0.50 | Triage |
| Sonnet 5.5 | 2.00 | 2.50 | 0.10 | 10.00 | RCA, fix |

Batch API is half price but slow (up to 24 h), so it fits only nightly re-checks, not live bugs.

**Worked estimate, one typical bug**

| Stage | Assumption | With caching | No caching |
| --- | --- | --- | --- |
| Triage | 1 call, 8k in, 0.5k out | $0.001 | $0.001 |
| RCA | 15 steps, 30k prefix, +3k new and 0.8k out a step | $0.38 | $1.68 |
| Fix | 1.5 attempts × 20 steps, 40k prefix, +4k new and 1.5k out a step | $1.15 | $5.25 |
| **Total** | | **$1.53** | **$6.93** |

These are planning numbers. The first 10 pilot runs replace them with measured ones.

**How it is enforced and measured**

1. Before each call: `budget.check()` refuses when spent + worst case (input + `max_tokens` out) would pass the stage cap.
2. After each call: `budget.charge(usage)` with the four token counts above.
3. Each charge writes an `events` row (run, stage, model, tokens, USD) and a Langfuse generation.
4. Stage caps: RCA $0.60, fix $1.40; run cap $2.05; daily cap $25 pauses intake.
5. Prices live in `adlc.yaml`, one table for both `budget.py` and `telemetry.py` (today they disagree).

## Security and guardrails

| Risk | Control |
| --- | --- |
| Writes to the wrong Jira issue | JiraGuard: project key + this run's ticket + `adlc-agent` label, re-read before every write; only comments, labels, transitions |
| Merge or push to protected code | Fine-grained token on one repo: contents write + pull requests only; branch protection on main and release; GitHubGuard allows `adlc/*` branches and draft PRs only |
| Production data | Logs via a read-only Elasticsearch key on named indices; no DB, Redis, Firestore or Qdrant credentials anywhere in the harness |
| PII to the model | `pii.redact()` on every text before any model call; Langfuse stores the redacted text only |
| Prompt injection in ticket or logs | Untrusted text fenced in tags; the coding agent sees the approved fix plan, not the ticket; tools are allow-listed |
| Secrets in the PR | gitleaks on the diff; blocked paths; no `.env` in the container |
| Runaway cost or loops | Step, attempt, stage, run and daily caps (see Cost) |
| Who did what | Service accounts (`adlc-bot`), not personal ones; every action in `events` with run ID; two named human approvals |
| Data leaving Trinet | Model provider under Trinet's agreement (zero data retention if available); self-hosted Langfuse |

## Demo before access is approved

Do not use browser session cookies to reach Trinet Jira or GitHub. Run the same harness on your own sandbox Jira and repo, fed with Trinet-like bugs. The audience sees the real flow; only the data source changes.

**Why cookies are the wrong path**

- It works around the approval your manager is still getting. If it is found, the pilot is likely stopped, not sped up.
- Every agent action lands in the audit log under your personal name, with your full permissions, not a scoped bot.
- Session cookies expire, and SSO or MFA re-prompts break the run mid-demo.
- Most client security policies treat scripted use of a personal session as a policy breach.

**What to show instead**

| Option | What it shows | Effort |
| --- | --- | --- |
| `make demo` on your own Jira Cloud + `adlc-sandbox` repo | The real end-to-end flow: ticket → RCA comment → approval → draft PR | Ready today |
| Trinet-like bug, sanitized | Rewrite 2–3 past RTB bugs with fake names, put matching log lines in `fixtures/errors/`, and seed the bug into the sandbox repo | 1 day |
| `make demo-fake` / `make demo-dry` | Same graph with fake backends; safe fallback if the network fails | Ready today |
| Recorded video | A 3-minute capture of a good run, in case of live failure | 1 hour |
| Cost panel | Real tokens and USD per stage from `events` or Langfuse | Ready once Langfuse is on |

**Ask that unblocks the real pilot fastest:** a read-only Jira PAT on one project and a fine-grained GitHub token on one non-critical repo, both under a service account. Shadow mode first: the agent posts RCAs as Jira comments only, no PRs, for 2 weeks.

## Build backlog

In this order; each item is one teaching-mode stage with tests.

1. Wire `pii.redact()` into `rootcause.py` and add a test that no email or phone reaches the LLM call.
2. One cost module: prices in `adlc.yaml`, cache-aware `charge(usage)`, drop the stale names in `telemetry.py`.
3. Turn on prompt caching in `AnthropicBackend` and run it live once on the sandbox.
4. Merge `config.py` into `adlc.yaml`.
5. `JiraDataCenterBackend` (REST v2, PAT) behind `JiraBackend`, tested against recorded responses.
6. `ElasticEvidenceLoader` behind `EvidenceLoader` (read-only key, fixed query).
7. Agentic RCA: tool loop with ripgrep, read_file, query_logs; then Serena; step and cost caps.
8. `services/agent-runner`: Docker sandbox + egress proxy + Claude Agent SDK fixer, diff guard, gitleaks.
9. Move the run store and checkpointer to Postgres; add PostgresStore for long-term memory.
10. Shadow-mode pilot on Trinet: RCA comments only, measure accuracy and cost for 2 weeks.

**Sources:** [Claude pricing](https://docs.claude.com/en/docs/about-claude/pricing) · [Prompt caching](https://docs.claude.com/en/docs/build-with-claude/prompt-caching) · [Jira Data Center REST API](https://developer.atlassian.com/server/jira/platform/rest/) · [GitHub fine-grained tokens](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/managing-your-personal-access-tokens) · [Serena](https://github.com/oraios/serena) · [LangGraph human-in-the-loop](https://langchain-ai.github.io/langgraph/concepts/human_in_the_loop/)
