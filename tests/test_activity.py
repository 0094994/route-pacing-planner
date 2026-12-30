import zipfile
from datetime import datetime, timedelta, timezone

import pytest

from route_pacing_planner.activity import rough_fade, ActivityError, fill_distance, load_activity, summarise

from helpers import north, write_gpx

T0 = datetime(2026, 12, 1, 8, tzinfo=timezone.utc)


def stamp(s):
    return (T0 + timedelta(seconds=s)).strftime("%Y-%m-%dT%H:%M:%SZ")


def samples():
    """2 km at 3 m/s climbing 40 m, with a 5 minute stop in the middle: (seconds, metres, altitude)."""
    out = [(i * 10, i * 30.0, 100 + min(i * 30, 1000) * 0.04) for i in range(34)]
    t, d, a = out[-1]
    out.append((t + 300, d, a))
    out += [(t + 300 + i * 10, d + i * 30.0, a) for i in range(1, 34)]
    return out


def write_tcx(path, rows, padding="          "):
    points = "".join(f"<Trackpoint><Time>{stamp(t)}</Time><AltitudeMeters>{a}</AltitudeMeters>"
                     f"<DistanceMeters>{d}</DistanceMeters></Trackpoint>" for t, d, a in rows)
    path.write_text(padding + '<?xml version="1.0"?><TrainingCenterDatabase '
                    'xmlns="http://www.garmin.com/xmlschemas/TrainingCenterDatabase/v2"><Activities>'
                    f"<Activity><Lap><Track>{points}</Track></Lap></Activity></Activities>"
                    "</TrainingCenterDatabase>")
    return path


def test_tcx_moving_time_excludes_the_stop(tmp_path):
    a = load_activity(write_tcx(tmp_path / "r.tcx", samples()))
    assert a.dist_km == pytest.approx(1.98)
    assert a.elapsed_s - a.moving_s == 300
    assert a.gain_m == pytest.approx(39, abs=2)


def test_darkness_is_measured_from_position_and_time():
    def run_at(hour, where):
        t = datetime(2027, 12, 21, hour, tzinfo=timezone.utc)
        return summarise("r", [(t + timedelta(seconds=i * 10), i * 30.0, 100.0, where) for i in range(101)])

    london = (51.5, -0.13)
    assert (run_at(12, london).night_factor, run_at(12, london).dark_km) == (1.0, 0)
    night = run_at(22, london)
    assert night.dark_km == pytest.approx(3.0) and night.night_factor == pytest.approx(1.0801, abs=1e-3)
    assert run_at(22, None).night_factor == 1.0       # e.g. a treadmill: nothing to go on


def test_zip_is_read_without_extracting(tmp_path):
    tcx = write_tcx(tmp_path / "r.tcx", samples())
    with zipfile.ZipFile(tmp_path / "r.zip", "w") as z:
        z.write(tcx, "../../nasty/r.tcx")
    tcx.unlink()
    assert load_activity(tmp_path / "r.zip").dist_km == pytest.approx(1.98)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["r.zip"]


def test_gpx_with_times(tmp_path):
    p = tmp_path / "r.gpx"
    pts = "".join(f'<trkpt lat="{north(i * 30):.8f}" lon="0"><ele>100</ele><time>{stamp(i * 10)}</time></trkpt>'
                  for i in range(101))
    p.write_text(f'<?xml version="1.0"?><gpx version="1.1" creator="t"><trk><trkseg>{pts}</trkseg></trk></gpx>')
    a = load_activity(p)
    assert (a.dist_km, a.moving_s) == (pytest.approx(3.0, abs=0.01), 1000)


@pytest.mark.parametrize("split", ["", "</trk><trk>"], ids=["segments", "tracks"])
def test_gpx_breaks_do_not_add_distance_climb_or_moving_time(tmp_path, split):
    def segment(start, seconds, altitude):
        pts = "".join(f'<trkpt lat="{north(start + i * 30):.8f}" lon="0"><ele>{altitude}</ele>'
                      f'<time>{stamp(seconds + i * 10)}</time></trkpt>' for i in range(401))
        return f"<trkseg>{pts}</trkseg>"

    # Two 12 km recordings. The recorder was off during a 20 minute transfer.
    p = tmp_path / "two.gpx"
    p.write_text('<gpx version="1.1" creator="t"><trk>' + segment(0, 0, 100)
                 + split + segment(24000, 5200, 500) + "</trk></gpx>")
    a = load_activity(p)
    assert a.dist_km == pytest.approx(24, abs=0.01)
    assert a.elapsed_s == 9200
    assert a.moving_s == 8000
    assert a.gain_m == a.loss_m == 0
    assert a.fade == pytest.approx(0, abs=1e-6)


def test_gpx_short_segments_do_not_count_the_pause(tmp_path):
    # Even without a position change the moving-time window must restart.
    def segment(t, start, height):
        return (f'<trkseg><trkpt lat="{north(start)}" lon="0"><ele>{height}</ele><time>{stamp(t)}</time></trkpt>'
                f'<trkpt lat="{north(start + 6)}" lon="0"><ele>{height}</ele><time>{stamp(t+2)}</time></trkpt></trkseg>')

    p = tmp_path / "short.gpx"
    p.write_text('<gpx version="1.1" creator="t"><trk>' + segment(0, 0, 100)
                 + "<trkseg/>" + segment(12, 6, 50) + "</trk></gpx>")
    a = load_activity(p)
    assert a.moving_s == 4
    assert a.elapsed_s == 14
    assert a.loss_m == 0


def test_refusals(tmp_path):
    with pytest.raises(ActivityError, match="route rather than a run"):
        load_activity(write_gpx(tmp_path / "route.gpx", [(0, 100), (100, 100)]))
    with pytest.raises(ActivityError, match="no distance"):
        load_activity(write_tcx(tmp_path / "t.tcx", [(0, 0, 100), (600, 0, 100)]))
    (tmp_path / "bad.fit").write_bytes(b"nonsense")
    with pytest.raises(ActivityError, match="damaged"):
        load_activity(tmp_path / "bad.fit")
    with pytest.raises(ActivityError, match="use a .fit"):
        load_activity(tmp_path / "run.kml")


def test_sparse_distance_keeps_the_climb_between_points():
    """A watch that writes distance only occasionally (one point in 100 here)."""
    t0 = datetime(2015, 6, 1, 9, tzinfo=timezone.utc)
    rows = [(t0 + timedelta(seconds=i * 10), i * 30.0 if i % 100 == 0 else None,
             100.0 + 50 * (1 - abs((i % 20) - 10) / 10), (north(i * 30), 0.0)) for i in range(401)]
    a = summarise("r", rows)
    assert a.dist_km == pytest.approx(12.0) and a.moving_s == 4000
    assert a.gain_m == pytest.approx(1000, rel=0.1)          # twenty 50 m climbs
    filled = fill_distance(rows)
    assert len(filled) == 401 and filled[50][1] == pytest.approx(1500, rel=0.001)


def test_distance_that_updates_in_jumps_still_counts_as_moving():
    t0 = datetime(2018, 6, 1, 9, tzinfo=timezone.utc)
    # one sample a second, distance refreshed every 8 s at 2 m/s, then a 10 minute stop
    rows = [(t0 + timedelta(seconds=i), 16.0 * (min(i, 3600) // 8), 100.0, None) for i in range(4201)]
    assert summarise("r", rows).moving_s == pytest.approx(3600, abs=10)


def test_distance_is_measured_from_gps_when_none_is_recorded():
    t0 = datetime(2015, 6, 1, 9, tzinfo=timezone.utc)
    rows = [(t0 + timedelta(seconds=i * 10), None, 100.0, (north(i * 30), 0.0)) for i in range(101)]
    assert summarise("r", rows).dist_km == pytest.approx(3.0, rel=0.001)


def test_rough_fade():
    samples, t = [], 0.0
    for i in range(3001):                       # 30 km, 1% slower each km
        samples.append((T0 + timedelta(seconds=t), i * 10.0, 100.0, None))
        t += 3.6 * (1 + 0.01 * i / 100)
    assert rough_fade(samples) == pytest.approx(0.01, rel=0.05)
    assert rough_fade(samples[:1200]) is None   # too short to say
    partial = [(t, d, None if d < 3000 else h, p) for t, d, h, p in samples]
    assert summarise("run", partial).fade == pytest.approx(rough_fade(partial))
