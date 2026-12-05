"""Tests for the core helpers."""

from app.core import compute, helper


def test_compute():
    assert compute(1) == 2


def test_helper():
    assert helper() == 1
