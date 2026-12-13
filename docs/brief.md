# Pilot brief: production bug harness

**Status:** SAMPLE DRAFT, not agreed. Items marked [FILL] or "proposed" need a decision.
**Owner:** [FILL]  **Approver (lead):** [FILL]  **Date agreed:** [FILL]

## Problem
Fixing a production bug starts with hours of manual work: reading the ticket, the Sentry
crash and recent commits before anyone knows the cause.

## Goal
An agent explains the root cause and proposes a tested fix. People own both gates:
approving the explanation, and merging the change.

## Targets
| | Mobile app | Assistant |
|---|---|---|
| Name | PocketCounsel mobile (`your-org/your-mobile-app`) | Trinet assistant |
| Language | React Native, TypeScript | Python |
| Errors from | Sentry, with readable (symbolicated) stack traces | Elasticsearch logs |
| Checks | Jest, TypeScript compiler, ESLint | pytest, ruff, mypy |

## In scope
- JavaScript/TypeScript crashes with a Sentry event.
- Python errors in the assistant that show a traceback in its logs.
- Missing null or undefined handling, wrong state or navigation params, logic errors.

## Out of scope (handed back to a person)
- Native iOS or Android code, build and signing problems.
- Visual or design bugs, performance problems.
- Tickets with minified stack traces or too little information.
- Assistant problems caused by a prompt or model answer: explanation only, no fix.
- Changes to dependencies, lockfiles, CI or infrastructure.

## Rules
- The agent never pushes, merges or deploys on its own.
- No personal data or secrets in any model call.
- Real company data is sent to a model only after written approval.
- Limits: $2.05 per bug, $25 per day, at most 10 files and 300 changed lines.

## How we measure success (targets are proposed)
| Metric | Meaning | Target |
|---|---|---|
| RCA approval rate | explanations approved at the first gate | 60% or more |
| Fail-to-pass rate | fixes whose new test fails before and passes after | 80% or more |
| PR merge rate | proposed changes that get merged | 50% or more |
| Cost per bug | model spend per ticket | $2.05 or less |
| Time to draft PR | claim to draft, excluding waiting for people | 30 minutes or less |

## Pilot
- Length: [FILL, proposed 3 weeks]. Bugs: [FILL, proposed 10 already fixed by people].
- Start in "RCA only" mode, then switch to "full" once approvals are reliable.

## Open questions
- Who owns the model account, and who approves sending data to it?
- Which Sentry project, Elasticsearch index, repositories and branches? Mobile: Sentry project
  `mobile-app`, fixes go to `ota/1.0.6` (moves with each release). Assistant: still [FILL].
- Who may approve each gate? The dashboard now has logins and per-project approver lists;
  the names are still [FILL].
