"""Contribution analytics: TDoc documents joined to companies/countries.

This is the bridge between the SA3 contribution tool (Excel TDoc lists) and
the attendance tool (SQLite DB). Documents are exploded into one record per
resolved *company* part of the Source cell (``resolve.source_bridge``):

- co-authored documents split their weight 1/n over the company parts;
- institutions/SDOs and functional roles (chair, MCC, SA WG3 Chair, ...)
  are excluded from company/country statistics;
- unresolved companies keep ``country=None`` and are reported separately,
  never guessed.

Attendance-side numbers (delegates per company/country/meeting) come from
the same SQLite DB the attendance tool uses, matched to SA3 registry
meetings by meeting number in the portal title (``...SA3#129``).
"""

from __future__ import annotations

import re
import sqlite3
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from .. import config
from ..resolve.source_bridge import company_key, resolve_sources

POSITIVE = ("approved", "agreed", "merged", "endorsed")
TECHNICAL_TYPES = {"pcr", "cr", "draftcr", "draft tr", "draft ts", "ts or tr cover"}

# Portal meeting location -> country, for the host-effect chart. Only cities
# hosting SA3 meetings in the registry range are listed; unknown/online
# locations return None and are excluded (counted in the sidecar).
LOCATION_COUNTRY = {
    "Athens": "Greece", "Athen": "Greece", "Berlin": "Germany",
    "Bratislava": "Slovakia", "Dalian": "China", "Wuhan": "China",
    "Chongqing": "China", "Chennai": "India", "Hyderabad": "India",
    "New Delhi": "India", "Goa": "India", "India": "India", "China": "China",
    "Dallas": "United States", "Orlando": "United States",
    "Chicago": "United States", "Washington": "United States",
    "Washington DC": "United States", "Jeju": "Korea (Republic of)",
    "Busan": "Korea (Republic of)", "Fukuoka": "Japan", "Sapporo": "Japan",
    "Goteborg": "Sweden", "Gothenburg": "Sweden",
    "Gothenburg Metropolitan Area": "Sweden", "Stor-Göteborg": "Sweden",
    "Stockholm": "Sweden", "Prague": "Czechia", "Toulouse": "France",
    "Sophia-Antipolis": "France", "Maastricht": "Netherlands",
    "Amsterdam": "Netherlands", "Florence": "Italy", "Lecce": "Italy",
    "Malta": "Malta", "Saint Paul's Bay": "Malta",
    "Saint Julian's": "Malta", "Calgary": "Canada", "Singapore": "Singapore",
    "Sydney": "Australia", "Kochi": "India", "Dali": "China",
    "Harbin": "China", "Ljubljana": "Slovenia", "Belgrade": "Serbia",
    "Wroclaw": "Poland", "Dubrovnik": "Croatia", "Sevilla": "Spain",
    "Tenerife - Santa Cruz": "Spain",
}

# US city names that appear in older portal data.
for _city in ("Albuquerque", "Basking Ridge (NJ)", "Kansas City",
              "La Jolla", "La Jolla (California)", "Las Vegas",
              "Newport Beach", "Newport Beach, California", "Reno, Nevada",
              "San Diego", "San Francisco", "San Jose del Cabo",
              "Spokane", "West Palm Beach", "West Palm Beach, Florida",
              "San Antonio"):
    LOCATION_COUNTRY[_city] = "United States"


def location_country(location: str | None) -> str | None:
    if not location:
        return None
    return LOCATION_COUNTRY.get(location.strip())


def _outcome(status: str) -> str:
    s = (status or "").lower()
    if "revised" in s:
        return "revised"
    if any(p in s for p in POSITIVE):
        return "positive"
    if any(n in s for n in ("withdrawn", "not pursued")):
        return "negative"
    return "pending"


def _norm_spec(spec) -> str:
    s = "" if pd.isna(spec) else str(spec).strip()
    if re.match(r"^\d\d\.\d\d$", s):
        s += "0"
    return s


def _is_adhoc_file(name: str) -> bool:
    return "adhoc" in name.lower() or "ad hoc" in name.lower()


@dataclass(frozen=True)
class MeetingMeta:
    label: str
    date: str | None
    number: int | None
    adhoc: bool
    file: str


@dataclass
class ContributionData:
    """Exploded (per company-part) document records plus meeting metadata."""

    parts: list[dict] = field(default_factory=list)      # one row per company part
    meetings: list[MeetingMeta] = field(default_factory=list)
    docs_total: int = 0
    docs_clean: int = 0
    parts_institution: int = 0
    parts_unresolved_country: int = 0


def _text(v) -> str:
    return "" if pd.isna(v) else str(v)


def load_contributions(data_dir: str | Path = ".",
                       registry: str | Path | None = None,
                       con: sqlite3.Connection | None = None) -> ContributionData:
    """Read the SA3 Excel registry and explode Source cells via the bridge."""
    from gppstats.meetings import load_meetings, read_registry

    data_dir = Path(data_dir)
    reg_path = Path(registry) if registry else None
    entries = read_registry(data_dir, reg_path)
    load_meetings(entries, data_dir, quiet=True)

    data = ContributionData()
    doc_id = 0
    for meeting in entries:
        data.meetings.append(MeetingMeta(
            label=meeting.label, date=meeting.date, number=meeting.number,
            adhoc=_is_adhoc_file(meeting.file), file=meeting.file))
        meta = data.meetings[-1]
        df = meeting.df
        for _, row in df.iterrows():
            doc_id += 1
            status = _text(row.get("TDoc Status"))
            clean = "revised" not in status.lower()
            data.docs_total += 1
            if clean:
                data.docs_clean += 1
            infos = resolve_sources(_text(row.get("Source")))
            companies = [i for i in infos if i.kind == "company"]
            data.parts_institution += len(infos) - len(companies)
            if not companies:
                continue
            weight = 1.0 / len(companies)
            wis = [w.strip() for w in _text(row.get("Related WIs")).split(",") if w.strip()
                   and str(w).strip().lower() != "nan"]
            for info in companies:
                if info.country is None:
                    data.parts_unresolved_country += 1
                data.parts.append({
                    "doc_id": doc_id,
                    "meeting": meta.label,
                    "number": meta.number,
                    "date": meta.date,
                    "adhoc": meta.adhoc,
                    "company": info.canonical,
                    "company_key": company_key(info.canonical),
                    "country": info.country,
                    "weight": weight,
                    "clean": clean,
                    "outcome": _outcome(status),
                    "status": status,
                    "type": _text(row.get("Type")),
                    "spec": _norm_spec(row.get("Spec")),
                    "wis": wis,
                    "scas": any("SCAS" in w.upper() for w in wis),
                    "contact": _text(row.get("Contact")),
                    "contact_id": row.get("Contact ID"),
                })
    return data


# --------------------------------------------------------------------------
# Attendance matching
# --------------------------------------------------------------------------

def match_attendance_meetings(con: sqlite3.Connection,
                              meetings: list[MeetingMeta]) -> dict[str, dict]:
    """Map registry label -> attendance meeting row (SA3, by meeting number)."""
    rows = [dict(r) for r in con.execute(
        "SELECT meeting_id, title, short_title, start_date, location, online,"
        " type, doc_count FROM meeting WHERE group_code='SA3' AND cancelled=0")]
    by_number: dict[int, list[dict]] = defaultdict(list)
    for r in rows:
        m = re.search(r"SA3#(\d+)", r["title"] or r["short_title"] or "")
        if m:
            by_number[int(m.group(1))].append(r)

    out: dict[str, dict] = {}
    for meta in meetings:
        if meta.number is None:
            continue
        cands = by_number.get(meta.number, [])
        if not cands:
            continue
        if meta.adhoc:
            pool = [c for c in cands if c["type"] == "AH"] or cands
        else:
            pool = [c for c in cands if c["type"] == "OR"] or cands
        # closest start date to the registry date, then most documents
        def key(r):
            days = abs((pd.Timestamp(r["start_date"][:10]) -
                        pd.Timestamp(meta.date or r["start_date"][:10])).days)
            return (days, -(r["doc_count"] or 0))
        out[meta.label] = min(pool, key=key)
    return out


def _attendance_sql(con, presence_sql: str, group_col: str):
    return con.execute(f"""
        SELECT m.meeting_id, m.title, {group_col} AS grp, COUNT(*) AS n,
               COUNT(DISTINCT a.person_id) AS people
        FROM attendance a
        JOIN meeting m ON m.meeting_id = a.meeting_id
        JOIN org_ownership o ON o.org_id = a.hiring_org_id AND o.version = 1
        WHERE m.cancelled = 0 AND m.group_code = 'SA3' {presence_sql}
        GROUP BY m.meeting_id, grp
    """).fetchall()


def attendance_tables(con: sqlite3.Connection, matched: dict[str, dict],
                      presence: str = "confirmed_f2f") -> dict:
    """Per matched SA3 meeting: delegates by country and by company key.

    Returns dict with keys by_meeting_country, by_meeting_company,
    meeting_meta (label -> {location, online, type, ...}).
    Presence filters mirror analytics.aggregates._PRESENCE_SQL.
    """
    from .aggregates import _PRESENCE_SQL

    frag = _PRESENCE_SQL.get(presence)
    presence_sql = f"AND {frag}" if frag else ""
    id_to_label = {v["meeting_id"]: k for k, v in matched.items()}

    by_country: dict[str, Counter] = defaultdict(Counter)
    people_country: dict[str, Counter] = defaultdict(Counter)
    for r in _attendance_sql(con, presence_sql, "o.owner_country"):
        label = id_to_label.get(r["meeting_id"])
        if label is None:
            continue
        country = r["grp"] or "(unresolved)"
        by_country[label][config.display_name(country)] += r["n"]
        people_country[label][config.display_name(country)] += r["people"]

    # company-level: hiring org -> bridge company_key
    org_rows = con.execute("""
        SELECT a.hiring_org_id, o.canonical_name AS org,
               COALESCE(oo.owner_country, '(unresolved)') AS country,
               COUNT(*) AS n, COUNT(DISTINCT a.person_id) AS people, m.meeting_id
        FROM attendance a JOIN meeting m ON m.meeting_id = a.meeting_id
        JOIN org o ON o.org_id = a.hiring_org_id
        JOIN org_ownership oo ON oo.org_id = o.org_id AND oo.version = 1
        WHERE m.cancelled = 0 AND m.group_code = 'SA3' """ +
        (f"AND {frag}" if frag else "") + """
        GROUP BY a.meeting_id, a.hiring_org_id
    """).fetchall()
    by_company: dict[str, Counter] = defaultdict(Counter)
    company_country: dict[str, str] = {}
    company_people: dict[str, Counter] = defaultdict(Counter)
    for r in org_rows:
        label = id_to_label.get(r["meeting_id"])
        if label is None:
            continue
        key = company_key(r["org"])
        by_company[label][key] += r["n"]
        company_people[label][key] += r["people"]
        company_country.setdefault(key, config.display_name(r["country"]))

    return {
        "by_meeting_country": dict(by_country),
        "by_meeting_people_country": dict(people_country),
        "by_meeting_company": dict(by_company),
        "by_meeting_company_people": dict(company_people),
        "company_country": company_country,
        "matched": matched,
    }


# --------------------------------------------------------------------------
# Aggregations (pure functions over ContributionData.parts)
# --------------------------------------------------------------------------

def _select(parts, clean_only=True, technical_only=False, meeting_labels=None):
    out = []
    for p in parts:
        if clean_only and not p["clean"]:
            continue
        if technical_only and p["type"].strip().lower() not in TECHNICAL_TYPES:
            continue
        if meeting_labels is not None and p["meeting"] not in meeting_labels:
            continue
        out.append(p)
    return out


def totals(parts, by: str, clean_only=True, technical_only=False,
           meeting_labels=None) -> list[dict]:
    """Weighted totals grouped by 'country' or 'company_key'/'company'."""
    sel = _select(parts, clean_only, technical_only, meeting_labels)
    agg: Counter = Counter()
    names: dict[str, str] = {}
    for p in sel:
        if by == "country":
            if p["country"] is None:
                continue
            agg[p["country"]] += p["weight"]
            names[p["country"]] = p["country"]
        elif by == "company":
            agg[p["company_key"]] += p["weight"]
            names[p["company_key"]] = p["company"]
        else:
            raise ValueError(by)
    return [{"key": k, "name": names[k], "value": round(v, 3)}
            for k, v in sorted(agg.items(), key=lambda kv: -kv[1])]


def outcome_table(parts, by: str, top: int = 15) -> list[dict]:
    """Clean, technical-only docs: outcome buckets per country/company."""
    sel = _select(parts, clean_only=True, technical_only=True)
    buckets = ("positive", "pending", "negative")
    agg: dict[str, Counter] = defaultdict(Counter)
    names: dict[str, str] = {}
    for p in sel:
        if p["outcome"] not in buckets:
            continue
        if by == "country":
            if p["country"] is None:
                continue
            key = p["country"]
        else:
            key = p["company_key"]
        agg[key][p["outcome"]] += p["weight"]
        names[key] = p["country"] if by == "country" else p["company"]
    ranked = sorted(agg, key=lambda k: -sum(agg[k].values()))[:top]
    rows = []
    for k in ranked:
        total = sum(agg[k].values()) or 1.0
        row = {"key": k, "name": names[k], "total": round(total, 2)}
        for b in buckets:
            row[b] = round(100 * agg[k][b] / total, 1)
        rows.append(row)
    return rows


def concentration_series(parts, meetings: list[MeetingMeta],
                         attendance_by_meeting_country=None) -> list[dict]:
    """Per meeting: contribution HHI/top shares (country + company)."""
    rows = []
    for meta in meetings:
        sel = _select(parts, clean_only=True, meeting_labels={meta.label})
        def stats(key_fn):
            c: Counter = Counter()
            for p in sel:
                k = key_fn(p)
                if k is not None:
                    c[k] += p["weight"]
            total = sum(c.values())
            if not total:
                return None, None, None
            hhi = sum((v / total) ** 2 for v in c.values())
            top1 = max(c.values()) / total
            top5 = sum(sorted(c.values(), reverse=True)[:5]) / total
            return hhi, top1, top5
        ch, ct1, ct5 = stats(lambda p: p["country"])
        kh, kt1, kt5 = stats(lambda p: p["company_key"])
        att_hhi = None
        if attendance_by_meeting_country and meta.label in attendance_by_meeting_country:
            c = attendance_by_meeting_country[meta.label]
            tot = sum(c.values())
            if tot:
                att_hhi = sum((v / tot) ** 2 for v in c.values())
        rows.append({
            "meeting": meta.label, "date": meta.date,
            "country_hhi": round(ch, 4) if ch is not None else None,
            "country_top1": round(ct1, 3) if ct1 is not None else None,
            "country_top5": round(ct5, 3) if ct5 is not None else None,
            "company_hhi": round(kh, 4) if kh is not None else None,
            "company_top1": round(kt1, 3) if kt1 is not None else None,
            "company_top5": round(kt5, 3) if kt5 is not None else None,
            "attendance_country_hhi": round(att_hhi, 4) if att_hhi is not None else None,
            "docs": round(sum(p["weight"] for p in sel), 1),
        })
    return rows


def portfolio_table(parts, row_by: str, col: str, top_rows: int = 15,
                    top_cols: int = 15) -> tuple[list[dict], list[str], list[str]]:
    """Row/col weighted counts for heatmaps (spec or WI columns)."""
    sel = _select(parts, clean_only=True)
    cell: dict[tuple[str, str], Counter] = defaultdict(Counter)
    row_names: dict[str, str] = {}
    col_totals: Counter = Counter()
    for p in sel:
        if row_by == "country":
            if p["country"] is None:
                continue
            rk = p["country"]
        else:
            rk = p["company_key"]
        cols = [p["spec"]] if col == "spec" else list(p["wis"])
        cols = [c for c in cols if c]
        for c in cols:
            cell[rk][c] += p["weight"]
            col_totals[c] += p["weight"]
        row_names[rk] = p["country"] if row_by == "country" else p["company"]
    ranked_rows = sorted(cell, key=lambda k: -sum(cell[k].values()))[:top_rows]
    cols = [c for c, _ in col_totals.most_common(top_cols)]
    rows = []
    for rk in ranked_rows:
        total = sum(cell[rk].values()) or 1.0
        row = {"key": rk, "name": row_names[rk], "total": round(total, 1)}
        for c in cols:
            row[c] = round(100 * cell[rk][c] / total, 1)  # row-normalised %
        rows.append(row)
    return rows, cols, [r["key"] for r in rows]


def cooperation_pairs(data: ContributionData, by: str) -> list[dict]:
    """Co-authorship lift between countries/companies (clean docs only)."""
    from itertools import combinations

    docs: dict[int, list[dict]] = defaultdict(list)
    for p in data.parts:
        if p["clean"]:
            docs[p["doc_id"]].append(p)
    def keys_of(part):
        if by == "country":
            return part["country"]
        return part["company_key"]

    total_docs = 0
    presence: Counter = Counter()
    co: Counter = Counter()
    for plist in docs.values():
        keys = sorted({keys_of(p) for p in plist if keys_of(p) is not None})
        if len(keys) < 2:
            continue
        total_docs += 1
        for k in keys:
            presence[k] += 1
        for a, b in combinations(keys, 2):
            co[(a, b)] += 1
    rows = []
    for (a, b), c in co.items():
        lift = c * total_docs / (presence[a] * presence[b]) if presence[a] and presence[b] else 0.0
        rows.append({"a": a, "b": b, "docs": c, "lift": round(lift, 2),
                     "meetings_a": presence[a], "meetings_b": presence[b]})
    rows.sort(key=lambda r: -r["lift"])
    return rows


def host_effect(data: ContributionData, matched: dict[str, dict]) -> list[dict]:
    """Local (host-country) share of docs/delegates vs non-host baseline."""
    rows = []
    for meta in data.meetings:
        att = matched.get(meta.label)
        if not att:
            continue
        host = location_country(att.get("location"))
        sel = _select(data.parts, clean_only=True, meeting_labels={meta.label})
        total = sum(p["weight"] for p in sel)
        local = sum(p["weight"] for p in sel if host and p["country"] == host)
        rows.append({
            "meeting": meta.label, "date": meta.date,
            "location": att.get("location"), "host_country": host or "",
            "online": att.get("online"),
            "docs": round(total, 1),
            "local_docs": round(local, 1),
            "local_doc_share_pct": round(100 * local / total, 1) if total else None,
        })
    return rows
