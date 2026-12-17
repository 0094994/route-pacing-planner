"""Command line. --dry-run prints a plan without opening a window."""
from __future__ import annotations

import argparse
import sys

from .shared.config import ConfigError

from . import planner
from .activity import load_activity
from .config import load_config
from .gpx import load_route
from .pacing import HEAT, Run
from .units import METRIC, UNITS


def parser():
    p = argparse.ArgumentParser(prog="route_pacing_planner", description="Pacing plan from a GPX route.")
    p.add_argument("--dry-run", action="store_true", help="print the plan here instead of opening the window")
    p.add_argument("--config", help="path to config.toml")
    p.add_argument("--route", help="GPX route file")
    p.add_argument("--run", action="append", default=[], metavar="FILE",
                   help="a recent run (.fit .tcx .gpx .zip); repeat for up to three or more")
    p.add_argument("--manual-run", action="append", default=[], metavar="TIME,KM,CLIMB",
                   help="a run typed in, e.g. 4:30:00,35,600")
    how = p.add_mutually_exclusive_group()
    how.add_argument("--every", type=float, metavar="KM", help="split at a fixed length")
    how.add_argument("--at", metavar="KM,KM", help="split at these distances from the start")
    how.add_argument("--legs", metavar="KM,KM", help="split into legs of these lengths")
    how.add_argument("--waypoints", action="store_true", help="split at the GPX file's waypoints")
    p.add_argument("--climbs", metavar="M,M", help="climb per segment, for routes without heights")
    p.add_argument("--stops", metavar="MIN,MIN", help="stop at the end of each segment, in order")
    p.add_argument("--fade", type=float, help="fade in percent per km")
    p.add_argument("--margin", default="0", metavar="PERCENT", help="safety margin on running time")
    p.add_argument("--units", default="metric", choices=list(UNITS),
                   help="imperial: distances in miles, climb in feet, fade per mile")
    p.add_argument("--heat", default="Cool", choices=list(HEAT), help="heat on the day")
    p.add_argument("--run-heat", default="", metavar="Cool,Hot", help="heat for each run, --run files first")
    p.add_argument("--date", default="", metavar="DD/MM/YYYY", help="start date; with --start, adds night")
    p.add_argument("--start", default="", metavar="HH:MM", help="start time, to show ETAs")
    p.add_argument("--csv", metavar="FILE", help="also save the plan as CSV")
    return p


def manual_run(text, units=METRIC):
    parts = text.split(",")
    if len(parts) != 3:
        raise planner.InputError("--manual-run takes TIME,KM,CLIMB")
    return Run(planner.parse_duration(parts[0]), units.km(planner.parse_number(parts[1], "Distance")),
               units.m(planner.parse_number(parts[2], "Climb")))


def dry_run(args):
    config, units = load_config(args.config), UNITS[args.units]
    if not args.route:
        raise planner.InputError("--dry-run needs --route")
    route = load_route(args.route)
    runs = [load_activity(f) for f in args.run] + [manual_run(t, units) for t in args.manual_run]
    heats = [h.strip().capitalize() for h in args.run_heat.split(",") if h.strip()]
    if len(heats) > len(runs) or any(h not in HEAT for h in heats):
        raise planner.InputError(f"--run-heat takes up to one of {', '.join(HEAT)} for each run.")
    runs = [Run(r.moving_s, r.dist_km, r.gain_m, r.start, r.night_factor, h, getattr(r, "afternoon", 1.0))
            for r, h in zip(runs, heats + ["Cool"] * len(runs))]
    if args.at or args.legs:
        parts, notes = planner.split(route, "distances", args.at or args.legs, sequential=bool(args.legs), units=units)
    elif args.waypoints:
        parts, notes = planner.split(route, "file", units=units)
    else:
        parts, notes = planner.split(route, "interval", str(args.every or units.d(config.split_km)), units=units)
    keys = [planner.segment_key(s) for s in parts]
    climbs = dict(zip(keys, (units.m(v) for v in planner.parse_distances(args.climbs or ""))))
    stops = {k: planner.parse_stop(t) for k, t in zip(keys, (args.stops or "").split(","))}
    fade = config.fade_percent_per_km if args.fade is None else args.fade / units.km_per
    result = planner.build(route, parts, runs, fade / 100, climbs, stops,
                           planner.parse_start(args.start), margin=planner.parse_margin(args.margin),
                           start_date=planner.parse_date(args.date), heat=args.heat, units=units)

    table = [planner.columns(units), *planner.rows(result)]
    widths = [max(len(r[i]) for r in table) for i in range(len(table[0]))]
    print(f"{route.name}: {units.d(route.length_km):.2f} {units.dist}")
    print(f"Fresh flat pace {planner.pace(units.pace(result.base.flat_pace_s))} /{units.dist}; "
          f"fade {round(units.fade(result.fade) * 100, 3):g}%/{units.dist} ({result.fade_source}); safety margin {result.margin * 100:g}%")
    for r in table:
        print("  ".join(c.ljust(w) if i == 0 else c.rjust(w) for i, (c, w) in enumerate(zip(r, widths))))
    for w in [*notes, *result.warnings]:
        print("Note:", w)
    print(planner.CAUTION)
    if args.csv:
        planner.write_csv(args.csv, result)
        print("Saved", args.csv)


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        if args.dry_run:
            dry_run(args)
        else:
            from . import ui
            ui.run(load_config(args.config))
    except (ValueError, ConfigError, OSError) as e:    # our input errors are all ValueErrors
        print(f"Error: {e}", file=sys.stderr)
        return 1
    return 0
