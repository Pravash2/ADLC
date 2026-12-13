import re
from collections import Counter
from datetime import datetime, timedelta

first_seen = datetime.fromisoformat("2026-12-08T10:00:00+00:00")
window = timedelta(minutes=15)
logs = [
    ("2026-12-08T09:30:00+00:00", "too early, outside the window"),
    ("2026-12-08T09:50:00+00:00", "cache miss for user 17"),
    ("2026-12-08T09:51:00+00:00", "cache miss for user 902"),
    ("2026-12-08T10:00:01+00:00", "KeyError: q-42"),
    ("2026-12-08T10:20:00+00:00", "too late, outside the window"),
]

# 1. keep only lines near the first time the error was seen
inside = [(ts, m) for ts, m in logs if abs(datetime.fromisoformat(ts) - first_seen) <= window]

# 2. dedupe: lines that differ only by numbers are the same shape; count them
counts = Counter(re.sub(r"\d+", "#", m) for _, m in inside)

# 3. most common first, and never more than 50
for shape, n in counts.most_common(50):
    print(n, shape)
