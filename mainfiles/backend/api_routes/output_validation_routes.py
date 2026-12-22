"""
api_routes/output_validation_routes.py — arbitrary output-schema validation (SG-0475, D-VC-5).

The user-facing path for the general validator in
``backend/output_validation.py``: the caller supplies an output and an
arbitrary JSON Schema, and gets a deterministic validation result.
The schema is validated first — an invalid schema is a 422 with the
exact schema errors, never silently validated against. The chat
route's built-in requested shapes (SG-0348) do not accept arbitrary
schemas; this endpoint is the general case, and the repair endpoint
(``POST /api/chat/repair-structured-output``) uses the same validator
when a caller supplies a ``json_schema``.
"""
from __future__ import annotations

from fastapi import Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from ..auth import get_current_user
from ..output_validation import extract_json_text, validate_output, validate_schema
from .common import router


class OutputValidateIn(BaseModel):
    # ``json_schema`` with alias ``schema``: the API field name is
    # unchanged, but a field literally named ``schema`` shadows
    # ``BaseModel.schema`` and warned on every startup.
    model_config = ConfigDict(populate_by_name=True)

    output: str = Field(min_length=1, max_length=100_000)
    json_schema: dict = Field(
        alias="schema",
        description="JSON Schema (subset, see backend/output_validation.py)")


@router.post("/output/validate")
async def validate_output_endpoint(
    payload: OutputValidateIn,
    user=Depends(get_current_user),
):
    """Validate ``output`` against an arbitrary JSON Schema (SG-0475)."""
    schema_check = validate_schema(payload.json_schema)
    if not schema_check["valid"]:
        raise HTTPException(status_code=422, detail={
            "schema_errors": schema_check["errors"],
        })
    candidate, error = extract_json_text(payload.output)
    if candidate is None:
        return {
            "valid": False,
            "errors": [{"path": "", "message": f"output is not valid JSON: {error}"}],
            "schema_valid": True,
        }
    import json as _json

    result = validate_output(_json.loads(candidate), payload.json_schema)
    return {
        "valid": result["valid"],
        "errors": result["errors"],
        "schema_valid": True,
    }
