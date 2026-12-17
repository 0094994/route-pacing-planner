import pytest

from route_pacing_planner.elevation import cumulative_climb
from route_pacing_planner.gpx import GpxError, load_route

from helpers import hills, write_gpx


def test_distance_and_climb(tmp_path):
    r = load_route(write_gpx(tmp_path / "r.gpx", hills()))
    assert r.length_km == pytest.approx(10.0, abs=0.01)
    assert r.gain_m == pytest.approx(500, rel=0.03)       # five 100 m climbs; summits round off slightly
    assert r.loss_m == pytest.approx(500, rel=0.03)


def test_jitter_does_not_inflate_climb(tmp_path):
    pts = hills(noise=2.0)
    naive = sum(max(0, b[1] - a[1]) for a, b in zip(pts, pts[1:]))
    r = load_route(write_gpx(tmp_path / "r.gpx", pts))
    assert naive > 1000                                    # what summing raw points would claim
    assert r.gain_m == pytest.approx(500, rel=0.04)


def test_small_ripples_ignored_but_steady_climb_kept():
    assert cumulative_climb([100, 102, 100, 102, 100])[0][-1] == 0
    assert cumulative_climb([100, 101, 102, 103, 104, 105])[0][-1] == 5
    assert cumulative_climb([100, 110, 108, 120])[0][-1] == 20   # a 2 m dip is noise: neither it nor the recovery counts
    assert cumulative_climb([100, 110, 100, 120])[0][-1] == 30


def test_waypoints_and_rte_files(tmp_path):
    r = load_route(write_gpx(tmp_path / "r.gpx", hills(), [("CP1", 3000)], tag="rte"))
    assert r.length_km == pytest.approx(10.0, abs=0.01)
    assert [w.name for w in r.waypoints] == ["CP1"]


@pytest.mark.parametrize("content,message", [
    ("not xml at all", "not a valid GPX"),
    ('<?xml version="1.0"?><gpx version="1.1" creator="t"></gpx>', "No track points"),
])
def test_bad_files(tmp_path, content, message):
    p = tmp_path / "bad.gpx"
    p.write_text(content)
    with pytest.raises(GpxError, match=message):
        load_route(p)


def test_no_elevation_is_flagged(tmp_path):
    r = load_route(write_gpx(tmp_path / "r.gpx", [(0, None), (100, None), (200, None)]))
    assert not r.has_elevation and r.length_km == pytest.approx(0.2)
