# Next steps: dashboard flow and production setup

Written 2026-12-12, after the first real ticket (SCRUM-99) went through end to end.

## 1. The dashboard flow we want

1. A bug is filed in Jira with the label `ready-for-agent`. A card appears on the board, by
   itself or after **Sync Jira**.
2. The card moves through Ready, Plan and Gate 1 by itself (about 30 seconds). "Waiting for
   you" goes to 1.
3. **Gate 1, review the analysis.** The ticket page opens on the root cause, the evidence as
   file links and the fix plan. Buttons: Approve, Revise (with a hint), Reject (reason needed).
4. **Build and Test** show live progress: attempt 1 of 3, cost so far. No clicking.
5. **Gate 2, review the fix.** The diff, the test result, the PR link, and where it ships:
   "OTA to Staging" or "store release". One button: "I merged it".
6. **Done.** Jira moves to Done. For OTA, a reminder: promote to Production by hand.

## 2. Dashboard problems seen in the browser

All six fixed on 2026-12-12 and checked in the browser.

1. "Pipeline setup incomplete" banner never goes away: it wants GitHub and Langfuse, though
   Jira and the model work. Warn only about what this setup needs.
2. Raw markdown on screen (`**`, `##`) in the description and the analysis. Render it.
3. A finished ticket shows the branch but no PR link, and nothing says it is an OTA fix.
4. "Start Run" shows on a completed ticket. The run time ("22h 11m") counts time spent waiting
   at gates.
5. Old wording: gates called "Spec review", search says "law provision", subtitle says
   "Jira & Sentry".
6. The board scrolls sideways, so the Done column is off-screen.

Not yet looked at: the gate screens while a ticket is waiting, Metrics, Audit log, Setup.
After 1 to 4: run a fresh test ticket through both gates in the browser.

## 3. Production setup

Must have before other people rely on it:

- **Run the runner as a service.** `adlc serve` under launchd or Docker with restart on
  failure, not the Sync button. Turn on the Jira webhook (`JIRA_WEBHOOK_SECRET`) so tickets
  start at once instead of on the next poll.
- **Bot accounts, not personal ones.** A Jira user for ADLC (so comments and labels are not
  "you"), and a GitHub fine-grained token for one repo with only Contents and Pull requests
  (or a GitHub App). Then set `pull_requests: github` in `config/adlc.yaml`.
- **Approvers.** `approvers` in `config/adlc.yaml` is empty, so label answers in Jira are
  refused. List the Jira account ids allowed to approve.
- **Secrets out of the laptop `.env`.** A secret manager (1Password CLI, Doppler, or the cloud
  one), and a rotation date for each token. The OpenAI key in its own project with a monthly
  budget and an alert.
- **Dashboard sign-in.** The API has no login and only trusts this machine. Before anyone else
  opens it: SSO (Google or Atlassian) in front, and each approval tied to that person.
- **Database.** Postgres with daily backups and a restore tested once. Migrations through
  Alembic only.
- **Branch protection on the mobile repo.** `ota/*` and `release/*`: PR required, one review,
  CI must pass, no direct push. The agent never merges, and the repo enforces that too.
- **Alerts.** `ALERT_WEBHOOK_URL` to Slack or Teams for a failed run, a run over budget, a
  gate waiting more than a day, and the runner being down (`/health`).

Good to have:

- **Langfuse** for traces and cost per ticket (the banner's other ask).
- **Sentry** as the error source for crashes, so crash tickets get stack traces; reported bugs
  keep using the ticket text.
- **Keep the target branch current.** `target_branch: ota/1.0.6` is set by hand; pick the
  newest `ota/*` automatically, or check it at start.
- **Rebuild the sandbox image** when `package-lock.json` changes, in CI, and update its sha.
- **CI for ADLC itself**: tests, ruff and mypy on every push.
- **Golden evals before changing a model or prompt**, so a cheaper model cannot quietly do
  worse.
- **More skill files** in `skills/<service>/`, written by the team from real fixes.

Never, whatever the setup: connect ADLC to PocketCounsel production data (Cloud Run, Upstash
Redis, Firestore, production Qdrant), merge to main, or deploy.
