from __future__ import annotations

from gpp_stats.analytics import graph


def test_group_bridges_are_unique_pairs(ingested_db):
    rows = graph.group_bridges(ingested_db)
    assert rows
    pairs = [(r["group_a"], r["group_b"]) for r in rows]
    assert len(pairs) == len(set(pairs))
    assert all(r["people"] >= 1 for r in rows)
    assert all(r["group_a"] <= r["group_b"] for r in rows)


def test_org_lift_shape(ingested_db):
    ids, labels, matrix, rows = graph.org_lift(ingested_db, top_n=12, min_co=5)
    assert len(ids) == len(labels)
    assert rows
    assert all(r["lift"] > 0 for r in rows)
