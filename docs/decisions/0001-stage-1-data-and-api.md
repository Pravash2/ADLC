# 0001: Stage 1 data and API decisions (2026-11-16)

- **UUID ids + `org_id` on every table.** Safe in URLs, ready for several companies. Until auth exists, `get_org_id` in `services/api/app/deps.py` returns one seeded org (`default`).
- **Enums are varchar + CHECK**, via `str_enum()` in `app/db.py`. Native Postgres enums are hard to change. `create_constraint=True` is required in SQLAlchemy 2.0.
- **No DELETE for work items.** `events` is append-only and `runs` cascades. Cancel with `status = cancelled`.
- **Docker Postgres on host port 5433.** A local Homebrew `postgresql@15` already uses 5432. Do not stop it.
- **Tests use a separate `adlc_test` database**, created by the test fixture. Dev data is never touched.
- **Alembic runs from `services/api`.** Migration files in `migrations/versions/` are excluded from ruff (generated).
