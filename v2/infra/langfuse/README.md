# Langfuse (tracing)

Optional. The harness runs without it; the dashboard already shows cost per stage.

1. `cp .env.example .env` and fill every value.
2. `docker compose up -d` (downloads several GB the first time).
3. In `v2/.env` set `LANGFUSE_HOST=http://localhost:3100`, `LANGFUSE_PUBLIC_KEY`,
   `LANGFUSE_SECRET_KEY`.

`docker compose down` stops only this stack. Add `-v` only to delete the traces too.

## 30-day retention

The built-in retention setting is a paid Langfuse feature. On the free version, set a
ClickHouse TTL once, after the first trace has arrived:

```sql
ALTER TABLE traces MODIFY TTL toDateTime(timestamp) + INTERVAL 30 DAY;
ALTER TABLE observations MODIFY TTL toDateTime(start_time) + INTERVAL 30 DAY;
ALTER TABLE scores MODIFY TTL toDateTime(timestamp) + INTERVAL 30 DAY;
```

Not yet run on a live stack: check the table names with `SHOW TABLES` first.
