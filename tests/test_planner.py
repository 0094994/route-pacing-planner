import csv
from datetime import date, datetime, timezone

import pytest

from route_pacing_planner import planner
from route_pacing_planner.cli import main
from route_pacing_planner.gpx import load_route
from route_pacing_planner.pacing import Run
from route_pacing_planner.units import IMPERIAL

from helpers import hills, write_gpx

RUNS = [Run(4 * 3600, 33, 500)]


@pytest.fixture
def gpx(tmp_path):
    return write_gpx(tmp_path / "r.gpx", hills(length_m=20_000, height=50), [("=CP1", 8000)])


def test_long_times_stay_in_hours():
    assert planner.clock(36.5 * 3600) == "36:30:00"


def test_eta_is_time_of_day():
    assert planner.time_of_day(planner.parse_start("08:00") + 7 * 3600) == "15:00"
    assert planner.time_of_day(planner.parse_start("08:00") + 36.5 * 3600) == "20:30"
    assert planner.parse_start("") is None
    with pytest.raises(planner.InputError):
        planner.parse_start("8am")


def test_date_and_time_add_night(gpx):
    route = load_route(gpx)
    parts, _ = planner.split(route, "interval", "5")
    assert planner.parse_date("21/12/2027") == planner.parse_date("2027-12-21") == date(2027, 12, 21)
    # Start times are read in this computer's time zone. Choose the one that is 23:00 UTC, which is dark
    # at the test route, so the test does not depend on where it is run.
    local = datetime(2027, 12, 21, 23, tzinfo=timezone.utc).astimezone()
    day, start_s = local.date(), local.hour * 3600 + local.minute * 60
    plain = planner.build(route, parts, RUNS, start_s=start_s)
    night = planner.build(route, parts, RUNS, start_s=start_s, start_date=day)
    assert planner.NO_NIGHT in plain.warnings and planner.NO_NIGHT not in night.warnings
    assert night.legs[-1].arrive_s > plain.legs[-1].arrive_s
    assert [r[9] for r in planner.rows(night)][0] == "5.0"
    with pytest.raises(planner.InputError):
        planner.parse_date("31/02/2027")


def test_typed_input():
    assert planner.parse_duration("4:30") == 16200 and planner.parse_duration("0:05:30") == 330
    assert planner.parse_stop("") == 0 and planner.parse_stop("2.5") == 150
    assert planner.parse_distances("5, 10;15 20") == [5, 10, 15, 20]
    assert planner.parse_waypoints("Top, of hill, 1.5, 2")[0].name == "Top,of hill"
    for bad, fn in (("4:75", planner.parse_duration), ("-1", planner.parse_stop),
                    ("a, 91, 0", planner.parse_waypoints)):
        with pytest.raises(planner.InputError):
            fn(bad)


def test_csv_matches_table_and_defuses_formulas(gpx, tmp_path):
    route = load_route(gpx)
    parts, _ = planner.split(route, "file")
    stops = {planner.segment_key(parts[0]): 600}
    result = planner.build(route, parts, RUNS, stops=stops, start_s=planner.parse_start("23:00"))
    table = planner.rows(result)
    assert table[0][-1] == "0:10:00"
    assert table[-1][7] == planner.clock(result.legs[-1].arrive_s)
    assert len(table[-1][8]) == 5 and result.start is None and table[-1][8] < "12:00"      # past midnight, no day marker
    planner.write_csv(tmp_path / "p.csv", result)
    saved = list(csv.reader(open(tmp_path / "p.csv", encoding="utf-8-sig")))
    assert saved[0] == list(planner.COLUMNS)
    assert saved[1][0] == "'=CP1" and saved[1][1:] == list(table[0][1:])


def test_unlikely_climb_is_flagged(tmp_path):
    route = load_route(write_gpx(tmp_path / "n.gpx", [(m, None) for m in range(0, 10_001, 100)]))
    parts, _ = planner.split(route, "interval", "5")
    climbs = {planner.segment_key(s): m for s, m in zip(parts, (100, 2000))}
    warnings = planner.build(route, parts, RUNS, climbs=climbs).warnings
    assert any("Check the climb for Segment 2:" in w for w in warnings)


def test_dry_run(gpx, tmp_path, capsys):
    out = tmp_path / "p.csv"
    assert main(["--dry-run", "--route", str(gpx), "--manual-run", "4:00:00,33,500",
                 "--every", "5", "--stops", "5", "--csv", str(out), "--config", str(tmp_path / "none")]) == 0
    text = capsys.readouterr().out
    assert "fade 0.5%/km (default)" in text and "0:05:00" in text and out.exists()
    assert main(["--dry-run", "--route", str(gpx)]) == 1
    assert "at least one recent run" in capsys.readouterr().err


def test_heat_needs_a_start_time(gpx):
    route = load_route(gpx)
    parts, _ = planner.split(route, "interval", "5")
    assert planner.NEED_TIME in planner.build(route, parts, RUNS, heat="Hot").warnings
    hot = planner.build(route, parts, RUNS, heat="Hot", start_s=12 * 3600)
    assert planner.NEED_TIME not in hot.warnings and hot.legs[0].hot_km > 0


def test_imperial_shows_miles_feet_and_min_per_mile(gpx, tmp_path):
    route = load_route(gpx)
    parts, _ = planner.split(route, "interval", "5", units=IMPERIAL)
    assert parts[0].end_km == pytest.approx(8.04672)
    metric = planner.build(route, parts, RUNS)
    imperial = planner.build(route, parts, RUNS, units=IMPERIAL)
    assert imperial.legs == metric.legs                      # only the display differs
    row, km_row = planner.rows(imperial)[0], planner.rows(metric)[0]
    assert row[1] == "5.00" and km_row[1] == "8.05"
    assert float(row[3]) == pytest.approx(parts[0].gain_m / 0.3048, abs=1)
    assert imperial.legs[0].pace_s * 1.609344 == pytest.approx(
        planner.parse_duration("0:0:0") + int(row[6].split(":")[0]) * 60 + int(row[6].split(":")[1]), abs=1)
    planner.write_csv(tmp_path / "p.csv", imperial)
    assert "Split mi" in (tmp_path / "p.csv").read_text(encoding="utf-8-sig").splitlines()[0]
    with pytest.raises(planner.InputError, match="20.00 mi is beyond"):
        planner.split(route, "distances", "20", units=IMPERIAL)


def test_cli_imperial(gpx, tmp_path, capsys):
    assert main(["--dry-run", "--units", "imperial", "--route", str(gpx), "--manual-run", "4:00:00,20,1500",
                 "--every", "3", "--config", str(tmp_path / "none")]) == 0
    out = capsys.readouterr().out
    assert "12.43 mi" in out and "Climb ft" in out and "0.805%/mi (default)" in out
