"""The only place counts are computed."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field

UNRESOLVED = "(unresolved)"

_PRESENCE_SQL = {
    "registered": None,
    "online": "a.presence_type = 1",
    "confirmed": "a.presence_confirmed = 1",
    "confirmed_f2f": "a.presence_type = 2 AND a.presence_confirmed = 1",
}


@dataclass
class CountryShares:
    rows: list[tuple[str, float]]
    total: float
    unresolved: float
    version: int
    basis: str = "owner"
    presence: str = "confirmed_f2f"
    weighted: bool = False

    @property
    def resolved(self) -> float:
        return self.total - self.unresolved

    @property
    def resolved_share(self) -> float:
        return self.resolved / self.total if self.total else 0.0

    def coverage_note(self) -> str:
        if not self.total:
            return "no rows"
        return (f"{100 * self.resolved_share:.0f}% resolved, "
                f"{self.unresolved:.0f} unclassified")

    def top(self, n: int = 13) -> "CountryShares":
        ordered = sorted(self.rows, key=lambda r: r[1], reverse=True)
        named = [r for r in ordered if r[0] != UNRESOLVED]
        rest = [r for r in ordered if r[0] == UNRESOLVED]
        head = named[:n]
        tail = named[n:]
        if tail:
            head = head + [("others", sum(v for _, v in tail))]
        head = head + rest
        return CountryShares(head, self.total, self.unresolved, self.version,
                             self.basis, self.presence, self.weighted)


def country_shares(con: sqlite3.Connection, version: int = 1, basis: str = "owner",
                   presence: str = "confirmed_f2f", weighted: bool = False,
                   role_classes: list[str] | None = None,
                   groups: list[str] | None = None,
                   period: tuple[str, str] | None = None,
                   include_cancelled: bool = False) -> CountryShares:
    if basis not in ("owner", "registration"):
        raise ValueError(f"unknown basis: {basis}")
    if presence not in _PRESENCE_SQL:
        raise ValueError(f"unknown presence: {presence}")

    if basis == "registration":
        country_col = "a.registration_country"
        join = ""
        join_params: list = []
    elif version == 0:
        # version 0 is the frozen legacy mapping, stored per attendance row
        country_col = "a.legacy_owner_country"
        join = ""
        join_params = []
    else:
        country_col = "o.owner_country"
        join = ("JOIN org_ownership o ON o.org_id = a.hiring_org_id "
                "AND o.version = ?")
        join_params = [version]
    measure = "COALESCE(SUM(m.weight), 0)" if weighted else "COUNT(*)"

    where = []
    params: list = []
    if not include_cancelled:
        where.append("m.cancelled = 0")
    if presence != "registered":
        where.append(_PRESENCE_SQL[presence])
    if role_classes:
        placeholders = ",".join("?" for _ in role_classes)
        where.append(f"a.role_class IN ({placeholders})")
        params.extend(role_classes)
    if groups:
        placeholders = ",".join("?" for _ in groups)
        where.append(f"m.group_code IN ({placeholders})")
        params.extend(groups)
    if period:
        where.append("substr(m.start_date,1,10) >= ? AND substr(m.start_date,1,10) <= ?")
        params.extend(period)

    where_sql = f"WHERE {' AND '.join(where)}" if where else ""
    sql = f"""
        SELECT COALESCE({country_col}, '{UNRESOLVED}') AS country, {measure} AS n
        FROM attendance a
        JOIN meeting m ON m.meeting_id = a.meeting_id
        {join}
        {where_sql}
        GROUP BY country
    """
    rows = [(r["country"], float(r["n"]))
            for r in con.execute(sql, join_params + params)]

    total = sum(v for _, v in rows)
    unresolved = sum(v for k, v in rows if k == UNRESOLVED)
    return CountryShares(rows, total, unresolved, version, basis, presence, weighted)
