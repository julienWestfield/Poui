#!/bin/bash
# Builds the ISO on any Linux computer that has Docker. Needs about 40 GB free.
# Usage:  bash build-in-docker.sh
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
# --privileged lets the build mount the file systems it creates.
docker run --rm --privileged -v "$PWD:/src" -e BUNDLE_MODEL="${BUNDLE_MODEL:-}" \
  archlinux:latest bash /src/build.sh
echo "The ISO is in $PWD/out"
