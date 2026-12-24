"""Compact output: every useless character of a response costs tokens."""

import json
from typing import Any

from pydantic import BaseModel


def prune(value: Any) -> Any:
    """Drop null and empty values from dictionaries, recursively."""
    if isinstance(value, dict):
        pruned = {k: prune(v) for k, v in value.items()}
        return {k: v for k, v in pruned.items() if v not in (None, "", [], {})}
    if isinstance(value, list):
        return [prune(v) for v in value]
    return value


def _encode(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return prune(value.model_dump(mode="json", exclude_none=True))
    return str(value)


def to_json(value: Any) -> str:
    """Serialize without indentation nor \\uXXXX escapes."""
    return json.dumps(value, default=_encode, ensure_ascii=False, separators=(",", ":"))
