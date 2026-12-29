"""Read a recorded run (.fit, .tcx, .gpx, or a .zip holding one) into the totals pacing needs."""
from __future__ import annotations

import io
import zipfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import fitdecode
import gpxpy
from gpxpy.geo import haversine_distance

from .elevation import cumulative_climb, smooth
from .pacing import HEAT_FROM_S, HEAT_TO_S, effort_km, night_multiplier, steep_factor
from .sun import is_dark

MOVE_STEP_M = 10.0                  # judge speed over at least this far: some watches update distance in jumps
STOPPED_BELOW_MS = 0.3              # slower than this (about 55 min/km) counts as standing still
FADE_BLOCK_KM = 5.0
MAX_UNZIPPED_BYTES = 100_000_000
SEMICIRCLE = 180 / 2 ** 31            # FIT stores positions in these units
TYPES = (".fit", ".tcx", ".gpx")     # preference order inside a zip


class ActivityError(ValueError):
    """A problem with the file, worded for the person who chose it."""


@dataclass
class Activity:
    source: str
    start: datetime
    moving_s: float
    elapsed_s: float
    dist_km: float
    gain_m: float
    loss_m: float
    night_factor: float = 1.0
    dark_km: float = 0.0
    afternoon: float = 1.0
    fade: float | None = None       # rough, per km; a clue for the runner, never used in the plan
    warnings: list[str] = field(default_factory=list)


def _fit_samples(data):
    """(time, cumulative metres or None, altitude or None, (lat, lon) or None)"""
    with fitdecode.FitReader(io.BytesIO(data)) as fit:
        for frame in fit:
            if isinstance(frame, fitdecode.FitDataMessage) and frame.name == "record":
                def get(*names):
                    for n in names:
                        if frame.has_field(n) and frame.get_value(n) is not None:
                            return frame.get_value(n)
                when = get("timestamp")
                if when is not None:
                    lat, lon = get("position_lat"), get("position_long")
                    where = (lat * SEMICIRCLE, lon * SEMICIRCLE) if lat is not None and lon is not None else None
                    yield when, get("distance"), get("enhanced_altitude", "altitude"), where


def _tcx_samples(data):
    root = ET.fromstring(data.lstrip())          # some exporters pad the start of the file
    ns = root.tag[: root.tag.index("}") + 1] if root.tag.startswith("{") else ""
    for tp in root.iter(f"{ns}Trackpoint"):
        when, dist, alt = (tp.findtext(f"{ns}{t}") for t in ("Time", "DistanceMeters", "AltitudeMeters"))
        lat, lon = (tp.findtext(f"{ns}Position/{ns}{t}") for t in ("LatitudeDegrees", "LongitudeDegrees"))
        if when:
            yield (datetime.fromisoformat(when.strip().replace("Z", "+00:00")),
                   float(dist) if dist else None, float(alt) if alt else None,
                   (float(lat), float(lon)) if lat and lon else None)


def _gpx_segments(data):
    """One list per continuous recording, with distance cumulative across the activity."""
    doc = gpxpy.parse(data.decode("utf-8-sig"))
    total = 0.0
    for seg in (s for track in doc.tracks for s in track.segments):
        rows, last = [], None
        for p in seg.points:
            if last is None and p.time is None:
                continue
            if last is not None:
                total += haversine_distance(last.latitude, last.longitude, p.latitude, p.longitude)
            last = p
            if p.time is not None:
                rows.append((p.time, total, p.elevation, (p.latitude, p.longitude)))
        if rows:
            total = rows[-1][1]      # exclude any untimed tail, but keep points between timestamps
            yield rows


_READERS = {".fit": _fit_samples, ".tcx": _tcx_samples}


def _unzip(path):
    try:
        with zipfile.ZipFile(path) as z:            # read in memory; nothing is extracted to disk
            for suffix in TYPES:
                for info in z.infolist():
                    if info.filename.lower().endswith(suffix):
                        if info.file_size > MAX_UNZIPPED_BYTES:
                            raise ActivityError(f"The activity inside {path.name} is too large.")
                        return suffix, z.read(info)
    except (zipfile.BadZipFile, RuntimeError) as e:
        raise ActivityError(f"{path.name} could not be opened as a zip file.") from e
    raise ActivityError(f"{path.name} holds no .fit, .tcx or .gpx file.")


def load_activity(path):
    path = Path(path)
    suffix = path.suffix.lower()
    try:
        if suffix == ".zip":
            suffix, data = _unzip(path)
        elif suffix in TYPES:
            data = path.read_bytes()
        else:
            raise ActivityError(f"{path.name}: use a .fit, .tcx, .gpx or .zip file.")
        segments = None
        if suffix == ".gpx":
            segments = list(_gpx_segments(data))
            samples = [s for segment in segments for s in segment]
        else:
            samples = list(_READERS[suffix](data))
    except ActivityError:
        raise
    except OSError as e:
        raise ActivityError(f"Could not open {path.name}: {e.strerror}") from e
    except Exception as e:  # each parser raises its own unrelated types
        raise ActivityError(f"{path.name} is damaged or not a valid {suffix} activity.") from e
    return summarise(path.name, samples, segments=segments)


def _darkness(samples):
    """(average night slow-down, km run in the dark). Without a position, daylight is assumed."""
    here = next((s[3] for s in samples if s[3]), None)
    first = samples[0][1]
    total = weighted = dark = 0.0
    for a, b in zip(samples, samples[1:]):
        step = (b[1] - a[1]) / 1000.0
        if step <= 0:
            continue
        when = b[0] if b[0].tzinfo else b[0].replace(tzinfo=timezone.utc)
        factor = 1.0
        if here and is_dark(when, *here):
            factor = night_multiplier((b[1] - first) / 1000.0)
            dark += step
        total += step
        weighted += step * factor
    return (weighted / total if total else 1.0), dark


def _afternoon_share(samples):
    """Share of the distance covered between 12:00 and 17:00, in this computer's time zone."""
    total = hot = 0.0
    for a, b in zip(samples, samples[1:]):
        step = b[1] - a[1]
        if step <= 0:
            continue
        when = b[0] if b[0].tzinfo else b[0].replace(tzinfo=timezone.utc)
        local = when.astimezone()
        total += step
        if HEAT_FROM_S <= local.hour * 3600 + local.minute * 60 + local.second <= HEAT_TO_S:
            hot += step
    return hot / total if total else 0.0


def fill_distance(samples):
    """Give every sample a distance. Some watches record it on only a few points; the gaps are
    shared out along the GPS track (or by time without one), keeping the watch's own figures."""
    known = [i for i, s in enumerate(samples) if s[1] is not None]
    if len(known) < 2:      # none recorded at all: measure it from the GPS track
        total, last, out = 0.0, None, []
        for s in samples:
            if s[3]:
                total += haversine_distance(*last, *s[3]) if last else 0.0
                last = s[3]
                out.append((s[0], total, *s[2:]))
        return out
    if len(known) < 2 or len(known) == len(samples):
        return [s for s in samples if s[1] is not None]
    out = list(samples)
    for i in range(known[0]):
        out[i] = (out[i][0], samples[known[0]][1], *out[i][2:])
    for i in range(known[-1] + 1, len(out)):
        out[i] = (out[i][0], samples[known[-1]][1], *out[i][2:])
    for a, b in zip(known, known[1:]):
        if b == a + 1:
            continue
        path, last = [0.0], samples[a][3]
        for i in range(a + 1, b + 1):
            here = samples[i][3]
            moved = haversine_distance(*last, *here) if here and last else 0.0
            last = here or last
            path.append(path[-1] + moved)
        if path[-1] <= 0:
            path = [(samples[i][0] - samples[a][0]).total_seconds() for i in range(a, b + 1)]
        span = samples[b][1] - samples[a][1]
        for i in range(a + 1, b):
            share = path[i - a] / path[-1] if path[-1] else 0.0
            out[i] = (out[i][0], samples[a][1] + span * share, *out[i][2:])
    return out


def _moving_seconds(samples):
    moving, since = 0.0, samples[0]
    for i, s in enumerate(samples[1:], 1):
        gone, dt = s[1] - since[1], (s[0] - since[0]).total_seconds()
        if gone >= MOVE_STEP_M or i == len(samples) - 1:
            if dt > 0 and gone / dt >= STOPPED_BELOW_MS:
                moving += dt
            else:      # mostly standing, but count the last interval if that one was moving
                prev = samples[i - 1]
                last = (s[0] - prev[0]).total_seconds()
                if last > 0 and (s[1] - prev[1]) / last >= STOPPED_BELOW_MS:
                    moving += last
            since = s
    return moving


def _profile(samples):
    s = [x for x in samples if x[2] is not None]
    if not s:
        return [], [], [], []
    km = [(x[1] - s[0][1]) / 1000.0 for x in s]
    gain, loss = cumulative_climb(smooth([x[2] for x in s], km))
    return s, km, gain, loss


def _fade_blocks(s, km, gain, offset):
    i0 = 0
    for i in range(1, len(s)):
        if km[i] - km[i0] >= FADE_BLOCK_KM or i == len(s) - 1:
            d = km[i] - km[i0]
            if d > FADE_BLOCK_KM / 2:
                climb = gain[i] - gain[i0]
                pace = _moving_seconds(s[i0:i + 1]) / effort_km(d, climb) / steep_factor(climb / d)
                yield offset + (km[i] + km[i0]) / 2, pace, d
            i0 = i


def rough_fade(samples):
    s, km, gain, _ = _profile(samples)
    return _fade(list(_fade_blocks(s, km, gain, 0)))


def _fade(blocks):
    """How much this run slowed per km, as a share of its starting pace: the slope of
    effort pace over 5 km blocks. None if the run is too short to say. One run is noisy
    (stops, mud and heat all look like fade), so it is only ever shown, not used."""
    if len(blocks) < 4:
        return None
    total = sum(w for _, _, w in blocks)
    mx = sum(x * w for x, _, w in blocks) / total
    my = sum(y * w for _, y, w in blocks) / total
    slope = (sum(w * (x - mx) * (y - my) for x, y, w in blocks)
             / sum(w * (x - mx) ** 2 for x, _, w in blocks))
    fresh = my - slope * mx
    return slope / fresh if fresh > 0 else None


def summarise(name, samples, *, segments=None):
    """Optional GPX segments partition the samples, which already have cumulative distances."""
    manual = "Enter its time, distance and climb by hand instead."
    if len(samples) < 2:
        raise ActivityError(f"{name} has no timed track points (is it a route rather than a run?). {manual}")
    with_dist = fill_distance(samples)
    if len(with_dist) < 2 or with_dist[-1][1] - with_dist[0][1] <= 0:
        raise ActivityError(f"{name} has no distance data. {manual}")
    if sum(s[2] is not None for s in with_dist) < len(with_dist) / 2:
        raise ActivityError(f"{name} has no elevation data. {manual}")

    # Do not bridge a recording gap with a speed window or an artificial climb.
    moving = gain = loss = 0.0
    origin = next(s[1] for s in with_dist if s[2] is not None)
    blocks = []
    for segment in segments or [with_dist]:
        moving += _moving_seconds(segment)
        s, km, up, down = _profile(segment)
        if s:
            gain += up[-1]
            loss += down[-1]
            blocks.extend(_fade_blocks(s, km, up, (s[0][1] - origin) / 1000.0))
    dist = (with_dist[-1][1] - with_dist[0][1]) / 1000.0
    out = Activity(name, samples[0][0], moving, (samples[-1][0] - samples[0][0]).total_seconds(),
                   dist, gain, loss, *_darkness(with_dist),
                   _afternoon_share(with_dist), _fade(blocks))
    pace = moving / dist / 60 if dist else 0
    if not 3.0 <= pace <= 25.0:
        out.warnings.append(f"A moving pace of {pace:.1f} min/km ({pace * 1.609344:.1f} min/mile) is unusual for a run. Check the file.")
    if out.gain_m / dist > 150:
        out.warnings.append(f"{out.gain_m / dist:.0f} m of climb per km ({out.gain_m / dist * 5.28:.0f} ft per mile) is unusually steep. Check the file.")
    return out
