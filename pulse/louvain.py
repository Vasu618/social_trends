"""Weighted directed Louvain for NetworkX graphs with positive integer counts."""

from collections import Counter, defaultdict
from random import Random

import networkx as nx


def partition(graph, seed=42):
    """Optimize directed modularity at resolution one. All gains are exact.

    Multiplying modularity by total_weight**2 leaves an integer objective
    sum_C (total_weight * internal_weight[C] - in_weight[C] * out_weight[C]).
    Only strictly positive moves are allowed. A tie cannot oscillate because of
    rounding, even with many repeated interactions.
    """
    if not graph:
        return []
    rng = Random(seed)
    members = {u: {u} for u in graph}
    total = graph.size(weight="weight")
    while True:
        labels = _local_moves(graph, total, rng)
        merged = defaultdict(set)
        for node, label in labels.items():
            merged[label].update(members[node])
        if len(merged) == len(graph):
            return list(merged.values())
        reduced = nx.DiGraph()
        reduced.add_nodes_from(merged)
        edges = Counter()
        for u, v, w in graph.edges(data="weight"):
            edges[labels[u], labels[v]] += w
        reduced.add_weighted_edges_from(
            (a, b, w) for (a, b), w in sorted(edges.items())
        )
        members, graph = merged, reduced


def _local_moves(graph, total, rng):
    nodes = list(graph)
    rng.shuffle(nodes)
    incoming = dict(graph.in_degree(weight="weight"))
    outgoing = dict(graph.out_degree(weight="weight"))
    group_in = incoming.copy()
    group_out = outgoing.copy()
    labels = {u: u for u in nodes}
    neighbors = {u: Counter() for u in nodes}
    for u, v, w in graph.edges(data="weight"):
        if not isinstance(w, int) or w < 1:
            raise ValueError("Interaction weights must be positive integers")
        # Loops remain internal under a move. Their degree contributions still count.
        if u != v:
            neighbors[u][v] += w
            neighbors[v][u] += w

    changed = True
    while changed:
        changed = False
        for u in nodes:
            old = labels[u]
            group_in[old] -= incoming[u]
            group_out[old] -= outgoing[u]
            incident = Counter()
            for v, w in neighbors[u].items():
                incident[labels[v]] += w
            # Compare adding u back to its old group to each adjacent group.
            best = old
            high = (
                total * incident[old]
                - incoming[u] * group_out[old]
                - outgoing[u] * group_in[old]
            )
            for group, weight in incident.items():
                gain = (
                    total * weight
                    - incoming[u] * group_out[group]
                    - outgoing[u] * group_in[group]
                )
                if gain > high:
                    high, best = gain, group
            group_in[best] += incoming[u]
            group_out[best] += outgoing[u]
            if best != old:
                labels[u] = best
                changed = True
    return labels
