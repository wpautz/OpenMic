#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
source "$ROOT/scripts/env.sh"
[[ "$(uname -s)" == Darwin && "$(uname -m)" == arm64 ]] || { echo 'Requires native Apple Silicon macOS.' >&2; exit 1; }
MODE="${1:---check}"
PYTHON="${OPENMIC_PYTHON:-python3}"
case "$MODE" in
--install)
    "$PYTHON" -c 'import platform,sys; assert platform.machine()=="arm64" and sys.version_info[:2]==(3,12), "Use native Python 3.12: OPENMIC_PYTHON=/path/to/python3.12"'
    "$PYTHON" -c 'import platform,shutil; assert int(platform.mac_ver()[0].split(".")[0])>=14, "macOS 14 or newer is required"; assert shutil.disk_usage(".").free >= 6*1024**3, "At least 6 GiB free disk space is required"'
    for tool in ffmpeg ffprobe; do command -v "$tool" >/dev/null || { echo 'Install media prerequisites: brew install ffmpeg' >&2; exit 1; }; done
    if [[ -d .venv && ! -f .venv/.openmic-macos ]]; then
        echo 'Existing .venv is not installer-managed; preserve it and select a clean checkout.' >&2; exit 1
    fi
    if [[ ! -d .venv ]]; then
        "$PYTHON" -m venv .venv
        touch .venv/.openmic-macos
    fi
    .venv/bin/python -c 'import platform,sys; assert platform.machine()=="arm64" and sys.version_info[:2]==(3,12)'
    .venv/bin/python -m pip install --require-hashes -r requirements-macos.lock.txt
    .venv/bin/python -m pip check
    if [[ ! -f .env ]]; then
        cat > .env <<'ENV'
OPENMIC_DEPLOYMENT_MODE=standalone
OPENMIC_DEVICE=mps
OPENMIC_SEPARATION_DEVICE=mps
OPENMIC_TRANSCRIPTION_DEVICE=cpu
OPENMIC_TRANSCRIPTION_COMPUTE_TYPE=int8
OPENMIC_JOB_TIMEOUT_SECONDS=7200
OPENMIC_GPU_PROVIDER=standalone
OPENMIC_PIPELINE=real
OPENMIC_HOST=127.0.0.1
OPENMIC_PORT=8000
OPENMIC_AUTH_REQUIRED=false
OPENMIC_DEV_ENABLED=true
ENV
    fi
    echo 'Installed. Next: bash scripts/install-macos.sh --download-models; bash scripts/run-dev.sh start'
    ;;
--download-models)
    exec .venv/bin/python -m app.preflight --download --verify-models
    ;;
--check)
    "$PYTHON" -c 'import platform,shutil; print("Host:", platform.platform(), platform.machine()); print("Free GiB:", round(shutil.disk_usage(".").free/1024**3,1))'
    [[ -x .venv/bin/python ]] || { echo 'Run: bash scripts/install-macos.sh --install' >&2; exit 1; }
    .venv/bin/python -m pip check
    exec .venv/bin/python -m app.preflight
    ;;
--verify)
    shift
    exec bash scripts/verify-macos.sh "$@"
    ;;
*) echo 'Usage: scripts/install-macos.sh --install | --check | --download-models | --verify --audio FILE' >&2; exit 2 ;;
esac
