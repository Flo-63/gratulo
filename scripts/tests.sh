#!/usr/bin/env bash
# Tests nach Stufen oder nach Änderung; Hilfe: scripts/tests.sh --help
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
exec uv run python scripts/testlauf.py "$@"
