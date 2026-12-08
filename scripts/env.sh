#!/usr/bin/env bash
# Shared trusted local configuration. Callers set ROOT before sourcing.
if [[ -f "$ROOT/.env" ]]; then set -a; source "$ROOT/.env"; set +a; fi
