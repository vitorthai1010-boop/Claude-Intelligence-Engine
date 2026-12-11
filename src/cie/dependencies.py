"""Deterministic analysis of caller-supplied project dependency maps."""
from collections import defaultdict, deque


def analyze_dependency_map(nodes: list, dependencies: list) -> dict:
    """Analyze a directed graph where each edge means from depends on to."""
    if not isinstance(nodes, list) or not nodes:
        raise ValueError("nodes must be a non-empty list")
    if not isinstance(dependencies, list):
        raise ValueError("dependencies must be a list")
    labels = {}
    for node in nodes:
        if not isinstance(node, dict):
            raise ValueError("each node must be an object")
        node_id = node.get("id")
        if not isinstance(node_id, str) or not node_id.strip():
            raise ValueError("each node needs a non-empty string id")
        node_id = node_id.strip()
        if node_id in labels:
            raise ValueError("node IDs must be unique")
        label = node.get("label", node_id)
        if not isinstance(label, str):
            raise ValueError("node label must be text")
        labels[node_id] = label
    required = {key: set() for key in labels}
    dependents = defaultdict(set)
    edges = set()
    for edge in dependencies:
        if not isinstance(edge, dict):
            raise ValueError("each dependency must be an object")
        source, target = edge.get("from"), edge.get("to")
        if source not in labels or target not in labels:
            raise ValueError("dependency references an unknown node")
        if source == target:
            raise ValueError("a node cannot depend on itself")
        if (source, target) in edges:
            continue
        edges.add((source, target))
        required[source].add(target)
        dependents[target].add(source)
    remaining = {key: len(required[key]) for key in labels}
    ready = deque(sorted(key for key, count in remaining.items() if count == 0))
    order = []
    while ready:
        current = ready.popleft()
        order.append(current)
        for dependent in sorted(dependents[current]):
            remaining[dependent] -= 1
            if remaining[dependent] == 0:
                ready.append(dependent)
    cycle_nodes = sorted(key for key, count in remaining.items() if count > 0)
    impact = {}
    for key in labels:
        seen, pending = set(), list(dependents[key])
        while pending:
            candidate = pending.pop()
            if candidate in seen:
                continue
            seen.add(candidate)
            pending.extend(dependents[candidate] - seen)
        impact[key] = sorted(seen)
    return {
        "node_count": len(labels), "dependency_count": len(edges),
        "topological_order": order if not cycle_nodes else [],
        "has_cycles": bool(cycle_nodes), "cycle_affected_nodes": cycle_nodes,
        "nodes": [{"id": key, "label": labels[key], "depends_on": sorted(required[key]),
                   "required_by": sorted(dependents[key]), "downstream_impact": impact[key]}
                  for key in sorted(labels)],
        "limitations": ["Only caller-supplied nodes and edges are analyzed; no repository scan or automatic inference occurs.",
                        "Cycle-affected nodes identify the unresolved graph portion, not a minimal cycle path."],
    }
