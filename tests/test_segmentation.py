import pytest

from route_pacing_planner.gpx import load_route
from route_pacing_planner.models import Waypoint
from route_pacing_planner.segmentation import (SegmentationError, custom_distances, fixed_interval,
                                               from_waypoints, segments)

from helpers import hills, north, write_gpx


@pytest.fixture
def route(tmp_path):
    return load_route(write_gpx(tmp_path / "r.gpx", hills()))


def kms(b):
    return [round(x.km, 2) for x in b.items]


def wp(name, metres, east=0.0):
    return Waypoint(name, north(metres), east)


def test_fixed_interval_keeps_remainder(route):
    assert kms(fixed_interval(route, 4)) == [0, 4, 8, 10.0]
    assert len(segments(route, fixed_interval(route, 5))) == 2      # no empty last segment


def test_segment_climb_adds_up(route):
    parts = segments(route, fixed_interval(route, 1.7))
    assert sum(s.gain_m for s in parts) == pytest.approx(route.gain_m)
    assert sum(s.dist_km for s in parts) == pytest.approx(route.length_km)


def test_custom_distances(route):
    assert kms(custom_distances(route, [9, 5, 5])) == [0, 5, 9, 10.0]
    assert kms(custom_distances(route, [5, 4], sequential=True)) == [0, 5, 9, 10.0]
    with pytest.raises(SegmentationError, match="beyond the end"):
        custom_distances(route, [5, 12])
    with pytest.raises(SegmentationError):
        custom_distances(route, [-1])


def test_waypoints_and_off_route_warning(route):
    b = from_waypoints(route, [wp("A", 3000), Waypoint("Typo", north(5000), 0.01), wp("B", 7000)])
    assert kms(b) == [0, 3.0, 7.0, 10.0]
    assert [s.label for s in segments(route, b)] == ["A", "B", "Finish"]
    assert "Typo" in b.warnings[0] and "left out" in b.warnings[0]


def test_duplicate_waypoint_is_merged_not_zero_length(route):
    b = from_waypoints(route, [wp("A", 3000), wp("A again", 3010)])
    assert len(b.items) == 3 and "merged" in b.warnings[0]


def test_out_and_back(tmp_path):
    pts = [(m, 100.0) for m in range(0, 5001, 10)] + [(m, 100.0) for m in range(4990, -1, -10)]
    r = load_route(write_gpx(tmp_path / "o.gpx", pts))
    ordered = from_waypoints(r, [wp("Out", 2000), wp("Turn", 5000), wp("Back", 2000)])
    assert kms(ordered) == [0, 2.0, 5.0, 8.0, 10.0]
    assert any("Out: the route passes it 2 times" in w for w in ordered.warnings)
    unordered = from_waypoints(r, [wp("Mid", 2000)], in_route_order=False)
    assert "passes it 2 times" in unordered.warnings[0]
