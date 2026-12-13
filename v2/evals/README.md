# Golden eval cases

One JSON file per past bug in `cases/`. Redact real data before saving it here.

```json
{
  "id": "answers-keyerror",
  "service": "trinet-assistant",
  "base_sha": "v1.4.2",
  "ticket": {"key": "SCRUM-1", "summary": "500 on some questions", "status": "ready-for-agent"},
  "event": {"error_id": "E1", "title": "KeyError", "first_seen": "2026-12-08T09:58:00+00:00",
            "frames": [{"file": "app/answers.py", "line": 7, "function": "lookup"}]},
  "logs": [],
  "expected_files": ["app/answers.py"],
  "expected_cause": "The lookup has no default for an unknown id."
}
```

Run `uv run adlc eval`. With a real model it asks you to add `--yes`, because it costs money.
Reports land in `docs/evals/`. Label causes in `docs/evals/labels.yaml`:

```yaml
answers-keyerror:
  "1a2b3c4d": true   # the answer hash from the report
```
