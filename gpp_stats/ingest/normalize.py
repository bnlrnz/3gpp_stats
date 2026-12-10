"""Raw snapshot -> canonical rows. Offline and idempotent."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path

from .. import config
from ..db import connect
from ..resolve.entities import normalize_name
from ..resolve.ownership import RESOLVERS, canonical_country, legacy_map

_ROLE_MAP = {
    "delegate": "delegate",
    "staff": "staff",
    "chair": "chair",
    "vice chair": "vice_chair",
    "subgroup chair": "subgroup_chair",
    "secretary": "secretary",
}

_DATE_RE = re.compile(r"/Date\((-?\d+)([+-]\d{4})?\)/")


def parse_dotnet_date(value: str | None) -> str | None:
    if not value:
        return None
    match = _DATE_RE.match(value)
    if not match:
        return value
    ms = int(match.group(1))
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).isoformat()


def group_code(tb: str | None) -> str:
    if not tb:
        return "OTHER"
    code = tb.replace("3GPP", "").replace(" ", "").strip()
    return code or "OTHER"


def role_class(role: str | None) -> str:
    return _ROLE_MAP.get((role or "").strip().lower(), "other")


def meeting_class(meeting_type: str | None, online: bool) -> str:
    if online:
        return "e_meeting"
    if meeting_type == "AH":
        return "ad_hoc"
    if meeting_type == "WS":
        return "working_group"
    if meeting_type == "OR":
        return "plenary"
    return "working_group"


def meeting_weight(meeting_type: str | None, online: bool) -> float:
    weights = config.meeting_weights()
    if meeting_type == "AH" or online:
        # Both ad-hoc and online count half; when both apply, still half.
        return min(weights.get("ad_hoc", 0.5), weights.get("e_meeting", 0.5))
    return weights.get(meeting_class(meeting_type, online), 1.0)


def _load_json(path: Path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _raw_files(raw_dir: Path) -> tuple[Path, list[tuple[int, Path]]]:
    meetings = raw_dir / "meetings.json"
    parts = []
    for path in raw_dir.glob("part_*.json"):
        match = re.fullmatch(r"part_(\d+)\.json", path.name)
        if match:
            parts.append((int(match.group(1)), path))
    return meetings, sorted(parts)


def run(raw_dir: str | Path | None = None, db_path: str | Path | None = None,
        results_per_page: int = 1000) -> dict:
    raw_dir = Path(raw_dir) if raw_dir else config.DEFAULT_RAW_DIR
    meetings_path, part_files = _raw_files(raw_dir)
    meetings = {m["Id"]: m for m in _load_json(meetings_path)}

    con = connect(db_path)
    cur = con.cursor()
    for table in ("attendance", "org_ownership", "org_alias", "org", "person", "meeting"):
        cur.execute(f"DELETE FROM {table}")

    alias_to_org: dict[str, int] = {}
    org_registration: dict[int, str | None] = {}
    statuses: dict[int, int] = {}  # org_id -> 1 if any ATIS/3GPP member status
    person_names: dict[int, str] = {}
    person_dates: dict[int, list[str]] = {}

    def org_id(short_name: str, country: str | None, statuses_in: list | None = None) -> int:
        key = short_name
        if key in alias_to_org:
            return alias_to_org[key]
        oid = len(alias_to_org) + 1
        alias_to_org[key] = oid
        cur.execute(
            "INSERT INTO org(org_id, canonical_name, kind) VALUES (?,?,?)",
            (oid, short_name, "unknown"),
        )
        cur.execute(
            "INSERT INTO org_alias(alias_id, raw_name_norm, org_id, seen_count, source) "
            "VALUES (?,?,?,0,'portal')",
            (oid, normalize_name(short_name), oid),
        )
        org_registration[oid] = country
        if statuses_in:
            statuses[oid] = 1 if any(s.get("Code") == "3GPPMEMBER" for s in statuses_in) else 0
        return oid

    stats = {"meetings": 0, "attendance": 0, "truncated": 0}

    for meeting_id, path in part_files:
        meeting = meetings.get(meeting_id)
        if not meeting:
            continue
        participants = _load_json(path)
        online = str(meeting.get("Location", "")).strip().lower() == "online"
        gc = group_code(meeting.get("TB"))
        cancelled = 1 if meeting.get("Status") == "Cancelled" else 0
        truncated = 1 if len(participants) >= results_per_page else 0
        stats["truncated"] += truncated

        cur.execute(
            "INSERT OR REPLACE INTO meeting(meeting_id, tb_id, tb, group_code, type, "
            "title, short_title, start_date, end_date, location, online, doc_count, "
            "cancelled, truncated, f2f_reported, weight) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                meeting_id,
                meeting.get("TBId"),
                meeting.get("TB"),
                gc,
                meeting.get("Type"),
                meeting.get("Title"),
                meeting.get("ShortTitle"),
                meeting.get("StartDate"),
                meeting.get("EndDate"),
                meeting.get("Location"),
                1 if online else 0,
                meeting.get("DocCount"),
                cancelled,
                truncated,
                meeting.get("Attendeesf2f"),
                meeting_weight(meeting.get("Type"), online),
            ),
        )
        stats["meetings"] += 1
        start_date = meeting.get("StartDate") or ""

        for delegate in participants:
            hiring = delegate.get("HiringOrganisation") or {}
            representing = delegate.get("RepresentingOrganisation") or {}
            short_name = hiring.get("ShortName") or hiring.get("Name") or "UNKNOWN"
            country = (hiring.get("Country") or {}).get("Name")
            oid = org_id(short_name, country, hiring.get("Statuses"))

            rep_name = representing.get("ShortName") or representing.get("Name") or short_name
            rid = org_id(rep_name, (representing.get("Country") or {}).get("Name"),
                         representing.get("Statuses"))

            person_id = delegate.get("PersonId") or delegate.get("ParticipantId")
            first = (delegate.get("Firstname") or "").strip()
            last = (delegate.get("Lastname") or "").strip()
            if person_id not in person_names and (first or last):
                person_names[person_id] = f"{first} {last}".strip()
            person_dates.setdefault(person_id, []).append(start_date)

            role = (delegate.get("Role") or {}).get("Name")
            # A meeting whose location is Online cannot have physical
            # attendance. Some snapshots still carry PresenceType=2 there, which
            # produced fake f2f spikes (e.g. one attendee = 100% of 2021-Q1).
            presence_type = 1 if online else delegate.get("PresenceType")
            cur.execute(
                "INSERT OR REPLACE INTO attendance(participant_id, person_id, meeting_id, "
                "hiring_org_id, representing_org_id, role_raw, role_class, presence_type, "
                "presence_confirmed, registered_at, confirmed_at, registration_country, "
                "legacy_owner_country, resolution_version) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    delegate.get("ParticipantId"),
                    person_id,
                    meeting_id,
                    oid,
                    rid,
                    role,
                    role_class(role),
                    presence_type,
                    1 if delegate.get("PresenceStatus") else 0,
                    parse_dotnet_date(delegate.get("RegistrationDate")),
                    parse_dotnet_date(delegate.get("LastPresenceConfirmationDate")),
                    canonical_country(country),
                    canonical_country(legacy_map().get(short_name, country)),
                    max(RESOLVERS),
                ),
            )
            stats["attendance"] += 1

    for pid, dates in person_dates.items():
        dates = [d for d in dates if d]
        cur.execute(
            "INSERT OR REPLACE INTO person(person_id, display, first_seen, last_seen) "
            "VALUES (?,?,?,?)",
            (pid, person_names.get(pid), min(dates) if dates else None,
             max(dates) if dates else None),
        )

    now = datetime.now(tz=timezone.utc).isoformat()
    orgs = cur.execute("SELECT org_id, canonical_name FROM org").fetchall()
    for version, resolver in RESOLVERS.items():
        for row in orgs:
            res = resolver(row["canonical_name"], org_registration.get(row["org_id"]))
            cur.execute(
                "INSERT OR REPLACE INTO org_ownership(org_id, version, ultimate_org_id, "
                "registration_country, owner_country, worker_country, method, confidence, "
                "evidence_url, decided_at, decided_by) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (
                    row["org_id"], version, None, res.registration_country,
                    res.owner_country, None, res.method, res.confidence,
                    None, now, "ingest",
                ),
            )

    con.commit()
    con.close()
    return stats
