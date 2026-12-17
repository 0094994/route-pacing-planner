"""Glue shared by the window and the command line: typed input, building a plan, table, CSV."""
from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta, timezone

from . import pacing, segmentation
from .models import Waypoint
from .units import METRIC, Units

def columns(units=METRIC):
    return ("Segment", f"Split {units.dist}", f"Total {units.dist}", f"Climb {units.height}",
            f"{units.height}/{units.dist}", "Split time", f"Pace /{units.dist}", "Elapsed", "ETA",
            f"Dark {units.dist}", "Stop")


COLUMNS = columns()
CAUTION = "These are estimates: a finish can easily be 10% faster or slower."
NEED_TIME = "Heat is not included: enter a start time to add it."
NO_NIGHT = "Night is not included: enter the start date and time to add it."


class InputError(ValueError):
    pass


def parse_duration(text):
    """'h:mm:ss' or 'h:mm' to seconds. Two parts are hours and minutes."""
    m = re.fullmatch(r"\s*(\d+):([0-5]?\d)(?::([0-5]?\d))?\s*", text)
    if not m:
        raise InputError(f"'{text}' is not a time. Use h:mm:ss or h:mm.")
    return int(m[1]) * 3600 + int(m[2]) * 60 + int(m[3] or 0)


def parse_stop(text):
    """Minutes ('5', '2.5') or h:mm:ss. Blank means no stop."""
    text = text.strip()
    if not text:
        return 0.0
    if ":" in text:
        return float(parse_duration(text))
    return parse_number(text, "Stop minutes") * 60


def parse_number(text, what):
    try:
        value = float(text.strip())
    except ValueError:
        value = -1.0
    if not 0 <= value < 1e6:
        raise InputError(f"{what}: '{text}' should be a number of zero or more.")
    return value


def parse_margin(text):
    """Percent to a fraction. Blank means none."""
    if not text.strip():
        return 0.0
    value = parse_number(text.strip().rstrip("%"), "Safety margin")
    if value > 50:
        raise InputError("Safety margin should be between 0 and 50%.")
    return value / 100


def parse_distances(text):
    parts = [p for p in re.split(r"[,;\s]+", text) if p]
    return [parse_number(p, "Distance") for p in parts]


def parse_waypoints(text):
    """One 'name, latitude, longitude' per line."""
    out = []
    for n, line in enumerate(filter(str.strip, text.splitlines()), 1):
        parts = [p.strip() for p in line.split(",")]
        try:
            name, lat, lon = ",".join(parts[:-2]) or f"Point {n}", float(parts[-2]), float(parts[-1])
        except (ValueError, IndexError):
            raise InputError(f"Waypoint line {n} should be: name, latitude, longitude") from None
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise InputError(f"Waypoint line {n}: those coordinates don't exist.")
        out.append(Waypoint(name, lat, lon))
    return out


def parse_start(text):
    """Start time of day as HH:MM, in seconds after midnight. Blank means not given."""
    if not text.strip():
        return None
    m = re.fullmatch(r"\s*([01]?\d|2[0-3]):([0-5]\d)\s*", text)
    if not m:
        raise InputError("Start time should be HH:MM on the 24-hour clock, e.g. 08:00.")
    return int(m[1]) * 3600 + int(m[2]) * 60


def parse_date(text):
    """Blank, DD/MM/YYYY or YYYY-MM-DD."""
    text = text.strip()
    if not text:
        return None
    for fmt in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            day = datetime.strptime(text, fmt).date()
        except ValueError:
            continue
        if 2000 <= day.year <= 2100:
            return day
    raise InputError("Start date should be DD/MM/YYYY, e.g. 20/03/2027.")


def split(route, mode, text="", sequential=False, units=METRIC):
    """mode: 'interval', 'distances', 'file' (the GPX's waypoints) or 'typed'.
    Distances in `text` are in `units`."""
    if mode == "interval":
        every = units.km(parse_number(text, "Split length"))
        bounds = segmentation.fixed_interval(route, every)
    elif mode == "distances":
        values = [units.km(v) for v in parse_distances(text)]
        end = sum(values) if sequential else max(values, default=0)
        if end > route.length_km + segmentation.MIN_SEGMENT_KM:
            raise InputError(f"{units.d(end):.2f} {units.dist} is beyond the end of the route "
                             f"({units.d(route.length_km):.2f} {units.dist}).")
        bounds = segmentation.custom_distances(route, values, sequential)
    elif mode == "file":
        bounds = segmentation.from_waypoints(route, route.waypoints, in_route_order=False, units=units)
    elif mode == "typed":
        bounds = segmentation.from_waypoints(route, parse_waypoints(text), units=units)
    else:
        raise InputError(f"Unknown split mode: {mode}")
    return segmentation.segments(route, bounds), bounds.warnings


def segment_key(seg):
    """Lets typed stops and climbs survive a re-split that keeps the same checkpoint."""
    return round(seg.start_km, 2), round(seg.end_km, 2)


@dataclass
class Result:
    legs: list
    base: pacing.Baseline
    fade: float
    warnings: list[str] = field(default_factory=list)
    start_s: int | None = None      # start time of day, for ETAs
    margin: float = 0.0
    start: datetime | None = None  # date and time in UTC; set when night is included
    heat: str = "Cool"
    units: Units = METRIC

    @property
    def fade_source(self):
        return "default" if abs(self.fade - pacing.FADE_PER_KM) < 1e-9 else "custom"


def build(route, parts, runs, fade=pacing.FADE_PER_KM, climbs=None, stops=None, start_s=None, now=None, margin=0.0, start_date=None,
          heat="Cool", units=METRIC):
    """`climbs` (metres) and `stops` (seconds) are keyed by segment_key."""
    base = pacing.baseline(runs, now, fade)
    warnings = list(base.warnings)
    if not route.has_elevation:
        climbs = climbs or {}
        missing = [s.label for s in parts if segment_key(s) not in climbs]
        if missing:
            raise InputError("This route has no heights. Enter the climb for: " + ", ".join(missing))
        parts = segmentation.with_climb(parts, [climbs[segment_key(s)] for s in parts])
    steep = [s.label for s in parts if s.climb_rate > 300]
    if steep:
        warnings.append(f"Check the climb for {', '.join(steep)}: over {units.rate(300):,.0f} {units.height} "
                        f"per {units.word} is very unlikely.")
    stops_by_index = {i: (stops or {}).get(segment_key(s), 0.0) for i, s in enumerate(parts)}
    start = None
    if start_date and start_s is not None:    # read in this computer's time zone, then kept in UTC
        local = datetime.combine(start_date, time()) + timedelta(seconds=start_s)
        start = local.astimezone(timezone.utc)
    legs = pacing.plan(route, parts, base, fade, stops_by_index, margin, start, heat, start_s)
    if start is None:
        warnings.append(NO_NIGHT)
    if heat != "Cool" and start_s is None:
        warnings.append(NEED_TIME)
    if warning := pacing.extrapolation_warning(route, base, units):
        warnings.append(warning)
    return Result(legs, base, fade, warnings, start_s, margin, start, heat, units)


def clock(seconds):
    s = int(seconds + 0.5)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}"


def pace(seconds):
    s = int(seconds + 0.5)
    return f"{s // 60}:{s % 60:02d}"


def time_of_day(seconds):
    """HH:MM on the 24-hour clock, whichever day of the race it is."""
    minutes = int(seconds / 60 + 0.5) % (24 * 60)
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def eta(result, seconds):
    if result.start:      # real clock time, so a clock change during the race is allowed for
        return (result.start + timedelta(seconds=seconds)).astimezone().strftime("%H:%M")
    return "" if result.start_s is None else time_of_day(result.start_s + seconds)


def rows(result):
    u = result.units
    return [(l.segment.label, f"{u.d(l.segment.dist_km):.2f}", f"{u.d(l.segment.end_km):.2f}",
             f"{u.h(l.segment.gain_m):.0f}", f"{u.rate(l.segment.climb_rate):.0f}", clock(l.run_s),
             pace(u.pace(l.pace_s)), clock(l.arrive_s), eta(result, l.arrive_s),
             f"{u.d(l.dark_km):.1f}" if l.dark_km else "", clock(l.stop_s) if l.stop_s else "")
            for l in result.legs]


def _safe(cell):
    """Stop a spreadsheet treating a name from a GPX file as a formula."""
    return "'" + cell if cell.startswith(("=", "+", "-", "@", "\t", "\r")) else cell


def write_csv(path, result):
    with open(path, "w", newline="", encoding="utf-8-sig") as f:    # BOM so Excel reads accents
        out = csv.writer(f)
        out.writerow(columns(result.units))
        out.writerows([_safe(r[0]), *r[1:]] for r in rows(result))
