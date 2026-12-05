"""Fixture project: a small Python package plus a JS app.

Used by tests/test_code_behaviour_cluster.py (SG-0248/0260/0262).
Deliberate fixture properties, pinned by tests:
- ``compute`` is the shared util: called from four files (core, services,
  main, tests) so impact analysis spans files.
- ``helper`` is defined TWICE (core + handlers) on purpose: the
  no-guessing rule must drop cross-file ``helper()`` calls as ambiguous
  while same-file ``compute -> helper`` still resolves EXTRACTED.
"""
