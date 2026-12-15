#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors
#
# Build the CLI as one self-contained file, mycelium-cli/dist/mycelium-<platform>,
# the binary a release attaches for installs without the desktop app.
#
# Usage: bash scripts/build-cli-binary.sh <platform>    (linux-x86_64, darwin-arm64)
#
# Run from anywhere, on the platform it builds for, with uv and Python 3.12.
# It generates the OpenAPI client from the committed openapi.json and builds
# its wheel, unless an earlier step on the same machine already built that wheel
# (the desktop app's staging does). The release sets the CLI's version in
# mycelium-cli/pyproject.toml before this runs.
#
# release.yml runs it for Linux; desktop.yml runs it for the Mac in the job
# that builds the Mac app.

set -euo pipefail

platform="${1:?usage: build-cli-binary.sh <platform>}"
repo="$(cd "$(dirname "$0")/.." && pwd)"

if ! compgen -G "$repo/mycelium-client/dist/*.whl" > /dev/null; then
  (
    cd "$repo"
    SPEC_FILE=openapi.json SKIP_FORMAT=1 bash scripts/gen-mycelium-client.sh
    cd mycelium-client && uv build --wheel
  )
fi

cd "$repo/mycelium-cli"
uv venv .venv --allow-existing
uv pip install --python .venv/bin/python -e . ../mycelium-client/dist/*.whl pyinstaller
.venv/bin/pyinstaller \
  --noconfirm \
  --onefile \
  --name mycelium \
  --collect-all mycelium \
  --collect-all pyfiglet \
  --collect-all keyring \
  --hidden-import mycelium_backend_client \
  -p src \
  src/mycelium/cli.py
mv dist/mycelium "dist/mycelium-$platform"
echo "built mycelium-cli/dist/mycelium-$platform"
