# ADLC Dashboard: LLD data model (Postgres)

Status: proposal for Day 3-4. Source: docs/brief.md + CLAUDE.md

## Rules for every table
- `id`: UUID, server default `gen_random_uuid()`. Safe to show in URLs and to merge across companies later.
- `org_id`: UUID -> `orgs.id`, NOT NULL, on every table except `orgs`. Every query filters by it.
- Time columns: `timestamptz`. `created_at` default `now()`. `updated_at` set on every update.
- Money: `numeric(12,6)` in USD. Never float.
- Enums: `varchar` + CHECK constraint (SQLAlchemy `Enum(..., native_enum=False)`), backed by a Python `StrEnum`. Native Postgres enums are painful to change later.
- Free-form extra data: `jsonb`.
- The LangGraph checkpointer creates its own tables. Don't model them.

## Shared enums
| Enum | Values |
|---|---|
| stage | plan, design, build, test, release, monitor, fix |
| work_item_status | queued, running, waiting_approval, blocked, done, failed, cancelled |
| run_status | queued, running, succeeded, failed, cancelled, stopped_limit |
| artifact_kind | spec, design_spec, pr, test_report, eval_report, triage |
| gate | spec, design, merge, release |
| decision | approved, rejected, changes_requested |
| role | admin, approver, viewer |
| actor_type | user, agent, system, webhook |

## orgs
| Column | Type | Rules |
|---|---|---|
| id | uuid | PK |
| name | varchar(200) | NOT NULL |
| slug | varchar(60) | NOT NULL, UNIQUE |
| created_at | timestamptz | default now() |

## users
| Column | Type | Rules |
|---|---|---|
| id | uuid | PK |
| org_id | uuid | FK orgs, NOT NULL |
| email | varchar(320) | NOT NULL; UNIQUE (org_id, lower(email)) |
| name | varchar(200) | NOT NULL |
| role | role | NOT NULL, default viewer |
| is_active | boolean | default true |
| last_login_at | timestamptz | NULL |
| created_at | timestamptz | default now() |

## user_passwords
Simple email and password login (v2 phase D). One row per user who can sign in.

| Column | Type | Rules |
|---|---|---|
| user_id | uuid | PK, FK users |
| org_id | uuid | FK orgs, NOT NULL |
| password_hash | varchar(300) | NOT NULL; `scrypt$n$r$p$salt$hash`, never the password |
| must_change | boolean | default true (a temporary password set by an admin) |
| failed_count | integer | default 0; 5 wrong in a row lock the account |
| locked_until | timestamptz | NULL |
| changed_at | timestamptz | default now() |

## user_sessions
One signed-in browser. Ends after 12 hours idle or on sign-out (the row is deleted).

| Column | Type | Rules |
|---|---|---|
| id | uuid | PK |
| org_id | uuid | FK orgs, NOT NULL |
| user_id | uuid | FK users, NOT NULL; indexed |
| token_hash | varchar(64) | NOT NULL, UNIQUE; SHA-256 of the cookie token, never the token |
| created_at | timestamptz | default now() |
| last_seen_at | timestamptz | default now() |

## work_items
One unit of work, usually one Jira ticket.

| Column | Type | Rules |
|---|---|---|
| id | uuid | PK |
| org_id | uuid | FK orgs, NOT NULL |
| source | varchar(20) | NOT NULL, default 'jira' (TrackerAdapter name) |
| external_key | varchar(50) | NOT NULL, e.g. SCRUM-12 (the brief's jira_key) |
| external_url | text | NULL |
| title | varchar(255) | NOT NULL (Jira summary max is 255) |
| description | text | NULL |
| repo | varchar(200) | NOT NULL, owner/name |
| epic | varchar(100) | NULL |
| sprint | varchar(100) | NULL |
| story_points | numeric(4,1) | NULL |
| stage | stage | NOT NULL, default plan |
| status | work_item_status | NOT NULL, default queued |
| branch_name | varchar(200) | NULL |
| pr_url | text | NULL |
| graph_thread_id | varchar(100) | NULL, LangGraph thread for this item |
| cost_limit_usd | numeric(12,2) | NULL (falls back to config) |
| total_cost_usd | numeric(12,6) | NOT NULL, default 0 |
| created_at | timestamptz | default now() |
| updated_at | timestamptz | default now(), on update |

Constraints and indexes: UNIQUE (org_id, source, external_key) makes Jira intake idempotent. INDEX (org_id, stage, status) for the board.

## agents
One row per agent version. Edits create a new row, so a run always points at the exact prompt it used.

| Column | Type | Rules |
|---|---|---|
| id | uuid | PK |
| org_id | uuid | FK orgs, NOT NULL |
| stage | stage | NOT NULL |
| name | varchar(100) | NOT NULL, e.g. plan-agent |
| version | int | NOT NULL |
| model | varchar(100) | NOT NULL |
| system_prompt | text | NOT NULL |
| allowed_tools | jsonb | NOT NULL, default [] |
| max_steps | int | NOT NULL |
| cost_limit_usd | numeric(12,2) | NOT NULL |
| is_active | boolean | default true, one active per (org_id, name) |
| created_by | uuid | FK users, NULL |
| created_at | timestamptz | default now() |

Constraints: UNIQUE (org_id, name, version).

## runs
One agent working one stage of one work item, once. A retry is a new run with attempt + 1.

| Column | Type | Rules |
|---|---|---|
| id | uuid | PK |
| org_id | uuid | FK orgs, NOT NULL |
| work_item_id | uuid | FK work_items, NOT NULL, on delete cascade |
| agent_id | uuid | FK agents, NOT NULL |
| stage | stage | NOT NULL |
| attempt | int | NOT NULL, default 1 |
| status | run_status | NOT NULL, default queued |
| triggered_by | uuid | FK users, NULL (NULL = automatic) |
| model | varchar(100) | NOT NULL, copied at start |
| input_tokens | int | NOT NULL, default 0 |
| output_tokens | int | NOT NULL, default 0 |
| cost_usd | numeric(12,6) | NOT NULL, default 0 |
| steps_used | int | NOT NULL, default 0 |
| error | text | NULL |
| langfuse_trace_id | varchar(64) | NULL |
| started_at | timestamptz | NULL |
| ended_at | timestamptz | NULL |
| created_at | timestamptz | default now() |

Constraints: UNIQUE (work_item_id, stage, attempt). INDEX (work_item_id, created_at).

## artifacts
What a run produced.

| Column | Type | Rules |
|---|---|---|
| id | uuid | PK |
| org_id | uuid | FK orgs, NOT NULL |
| run_id | uuid | FK runs, NOT NULL, on delete cascade |
| work_item_id | uuid | FK work_items, NOT NULL (copied for fast queries) |
| kind | artifact_kind | NOT NULL |
| version | int | NOT NULL, default 1 |
| content_md | text | NULL (spec text, report) |
| url | text | NULL (PR link, report link) |
| data | jsonb | NULL (e.g. tests passed/failed, eval scores) |
| created_at | timestamptz | default now() |

Constraints: CHECK (content_md IS NOT NULL OR url IS NOT NULL OR data IS NOT NULL). INDEX (work_item_id, kind).

## approvals
A named human's decision at a gate, on one specific run.

| Column | Type | Rules |
|---|---|---|
| id | uuid | PK |
| org_id | uuid | FK orgs, NOT NULL |
| work_item_id | uuid | FK work_items, NOT NULL |
| run_id | uuid | FK runs, NOT NULL |
| artifact_id | uuid | FK artifacts, NULL (the exact spec version approved) |
| gate | gate | NOT NULL |
| decision | decision | NOT NULL |
| comment | text | NULL; required in the API when rejected or changes_requested |
| decided_by | uuid | FK users, NOT NULL |
| decided_at | timestamptz | default now() |

Constraints: UNIQUE (run_id, gate) = one decision per run per gate. Role check (admin or approver) is done in the API, not in the DB.

## events
Append-only timeline and audit log. It also stores incoming webhooks.

| Column | Type | Rules |
|---|---|---|
| id | bigint | PK, identity (high volume, keeps order) |
| org_id | uuid | FK orgs, NOT NULL |
| work_item_id | uuid | FK work_items, NULL |
| run_id | uuid | FK runs, NULL |
| actor_type | actor_type | NOT NULL |
| actor_id | varchar(100) | NULL (user id, agent name, or webhook source) |
| action | varchar(100) | NOT NULL, e.g. run.started, approval.decided, webhook.jira |
| source | varchar(20) | NOT NULL, e.g. internal, jira, github |
| dedupe_key | varchar(200) | NULL, UNIQUE (org_id, dedupe_key): the same webhook is never processed twice |
| payload | jsonb | NOT NULL, default {} (no secrets, PII redacted) |
| created_at | timestamptz | default now() |

Indexes: (work_item_id, created_at), (org_id, created_at). No UPDATE or DELETE from app code.

## Relationships
```
orgs 1--* users, work_items, agents, runs, artifacts, approvals, events
users 1--0..1 user_passwords; users 1--* user_sessions

work_items 1--* runs 1--* artifacts
     |           |
     |           +--* approvals *--1 users (decided_by)
     |                    +--0..1 artifacts (which spec version)
     +--* events *--0..1 runs

agents 1--* runs   (exact agent version used)
```
