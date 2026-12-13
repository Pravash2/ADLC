# Skills

Markdown files that teach the fix agent your team's patterns, one folder per service in
`config/adlc.yaml`: `skills/mobile-app/*.md`. The agent sees them when it writes a fix, and the
dashboard's Agents page lists them. Keep each file short: what goes wrong, the rule, and a test
that proves it.

## Drafted from the repo

**Add project → Scan repo** reads the local clone and drafts the skills, and the branch fixes
should target. For a project that already exists, run `uv run adlc skills <service> --write`.

| Skill | Written when the repo has |
| --- | --- |
| `branching-and-release` | CI workflows that run on branch names (`ota/*`, `release/*`) |
| `ota-safe-changes` | an OTA workflow, `check-ota-safe.js`, or Revopush / CodePush / expo-updates |
| `testing` | tests: the framework, where they live, mocks, the import style |
| `code-style` | ESLint, Prettier, tsconfig or ruff config, and the npm scripts |
| `project-structure` | folders under `src/` (or the Python package) |
| `i18n` | translation files in two or more languages |
| `data-and-backend` | a data or API client (Firestore, Supabase, axios...) or `services/` / `api/` folders |
| `do-not-touch` | native folders, patches, migrations, `.env`, generated files, lockfiles |
| `repo-notes-*` | `CLAUDE.md`, `AGENTS.md`, `CONTRIBUTING.md`, `.claude/skills/*/SKILL.md` |

The target branch: the newest `ota/X.Y.Z` if CI publishes from `ota/*`, else the newest
`release/X.Y.Z`, else the default branch. Run `git fetch` in the clone first.

## The format

```
---
name: ota-safe-changes
applies_to: ["src/**"]        # shown only when the fix touches these paths
detected_from: [".github/workflows/ota.yml"]
generated: auto               # a new scan replaces it only while nobody has changed it
---
# Skill: <title>
## Why it matters
## Rule
## Check
```

A file with no header applies to every fix and is never replaced. The agent gets at most 6,000
characters of skills: whole skills are added, people's own first, until that is full.
