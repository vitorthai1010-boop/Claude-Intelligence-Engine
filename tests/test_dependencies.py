import pytest

from cie.dependencies import analyze_dependency_map


def test_dependency_order_places_prerequisites_first():
    result = analyze_dependency_map(
        [{"id": "app"}, {"id": "api"}, {"id": "db"}],
        [{"from": "app", "to": "api"}, {"from": "api", "to": "db"}],
    )
    assert result["topological_order"] == ["db", "api", "app"]
    assert result["has_cycles"] is False


def test_dependency_map_reports_transitive_downstream_impact():
    result = analyze_dependency_map(
        [{"id": "frontend"}, {"id": "service"}, {"id": "database"}],
        [{"from": "frontend", "to": "service"}, {"from": "service", "to": "database"}],
    )
    database = next(node for node in result["nodes"] if node["id"] == "database")
    assert database["downstream_impact"] == ["frontend", "service"]


def test_dependency_map_detects_cycles():
    result = analyze_dependency_map(
        [{"id": "a"}, {"id": "b"}, {"id": "c"}],
        [{"from": "a", "to": "b"}, {"from": "b", "to": "a"}, {"from": "c", "to": "a"}],
    )
    assert result["has_cycles"] is True
    assert result["topological_order"] == []
    assert result["cycle_affected_nodes"] == ["a", "b", "c"]


def test_duplicate_edges_are_counted_once():
    result = analyze_dependency_map(
        [{"id": "app"}, {"id": "lib"}],
        [{"from": "app", "to": "lib"}, {"from": "app", "to": "lib"}],
    )
    assert result["dependency_count"] == 1


@pytest.mark.parametrize(
    "nodes,edges",
    [
        ([], []),
        ([{"id": "a"}, {"id": "a"}], []),
        ([{"id": "a"}], [{"from": "a", "to": "missing"}]),
        ([{"id": "a"}], [{"from": "a", "to": "a"}]),
        ([{"id": ""}], []),
        ([{"id": "a"}], "not a list"),
    ],
)
def test_invalid_dependency_maps_are_rejected(nodes, edges):
    with pytest.raises(ValueError):
        analyze_dependency_map(nodes, edges)
