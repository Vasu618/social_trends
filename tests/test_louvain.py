"""Isolated mathematical unit cases, never loaded by the live pipeline."""

import networkx as nx
import pytest

from pulse.louvain import partition


def test_integer_gain_units():
    g = nx.DiGraph()
    for clique in ([0, 1, 2], [3, 4, 5]):
        g.add_weighted_edges_from((a, b, 30) for a in clique for b in clique if a != b)
    g.add_edge(2, 3, weight=1)
    observed = partition(g)
    assert {frozenset(c) for c in observed} == {
        frozenset([0, 1, 2]),
        frozenset([3, 4, 5]),
    }
    assert nx.community.modularity(g, observed) > 0.45
    assert partition(g) == observed


def test_zero_gain_tie_units():
    g = nx.DiGraph()
    g.add_weighted_edges_from((0, i, 3) for i in range(1, 128))
    result = partition(g)
    # All edges share the same sender. Joining a receiver has zero modularity gain.
    assert len(result) == len(g)
    assert nx.community.modularity(g, result) == pytest.approx(0)


def test_modularity_on_observed_graph():
    from datetime import timedelta

    from pulse.db import connect
    from pulse.graph import ObservedGraph, observations

    with connect() as db:
        end = db.execute("SELECT max(ts) FROM events").fetchone()[0] + timedelta(
            microseconds=1
        )
        sample = observations(db, end - timedelta(seconds=60), end)
    g = ObservedGraph()
    g.update(sample)
    result = partition(g.graph)
    assert nx.community.is_partition(g.graph, result)
    baseline = nx.community.modularity(g.graph, [{v} for v in g.graph])
    achieved = nx.community.modularity(g.graph, result)
    assert achieved >= baseline - 1e-10
    print("Live modularity singleton and optimized", baseline, achieved)
