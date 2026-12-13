#!/bin/sh
# Download gitleaks (step 7.9) into v2/.tools/, only if its checksum matches the pinned one.
set -eu
cd "$(dirname "$0")/.."
version=8.30.1
case "$(uname -s)-$(uname -m)" in
  Darwin-arm64)
    file="gitleaks_${version}_darwin_arm64.tar.gz"
    sha=b40ab0ae55c505963e365f271a8d3846efbc170aa17f2607f13df610a9aeb6a5 ;;
  *) echo "no pinned checksum for this machine: add it to $0" >&2; exit 1 ;;
esac
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
curl -fsSL -o "$tmp/$file" "https://github.com/gitleaks/gitleaks/releases/download/v${version}/$file"
echo "$sha  $tmp/$file" | shasum -a 256 -c -
mkdir -p .tools
tar -xzf "$tmp/$file" -C .tools gitleaks   # only the program, nothing else from the archive
.tools/gitleaks version
