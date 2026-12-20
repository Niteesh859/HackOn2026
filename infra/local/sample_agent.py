"""Explicit sample mode only. No SSM, audio downloads, or provider calls."""
import json
from pathlib import Path


def generate(*, recipeId, audioKey):
    """Every upload receives a fresh copy of the development recipe."""
    return json.loads(Path(__file__).with_name("sample-recipe.json").read_text(encoding="utf8"))
