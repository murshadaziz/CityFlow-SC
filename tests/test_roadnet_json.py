"""Tests for the simplified road-network JSON loader."""

import json
from pathlib import Path

import pytest

from cityflow_lite.roadnet import load_roadnet
from cityflow_lite.routing import route


def test_sample_roadnet_loads_and_satisfies_rep_invariants() -> None:
    """Load the sample 2x2 network and verify its required identifiers and phases.

    Args: None.
    Returns: None.
    Raises: AssertionError if the sample network violates its contract.
    Requires (pre): examples/roadnet.json is present and valid.
    Ensures (post): The returned network contains four intersections and roads.
    """
    path = Path(__file__).parents[1] / "examples" / "roadnet.json"

    roadnet = load_roadnet(path)

    assert roadnet._check_rep()
    assert set(roadnet.get_roads()) == {"road_A", "road_B", "road_C", "road_D"}
    assert set(roadnet.get_intersections()) == {"int_1", "int_2", "int_3", "int_4"}
    lane_ids = {
        lane.get_lane_id()
        for road in roadnet.get_roads().values()
        for lane in road.get_lanes()
    }
    assert {"lane_N1", "lane_E1", "lane_N2", "lane_S2"} <= lane_ids
    expected_phases = {"NS_GREEN", "NS_YELLOW", "EW_GREEN", "EW_YELLOW"}
    for intersection in roadnet.get_intersections().values():
        phase_names = {
            phase["name"]
            for phase in intersection.get_traffic_light().get_lightphases()
        }
        assert phase_names == expected_phases


def test_malformed_json_raises_value_error(tmp_path: Path) -> None:
    """Reject malformed JSON input.

    Args: tmp_path: Temporary directory for the malformed input.
    Returns: None.
    Raises: AssertionError if malformed JSON is accepted.
    Requires (pre): The path is writable.
    Ensures (post): The loader reports malformed JSON as ValueError.
    """
    path = tmp_path / "malformed.json"
    path.write_text("{", encoding="utf-8")

    with pytest.raises(ValueError):
        load_roadnet(path)


def test_missing_required_field_raises_value_error(tmp_path: Path) -> None:
    """Reject JSON that omits a required root field.

    Args: tmp_path: Temporary directory for the incomplete input.
    Returns: None.
    Raises: AssertionError if incomplete JSON is accepted.
    Requires (pre): The path is writable.
    Ensures (post): Missing fields are reported as ValueError.
    """
    path = tmp_path / "missing.json"
    path.write_text(json.dumps({"roads": []}), encoding="utf-8")

    with pytest.raises(ValueError):
        load_roadnet(path)


def test_unknown_road_reference_raises_value_error(tmp_path: Path) -> None:
    """Reject a road link that references an unknown road.

    Args: tmp_path: Temporary directory for the invalid network input.
    Returns: None.
    Raises: AssertionError if an unknown road reference is accepted.
    Requires (pre): The sample network is valid JSON.
    Ensures (post): Unknown road references are reported as ValueError.
    """
    sample_path = Path(__file__).parents[1] / "examples" / "roadnet.json"
    document = json.loads(sample_path.read_text(encoding="utf-8"))
    document["intersections"][0]["roadLinks"][0]["startRoad"] = "road_missing"
    path = tmp_path / "unknown-road.json"
    path.write_text(json.dumps(document), encoding="utf-8")

    with pytest.raises(ValueError):
        load_roadnet(path)


def test_sample_roadnet_forms_connected_loop_for_all_intersections() -> None:
    """Verify every sample intersection has incoming and outgoing roads in a loop.

    Args: None.
    Returns: None.
    Raises: AssertionError if any intersection lacks an approach or loop routes fail.
    Requires (pre): examples/roadnet.json exists and satisfies its invariants.
    Ensures (post): road_A->road_C->road_D->road_B forms a clockwise cycle.
    """
    sample_path = Path(__file__).parents[1] / "examples" / "roadnet.json"
    roadnet = load_roadnet(sample_path)
    intersections = set(roadnet.get_intersections())

    incoming = {road.end_intersection for road in roadnet.get_roads().values()}
    outgoing = {road.start_intersection for road in roadnet.get_roads().values()}
    assert incoming == intersections
    assert outgoing == intersections

    assert route(roadnet, "road_A", "road_B") == (
        "road_A",
        "road_C",
        "road_D",
        "road_B",
    )
    assert route(roadnet, "road_B", "road_C") == (
        "road_B",
        "road_A",
        "road_C",
    )
