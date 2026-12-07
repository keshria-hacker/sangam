"""
Inaccessible model tracking - models that returned 404 during streaming.
"""

# Global set of model IDs (litellm format) confirmed inaccessible
_inaccessible_models: set[str] = set()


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


