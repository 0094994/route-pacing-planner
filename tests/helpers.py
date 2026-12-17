"""Synthetic routes, so that no real location is ever committed."""
import math

M_PER_DEG = 111_319.5    # along a meridian, on the radius gpxpy uses


def north(metres):
    return metres / M_PER_DEG


def write_gpx(path, points, waypoints=(), tag="trk"):
    """points: (metres_north, elevation or None)."""
    def pt(name, m, e):
        ele = "" if e is None else f"<ele>{e:.2f}</ele>"
        return f'<{name} lat="{north(m):.8f}" lon="0.0">{ele}</{name}>'
    wpts = "".join(f'<wpt lat="{north(m):.8f}" lon="0.0"><name>{n}</name></wpt>' for n, m in waypoints)
    if tag == "trk":
        body = "<trk><name>Test</name><trkseg>" + "".join(pt("trkpt", *p) for p in points) + "</trkseg></trk>"
    else:
        body = "<rte><name>Test</name>" + "".join(pt("rtept", *p) for p in points) + "</rte>"
    path.write_text('<?xml version="1.0"?><gpx version="1.1" creator="t" '
                    f'xmlns="http://www.topografix.com/GPX/1/1">{wpts}{body}</gpx>', encoding="utf-8")
    return path


def hills(length_m=10_000, step=10, height=100, every=2_000, noise=0.0):
    """Repeated climbs and descents of `height`; `noise` adds point-to-point jitter."""
    pts = []
    for i, m in enumerate(range(0, length_m + 1, step)):
        phase = (m % every) / every
        e = 100 + height * (1 - abs(2 * phase - 1))
        pts.append((m, e + noise * (1 if i % 2 else -1) * (1 + math.sin(i)) / 2))
    return pts
