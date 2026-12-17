from datetime import date
from decimal import Decimal
from urllib.parse import quote

from fastapi import Response
from sqlalchemy import inspect

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def to_dict(obj, exclude: set[str] = frozenset(), **extra) -> dict:
    if obj is None:
        return None
    d = {c.key: getattr(obj, c.key) for c in inspect(obj).mapper.column_attrs if c.key not in exclude}
    d.update(extra)
    return d


def xlsx_response(content: bytes, filename: str) -> Response:
    return Response(content, media_type=XLSX,
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"})


def parse_date(v, default: date | None = None) -> date | None:
    if not v:
        return default
    if isinstance(v, date):
        return v
    return date.fromisoformat(v)
