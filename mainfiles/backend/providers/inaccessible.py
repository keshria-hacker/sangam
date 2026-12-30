"""
Inaccessible model tracking - models that returned 404 during streaming.
"""
from collections import OrderedDict

# Global set of model IDs (litellm format) confirmed inaccessible.
# FIX15-SPEED: bounded LRU — ids arrive from provider responses /
# user-configured model names, so an unbounded set grew one entry
# per distinct id for the life of the process. An evicted id is
# simply re-probed (and re-marked) on next use.
_MAX_INACCESSIBLE = 512


class _BoundedModelSet(OrderedDict):
    """OrderedDict with the set-shaped add/discard older callers
    (``llm.inaccessible_models.add(...)``) expect, capped LRU."""

    def add(self, litellm_id: str) -> None:
        self.pop(litellm_id, None)
        self[litellm_id] = None
        while len(self) > _MAX_INACCESSIBLE:
            self.popitem(last=False)

    def discard(self, litellm_id: str) -> None:
        self.pop(litellm_id, None)


_inaccessible_models = _BoundedModelSet()


def track_inaccessible(litellm_id: str) -> None:
    """Mark a model as inaccessible (returned 404/NotFound)."""
    _inaccessible_models.add(litellm_id)


def is_inaccessible(litellm_id: str) -> bool:
    """Check if a model is in the inaccessible set."""
    return litellm_id in _inaccessible_models


def clear_inaccessible() -> int:
    """Clear the inaccessible set and return count of removed models."""
    count = len(_inaccessible_models)
    _inaccessible_models.clear()
    return count
