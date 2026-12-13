#!/bin/sh
# Build the sandbox image for one Node repo and print its ID. Needs Docker and the internet
# (build time only). Run scripts/build_sandbox.sh first.
#   scripts/build_node_sandbox.sh ~/work/my-app my-app
# Rebuild whenever the repo's package-lock.json changes.
set -eu
repo=${1:?usage: build_node_sandbox.sh <repo folder> <name>}
name=${2:?usage: build_node_sandbox.sh <repo folder> <name>}
v2=$(cd "$(dirname "$0")/.." && pwd)
context=$(mktemp -d)
trap 'rm -rf "$context"' EXIT

cp "$repo/package.json" "$repo/package-lock.json" "$context/"
mkdir "$context/patches"
if [ -d "$repo/patches" ]; then cp -R "$repo/patches/." "$context/patches/"; fi

docker build -f "$v2/docker/sandbox-node.Dockerfile" -t "adlc-sandbox-$name" "$context"
echo "image id: $(docker image inspect --format '{{.Id}}' "adlc-sandbox-$name")"
