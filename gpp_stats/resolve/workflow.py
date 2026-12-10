"""Human review workflow for unresolved organisations."""

from __future__ import annotations

import csv
from datetime import datetime, timezone
from pathlib import Path

from ..db import connect
from .entities import normalize_name
from .ownership import _OVERRIDES, reload_overrides, resolve_v1


def export_review(con, out_path: str | Path, version: int = 1,
                  min_attendance: int = 1) -> int:
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    rows = con.execute(
        """
        SELECT o.org_id, o.canonical_name, oo.registration_country,
               COUNT(a.participant_id) AS attendance
        FROM org o
        JOIN org_ownership oo ON oo.org_id = o.org_id AND oo.version = ?
        LEFT JOIN attendance a ON a.hiring_org_id = o.org_id
        WHERE oo.owner_country IS NULL
        GROUP BY o.org_id
        HAVING attendance >= ?
        ORDER BY attendance DESC, o.canonical_name
        """,
        (version, min_attendance),
    ).fetchall()
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["org_id", "name", "attendance", "registration_country",
                    "country", "note"])
        for r in rows:
            w.writerow([r["org_id"], r["canonical_name"], r["attendance"],
                        r["registration_country"] or "", "", ""])
    return len(rows)


def _merge_overrides(decisions: dict[str, str]) -> int:
    existing: dict[str, str] = {}
    if _OVERRIDES.exists():
        with open(_OVERRIDES, newline="", encoding="utf-8") as f:
            existing = {row["name"]: row["country"] for row in csv.DictReader(f)}
    existing.update(decisions)
    with open(_OVERRIDES, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["name", "country", "source"])
        for name, country in sorted(existing.items()):
            w.writerow([name, country, "review"])
    return len(decisions)


def apply_review(con, in_path: str | Path, version: int = 1) -> int:
    decisions: dict[str, str] = {}
    with open(in_path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            country = (row.get("country") or "").strip()
            if country and row.get("name"):
                decisions[row["name"]] = country
    if not decisions:
        return 0

    _merge_overrides(decisions)
    reload_overrides()

    orgs = con.execute(
        """
        SELECT o.org_id, o.canonical_name, oo.registration_country
        FROM org o JOIN org_ownership oo ON oo.org_id = o.org_id AND oo.version = ?
        """,
        (version,),
    ).fetchall()
    now = datetime.now(tz=timezone.utc).isoformat()
    for org in orgs:
        res = resolve_v1(org["canonical_name"], org["registration_country"])
        con.execute(
            "UPDATE org_ownership SET owner_country=?, method=?, confidence=?, "
            "decided_at=?, decided_by=? WHERE org_id=? AND version=?",
            (res.owner_country, res.method, res.confidence, now, "review",
             org["org_id"], version),
        )
    con.commit()
    return len(decisions)


def main(argv: list[str] | None = None) -> int:
    import argparse

    from .. import config

    p = argparse.ArgumentParser(prog="3gpp_stats resolve")
    sub = p.add_subparsers(dest="what", required=True)
    e = sub.add_parser("review")
    e.add_argument("--db", default=str(config.DEFAULT_DB))
    e.add_argument("--out", default="resolve/review.csv")
    a = sub.add_parser("apply")
    a.add_argument("--db", default=str(config.DEFAULT_DB))
    a.add_argument("--input", default="resolve/review.csv")
    args = p.parse_args(argv)

    con = connect(args.db)
    if args.what == "review":
        n = export_review(con, args.out)
        print(f"wrote {n} unresolved organisations to {args.out}")
    else:
        n = apply_review(con, args.input)
        print(f"applied {n} decisions")
    return 0
