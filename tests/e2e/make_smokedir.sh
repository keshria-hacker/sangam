#!/usr/bin/env bash
# Print a writable temp dir path to stdout for the Phase 8 smoke test.
# This lives in its own file because inline command substitution with a
# Windows powershell fallback was breaking bash -n / run_smoke.sh parsing.
set -euo pipefail
TMPDIR_WORK="$(mktemp -d /tmp/sangam-smoke-XXXXXX 2>/dev/null)" || true
if [ -z "${TMPDIR_WORK:-}" ] || [ ! -d "${TMPDIR_WORK:-}" ]; then
  TMPDIR_WORK="$(powershell -NoProfile -Command 'New-Item -ItemType Directory -Path (Join-Path $env:TEMP ("sangam-smoke-" + ([guid]::NewGuid().ToString().Substring(0,6))) ) -Force | Select-Object -ExpandProperty FullName' 2>/dev/null)" || true
fi
if [ -z "${TMPDIR_WORK:-}" ] || [ ! -d "${TMPDIR_WORK:-}" ]; then
  TMPDIR_WORK="$(mktemp -d "${HOME:-${USERPROFILE}}/AppData/Local/Temp/sangam-smoke-XXXXXX" 2>/dev/null)" || true
fi
if [ -z "${TMPDIR_WORK:-}" ] || [ ! -d "${TMPDIR_WORK:-}" ]; then
  echo "ERROR: could not create a writable temp dir for the smoke DB" >&2
  exit 2
fi
# sanity: make sure sqlite can actually create a file here
touch "${TMPDIR_WORK}/.writable" && rm -f "${TMPDIR_WORK}/.writable" || {
  echo "ERROR: temp dir exists but is not writable: ${TMPDIR_WORK}" >&2
  exit 2
}
echo "${TMPDIR_WORK}"
