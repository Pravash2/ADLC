"""Words from a sentence, and writing a file unchanged.  Run: uv run python learn/d8_1/example.py"""

import re
import tempfile
from pathlib import Path

title = "Login fails: 500 on /api/Users (since v1.4!)"
words = re.findall(r"[a-z0-9]+", title.lower())  # like title.match(/[a-z0-9]+/g) in JS
print(words)
print(bool(re.fullmatch(r"[A-Z]+-[0-9]+", "SCRUM-101")), end=" ")
print(bool(re.fullmatch(r"[A-Z]+-[0-9]+", "SCRUM-101/../x")))  # the WHOLE string must match

line = "adlc"
for word in words:
    if len(f"{line}-{word}") > 20:
        break  # stop here: no half words
    line = f"{line}-{word}"
print(line, len(line))

with tempfile.TemporaryDirectory() as folder:
    target = Path(folder) / "a" / "b"
    target.mkdir(parents=True, exist_ok=True)  # like fs.mkdirSync(p, {recursive: true})
    target.mkdir(parents=True, exist_ok=True)  # a second time is fine
    (target / "x.patch").write_bytes(b"+one\r\n")
    print((target / "x.patch").read_bytes())
