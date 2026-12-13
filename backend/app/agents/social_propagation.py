import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from typing import Any

import networkx as nx


def analyze_propagation_network(inv_id: str, target_post: Any, all_posts: list[Any]) -> dict[str, Any]:
    start = time.perf_counter()
    scenario_id = getattr(target_post, "scenario_id", None)
    relevant = [p for p in all_posts if p.scenario_id == scenario_id] if scenario_id else list(all_posts)

    parents = Counter(p.parent_post_id for p in relevant if p.parent_post_id)
    roots = [p for p in relevant if not p.parent_post_id]
    times = sorted(p.created_at for p in relevant)

    burst = False
    span_seconds = 0.0
    if len(times) >= 2:
        span_seconds = round((times[-1] - times[0]).total_seconds(), 2)
        burst = span_seconds < 600 and len(times) >= 8

    graph = nx.DiGraph()
    repost_tree = nx.DiGraph()
    account_post_counts: Counter[str] = Counter()
    for p in relevant:
        account_post_counts[p.account_id] += 1
        graph.add_node(p.account_id, kind="account")
        graph.add_node(p.id, kind="post")
        graph.add_edge(p.account_id, p.id, kind="published")
        repost_tree.add_node(p.id)
        if p.parent_post_id:
            graph.add_node(p.parent_post_id, kind="post")
            graph.add_edge(p.parent_post_id, p.id, kind="repost")
            repost_tree.add_edge(p.parent_post_id, p.id)

    # Community detection on undirected projection
    communities_list: list[list[str]] = []
    cross_community_edges = 0
    if graph.number_of_nodes() >= 2 and graph.number_of_edges() >= 1:
        undir = graph.to_undirected()
        try:
            comms = list(nx.community.greedy_modularity_communities(undir))
            node_comm: dict[str, int] = {}
            for idx, c in enumerate(comms):
                communities_list.append(sorted(list(c))[:25])
                for n in c:
                    node_comm[n] = idx
            for u, v in graph.edges():
                if node_comm.get(u) != node_comm.get(v):
                    cross_community_edges += 1
        except Exception:
            pass

    # Centrality & influential node identification
    top_influential: list[dict[str, Any]] = []
    if graph.number_of_nodes() > 0:
        try:
            pr = nx.pagerank(graph)
            deg = nx.degree_centrality(graph)
            btw = nx.betweenness_centrality(graph)
            ranked_nodes = sorted(pr.items(), key=lambda x: x[1], reverse=True)[:8]
            for nid, score in ranked_nodes:
                top_influential.append(
                    {
                        "node_id": nid,
                        "kind": graph.nodes[nid].get("kind", "unknown"),
                        "pagerank": round(float(score), 4),
                        "degree_centrality": round(float(deg.get(nid, 0.0)), 4),
                        "betweenness_centrality": round(float(btw.get(nid, 0.0)), 4),
                    }
                )
        except Exception:
            pass

    # Longest cascade depth & diffusion path reconstruction in repost tree
    max_depth = 0
    major_diffusion_paths: list[list[str]] = []
    if repost_tree.number_of_nodes() > 0 and nx.is_directed_acyclic_graph(repost_tree):
        try:
            max_depth = nx.dag_longest_path_length(repost_tree)
            root_ids = [n for n, d in repost_tree.in_degree() if d == 0]
            leaf_ids = [n for n, d in repost_tree.out_degree() if d == 0]
            for r in root_ids[:3]:
                for lf in leaf_ids[:8]:
                    if r != lf and nx.has_path(repost_tree, r, lf):
                        path = nx.shortest_path(repost_tree, r, lf)
                        if len(path) >= 2:
                            major_diffusion_paths.append(path)
            major_diffusion_paths.sort(key=len, reverse=True)
            major_diffusion_paths = major_diffusion_paths[:5]
        except Exception:
            max_depth = 0

    # Temporal bucketing (5 buckets across observed span) & anomaly z-score
    timeline_buckets: list[dict[str, Any]] = []
    burst_z_score = 0.0
    if times:
        t0 = times[0].timestamp()
        t1 = times[-1].timestamp()
        bucket_span = max(1.0, (t1 - t0) / 5.0)
        counts = defaultdict(int)
        for t in times:
            b = min(4, int((t.timestamp() - t0) / bucket_span))
            counts[b] += 1
        vals = [counts[b] for b in range(5)]
        mean_v = sum(vals) / 5.0
        var_v = sum((v - mean_v) ** 2 for v in vals) / 5.0
        std_v = var_v ** 0.5
        burst_z_score = round((max(vals) - mean_v) / std_v, 2) if std_v > 0 else 0.0
        for b in range(5):
            timeline_buckets.append({"bucket": b + 1, "events": counts[b]})

    unique_accounts = len({p.account_id for p in relevant})
    coordination_risk = "ELEVATED_INDICATORS" if (burst and unique_accounts >= 5) else "NO_STRONG_INDICATOR"
    coordination_evidence: list[str] = []
    if burst:
        coordination_evidence.append(f"Temporal compression: {len(relevant)} events occurred within {span_seconds}s (<600s threshold).")
    if unique_accounts >= 5:
        coordination_evidence.append(f"Multi-account spread: {unique_accounts} distinct accounts participated in the observed window.")
    if cross_community_edges > 0:
        coordination_evidence.append(f"Cross-community diffusion: {cross_community_edges} edges bridge distinct modularity clusters.")

    findings = {
        "post_count": len(relevant),
        "unique_accounts": unique_accounts,
        "repost_edges": sum(parents.values()),
        "root_posts": len(roots),
        "first_observed_post": min(relevant, key=lambda p: p.created_at).id if relevant else None,
        "observed_span_seconds": span_seconds,
        "max_cascade_depth": max_depth,
        "major_diffusion_paths": major_diffusion_paths,
        "burst_indicator": burst,
        "burst_z_score": burst_z_score,
        "coordination_risk": coordination_risk,
        "coordination_evidence": coordination_evidence,
        "community_count": len(communities_list),
        "community_clusters": [{"cluster_id": idx + 1, "size": len(c), "sample_nodes": c[:6]} for idx, c in enumerate(communities_list[:6])],
        "cross_community_edges": cross_community_edges,
        "top_influential_nodes": top_influential,
        "temporal_buckets": timeline_buckets,
        "alternative_explanations": [
            "Breaking news events naturally produce rapid synchronized posting across independent users.",
            "Shared official advisories or scheduled publishing tools can create similar temporal clustering.",
        ],
        "graph_nodes": graph.number_of_nodes(),
        "graph_edges": graph.number_of_edges(),
        "graph_density": round(nx.density(graph), 4) if graph.number_of_nodes() > 1 else 0.0,
        "connected_components": nx.number_weakly_connected_components(graph) if graph.number_of_nodes() else 0,
        "processing_timestamp": datetime.now(timezone.utc).isoformat(),
    }
    return {
        "agent_name": "Social Propagation",
        "investigation_id": inv_id,
        "status": "COMPLETED",
        "findings": findings,
        "evidence_ids": [],
        "confidence": 0.65 if relevant else 0.0,
        "uncertainty": "Coordination and centrality indicators are structural observations, never proof of bot or malicious intent.",
        "execution_time_ms": int((time.perf_counter() - start) * 1000),
        "errors": "",
        "recommended_next_action": "CORRELATE",
    }
