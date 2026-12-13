# The box the fix agent runs in, for our own Python fixtures. (step 7.3)
# Build from v2/:  scripts/build_sandbox.sh
# The build context is docker/ only, so no .env or source can end up in the image by accident.

# Pinned by digest, not just a tag: "3.12-slim" moves, a digest never does.
FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

RUN apt-get update \
 && apt-get install -y --no-install-recommends git ripgrep \
 && rm -rf /var/lib/apt/lists/*

# Every package with its hash: like `npm ci` with a lockfile.
# claude-agent-sdk brings its own Claude Code binary, so no Node is needed.
COPY sandbox-requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir --require-hashes -r /tmp/requirements.txt \
 && rm /tmp/requirements.txt

# A normal user, never root. /work is where the repo copy goes.
RUN useradd --create-home --uid 1000 agent \
 && install -d -o agent -g agent /work \
 && git config --system --add safe.directory /work

ENV PYTHONDONTWRITEBYTECODE=1
USER 1000:1000
WORKDIR /work
CMD ["sleep", "infinity"]
