#!/bin/bash
# Quality checks for Sangam — run before commit
# Usage: ./scripts/quality.sh

set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_ROOT"

BACKEND="mainfiles/backend"
FRONTEND="mainfiles/frontend"

echo "🔍 Running quality checks..."

# ─── Backend ───────────────────────────────────────
echo ""
echo "▶ Backend: Ruff lint"
if command -v uv &> /dev/null; then
    uv run ruff check "$BACKEND" --output-format=github
    uv run ruff format --check "$BACKEND" --output-format=github
    uv run mypy "$BACKEND" --show-error-codes
    uv run bandit -r "$BACKEND" -ll --exit-on-error
else
    python -m ruff check "$BACKEND" --output-format=github
    python -m ruff format --check "$BACKEND" --output-format=github
    python -m mypy "$BACKEND" --show-error-codes
    python -m bandit -r "$BACKEND" -ll --exit-on-error
fi

# ─── Frontend ─────────────────────────────────────
echo ""
echo "▶ Frontend: syntax checks"
find "$FRONTEND/js" -name "*.js" -print0 | xargs -0 -n1 node --check

# ─── Tests ───────────────────────────────────────────
echo ""
echo "▶ Frontend tests: anatomy gate (P3-47 — 3-part names + AAA for new tests)"
python scripts/check_test_anatomy.py

echo ""
echo "▶ Mutation sample (P3-47 — report-only in v1, advisory, not blocking)"
if python scripts/mutation_sample.py; then
  echo "Mutation sample: 100% caught"
else
  echo "⚠ Mutation sample: score below 100% (advisory only in v1 — see D-P47-2)"
fi

echo ""
echo "▶ Tests: Ruff lint (must be zero — FIN-7)"
if command -v uv &> /dev/null; then
    uv run ruff check tests/ --output-format=github
else
    python -m ruff check tests/ --output-format=github
fi

echo ""
echo "▶ Backend tests"
# Clear the proxy env vars that poison httpx at collection: NO_PROXY carries
# bracketed IPv6 literals ([::1]) and httpx raises
# `InvalidURL: Invalid port: ':1]'` — 84 collection errors with them set,
# clean collection without (D-STAB14-3; same precedent as run_smoke.sh).
# P4-B2 (P2-8): plain `pytest tests/ -q` fails at collection in this
# environment — the isolated runner is the working path (and was already
# the release-verification path: snapshot + audit hook + scratch DB).
# It runs the full suite in the snapshot; use --cached-embeddings so
# the run does not re-download the embedding model.
for v in HTTP_PROXY HTTPS_PROXY http_proxy https_proxy ALL_PROXY all_proxy NO_PROXY no_proxy; do
  unset "$v" 2>/dev/null || true
done
python scripts/run_isolated_tests.py --cached-embeddings -- tests/ -q

echo ""
echo "✅ All quality checks passed!"
