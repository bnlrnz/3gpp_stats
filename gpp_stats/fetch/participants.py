"""Fetch participant lists, paginating so large working groups are not truncated."""

from __future__ import annotations

import json
from pathlib import Path

from .. import config
from .client import URL_PARTICIPANTS, Client

PAGE = 1000
MAX_PAGES = 50
GROUP_MARKERS = ("RAN", "SA", "CT")


def wanted(meeting: dict, include_all: bool = False) -> bool:
    if include_all:
        return True
    if meeting.get("Status") == "Cancelled":
        return False
    title = meeting.get("ShortTitle", "")
    return any(marker in title for marker in GROUP_MARKERS)


def fetch(client: Client, raw_dir: str | Path | None = None,
          include_all: bool = False, refresh: bool = False) -> dict:
    raw_dir = Path(raw_dir) if raw_dir else config.DEFAULT_RAW_DIR
    meetings = json.loads((raw_dir / "meetings.json").read_text(encoding="utf-8"))
    stats = {"written": 0, "skipped": 0, "truncated": 0}

    for meeting in meetings:
        if not wanted(meeting, include_all):
            continue
        meeting_id = meeting["Id"]
        out = raw_dir / f"part_{meeting_id}.json"
        if out.exists() and not refresh:
            stats["skipped"] += 1
            continue

        rows: list = []
        for page in range(MAX_PAGES):
            body = {
                "getParticipantsInput": {
                    "MeetingId": str(meeting_id),
                    "ResultsPerPage": PAGE,
                    "StartRow": page * PAGE,
                    "PresenceType": "null",
                    "PresenceStatus": "null",
                    "Role": "null",
                }
            }
            chunk = client.post(URL_PARTICIPANTS, body)
            rows.extend(chunk)
            if len(chunk) < PAGE:
                break
        else:
            stats["truncated"] += 1

        out.write_text(json.dumps(rows), encoding="utf-8")
        stats["written"] += 1
    return stats
