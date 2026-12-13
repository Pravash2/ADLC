# ADLC dashboard: the end-to-end experience

Written 2026-12-12. What the product should feel like, screen by screen, and the order to build
it. "Today" lines describe the code as it is now.

## Principles

1. **Every screen answers "what do I do next?"** One clear next action, never a dead end.
2. **Honest data only.** No sample numbers in a real project. Unknown means "not measured yet".
3. **Say the cost of a click.** A button that spends money, writes to Jira or touches GitHub
   says so before you press it.
4. **Secrets never travel back to the browser.** You can set or replace one, never read it.
5. **The agent never merges or deploys.** People decide at the two gates, and the repo
   enforces it too.

## Who uses it

| Role | Can do |
| --- | --- |
| Admin | Everything an approver can, plus projects, setup, budgets, people |
| Approver | Decide at the gates of the projects they are listed on |
| Viewer | See boards, tickets, traces and metrics. No buttons that change anything |

## 1. Login

Built in phase D (`src/adlc/auth.py`, `src/adlc/api/login.py`). Off by default; `ADLC_LOGIN=password` turns it on.

Target:
- **Simple login**: email and password on a login page. No Atlassian or Google sign-in.
- Passwords are stored only as a salted hash (Python's built-in `hashlib.scrypt`, so no new
  package). A login gives an http-only session cookie; the session lives in Postgres.
- The first admin is created from the command line (`adlc user add --admin`). After that the
  admin adds people in the dashboard with a temporary password they change on first login.
- Each person gets a role per project. Approvers in `adlc.yaml` are these login names.
- Five wrong passwords lock the account for 15 minutes. An admin can reset a password.
- Every gate decision, setting change and run start records the signed-in person.
- A **local mode** stays for one person on a laptop: no login, a banner says "single-user".
- Sessions end after 12 hours idle. Sign out is in the user menu at the bottom of the sidebar.

## 2. Multiple projects

Today: one config file; the switcher is a fixed label. "Services" (mobile-app,
trinet-assistant) already exist inside it.

Target:
- A **project** = one Jira project + its repos (services) + its own budget, approvers,
  skills and rules. PocketCounsel is one project; a client's app would be another.
- **Home ("All projects")**: one card per project with what waits for you, what is running,
  spend today against its cap, and health. Click a card to go into it.
- **Switcher** in the sidebar lists your projects; the URL carries it (`/p/pocketcounsel/...`)
  so links can be shared.
- Inside a project every page (board, skills, metrics, audit, settings) shows only that
  project. Budgets and the pause switch are per project.
- **Add project** opens the setup wizard below.

## 3. Setup, and editing it later

Today: the wizard screens exist but save nothing; real setup is editing `adlc.yaml` and `.env`.

**New project wizard** (each step can be left and resumed):
1. **Jira**: pick the site and project, press *Test*: shows the statuses and labels it found;
   you choose the "ready" status and the intake label from those lists.
2. **Repos**: add each repo: GitHub name, local path, target branch (suggests the newest
   `ota/*` or `release/*`), toolchain detected from the files (Node, Python...), test and lint
   commands pre-filled. *Build sandbox* shows progress and the image size.
3. **Models and budget**: provider, model per stage, cost per run and per day, with an
   estimate per ticket.
4. **People**: choose approvers from Jira users; invite viewers.
5. **Optional**: Langfuse, Sentry, Slack or Teams alerts, GitHub PRs.
6. **Rehearsal**: runs one sample ticket with mock models, free, and shows the whole flow.
   *Go live* only after it passes.

**Settings page** (same sections as the wizard, for later edits):
- Each section shows its current values, a *Test* button and the last time it worked.
- Saving validates first (the same checks `adlc check` runs) and shows what will change.
- Every change is kept with who and when, and can be rolled back.
- Secrets show only "set on 12 Dec" or "not set", with *Replace*. New values go to the
  secret store, never to the browser again.

## 4. Guide and demo for every button

- **First visit tour**: five short highlights: the board, a gate, the ticket page, skills,
  settings. Skippable, and replayable from the help menu.
- **Every action button has a "?"** with one sentence: what it does, whether it costs money,
  what it writes. The list:

| Button | Where | What it does | Cost or writes |
| --- | --- | --- | --- |
| Sync Jira | Board | Picks up tickets with the intake label | Labels and comments in Jira; a few cents of model |
| Start run | Board, ticket | Runs one ticket now | Model credit |
| Approve analysis | Gate 1 | Lets the agent write the fix | Model credit for the fix |
| Revise | Gate 1 | Re-runs the analysis with your hint | Model credit |
| Reject | Gate 1 or 2 | Stops the ticket, needs a reason | Comment in Jira |
| I merged it | Gate 2 | Records the merge, moves Jira to Done | Jira status |
| Trace | Ticket | Opens every step in Langfuse | Nothing |
| Pause intake | Project | Stops picking up new tickets | Nothing |
| Run golden evals | Metrics | Checks the agent against fixed cases | Model credit |
| Copy skill | Skills | Copies the file text | Nothing |

- **Empty states teach**: an empty board says "Add the label `ready-for-agent` to a Jira
  bug, then press Sync Jira".
- **Demo project**: a separate project filled with sample data (the existing `scripts/demo.py`
  world), always badged "Demo data", so nobody confuses it with real work.

## 5. Improving the process and the skills

- **Every gate answer teaches something**: a reject or revise asks for a reason from a short
  list (wrong cause, missing evidence, too big a change, wrong repo) plus free text.
- **Learning page** per project: the most common reasons, which stage fails most, cost and
  time trends.
- **Skill suggestions**: after a merged fix, the agent drafts a skill ("what went wrong, the
  rule, the test"). It appears as a suggestion; a person edits and accepts it, and it lands as
  a reviewed change to `skills/<service>/`. Nothing becomes a skill without a person.
- **Skill stats** from real runs: how often each skill was given to the agent and how many of
  those fixes were merged.
- **Changing a model or a prompt** requires the golden evals to pass first, shown side by side.

## 6. Monitoring

- **Health page**: runner up or down, tickets stuck, gates waiting too long, queue, Docker,
  and each integration with a live check and when it last worked. Today `/health` already knows
  "runner down" and "stuck".
- **Alerts** to Slack or Teams: run failed, over budget, gate waiting over a day, runner down,
  an integration failing. The setting exists today; nothing sends yet.
- **Cost**: per day and per project against the caps, and per ticket on its page.
- **Traces**: every ticket links to Langfuse (done).
- **Audit log**: who did what, filterable, exportable.
- **Metrics**: ticket to PR time, approval rate, fix success on the first attempt. Remove the
  made-up fallbacks shown today (for example "34 min" when there is no data).

## 7. Everything else

- **Notifications**: "a gate is waiting for you" by Slack or email, with a link straight to it.
- **Phone-friendly gates**: approving from a phone is the common case.
- **Safety**: a pause switch per project and a global stop; the agent's rules shown read-only.
- **Data**: retention shown in settings (events, traces after 30 days).
- **Accessibility**: keyboard use, labels on every control, enough contrast.

## Build order

Each phase ships on its own, with tests, and is checked in the browser.

| Phase | What | Needs from you |
| --- | --- | --- |
| A. Guide and honesty | "?" help on buttons, teaching empty states, first-visit tour, remove fake metric fallbacks, real health page | Nothing |
| B. Projects (read) | Switcher and Home built from the services in config; per-project board, skills, metrics | Nothing |
| C. Settings (edit) | Settings page that validates and saves non-secret config with history; *Test* buttons; secrets as set/replace | OK on how secrets are stored |
| D. Login (done) | Email and password, sessions, roles, approvers tied to people. Turn on with `ADLC_LOGIN=password`. Roles are per org for now; per project comes with E | OK on the new users and sessions tables |
| E. Many projects (done) | Add project wizard that writes a new service to adlc.yaml. No projects table: adlc.yaml stays the one source of truth | Nothing |
| F. Learning and alerts (done) | Learning page (first-try rate, reasons, keyword-based suggestions), alerts for tickets waiting at a gate | `ALERT_WEBHOOK_URL` in .env to send them to Slack or Teams |

A and B make the current single-project setup feel complete; C to F turn it into a team product.
