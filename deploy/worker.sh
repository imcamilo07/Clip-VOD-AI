#!/usr/bin/env bash
set -euo pipefail
args=(--datos /var/lib/clipvod/biblioteca --autorizados /var/lib/clipvod/autorizados)
case "${DISCOVERY:-local}" in
  local) args+=(--solo-local) ;;
  kick) ;;
  *) echo 'DISCOVERY debe ser local o kick' >&2; exit 2 ;;
esac
if [[ "${1:-}" == monitor ]]; then args+=(--intervalo "${POLL_SECONDS:-300}"); fi
exec /opt/clipvod/venv/bin/python -u /opt/clipvod/kick.py "${args[@]}"
