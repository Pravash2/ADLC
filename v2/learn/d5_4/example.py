import json
from typing import Any

# A model claims things. Our code checks every claim against what we really have.
lines_in_file = {"src/answer.ts": 10}  # facts: file -> how many lines it has
log_lines = ["lookup failed for q-42"]  # facts: what the logs really say

claims: list[dict[str, Any]] = json.loads("""[
  {"file": "src/answer.ts", "line": 5,  "quote": "lookup failed for q-42"},
  {"file": "src/answer.ts", "line": 99, "quote": ""},
  {"file": "src/made_up.ts", "line": 1, "quote": ""},
  {"file": "src/answer.ts", "line": 6,  "quote": "the database exploded"}
]""")

for c in claims:
    if c["file"] not in lines_in_file:
        print("DROP  no such file:", c["file"])
    elif not 1 <= c["line"] <= lines_in_file[c["file"]]:
        print("DROP  line", c["line"], "is past the end of", c["file"])
    elif c["quote"] and c["quote"] not in log_lines:
        print("DROP  quote not in the logs:", c["quote"])
    else:
        print("KEEP ", c["file"], c["line"])
