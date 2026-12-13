#!/bin/sh
# Build the sandbox image and print its ID. Needs Docker and the internet (build time only).
set -eu
cd "$(dirname "$0")/.."
docker build -f docker/sandbox-fixtures.Dockerfile -t adlc-sandbox-fixtures docker
echo "image id: $(docker image inspect --format '{{.Id}}' adlc-sandbox-fixtures)"
# The gateway adds one file to that image. Its build context is only src/adlc/gateway.
docker build -f docker/gateway.Dockerfile -t adlc-gateway src/adlc/gateway
