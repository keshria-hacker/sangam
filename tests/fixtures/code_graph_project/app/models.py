"""Data models."""


class Record:
    """A stored record."""

    def __init__(self, name):
        self.name = name

    def label(self):
        return f"record:{self.name}"
