"""Deferred stylesheet shared by frontend regression checks."""
from pathlib import Path

SURFACES = (Path(__file__).resolve().parents[1] / "mainfiles/frontend/css/surfaces.css").read_text(encoding="utf-8")
