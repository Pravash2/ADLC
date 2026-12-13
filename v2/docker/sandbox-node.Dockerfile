# The box for one Node repo: our Python sandbox (the agent runner needs it) + Node + the repo's
# own packages. Build with scripts/build_node_sandbox.sh <repo folder> <name>.
#
# The packages sit in /node_modules, not in the repo copy. Node looks upwards from /work and
# finds them, and the box's read-only root means the agent cannot change them.

# Pinned by digest, not just a tag.
FROM node:22-slim@sha256:bb1bfa8eeb0ecbb463fc52f1b689d147b73f53cc57ab6cf0d22eb27504e27070 AS node

FROM node AS deps
WORKDIR /app
# Only these: the build context holds no source and no .env.
COPY package.json package-lock.json ./
COPY patches ./patches
RUN npm ci --no-audit --no-fund && rm -rf /root/.npm

FROM adlc-sandbox-fixtures
USER root
COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=deps /app/node_modules /node_modules
USER 1000:1000
