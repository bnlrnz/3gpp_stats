"""Time-series metrics built on the attendance facts."""

from __future__ import annotations

from collections import Counter, defaultdict

from .. import config
from .aggregates import UNRESOLVED, _PRESENCE_SQL, country_shares

_GRAIN_SQL = {
    "quarter": "substr(m.start_date,1,4) || '-Q' || "
               "((CAST(substr(m.start_date,6,2) AS INTEGER) + 2) / 3)",
    "year": "substr(m.start_date,1,4)",
    "month": "substr(m.start_date,1,7)",
}


def country_series(con, version: int = 1, basis: str = "owner",
                   presence: str = "confirmed_f2f", grain: str = "quarter",
                   weighted: bool = False, role_classes: list[str] | None = None,
                   period: tuple[str, str] | None = None) -> list[dict]:
    if grain not in _GRAIN_SQL:
        raise ValueError(f"unknown grain: {grain}")
    if basis == "registration":
        country_col = "a.registration_country"
        join = ""
        join_params: list = []
    elif version == 0:
        country_col = "a.legacy_owner_country"
        join = ""
        join_params = []
    else:
        country_col = "o.owner_country"
        join = "JOIN org_ownership o ON o.org_id = a.hiring_org_id AND o.version = ?"
        join_params = [version]

    where = ["m.cancelled = 0"]
    params = list(join_params)
    if presence != "registered":
        where.append(_PRESENCE_SQL[presence])
    if role_classes:
        where.append(f"a.role_class IN ({','.join('?' for _ in role_classes)})")
        params.extend(role_classes)
    if period:
        where.append("substr(m.start_date,1,10) >= ? AND substr(m.start_date,1,10) <= ?")
        params.extend(period)

    measure = "SUM(m.weight)" if weighted else "COUNT(*)"
    sql = f"""
        SELECT {_GRAIN_SQL[grain]} AS period, m.group_code,
               COALESCE({country_col}, '{UNRESOLVED}') AS country,
               {measure} AS n
        FROM attendance a
        JOIN meeting m ON m.meeting_id = a.meeting_id
        {join}
        WHERE {' AND '.join(where)}
        GROUP BY period, m.group_code, country
        ORDER BY period, m.group_code, n DESC
    """
    rows = [dict(r) for r in con.execute(sql, params)]
    for row in rows:
        row["country"] = config.display_name(row["country"])
        row["n"] = float(row["n"])
    return rows


def hhi_by_group(series: list[dict]) -> list[dict]:
    """Herfindahl index of country shares per period and group (0..1)."""
    buckets: dict[tuple[str, str], Counter] = defaultdict(Counter)
    for row in series:
        if row["country"] == "(unresolved)":
            continue
        buckets[(row["period"], row["group_code"])][row["country"]] += row["n"]
    out = []
    for (period, group), counts in sorted(buckets.items()):
        total = sum(counts.values()) or 1
        hhi = sum((v / total) ** 2 for v in counts.values())
        top_country, top_n = counts.most_common(1)[0]
        out.append({"period": period, "group_code": group, "hhi": round(hhi, 4),
                    "top_country": top_country, "top_share": round(top_n / total, 4),
                    "n": total})
    return out


def newcomers(con, version: int = 1, basis: str = "owner") -> list[dict]:
    """First confirmed-f2f appearance of a person in a group, by country."""
    country_col = ("a.registration_country" if basis == "registration"
                   else "a.legacy_owner_country" if version == 0
                   else "o.owner_country")
    join = ("" if version == 0 or basis == "registration"
            else "JOIN org_ownership o ON o.org_id = a.hiring_org_id AND o.version = ?")
    params = [] if not join else [version]
    sql = f"""
        SELECT person_id, group_code, MIN(substr(m.start_date,1,10)) AS first_date
        FROM attendance a
        JOIN meeting m ON m.meeting_id = a.meeting_id
        {join}
        WHERE m.cancelled = 0 AND a.presence_confirmed = 1
        GROUP BY person_id, group_code
    """
    firsts = con.execute(sql, params).fetchall()

    # country of the first appearance
    rows = con.execute(f"""
        SELECT a.person_id, m.group_code, substr(m.start_date,1,10) AS d,
               COALESCE({country_col}, '{UNRESOLVED}') AS country
        FROM attendance a
        JOIN meeting m ON m.meeting_id = a.meeting_id
        {join}
        WHERE m.cancelled = 0 AND a.presence_confirmed = 1
    """, params).fetchall()
    by_key: dict[tuple[int, str, str], str] = {}
    for r in rows:
        by_key.setdefault((r["person_id"], r["group_code"], r["d"]), r["country"])

    counts: Counter = Counter()
    for f in firsts:
        country = by_key.get((f["person_id"], f["group_code"], f["first_date"]),
                             UNRESOLVED)
        counts[(f["first_date"][:7], config.display_name(country))] += 1
    return [{"month": m, "country": c, "new_people": n}
            for (m, c), n in sorted(counts.items())]


def f2f_ratio(con, version: int = 1, basis: str = "owner") -> list[dict]:
    reg = country_shares(con, version, basis, "registered")
    f2f = country_shares(con, version, basis, "confirmed_f2f")
    reg_map = dict(reg.rows)
    out = []
    for country, n in f2f.rows:
        base = reg_map.get(country, 0)
        out.append({"country": config.display_name(country), "confirmed_f2f": n,
                    "registered": base,
                    "ratio": round(n / base, 3) if base else None})
    return sorted(out, key=lambda r: r["confirmed_f2f"], reverse=True)


def org_churn(con) -> list[dict]:
    """People seen at more than one organisation, ordered by first appearance."""
    rows = con.execute("""
        SELECT a.person_id, p.display, o.canonical_name AS org,
               MIN(substr(m.start_date,1,10)) AS first_date, COUNT(*) AS n
        FROM attendance a
        JOIN person p ON p.person_id = a.person_id
        JOIN org o ON o.org_id = a.hiring_org_id
        JOIN meeting m ON m.meeting_id = a.meeting_id
        WHERE a.presence_confirmed = 1 AND m.cancelled = 0
        GROUP BY a.person_id, o.org_id
    """).fetchall()
    by_person: dict[int, list] = defaultdict(list)
    names: dict[int, str] = {}
    for r in rows:
        by_person[r["person_id"]].append(r)
        names[r["person_id"]] = r["display"]
    out = []
    for pid, orgs in by_person.items():
        if len({o["org"] for o in orgs}) > 1:
            orgs.sort(key=lambda o: o["first_date"])
            out.append({
                "person_id": pid,
                "display": names[pid],
                "orgs": " -> ".join(o["org"] for o in orgs),
                "first_date": orgs[0]["first_date"],
                "movements": len(orgs) - 1,
            })
    return sorted(out, key=lambda r: r["first_date"])
