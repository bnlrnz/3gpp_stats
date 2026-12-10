"""Fetch the meeting list.

Paginates, because a multi-year range exceeds the portal's page size, and merges
into the existing ``meetings.json`` instead of overwriting it, so extending the
range backwards never drops meetings that were already fetched.
"""

from __future__ import annotations

import json
from pathlib import Path

from .. import config
from .client import URL_MEETINGS, Client

PAGE = 1000
MAX_PAGES = 100

DEFAULT_START = "2024-01-01 00:00:00"
DEFAULT_END = "2026-09-01 00:00:00"


def _datetime(value: str) -> str:
    """The portal expects 'YYYY-MM-DD HH:MM:SS'; a bare date is ignored."""
    value = value.strip()
    return value if len(value) > 10 else f"{value} 00:00:00"


def _body(start: str, end: str, row: int) -> dict:
    return {
        "getMeetingsInput": {
            "StartRow": row,
            "ResultsPerPage": PAGE,
            "SortBy": "Date",
            "SortAscending": "false",
            "StartDate": start,
            "EndDate": end,
            "Tbs": [369],
            "IncludeChildTbs": "true",
            "IncludeNonTBMeetings": "false",
            "Reference": "",
            "Registered": "false",
        }
    }


def fetch(client: Client, raw_dir: str | Path | None = None,
          start: str = DEFAULT_START, end: str = DEFAULT_END,
          refresh: bool = False) -> Path:
    raw_dir = Path(raw_dir) if raw_dir else config.DEFAULT_RAW_DIR
    raw_dir.mkdir(parents=True, exist_ok=True)
    out = raw_dir / "meetings.json"

    fetched: list[dict] = []
    start, end = _datetime(start), _datetime(end)
    for page in range(MAX_PAGES):
        chunk = client.post(URL_MEETINGS, _body(start, end, page * PAGE))
        fetched.extend(chunk)
        if len(chunk) < PAGE:
            break

    existing: list[dict] = []
    if out.exists() and not refresh:
        existing = json.loads(out.read_text(encoding="utf-8"))

    merged = {m["Id"]: m for m in existing}
    for meeting in fetched:
        merged[meeting["Id"]] = meeting
    ordered = sorted(merged.values(), key=lambda m: m.get("StartDate") or "",
                     reverse=True)
    out.write_text(json.dumps(ordered), encoding="utf-8")
    return out
