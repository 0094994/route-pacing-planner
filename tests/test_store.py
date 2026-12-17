from datetime import datetime, timezone

from route_pacing_planner.pacing import Run
from route_pacing_planner.store import load_runs, save_runs


def test_runs_round_trip(tmp_path):
    runs = [Run(19141.0, 35.61, 954.2, datetime(2026, 12, 13, 8, tzinfo=timezone.utc), 1.05, "Hot", 0.4, False), Run(3600, 10, 0)]
    save_runs(tmp_path / "sub" / "runs.json", runs)
    assert load_runs(tmp_path / "sub" / "runs.json") == (runs, None)
    assert load_runs(tmp_path / "none.json") == ([], None)


def test_damaged_file_is_set_aside(tmp_path):
    path = tmp_path / "runs.json"
    for content in ("{not json", '[{"moving_s": 0, "dist_km": 1, "gain_m": 0, "start": null}]', '{"a": 1}'):
        path.write_text(content)
        runs, problem = load_runs(path)
        assert runs == [] and "add them again" in problem
        assert not path.exists() and (tmp_path / "runs.damaged.json").read_text() == content
