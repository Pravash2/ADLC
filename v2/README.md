# ADLC v2: the production bug harness

Jira bug → triage → evidence → root cause → **Gate 1** → fix in Docker → checks → draft PR →
**Gate 2**. The agent never merges and never deploys.

Run every command from `v2/`.

## First time

```bash
cp .env.example .env        # fill POSTGRES_PASSWORD and DATABASE_URL (port 5434)
```

```bash
docker compose -f infra/docker-compose.yml up -d
```

```bash
uv sync
```

```bash
uv run alembic upgrade head
```

```bash
scripts/build_sandbox.sh    # then paste the printed image ID into config/adlc.yaml
```

```bash
scripts/install_gitleaks.sh
```

## The free demo

A real git repo with a real bug, real Postgres, real Docker tests. Only the model's answers are
recorded, so it needs no key and costs nothing.

```bash
uv run python scripts/demo.py setup
```

Terminal 1, the API:

```bash
uv run python scripts/demo.py api
```

Terminal 2, the dashboard on http://localhost:3001 (run `npm install` in `apps/admin` once):

```bash
npm --prefix apps/admin run dev:v2
```

Then: **Sync Jira** → open SCRUM-201 → **Approve Spec** → wait about a minute → **Approve Merge**.
SCRUM-202 has no error ID, so it is handed back (Blocked). The draft fix is in `.demo/prs/`.

Without the dashboard:

```bash
uv run python scripts/demo.py serve
```

```bash
uv run python scripts/demo.py approve SCRUM-201 --by yourname
```

```bash
uv run python scripts/demo.py merge SCRUM-201 --by yourname
```

## Real models (paid)

Put one key in `.env` and pick the model set:

| Claude | OpenAI |
| --- | --- |
| `ANTHROPIC_API_KEY=...` | `OPENAI_API_KEY=...` |
| `ADLC_MODELS=anthropic` | `ADLC_MODELS=openai` |

Caps per ticket: $2.05. Per day: $25. Model names and prices are in `config/adlc.yaml`; check
the prices against the vendor's page before the first real run. With Claude Sonnet 5.5 the
adapter turns on server-side fallbacks (`fallbacks: "default"`).

## Other languages

The fix step is Python by default. For another language, a service names a **toolchain** and
its own sandbox image and commands in `config/adlc.yaml` (see the `mobile-app` entry):

| Setting | Meaning |
| --- | --- |
| `toolchain` | `python` or `node` (Jest + ESLint). The repo never chooses for itself. |
| `sandbox_image` | The image ID for this repo's packages. |
| `test_command`, `lint_command` | Run inside the box. `lint_command` ends with `.` |

Build the image for a Node repo, and again whenever its lockfile changes:

```bash
scripts/build_sandbox.sh
```

```bash
scripts/build_node_sandbox.sh ~/work/your-mobile-app mobile
```

To add a language (say Java): one class in `src/adlc/fix/toolchains.py`, one Dockerfile, its name
in `Service.toolchain`, and a test like `tests/integration/test_node_fixer.py`.

In a Node repo, test and lint failures that were there before the change do not block a fix; new
ones do. `typecheck_command` is not run yet.

## Real sources

| What | `.env` |
| --- | --- |
| Jira Data Center | `JIRA_URL`, `JIRA_PAT` (a service account, never your own, never cookies) |
| Sentry | `SENTRY_AUTH_TOKEN` |
| Elasticsearch logs | `ELASTIC_URL`, `ELASTIC_API_KEY` |
| GitHub draft PRs | `GITHUB_TOKEN`, and `pull_requests: github` in `config/adlc.yaml` |
| Alerts | `ALERT_WEBHOOK_URL` (Teams or Slack) |
| Tracing (optional) | `LANGFUSE_*`, see `infra/langfuse/README.md` |

With a real Jira the runner refuses to start unless real models and an error source are set.

## The dashboard

`uv run adlc api` and `npm --prefix apps/admin run dev:v2`, then http://localhost:3001.

| Page | What it is for |
| --- | --- |
| Projects | one card per repo; **Add project** writes a new service to `config/adlc.yaml` |
| Pipeline | the tickets of the project picked in the sidebar, by stage |
| Settings | with *All projects*: keys (set or not), mode, budgets, approvers, people. With one project: its branch, commands, approvers |
| Learning | how often Gate 1 says yes first time, the reasons people gave, and what to change (keyword rules, no model call) |
| Health, Metrics, Agents, Audit log | is it running, what it costs, what it is, who did what |

**Login.** Off by default (single user). To ask for an email and password: add the first admin
with `uv run adlc user add`, set `ADLC_LOGIN=password` in `.env`, restart the API. Admins add
others under Settings → People with a temporary password they change at first sign-in. Viewers
read; approvers decide at gates; admins also change settings, projects and people. A gate's
approvers in `adlc.yaml` may be login names or emails.

## Commands

| Command | What it does |
| --- | --- |
| `uv run adlc serve` | claim ready tickets, watch the gates, daily clean-up |
| `uv run adlc approve / reject / revise KEY --by NAME` | Gate 1 |
| `uv run adlc merge / close KEY --by NAME` | Gate 2 in local mode |
| `uv run adlc status KEY` | where a run is |
| `uv run adlc pause / unpause` | stop or start claiming |
| `uv run adlc api` | the dashboard's API (this machine only; sign-in when `ADLC_LOGIN=password`) |
| `uv run adlc user add EMAIL --name N --role admin` | a dashboard login; the password is asked, never typed on the line |
| `uv run adlc user reset EMAIL` / `list` | a new password (ends their sessions) / who can sign in |
| `uv run adlc monitor` | health checks every 5 minutes, one alert per problem, and one per ticket waiting at a gate |
| `uv run adlc cleanup` | delete what is past its retention window |
| `uv run adlc memory list / seed / forget SERVICE ID` | what the agent remembers |
| `uv run adlc eval` | score root causes on past bugs (`evals/README.md`) |

Kill switch: remove the `ready-for-agent` label from a ticket and its run stops.

## Tests

```bash
uv run ruff check src tests
```

```bash
uv run mypy src
```

```bash
uv run pytest
```

## Known limits

- The fix step knows Python and Node (see Other languages). Native `android` and `ios` code
  cannot be built or tested in the box.
- The error source is Sentry or a recorded file. There is no Elasticsearch *error* source yet,
  only logs.
- The dashboard still has placeholder text from v1 on the Agents page.
- Roles are for the whole org; a project limits who decides its gates only through its approvers list.
- New projects are read by `adlc serve` only after a restart.
