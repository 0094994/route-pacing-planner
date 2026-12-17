"""Keep the recent runs between sessions. Only the totals are saved: no file paths, no GPS."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from .shared.config import write_text_atomic
from .shared.paths import app_data_dir

from .config import APP_DIR
from .pacing import HEAT, Run
from .units import METRIC, UNITS


def default_path():
    return app_data_dir(APP_DIR) / "runs.json"


def save_runs(path, runs):
    data = [{"moving_s": r.moving_s, "dist_km": r.dist_km, "gain_m": r.gain_m,
             "start": r.start.isoformat() if r.start else None, "night_factor": r.night_factor,
             "heat": r.heat, "afternoon": r.afternoon, "include": r.include, "own_fade": r.own_fade} for r in runs]
    write_text_atomic(path, json.dumps(data, indent=2))


def load_runs(path):
    """(runs, problem). A damaged file is set aside, not overwritten, and reported."""
    path = Path(path)
    if not path.exists():
        return [], None
    try:
        runs = []
        for d in json.loads(path.read_text(encoding="utf-8")):
            run = Run(float(d["moving_s"]), float(d["dist_km"]), float(d["gain_m"]),
                      datetime.fromisoformat(d["start"]) if d["start"] else None,
                      float(d.get("night_factor", 1.0)),
                      d.get("heat", "Cool"), float(d.get("afternoon", 1.0)),
                      bool(d.get("include", True)),
                      None if d.get("own_fade") is None else float(d["own_fade"]))
            if not (run.moving_s > 0 and run.dist_km > 0 and run.gain_m >= 0 and 1 <= run.night_factor < 2
                    and run.heat in HEAT and 0 <= run.afternoon <= 1):
                raise ValueError("impossible run")
            runs.append(run)
        return runs, None
    except (ValueError, TypeError, KeyError):
        kept = path.with_suffix(".damaged.json")
        path.replace(kept)
        return [], f"Your saved runs couldn't be read, so please add them again. The old file is at {kept}."


def load_units(path):
    try:
        return UNITS[json.loads(Path(path).read_text(encoding="utf-8"))["units"]]
    except (OSError, ValueError, TypeError, KeyError):
        return METRIC      # only a display preference: fall back quietly


def save_units(path, units):
    write_text_atomic(path, json.dumps({"units": units.name}))
