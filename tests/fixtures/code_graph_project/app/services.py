"""Service layer: uses core helpers."""

from app.core import compute, helper


def serve():
    return compute(1)


def report():
    return helper()
