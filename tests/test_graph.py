from __future__ import annotations

from gpp_stats.analytics import graph


def test_betweenness_path_graph():
    adj = {1: {2: 1}, 2: {1: 1, 3: 1}, 3: {2: 1}}
    scores = graph.betweenness(adj)
    assert set(scores) == set(adj)
    assert scores[2] == 1.0
    assert scores[1] == scores[3] == 0.0


def test_betweenness_triangle_is_zero():
    adj = {1: {2: 1, 3: 1}, 2: {1: 1, 3: 1}, 3: {1: 1, 2: 1}}
    assert all(v == 0.0 for v in graph.betweenness(adj).values())


def test_org_graph_is_symmetric(ingested_db):
    adj = graph.org_graph(ingested_db, min_delegates=10)
    assert adj
    for a, nbrs in adj.items():
        for b, w in nbrs.items():
            assert adj[b][a] == w
