"""Graph analytics: org co-presence, group bridges and org lift.

Pure Python; no networkx dependency. Uses confirmed participation (physical and
remote), because presence-type codes are not comparable across years.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from itertools import combinations


def _confirmed(con):
    return con.execute("""
        SELECT a.person_id, a.hiring_org_id, m.group_code, m.meeting_id,
               substr(m.start_date,1,10) AS d
        FROM attendance a
        JOIN meeting m ON m.meeting_id = a.meeting_id
        WHERE m.cancelled = 0 AND a.presence_confirmed = 1
    """).fetchall()


def org_graph(con, min_delegates: int = 10) -> dict[int, dict[int, int]]:
    """Orgs co-present in the same meeting."""
    rows = _confirmed(con)
    counts = Counter((r["meeting_id"], r["hiring_org_id"]) for r in rows)
    totals = Counter()
    for (_, org), n in counts.items():
        totals[org] += n
    keep = {org for org, n in totals.items() if n >= min_delegates}
    by_meeting: dict[int, set[int]] = defaultdict(set)
    for (meeting, org) in counts:
        if org in keep:
            by_meeting[meeting].add(org)
    adj: dict[int, dict[int, int]] = defaultdict(dict)
    for orgs in by_meeting.values():
        for a, b in combinations(sorted(orgs), 2):
            adj[a][b] = adj[a].get(b, 0) + 1
            adj[b][a] = adj[b].get(a, 0) + 1
    return dict(adj)


def betweenness(adj: dict[int, dict[int, int]]) -> dict[int, float]:
    """Brandes' algorithm for unweighted undirected graphs."""
    cb = {v: 0.0 for v in adj}
    for s in adj:
        stack: list[int] = []
        pred: dict[int, list[int]] = {v: [] for v in adj}
        sigma: dict[int, float] = {v: 0.0 for v in adj}
        dist: dict[int, int] = {v: -1 for v in adj}
        sigma[s] = 1.0
        dist[s] = 0
        queue = [s]
        while queue:
            v = queue.pop(0)
            stack.append(v)
            for w in adj[v]:
                if dist[w] < 0:
                    dist[w] = dist[v] + 1
                    queue.append(w)
                if dist[w] == dist[v] + 1:
                    sigma[w] += sigma[v]
                    pred[w].append(v)
        delta = {v: 0.0 for v in adj}
        while stack:
            w = stack.pop()
            for v in pred[w]:
                if sigma[w]:
                    delta[v] += sigma[v] / sigma[w] * (1.0 + delta[w])
            if w != s:
                cb[w] += delta[w]
    for v in cb:
        cb[v] /= 2.0
    return cb


def group_bridges(con) -> list[dict]:
    """Number of distinct people attending each pair of working groups."""
    rows = con.execute("""
        SELECT a.person_id, m.group_code, COUNT(*) AS n
        FROM attendance a JOIN meeting m ON m.meeting_id = a.meeting_id
        WHERE m.cancelled = 0 AND a.presence_confirmed = 1
        GROUP BY a.person_id, m.group_code
    """)
    by_person: dict[int, set[str]] = defaultdict(set)
    group_people: Counter = Counter()
    for r in rows:
        by_person[r["person_id"]].add(r["group_code"])
        group_people[r["group_code"]] += 1
    pairs: Counter = Counter()
    for groups in by_person.values():
        for a, b in combinations(sorted(groups), 2):
            pairs[(a, b)] += 1
    return [{"group_a": a, "group_b": b, "people": n,
             "people_a": group_people[a], "people_b": group_people[b]}
            for (a, b), n in pairs.most_common()]


def org_lift(con, top_n: int = 30, min_co: int = 10):
    """Co-presence lift and Jaccard for the largest organisations.

    Returns (ids, labels, matrix, rows); matrix is keyed by org id pairs.
    """
    rows = _confirmed(con)
    meeting_orgs: dict[int, set[int]] = defaultdict(set)
    for r in rows:
        meeting_orgs[r["meeting_id"]].add(r["hiring_org_id"])
    org_meetings: Counter = Counter()
    for orgs in meeting_orgs.values():
        for org in orgs:
            org_meetings[org] += 1

    keep = [org for org, _ in org_meetings.most_common(top_n)]
    keep_set = set(keep)
    names = {r["org_id"]: r["canonical_name"]
             for r in con.execute("SELECT org_id, canonical_name FROM org")}
    relevant = [s for s in meeting_orgs.values() if s & keep_set]
    total = len(relevant)
    na = {org: sum(1 for s in relevant if org in s) for org in keep}
    co: Counter = Counter()
    for s in relevant:
        present = [o for o in s if o in keep_set]
        for a, b in combinations(sorted(present), 2):
            co[(a, b)] += 1

    matrix: dict[tuple[int, int], float] = {}
    out = []
    for a, b in combinations(sorted(keep), 2):
        c = co[(a, b)]
        if c < min_co:
            continue
        lift = c * total / (na[a] * na[b]) if na[a] and na[b] else 0.0
        jaccard = c / (na[a] + na[b] - c) if (na[a] + na[b] - c) else 0.0
        matrix[(a, b)] = lift
        matrix[(b, a)] = lift
        out.append({"org_a": names.get(a, a), "org_b": names.get(b, b),
                    "meetings_a": na[a], "meetings_b": na[b],
                    "shared": c, "lift": round(lift, 2),
                    "jaccard": round(jaccard, 3)})
    out.sort(key=lambda r: r["lift"], reverse=True)
    top_orgs = sorted(keep, key=lambda o: na[o], reverse=True)[:20]
    return top_orgs, [names.get(o, str(o)) for o in top_orgs], matrix, out
