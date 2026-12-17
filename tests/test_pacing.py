import time
from datetime import datetime, timezone

import pytest

from route_pacing_planner.gpx import load_route
from route_pacing_planner.pacing import PacingError, Run, baseline, plan, steep_factor
from route_pacing_planner.segmentation import (SegmentationError, fixed_interval, segments,
                                               with_climb)

from helpers import hills, write_gpx

NOW = datetime(2026, 12, 17)
SHEET_RUN = Run(moving_s=2 * 3600 + 58 * 60 + 23, dist_km=28.66, gain_m=213)


@pytest.fixture
def route(tmp_path):
    return load_route(write_gpx(tmp_path / "r.gpx", hills(length_m=40_000, height=50)))


def test_flat_pace_matches_the_worked_example():
    assert baseline([SHEET_RUN], NOW, fade=0).flat_pace_s == pytest.approx(5 * 60 + 52, abs=1)


def test_runs_are_pooled_not_averaged():
    runs = [Run(3600, 10, 0), Run(14400, 30, 500)]        # effort 10 km and 34 km
    assert baseline(runs, NOW, fade=0).flat_pace_s == pytest.approx(18000 / 44)


def test_baseline_warnings():
    assert "0 of the recommended 3" in baseline([SHEET_RUN], NOW).warnings[0]
    good = [Run(14400, 33, 500, datetime(2026, 12, 1))] * 3
    assert baseline(good, NOW).warnings == []
    old = [Run(14400, 33, 500, datetime(2026, 6, 1))] * 3
    assert "12 weeks" in baseline(old, NOW).warnings[0]
    with pytest.raises(PacingError):
        baseline([], NOW)


def test_steep_penalty():
    assert [steep_factor(r) for r in (10, 30, 40, 200)] == pytest.approx([1, 1, 1.02, 1.10])


def test_flat_segment_with_fade(tmp_path):
    flat = load_route(write_gpx(tmp_path / "f.gpx", [(m, 100.0) for m in range(0, 10_001, 100)]))
    base = baseline([Run(3600, 10, 0)], NOW, fade=0)
    one, = plan(flat, segments(flat, fixed_interval(flat, 20)), base)
    assert one.run_s == pytest.approx(360 * flat.length_km * (1 + 0.005 * flat.length_km / 2))


def test_total_does_not_depend_on_segmentation(route):
    base = baseline([SHEET_RUN], NOW)                     # climb rate below the steep threshold
    totals = [plan(route, segments(route, fixed_interval(route, n)), base)[-1].arrive_s
              for n in (4, 8, 40)]
    assert totals == pytest.approx([totals[0]] * 3, rel=1e-6)


def test_stops_count_towards_later_arrivals(route):
    base = baseline([SHEET_RUN], NOW)
    parts = segments(route, fixed_interval(route, 10))
    moving = plan(route, parts, base)
    legs = plan(route, parts, base, stops_s={0: 300, 3: 999})
    assert legs[0].arrive_s == moving[0].arrive_s          # the stop comes after arriving
    assert legs[-1].arrive_s == pytest.approx(moving[-1].arrive_s + 300)   # none at the finish


@pytest.mark.parametrize("fade", [0.0, 0.005, 0.008])
def test_replanning_the_baseline_route_gives_the_run_back(tmp_path, fade):
    r = load_route(write_gpx(tmp_path / "f.gpx", [(m, 100.0) for m in range(0, 36_001, 500)]))
    base = baseline([Run(5 * 3600, r.length_km, 0)], NOW, fade)
    legs = plan(r, segments(r, fixed_interval(r, 10)), base, fade)
    assert legs[-1].arrive_s == pytest.approx(5 * 3600)


def test_typed_climb_for_a_route_without_heights(tmp_path):
    def legs_for(points, gains=None):
        r = load_route(write_gpx(tmp_path / "n.gpx", points))
        parts = segments(r, fixed_interval(r, 5))
        if gains:
            parts = with_climb(parts, gains)
        return plan(r, parts, baseline([SHEET_RUN], NOW))

    bare = [(m, None) for m in range(0, 10_001, 100)]
    with pytest.raises(PacingError, match="Enter the climb"):
        legs_for(bare)
    with pytest.raises(SegmentationError):
        legs_for(bare, [100])
    flat = legs_for([(m, 100.0) for m, _ in bare])
    typed = legs_for(bare, [100, 0])
    assert typed[0].run_s / flat[0].run_s == pytest.approx(5.8 / 5, rel=1e-3)
    assert typed[1].run_s == pytest.approx(flat[1].run_s)


def test_safety_margin_slows_running_but_not_stops(route):
    base = baseline([SHEET_RUN], NOW)
    parts = segments(route, fixed_interval(route, 20))
    plain = plan(route, parts, base, stops_s={0: 600})
    padded = plan(route, parts, base, stops_s={0: 600}, margin=0.1)
    assert padded[-1].arrive_s - 600 == pytest.approx((plain[-1].arrive_s - 600) * 1.1)


def test_night_slows_only_the_dark_part(route):
    base = baseline([SHEET_RUN], NOW)
    parts = segments(route, fixed_interval(route, 10))
    day = plan(route, parts, base)
    noon = plan(route, parts, base, start=datetime(2027, 6, 21, 12, tzinfo=timezone.utc))
    assert noon[0].arrive_s == day[0].arrive_s and noon[0].dark_km == 0
    midnight = plan(route, parts, base, start=datetime(2027, 12, 21, 0, tzinfo=timezone.utc))
    assert midnight[0].dark_km == pytest.approx(10)
    assert midnight[0].run_s / day[0].run_s == pytest.approx(1.0804, abs=1e-3)
    dusk = plan(route, parts, base, start=datetime(2027, 12, 21, 17, tzinfo=timezone.utc))    # equator: dark about 18:00
    assert 0 < dusk[0].dark_km < 10                    # night falls part way through


def test_a_dark_run_gives_a_faster_daylight_pace():
    day = baseline([Run(3600, 10, 0)], NOW).flat_pace_s
    assert baseline([Run(3600, 10, 0, night_factor=1.08)], NOW).flat_pace_s == pytest.approx(day / 1.08)


def test_heat_slows_only_the_afternoon(route):
    base = baseline([SHEET_RUN], NOW)
    parts = segments(route, fixed_interval(route, 10))
    cool = plan(route, parts, base, start_clock_s=13 * 3600)
    hot = plan(route, parts, base, heat="Hot", start_clock_s=13 * 3600)
    assert hot[0].run_s == pytest.approx(cool[0].run_s * 1.15) and hot[0].hot_km == pytest.approx(10)
    early = plan(route, parts, base, heat="Hot", start_clock_s=6 * 3600)
    assert early[0].run_s == plan(route, parts, base)[0].run_s       # done before noon
    assert plan(route, parts, base, heat="Hot")[0].hot_km == 0       # no start time, no heat


def test_a_hot_run_gives_a_faster_cool_pace():
    cool = baseline([Run(3600, 10, 0)], NOW).flat_pace_s
    assert baseline([Run(3600, 10, 0, heat="Hot")], NOW).flat_pace_s == pytest.approx(cool / 1.15)
    half = baseline([Run(3600, 10, 0, heat="Hot", afternoon=0.5)], NOW).flat_pace_s
    assert half == pytest.approx(cool / 1.075)


def test_a_very_detailed_route_plans_quickly(tmp_path):
    r = load_route(write_gpx(tmp_path / "big.gpx", hills(length_m=100_000, step=2, height=50)))
    began = time.perf_counter()
    plan(r, segments(r, fixed_interval(r, 10)), baseline([SHEET_RUN], NOW))
    assert len(r.points) == 50_001 and time.perf_counter() - began < 5


def test_unticked_runs_are_not_used():
    good, bad = Run(3600, 10, 0), Run(7200, 40, 0, include=False)
    base = baseline([good, bad], NOW)
    assert base.flat_pace_s == baseline([good], NOW).flat_pace_s and base.longest_km == 10
    assert any("Only one run" in w for w in base.warnings)
    with pytest.raises(PacingError, match="Tick at least one"):
        baseline([bad], NOW)
