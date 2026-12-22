"""P51B96-A: model-fit benchmark-note defect found re-auditing REQ-A #32.

Probed at base 94b454ebd: a stored benchmark of 0 tok/s (what
``run_benchmark`` returns for an empty provider response) — or any
non-positive / non-finite value — was reported to the user as
"exceeds the 10000 tok/s plausibility cap", which is false and
confusing. The estimate fallback itself was correct; only the
explanation was wrong.
"""
import math

import pytest

from backend.model_fit import USE_CASE_WEIGHTS, weighted_score

ENTRY = {"context": 8192}
FIT = {"quality_class": "good", "speed_class": "fast",
       "fits": True, "bottleneck": "none"}


def _score(measured):
    return weighted_score(ENTRY, FIT, USE_CASE_WEIGHTS["general"], 4096,
                          measured_tok_s=measured)


@pytest.mark.parametrize("measured", [0, 0.0, -5, math.nan, -math.inf])
def test_unusable_measurement_note_does_not_claim_cap_exceeded(measured):
    result = _score(measured)
    assert result["speed_source"] == "estimated"
    assert "exceeds" not in result["speed_note"]
    assert "not a usable measurement" in result["speed_note"]


def test_over_cap_measurement_note_still_names_the_cap():
    result = _score(20000)
    assert result["speed_source"] == "estimated"
    assert "exceeds the 10000 tok/s plausibility cap" in result["speed_note"]


def test_plausible_measurement_still_replaces_estimate():
    result = _score(50)
    assert result["speed_source"] == "measured"
    assert result["dimensions"]["speed"] == 0.5
    assert result["speed_note"] == ""
