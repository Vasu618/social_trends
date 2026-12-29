"""Bounded, directed graph of observed interactions. No global network claims."""

import os

import networkx as nx

LIMIT = int(os.getenv("GRAPH_LIMIT", "8000"))


def observations(db, since, until, clause="", params=()):
    return db.execute(
        f"""SELECT e.n,r.actor,r.target FROM events e
        JOIN records r ON r.version=e.n WHERE e.ts >= %s AND e.ts < %s
        AND r.actor IS NOT NULL AND r.target IS NOT NULL AND r.actor<>r.target {clause}
        ORDER BY e.ts DESC,e.n DESC LIMIT %s""",
        (since, until, *params, LIMIT + 1),
    ).fetchall()


class ObservedGraph:
    def __init__(self):
        self.edges = {}
        self.graph = nx.DiGraph()

    def update(self, rows):
        # Remove expired / superseded versions before adding new versions.
        latest = {n: (a, b) for n, a, b in rows[:LIMIT]}
        g = self.graph
        removed, added = (
            self.edges.keys() - latest.keys(),
            latest.keys() - self.edges.keys(),
        )
        for n in removed:
            a, b = self.edges[n]
            g[a][b]["weight"] -= 1
            if not g[a][b]["weight"]:
                g.remove_edge(a, b)
                for node in (a, b):
                    if not g.degree(node):
                        g.remove_node(node)
        for n in sorted(added):
            a, b = latest[n]
            if g.has_edge(a, b):
                g[a][b]["weight"] += 1
            else:
                g.add_edge(a, b, weight=1)
        self.edges = latest
        self.capped = len(rows) > LIMIT
        return len(added), len(removed)

    def metrics(self):
        # Canonical order makes the seeded optimizer independent of update history.
        g = nx.DiGraph()
        g.add_nodes_from(sorted(self.graph))
        g.add_weighted_edges_from(sorted(self.graph.edges(data="weight")))
        stats = {
            "nodes": len(g),
            "edges": g.size(),
            "observations": len(self.edges),
            "capped": self.capped,
            "limit": LIMIT,
            "communities": 0,
            "groups": [],
            "ranking": [],
            "links": [],
            "vertices": [],
        }
        if not g:
            return stats
        communities = sorted(
            nx.community.louvain_communities(g, seed=42, weight="weight"),
            key=lambda c: (-len(c), min(c)),
        )
        membership = {v: i for i, c in enumerate(communities) for v in c}
        pr = nx.pagerank(g, weight="weight", tol=1e-10, max_iter=300)
        degree = nx.in_degree_centrality(g)
        order = sorted(g, key=lambda v: (-pr[v], v))
        names = {v: v[:10] for v in g}
        ranking = [
            {
                "account": names[v],
                "score": pr[v],
                "centrality": degree[v],
                "inbound": g.in_degree(v, weight="weight"),
                "group": membership[v],
            }
            for v in order[:20]
        ]
        # Render genuine edges around high-ranked accounts. Preserve all metrics above.
        chosen = set(order[:12])
        for v in order[:12]:
            chosen.update(
                sorted(
                    g.predecessors(v), key=lambda u: (-g[u][v]["weight"], -pr[u], u)
                )[:7]
            )
        view = g.subgraph(chosen)
        stats.update(
            communities=len(communities),
            groups=[len(c) for c in communities[:10]],
            ranking=ranking,
            vertices=[
                {"id": names[v], "group": membership[v], "score": pr[v]}
                for v in sorted(view)
            ],
            links=[
                {"source": names[a], "target": names[b], "weight": w}
                for a, b, w in sorted(view.edges(data="weight"))
            ],
        )
        return stats
