# FIX22 backend (worker B, base 90cf86ae, phases stopped, no push/ZIP)

Probes (synthetic DB, mock provider): malformed-input fuzz across
all 1,367 OpenAPI routes (wrong types/nulls/blank/huge pagination
— clean except websearch below), everyday text-tool fuzz (206
actions x huge/zero/negative templates), money/date/convert
extremes, duplicate projects (allowed, by design), goal status,
habit windows, chat FTS syntax, budget/life raw Infinity/NaN
(clean), calendar windows at year 0001/9999 (clean; OverflowError
is already a plain 422 globally). 4 defect groups fixed:

1. **Everyday huge-number 500s** — interest at the allowed
   extremes (1e12 at 100% for 1200 months) overflowed Decimal
   quantize (`InvalidOperation`); 5,000-digit numbers in
   number_words/percent/ratio/roman hit Python's int-conversion
   limit; the numbers tool parsed `Decimal("nan")` then crashed
   comparing it; the JSON format tool crashed on a 5,000-digit
   integer. `_paise`/`_plain_number` now refuse plainly, the
   text-tool dispatch turns unworkable numbers into a plain
   refusal, numbers rejects non-finite tokens, JSON format
   keeps its {ok, error} contract.
2. **Unit convert** — Infinity/NaN in, or an overflowing result
   (1e308 km -> mm), reached JSON rendering and 500'd; -500 C
   converted to a negative Kelvin. Plain refusals; absolute
   zero itself (-273.15 C -> 0 K) still converts.
3. **Loan EMI rounding** — half-up could round the EMI below
   the monthly interest itself (1e12 at 100% for 600 months),
   so the shown balance grew to 2.8e19 instead of reaching
   zero while total_paid claimed the loan was paid. EMI now
   rounds up to the paisa; the normal 8884.88 EMI is unchanged
   and still_owed ends at exactly 0.
4. **Web search bounds** — an unbounded query (5,000 chars
   measured, straight upstream and into the in-flight cache
   key) and unbounded max_results. Plain 422s before any
   upstream call (q 500 max, max_results 1-20).

Tests: `tests/test_fix22_backend.py` (6 passed) plus fix21
backend, p18 everyday, p27 creative everyday, p8 life depth —
30 passed via `run_isolated_tests.py --cached-embeddings
--scratch-dir /dev/shm/sangam-f22be`.

Honest remaining: duplicate project names are allowed (no
evidence that is wrong); goal create ignores an unknown extra
`status` field (pydantic default, planned); websearch upstream
timeout still answers a plain 502 (truthful); voice engines
absent here. No zero-defect claim. Counts 729/4/0.
