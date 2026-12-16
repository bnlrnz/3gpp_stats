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
from ..resolve.entities import base_name, normalize_name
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
    # Additional unambiguous host cities seen in all-groups portal data
    # (the SA3-only charts above never reach most of these).
    "Vancouver": "Canada", "Toronto": "Canada", "Montreal": "Canada",
    "Ottawa": "Canada", "Yokohama": "Japan", "Tokyo": "Japan",
    "Paris": "France", "London": "United Kingdom", "Madrid": "Spain",
    "Brussels": "Belgium", "Helsinki": "Finland", "Copenhagen": "Denmark",
    "Oslo": "Norway", "Zurich": "Switzerland", "Geneva": "Switzerland",
    "Taipei": "Taiwan", "Seoul": "Korea (Republic of)",
    "Beijing": "China", "Shanghai": "China", "Shenzhen": "China",
    "Melbourne": "Australia", "New York": "United States",
    "Los Angeles": "United States", "Austin": "United States",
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

    # Synthetic gov delegate entities: distinct people per meeting hired by
    # agencies folded into uk gov / us gov (same vocabulary as cooperation).
    org_group = _gov_org_labels(con)
    gov_people: dict[str, Counter] = {}
    if org_group:
        org_ids = list(org_group)
        placeholders = ",".join("?" * len(org_ids))
        gov_rows = con.execute(f"""
            SELECT DISTINCT a.meeting_id, a.person_id, a.hiring_org_id
            FROM attendance a JOIN meeting m ON m.meeting_id = a.meeting_id
            WHERE m.cancelled = 0 AND m.group_code = 'SA3' """ +
            (f"AND {frag} " if frag else "") + f"""
              AND a.hiring_org_id IN ({placeholders})""", org_ids).fetchall()
        gov_sets: dict[str, dict[str, set]] = defaultdict(lambda: defaultdict(set))
        for r in gov_rows:
            label = id_to_label.get(r["meeting_id"])
            if label is None:
                continue
            gov_sets[label][org_group[r["hiring_org_id"]]].add(r["person_id"])
        gov_people = {label: Counter({group: len(people) for group, people in groups.items()})
                      for label, groups in gov_sets.items()}

    return {
        "by_meeting_country": dict(by_country),
        "by_meeting_people_country": dict(people_country),
        "by_meeting_company": dict(by_company),
        "by_meeting_company_people": dict(company_people),
        "by_meeting_gov_people": gov_people,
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


def company_display_names(parts) -> dict[str, str]:
    """Stable display name per company key.

    Preference: a raw spelling whose normalised form equals the key
    (``Huawei`` for ``huawei``, ``OPPO`` for ``oppo``), else one whose
    ``base_name`` equals the key (``Qualcomm Incorporated`` variants
    resolved by key), else the shortest spelling. Ties by frequency,
    then alphabetically. Deterministic regardless of part order.
    """
    by_key: dict[str, Counter] = defaultdict(Counter)
    for p in parts:
        by_key[p["company_key"]][p["company"]] += 1
    out: dict[str, str] = {}
    for key, counter in by_key.items():
        exact = [r for r in counter if normalize_name(r) == key]
        based = [r for r in counter if base_name(r) == key]
        if exact or based:
            pool = exact or based
            out[key] = sorted(pool, key=lambda r: (-counter[r], len(r), r))[0]
        else:
            out[key] = sorted(counter, key=lambda r: (len(r), -counter[r], r))[0]
    return out


def totals(parts, by: str, clean_only=True, technical_only=False,
           meeting_labels=None) -> list[dict]:
    """Weighted totals grouped by 'country' or 'company_key'/'company'."""
    sel = _select(parts, clean_only, technical_only, meeting_labels)
    agg: Counter = Counter()
    names: dict[str, str] = {}
    display = company_display_names(sel) if by == "company" else {}
    for p in sel:
        if by == "country":
            if p["country"] is None:
                continue
            agg[p["country"]] += p["weight"]
            names[p["country"]] = p["country"]
        elif by == "company":
            agg[p["company_key"]] += p["weight"]
            names[p["company_key"]] = display.get(p["company_key"], p["company"])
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
    display = company_display_names(sel)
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
        names[key] = p["country"] if by == "country" else display.get(key, p["company"])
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
    display = company_display_names(sel)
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
        row_names[rk] = p["country"] if row_by == "country" else display.get(rk, p["company"])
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


# Agency company-keys folded into synthetic gov nodes for the company
# cooperation heatmap (mirrors the SA3 coop grouping vocabulary).
UK_GOV_KEYS = {"ncsc", "uk ncsc", "npl", "ntac", "uk ntac", "dsit"}
US_GOV_KEYS = {
    "nsa", "us nsa", "us national security agency",
    "u s national security agency", "us national", "u s",
    "nist", "fbi", "cisa", "cisa ecd",
}
_GOV_GROUP = {k: "uk gov" for k in UK_GOV_KEYS} | {k: "us gov" for k in US_GOV_KEYS}
# Display labels and home countries for the synthetic gov entities used as
# delegate overlays in the negative-host-effect heatmaps.
_GOV_LABELS = {"uk gov": "UK Gov", "us gov": "US Gov"}
_GOV_LABEL_ORDER = ("US Gov", "UK Gov")
_GOV_HOME = {"US Gov": "United States", "UK Gov": "United Kingdom"}


def _gov_org_labels(con: sqlite3.Connection) -> dict[int, str]:
    """Map attendance-DB org_id -> synthetic gov label for matched agencies."""
    out: dict[int, str] = {}
    for r in con.execute("SELECT org_id, canonical_name FROM org"):
        name = r["canonical_name"]
        if not name:
            continue
        group = _GOV_GROUP.get(company_key(name))
        if group:
            out[r["org_id"]] = _GOV_LABELS[group]
    return out


def cooperation_pairs(data: ContributionData, by: str,
                      group_gov: bool = False) -> list[dict]:
    """Co-authorship lift between countries/companies (clean docs only).

    With ``group_gov`` (company only), agency keys fold into synthetic
    ``uk gov`` / ``us gov`` nodes before presence/lift computation.
    """
    from itertools import combinations

    docs: dict[int, list[dict]] = defaultdict(list)
    for p in data.parts:
        if p["clean"]:
            docs[p["doc_id"]].append(p)
    def keys_of(part):
        if by == "country":
            return part["country"]
        key = part["company_key"]
        return _GOV_GROUP.get(key, key) if group_gov else key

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


def rework_table(parts, by: str = "company", min_clean: float = 10.0,
                 top: int = 25) -> list[dict]:
    """Revision intensity: revised weight per clean weight, per company/country.

    ``ratio = (total - clean) / clean`` over all documents (1/n split).
    Companies below ``min_clean`` clean weighted docs are excluded.
    """
    agg: dict[str, dict] = {}
    display = company_display_names(parts)
    for p in parts:
        if by == "country":
            if p["country"] is None:
                continue
            key = p["country"]
        else:
            key = p["company_key"]
        row = agg.setdefault(key, {"clean": 0.0, "total": 0.0,
                                   "country": p["country"]})
        row["total"] += p["weight"]
        if p["clean"]:
            row["clean"] += p["weight"]
    rows = []
    for key, r in agg.items():
        if r["clean"] < min_clean:
            continue
        rows.append({
            "key": key,
            "name": key if by == "country" else display.get(key, key),
            "country": r["country"] or "",
            "clean": round(r["clean"], 2),
            "revised": round(r["total"] - r["clean"], 2),
            "total": round(r["total"], 2),
            "ratio": round((r["total"] - r["clean"]) / r["clean"], 3) if r["clean"] else None,
        })
    rows.sort(key=lambda r: (-(r["ratio"] or 0), -r["clean"]))
    return rows[:top]


def lifecycle_series(parts, meetings: list[MeetingMeta],
                     min_docs: float = 5.0) -> list[dict]:
    """Per-meeting company entry/exit counts (clean docs only).

    Companies with less than ``min_docs`` total clean weighted docs are
    ignored entirely, so one-off Source strings do not count as
    entries/exits. ``departing`` = eligible companies whose last
    contribution meeting is this meeting.
    """
    totals_w: Counter = Counter()
    span: dict[str, list[int]] = {}
    order = {m.label: i for i, m in enumerate(meetings)}
    for p in parts:
        if not p["clean"] or p["meeting"] not in order:
            continue
        k = p["company_key"]
        totals_w[k] += p["weight"]
        i = order[p["meeting"]]
        if k in span:
            span[k][0] = min(span[k][0], i)
            span[k][1] = max(span[k][1], i)
        else:
            span[k] = [i, i]
    eligible = {k for k, w in totals_w.items() if w >= min_docs}
    rows = []
    for i, meta in enumerate(meetings):
        active = sum(1 for k in eligible if span[k][0] <= i <= span[k][1])
        # "active" here means within first..last span; also count present:
        present = {p["company_key"] for p in parts
                   if p["clean"] and p["meeting"] == meta.label} & eligible
        rows.append({
            "meeting": meta.label,
            "date": meta.date or "",
            "active_companies": len(present),
            "within_span": active,
            "new_companies": sum(1 for k in eligible if span[k][0] == i),
            "departing_companies": sum(1 for k in eligible if span[k][1] == i),
            "eligible_companies": len(eligible),
        })
    return rows


def cross_group_footprint(parts, con: sqlite3.Connection, top: int = 20,
                          presence: str = "confirmed_f2f") -> list[dict]:
    """SA3 contribution weight vs attendance in other 3GPP groups.

    For the top SA3-contributing companies (clean, 1/n): distinct other
    groups attended and distinct people present outside SA3, plus the
    SA3 people count for comparison. Presence basis follows A-H.
    """
    from .aggregates import _PRESENCE_SQL

    frag = _PRESENCE_SQL.get(presence)
    presence_sql = f"AND {frag}" if frag else ""
    display = company_display_names(parts)
    weights: Counter = Counter()
    countries: dict[str, str] = {}
    for p in parts:
        if p["clean"]:
            weights[p["company_key"]] += p["weight"]
            countries.setdefault(p["company_key"], p["country"] or "")
    org_ids: dict[str, list[int]] = defaultdict(list)
    for org_id, org in con.execute("SELECT org_id, canonical_name FROM org"):
        org_ids[company_key(org)].append(org_id)

    rows = []
    for key, w in weights.most_common():
        if len(rows) >= top:
            break
        ids = org_ids.get(key) or []
        if not ids:
            continue
        placeholders = ",".join("?" * len(ids))
        groups, people = con.execute(f"""
            SELECT COUNT(DISTINCT m.group_code), COUNT(DISTINCT a.person_id)
            FROM attendance a JOIN meeting m ON m.meeting_id = a.meeting_id
            WHERE a.hiring_org_id IN ({placeholders})
              AND m.group_code <> 'SA3' AND m.cancelled = 0 {presence_sql}""", ids).fetchone()
        _, sa3_people = con.execute(f"""
            SELECT COUNT(DISTINCT m.group_code), COUNT(DISTINCT a.person_id)
            FROM attendance a JOIN meeting m ON m.meeting_id = a.meeting_id
            WHERE a.hiring_org_id IN ({placeholders})
              AND m.group_code = 'SA3' AND m.cancelled = 0 {presence_sql}""", ids).fetchone()
        rows.append({
            "key": key,
            "name": display.get(key, key),
            "country": countries.get(key, ""),
            "sa3_weight": round(w, 1),
            "other_groups": groups or 0,
            "other_people": people or 0,
            "sa3_people": sa3_people or 0,
        })
    return rows


def host_effect(data: ContributionData, matched: dict[str, dict]) -> list[dict]:
    """Local (host-country) share of clean docs vs the country's own baseline.

    Besides the raw ``local_doc_share_pct``, each known-host row carries a
    baseline-normalised read: ``baseline_nonhost_share_pct`` is the host
    country's pooled clean-doc share in the nearest up-to-8 known-location
    meetings *not* hosted in that country (era-matched, so a country's
    long-term rise/fall does not masquerade as a home boost); ``excess_pp``
    is ``local - baseline`` in percentage points and ``lift_ratio`` the
    ratio. Fewer than 3 such meetings -> baseline/excess/lift are None and
    ``n_baseline_meetings`` says how many were available.
    """
    window_n, min_n = 8, 3
    totals_by_meeting: Counter = Counter()
    country_by_meeting: dict[str, Counter] = defaultdict(Counter)
    for p in _select(data.parts, clean_only=True):
        totals_by_meeting[p["meeting"]] += p["weight"]
        if p.get("country"):
            country_by_meeting[p["meeting"]][p["country"]] += p["weight"]

    rows = []
    for meta in data.meetings:
        att = matched.get(meta.label)
        if not att:
            continue
        host = location_country(att.get("location"))
        total = totals_by_meeting.get(meta.label, 0.0)
        local = country_by_meeting[meta.label][host] if host else 0.0
        share = 100 * local / total if total else None
        rows.append({
            "meeting": meta.label, "date": meta.date,
            "location": att.get("location"), "host_country": host or "",
            "online": att.get("online"),
            "docs": round(total, 1),
            "local_docs": round(local, 1),
            "local_doc_share_pct": round(share, 1) if share is not None else None,
            "baseline_nonhost_share_pct": None,
            "excess_pp": None,
            "lift_ratio": None,
            "n_baseline_meetings": 0,
            "_share": share,
        })

    known = [i for i, r in enumerate(rows) if r["host_country"]]
    position = {row_i: k for k, row_i in enumerate(known)}
    for i, row in enumerate(rows):
        if not row["host_country"] or row["_share"] is None:
            continue
        host = row["host_country"]
        candidates = [j for j in known if rows[j]["host_country"] != host]
        candidates.sort(key=lambda j: (abs(position[j] - position[i]), j))
        window = candidates[:window_n]
        row["n_baseline_meetings"] = len(window)
        if len(window) < min_n:
            continue
        base_docs = sum(country_by_meeting[rows[j]["meeting"]][host] for j in window)
        base_total = sum(totals_by_meeting[rows[j]["meeting"]] for j in window)
        if not base_total:
            continue
        baseline = 100 * base_docs / base_total
        row["baseline_nonhost_share_pct"] = round(baseline, 1)
        row["excess_pp"] = round(row["_share"] - baseline, 1)
        row["lift_ratio"] = round(row["_share"] / baseline, 2) if baseline > 0 else None

    for row in rows:
        del row["_share"]
    return rows


# --------------------------------------------------------------------------
# Negative host effect: confirmed-F2F presence of delegate countries at
# meetings hosted in a country where they are (relatively) absent.
# --------------------------------------------------------------------------

_UNRESOLVED_KEYS = ("(unresolved)", "unresolved")


def _negative_host_effect_rows(meetings: list[dict], top_countries: int = 12,
                               baseline_window: int = 8, min_hosted: int = 2,
                               min_baseline: int = 3,
                               min_expected: float = 30.0,
                               min_expected_gov: float = 5.0,
                               min_delegate_share_pct: float = 2.0,
                               min_countries: int = 10) -> dict:
    """Pairwise host x delegate-country presence ratios (confirmed F2F only).

    ``meetings`` is a chronological list of ``{label, date, host_country,
    people}`` with known host country and at least one attendee; ``people``
    maps owner country -> distinct confirmed-F2F people. Optional
    ``gov_people`` maps synthetic gov labels (``US Gov`` / ``UK Gov``) ->
    distinct confirmed-F2F people hired by those agencies; these are added
    as extra delegate columns after the countries, using the same
    non-host-country denominator (so they never double-count it) and a lower
    ``min_expected_gov`` expected-people cutoff because the gov groups are
    small subsets of their countries. For each host ``H`` and delegate
    country ``C != H`` the actual share is C's pooled people at H-hosted
    meetings over all *non-H* people there (excluding H from the
    denominator, so the host's own home boost cannot mechanically deflate
    everyone else); the baseline is the same share pooled over the union of
    the nearest ``baseline_window`` non-H meetings around each hosted meeting
    (era-matched, as in ``host_effect``). Only major delegate countries are
    shown: the top ``top_countries`` by total confirmed-F2F people, keeping
    at least the ``min_countries`` largest even if they fall below
    ``min_delegate_share_pct`` of all delegates (usually China, US, UK,
    Germany, India, Korea, Sweden, Finland, Spain, Italy, ...); beyond the
    top ``min_countries`` a country must reach that share — small countries
    would produce ratios from a handful of people. Gov columns are always
    appended when present, regardless of the share cut. Host rows with no
    eligible cell are likewise dropped (listed in ``excluded_hosts``). A
    pair is eligible only with at least ``min_hosted`` hosted meetings,
    ``min_baseline`` baseline meetings and the applicable expected-people
    threshold at the hosted meetings; ineligible pairs carry the ratio as
    None plus a ``mask_reason``.
    """
    totals: Counter = Counter()
    for m in meetings:
        for c, n in m["people"].items():
            if c not in _UNRESOLVED_KEYS:
                totals[c] += n
    grand_total = sum(totals.values()) or 1
    delegates = [c for rank, (c, n) in enumerate(totals.most_common(top_countries))
                 if rank < min_countries or 100 * n / grand_total >= min_delegate_share_pct]

    gov_totals: Counter = Counter()
    for m in meetings:
        for label, n in m.get("gov_people", {}).items():
            gov_totals[label] += n
    gov_delegates = [label for label in _GOV_LABEL_ORDER if gov_totals.get(label)]

    hosts: list[str] = []
    seen: set[str] = set()
    for m in meetings:
        if m["host_country"] not in seen:
            seen.add(m["host_country"])
            hosts.append(m["host_country"])
    hosted_people = {h: sum(sum(m["people"].values()) for m in meetings
                            if m["host_country"] == h) for h in hosts}
    hosts.sort(key=lambda h: (-sum(1 for m in meetings if m["host_country"] == h),
                              -hosted_people[h], h))

    def pooled(pool: list[dict], host: str) -> tuple[Counter, int, Counter]:
        counts: Counter = Counter()
        nonhost_total = 0
        gov_counts: Counter = Counter()
        for m in pool:
            for c, n in m["people"].items():
                if c in _UNRESOLVED_KEYS or c == host:
                    continue
                counts[c] += n
                nonhost_total += n
            for label, n in m.get("gov_people", {}).items():
                if _GOV_HOME.get(label) == host:
                    continue
                gov_counts[label] += n
        return counts, nonhost_total, gov_counts

    rows: list[dict] = []
    for host in hosts:
        hosted_pos = [i for i, m in enumerate(meetings) if m["host_country"] == host]
        candidates = [i for i, m in enumerate(meetings) if m["host_country"] != host]
        baseline_pos: set[int] = set()
        for i in hosted_pos:
            nearest = sorted(candidates, key=lambda j: (abs(j - i), j))
            baseline_pos.update(nearest[:baseline_window])
        hosted = [meetings[i] for i in hosted_pos]
        baseline = [meetings[i] for i in sorted(baseline_pos)]
        actual_counts, actual_total, actual_gov = pooled(hosted, host)
        base_counts, base_total, base_gov = pooled(baseline, host)

        def presence_row(country: str, kind: str, cutoff: float,
                         actual: int, base: int) -> dict:
            actual_share = 100 * actual / actual_total if actual_total else None
            base_share = 100 * base / base_total if base_total else None
            expected = (base_share / 100 * actual_total
                        if base_share is not None else None)
            ratio = actual / expected if expected else None
            reasons: list[str] = []
            if country == host or _GOV_HOME.get(country) == host:
                reasons.append("host_country")
            if len(hosted) < min_hosted:
                reasons.append("few_hosted_meetings")
            if len(baseline) < min_baseline:
                reasons.append("few_baseline_meetings")
            if expected is None or expected < cutoff:
                reasons.append("small_expected")
            eligible = not reasons
            return {
                "host_country": host,
                "delegate_country": country,
                "delegate_kind": kind,
                "eligible": eligible,
                "mask_reason": ";".join(reasons),
                "n_hosted_meetings": len(hosted),
                "hosted_meetings": ";".join(m["label"] for m in hosted),
                "n_baseline_meetings": len(baseline),
                "actual_people": actual,
                "expected_people": round(expected, 1) if expected is not None else None,
                "baseline_people": base,
                "actual_share_pct": round(actual_share, 2) if actual_share is not None else None,
                "baseline_share_pct": round(base_share, 2) if base_share is not None else None,
                "presence_ratio": round(ratio, 3) if eligible and ratio is not None else None,
                "deficit_pp": (round(actual_share - base_share, 2)
                               if eligible and actual_share is not None
                               and base_share is not None else None),
            }

        for country in delegates:
            rows.append(presence_row(country, "country", min_expected,
                                     actual_counts.get(country, 0),
                                     base_counts.get(country, 0)))
        for label in gov_delegates:
            rows.append(presence_row(label, "gov", min_expected_gov,
                                     actual_gov.get(label, 0),
                                     base_gov.get(label, 0)))
    eligible_hosts = [h for h in hosts
                      if any(r["eligible"] for r in rows if r["host_country"] == h)]
    rows = [r for r in rows if r["host_country"] in eligible_hosts]
    return {"rows": rows, "delegate_countries": delegates + gov_delegates,
            "gov_delegates": gov_delegates,
            "hosts": eligible_hosts,
            "excluded_hosts": [h for h in hosts if h not in eligible_hosts],
            "meetings_used": len(meetings)}


def negative_host_effect(data: ContributionData, att: dict,
                         matched: dict[str, dict], **kwargs) -> dict:
    """SA3 negative host effect from ``attendance_tables`` (confirmed F2F).

    Meetings are taken in registry order; online and unknown-location
    meetings are excluded (and counted in the returned coverage).
    """
    people_by_meeting = att.get("by_meeting_people_country", {}) if att else {}
    gov_by_meeting = att.get("by_meeting_gov_people", {}) if att else {}
    meetings: list[dict] = []
    excluded = {"online": 0, "unknown_location": 0, "unmatched": 0, "no_f2f": 0}
    for meta in data.meetings:
        m = matched.get(meta.label)
        if not m:
            excluded["unmatched"] += 1
            continue
        if m.get("online"):
            excluded["online"] += 1
            continue
        host = location_country(m.get("location"))
        if not host:
            excluded["unknown_location"] += 1
            continue
        people = Counter({c: n for c, n in people_by_meeting.get(meta.label, {}).items()
                          if c not in _UNRESOLVED_KEYS})
        if not people:
            excluded["no_f2f"] += 1
            continue
        meetings.append({"label": meta.label, "date": meta.date,
                         "host_country": host, "people": people,
                         "gov_people": Counter(gov_by_meeting.get(meta.label, {}))})
    payload = _negative_host_effect_rows(meetings, **kwargs)
    payload["coverage"] = {"meetings_total": len(data.meetings),
                           "meetings_used": payload["meetings_used"],
                           **excluded}
    return payload


def _all_groups_meetings(con: sqlite3.Connection):
    """Usable all-groups meetings plus coverage, globally and per start year.

    Returns ``(meetings, coverage, by_year_coverage)`` where ``coverage`` is
    the whole-DB ``{meetings_total, online, unknown_location, no_f2f}``
    counts and ``by_year_coverage`` maps each 4-digit start year to the same
    counts restricted to meetings starting in that year, so a per-year
    payload's coverage sums within its year.
    """
    people_rows = con.execute("""
        SELECT m.meeting_id, o.owner_country AS country,
               COUNT(DISTINCT a.person_id) AS people
        FROM attendance a
        JOIN meeting m ON m.meeting_id = a.meeting_id
        JOIN org_ownership o ON o.org_id = a.hiring_org_id AND o.version = 1
        WHERE m.cancelled = 0 AND a.presence_type = 2 AND a.presence_confirmed = 1
        GROUP BY m.meeting_id, o.owner_country
    """).fetchall()
    by_meeting: dict[int, Counter] = defaultdict(Counter)
    for r in people_rows:
        country = config.display_name(r["country"])
        if country not in _UNRESOLVED_KEYS and r["people"]:
            by_meeting[r["meeting_id"]][country] += r["people"]

    # Synthetic gov delegate entities, distinct people per meeting hired by
    # agencies folded into uk gov / us gov (same vocabulary as cooperation).
    org_group = _gov_org_labels(con)
    gov_by_meeting: dict[int, Counter] = defaultdict(Counter)
    if org_group:
        org_ids = list(org_group)
        placeholders = ",".join("?" * len(org_ids))
        gov_rows = con.execute(f"""
            SELECT DISTINCT a.meeting_id, a.person_id, a.hiring_org_id
            FROM attendance a
            WHERE a.presence_type = 2 AND a.presence_confirmed = 1
              AND a.hiring_org_id IN ({placeholders})""", org_ids).fetchall()
        gov_sets: dict[int, dict[str, set]] = defaultdict(lambda: defaultdict(set))
        for r in gov_rows:
            gov_sets[r["meeting_id"]][org_group[r["hiring_org_id"]]].add(r["person_id"])
        for mid, groups in gov_sets.items():
            gov_by_meeting[mid] = Counter(
                {label: len(people) for label, people in groups.items()})

    meetings: list[dict] = []
    excluded = {"online": 0, "unknown_location": 0, "no_f2f": 0}
    by_year_coverage: dict[str, dict] = {}
    total = 0
    for r in con.execute("SELECT * FROM meeting WHERE cancelled = 0"):
        total += 1
        year_key = (r["start_date"] or "")[:4]
        bucket = by_year_coverage.setdefault(
            year_key, {"meetings_total": 0, "online": 0,
                       "unknown_location": 0, "no_f2f": 0})
        bucket["meetings_total"] += 1
        people = by_meeting.get(r["meeting_id"], Counter())
        if r["online"]:
            excluded["online"] += 1
            bucket["online"] += 1
            continue
        host = location_country(r["location"])
        if not host:
            excluded["unknown_location"] += 1
            bucket["unknown_location"] += 1
            continue
        if not people:
            excluded["no_f2f"] += 1
            bucket["no_f2f"] += 1
            continue
        label = r["short_title"] or r["title"] or f"meeting#{r['meeting_id']}"
        meetings.append({"label": label, "date": r["start_date"],
                         "host_country": host, "people": Counter(people),
                         "gov_people": Counter(gov_by_meeting.get(r["meeting_id"], {})),
                         "_id": r["meeting_id"]})
    meetings.sort(key=lambda m: (m["date"] or "", m["_id"]))
    for m in meetings:
        del m["_id"]
    coverage = {"meetings_total": total, **excluded}
    return meetings, coverage, by_year_coverage


def _all_groups_payload(meetings: list[dict], coverage: dict, year, kwargs: dict) -> dict:
    payload = _negative_host_effect_rows(meetings, **kwargs)
    payload["coverage"] = {"meetings_total": coverage["meetings_total"],
                           "meetings_used": payload["meetings_used"],
                           "online": coverage["online"],
                           "unknown_location": coverage["unknown_location"],
                           "no_f2f": coverage["no_f2f"]}
    payload["year"] = year
    return payload


def _all_groups_payloads(con: sqlite3.Connection, kwargs: dict):
    """``(overall, by_year)`` payloads from one DB pass (see below)."""
    kwargs.setdefault("baseline_window", 25)
    meetings, coverage, by_year_coverage = _all_groups_meetings(con)
    overall = _all_groups_payload(meetings, coverage, None, kwargs)
    by_year: dict[int, dict] = {}
    for year_key in sorted(k for k in by_year_coverage
                           if len(k) == 4 and k.isdigit()):
        subset = [m for m in meetings if (m["date"] or "")[:4] == year_key]
        if not subset:
            continue
        by_year[int(year_key)] = _all_groups_payload(
            subset, by_year_coverage[year_key], int(year_key), kwargs)
    return overall, by_year


def negative_host_effect_all_groups(con: sqlite3.Connection, year=None, **kwargs) -> dict:
    """Negative host effect over all 3GPP groups, confirmed F2F only.

    Uses the full portal DB (not just SA3-matched meetings). Meetings whose
    location does not map to a country via ``LOCATION_COUNTRY`` (SA3 host
    cities) or that are online are excluded and counted in the coverage.

    With ``year`` (e.g. ``2025``), only meetings starting in that calendar
    year are pooled -- actual *and* baseline meetings alike -- and the
    coverage counts only that year's meetings. The default (``year=None``)
    is the pooled whole-period stat and is unchanged.
    """
    kwargs.setdefault("baseline_window", 25)
    meetings, coverage, by_year_coverage = _all_groups_meetings(con)
    if year is None:
        return _all_groups_payload(meetings, coverage, None, kwargs)
    year_key = str(year)
    subset = [m for m in meetings if (m["date"] or "")[:4] == year_key]
    counts = by_year_coverage.get(
        year_key, {"meetings_total": 0, "online": 0,
                   "unknown_location": 0, "no_f2f": 0})
    return _all_groups_payload(subset, counts, year, kwargs)


def negative_host_effect_all_groups_by_year(con: sqlite3.Connection, **kwargs) -> dict:
    """Per-calendar-year negative host effect over all 3GPP groups.

    Returns ``{year: payload}`` (int years, ascending) with the same
    definition and thresholds as :func:`negative_host_effect_all_groups`,
    computed within each year alone. Years with no usable meeting are
    omitted. Independent of the pooled overall payload.
    """
    return _all_groups_payloads(con, kwargs)[1]


def negative_host_effect_all_groups_with_by_year(
        con: sqlite3.Connection, **kwargs) -> tuple[dict, dict]:
    """``(overall, by_year)`` negative-host-effect payloads, one DB pass."""
    return _all_groups_payloads(con, kwargs)
