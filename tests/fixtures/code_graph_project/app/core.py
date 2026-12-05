"""Core helpers for the fixture project."""


def helper():
    """Return the shared base value."""
    return 1


def compute(x):
    """Add the shared base value to x."""
    return helper() + x


class Engine:
    """Run computations."""

    def run(self, x):
        return compute(x)
