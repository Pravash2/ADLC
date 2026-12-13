"""A "pull request" that is two files in a folder. For local mode and the demo. (step 8.1)

<folder>/<KEY>.md      what a reviewer reads
<folder>/<KEY>.patch   the exact change: `git apply <KEY>.patch`
"""

from pathlib import Path

from adlc.core.models import PullRequest
from adlc.ports import PRDraft


class LocalPRs:
    def __init__(self, folder: Path) -> None:
        self.folder = folder

    async def open(self, draft: PRDraft) -> PullRequest:
        """Write the two files and say where they are. Writing them again is fine."""
        self.folder.mkdir(parents=True, exist_ok=True)
        (self.folder / f"{draft.key}.patch").write_bytes(draft.patch.encode())
        page = self.folder / f"{draft.key}.md"
        text = f"# {draft.title}\n\nBranch: {draft.branch}\n\n{draft.body}"
        page.write_bytes(text.encode())
        return PullRequest(branch=draft.branch, title=draft.title, url=str(page))
