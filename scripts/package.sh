#!/usr/bin/env bash
# Run on an amd64 Linux Docker build host, after frontend/dist and build wheels are ready.
set -euo pipefail
cd "$(dirname "$0")/.."
docker build -f Dockerfile.runtime -t local/python-runner-runtime:1 .
docker build --network none -t local/python-runner-panel:1 .
mkdir -p release
stage=$(mktemp -d)
trap 'rm -rf -- "$stage"' EXIT
bundle="$stage/python-runner-panel"
mkdir -p "$bundle"
docker save -o "$bundle/images.tar" local/python-runner-runtime:1 local/python-runner-panel:1
cp -r examples "$bundle/"
mkdir "$bundle/host"
cp host/firewall.py host/python-runner-firewall.service host/install-firewall.sh host/compose.firewall.yaml "$bundle/host/"
cp -r build/wheels "$bundle/"
cp compose.yaml README.md scripts/install.sh "$bundle/"
(cd "$bundle"; sha256sum images.tar compose.yaml examples/*/* host/* wheels/* > SHA256SUMS)
tar -C "$stage" -czf release/python-runner-panel-linux-amd64.tar.gz.tmp python-runner-panel
mv release/python-runner-panel-linux-amd64.tar.gz{.tmp,}
(cd release; sha256sum python-runner-panel-linux-amd64.tar.gz > SHA256SUMS)
