"""JSON serijalizacija sa type-preserving encoder/decoder."""
from __future__ import annotations

import json
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID


class _TypePreservingEncoder(json.JSONEncoder):
    """JSON encoder koji čuva type informacije za datetime, UUID, Decimal, set, bytes."""

    def default(self, obj: Any) -> Any:
        if isinstance(obj, datetime):
            return {"__type__": "datetime", "value": obj.isoformat()}
        if isinstance(obj, date):
            return {"__type__": "date", "value": obj.isoformat()}
        if isinstance(obj, UUID):
            return {"__type__": "uuid", "value": str(obj)}
        if isinstance(obj, set):
            return {"__type__": "set", "value": list(obj)}
        if isinstance(obj, bytes):
            return {"__type__": "bytes", "value": obj.hex()}
        if isinstance(obj, Decimal):
            return {"__type__": "decimal", "value": str(obj)}
        return super().default(obj)


def _decode_types(obj: Any) -> Any:
    """Rekurzivno dekodira type markere nazad u Python tipove."""
    if isinstance(obj, dict):
        if "__type__" in obj:
            t = obj["__type__"]
            v = obj["value"]
            if t == "datetime":
                return datetime.fromisoformat(v)
            if t == "date":
                return date.fromisoformat(v)
            if t == "uuid":
                return UUID(v)
            if t == "decimal":
                return Decimal(v)
            if t == "set":
                return set(v)
            if t == "bytes":
                return bytes.fromhex(v)
            if t == "datetime_utc":
                return datetime.fromisoformat(v.replace("Z", "+00:00"))
        return {k: _decode_types(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_decode_types(v) for v in obj]
    return obj


def json_dumps(data: Any) -> bytes:
    """Serijalizuje Python objekat u UTF-8 JSON bytes."""
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"), cls=_TypePreservingEncoder).encode("utf-8")


def json_loads(data: bytes) -> Any:
    """Deserijalizuje JSON bytes nazad u Python objekte sa type restoration."""
    try:
        return _decode_types(json.loads(data.decode("utf-8")))
    except (json.JSONDecodeError, UnicodeDecodeError):
        # Fallback za stari pickle podaci (transition period).
        # data.decode() baca UnicodeDecodeError za binarne podatke, ne samo JSONDecodeError.
        import pickle
        return pickle.loads(data)
