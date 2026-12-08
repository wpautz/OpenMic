#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
source "$ROOT/scripts/env.sh"
if [[ "$(uname -s)" == Darwin ]]; then
    exec bash "$ROOT/scripts/install-macos.sh" "${@:---check}"
fi
case "${1:---check}" in
 --check) .venv/bin/python -m pip check; .venv/bin/python -m app.preflight ;;
 --install) .venv/bin/python -m pip install --dry-run -r requirements-app.txt; .venv/bin/python -m pip install -r requirements-app.txt; .venv/bin/python -m pip check ;;
 --download-models) .venv/bin/python -m app.preflight --download ;;
 *) echo 'Usage: scripts/setup.sh --check | --install | --download-models' >&2; exit 2 ;;
esac
