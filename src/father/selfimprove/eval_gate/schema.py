"""Golden-set schema validation."""

from __future__ import annotations

import jsonschema

__all__ = [
    "GOLDEN_SET_SCHEMA",
    "_validate_golden_set",
]


GOLDEN_SET_SCHEMA = {
    "type": "object",
    "required": ["name", "template", "intent", "cases"],
    "properties": {
        "name": {"type": "string", "minLength": 1},
        "template": {"type": "string", "minLength": 1},
        "intent": {"type": "string", "minLength": 1},
        "cases": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "required": ["input", "expected_intent", "expected_quality"],
                "properties": {
                    "input": {"type": "string", "minLength": 1},
                    "expected_intent": {"type": "string", "minLength": 1},
                    "expected_quality": {"type": "string", "minLength": 1},
                },
                "additionalProperties": False,
            },
        },
    },
    "additionalProperties": False,
}


def _validate_golden_set(data: dict) -> None:
    """Validate golden set against schema. Raises jsonschema.ValidationError on failure."""
    jsonschema.validate(instance=data, schema=GOLDEN_SET_SCHEMA)
