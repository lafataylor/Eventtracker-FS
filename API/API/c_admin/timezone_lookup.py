"""IANA timezone from a map pin (owner 2026-12-31).

City save and the New city dialog call this. The nightly scrape does not.
No pip package: a requirements change would STOP autodeploy. Polygons are
timezone-boundary-builder 2026f, simplified to 0.01°, ODbL, stored gzipped
next to this module.

A pin with no containing polygon returns None. Callers must not invent
America/Los_Angeles.
"""
from __future__ import annotations

import gzip
import json
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

_DATA = Path(__file__).resolve().parent / 'data' / 'timezone-boundaries.json.gz'


def validate_timezone_name(value):
    """Return a real IANA zone name, or raise ValueError."""
    name = str(value or '').strip()
    if not name:
        raise ValueError('timezone is empty')
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, Exception) as e:
        raise ValueError('timezone must be a real IANA name') from e
    return name


def _ring_bbox(ring):
    xs = [p[0] for p in ring]
    ys = [p[1] for p in ring]
    return min(xs), min(ys), max(xs), max(ys)


def _point_in_ring(lng, lat, ring):
    # Ray cast. Ring is closed GeoJSON [lng, lat] pairs.
    inside = False
    n = len(ring)
    if n < 4:
        return False
    j = n - 1
    for i in range(n):
        xi, yi = ring[i][0], ring[i][1]
        xj, yj = ring[j][0], ring[j][1]
        intersects = ((yi > lat) != (yj > lat)) and (
            lng < (xj - xi) * (lat - yi) / ((yj - yi) or 1e-18) + xi
        )
        if intersects:
            inside = not inside
        j = i
    return inside


def _point_in_polygon(lng, lat, rings):
    if not rings:
        return False
    if not _point_in_ring(lng, lat, rings[0]):
        return False
    for hole in rings[1:]:
        if _point_in_ring(lng, lat, hole):
            return False
    return True


def _polygons_of(geometry):
    gtype = geometry.get('type')
    coords = geometry.get('coordinates') or []
    if gtype == 'Polygon':
        return [coords]
    if gtype == 'MultiPolygon':
        return list(coords)
    return []


@lru_cache(maxsize=1)
def _loaded_zones():
    raw = gzip.decompress(_DATA.read_bytes())
    data = json.loads(raw.decode('utf-8'))
    zones = []
    for feature in data.get('features') or []:
        name = (feature.get('properties') or {}).get('tzid')
        if not name:
            continue
        polys = []
        minx = miny = float('inf')
        maxx = maxy = float('-inf')
        for rings in _polygons_of(feature.get('geometry') or {}):
            if not rings:
                continue
            bx0, by0, bx1, by1 = _ring_bbox(rings[0])
            minx, miny = min(minx, bx0), min(miny, by0)
            maxx, maxy = max(maxx, bx1), max(maxy, by1)
            polys.append(rings)
        if not polys:
            continue
        zones.append({
            'tzid': name,
            'bbox': (minx, miny, maxx, maxy),
            'polys': polys,
        })
    return tuple(zones)


def timezone_from_pin(lat, lng):
    """IANA zone containing this pin, or None when the pin is missing/offshore."""
    if lat is None or lng is None or lat == '' or lng == '':
        return None
    try:
        lat = float(lat)
        lng = float(lng)
    except (TypeError, ValueError):
        return None
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lng <= 180.0):
        return None
    hits = []
    for zone in _loaded_zones():
        minx, miny, maxx, maxy = zone['bbox']
        if lng < minx or lng > maxx or lat < miny or lat > maxy:
            continue
        if any(_point_in_polygon(lng, lat, rings) for rings in zone['polys']):
            hits.append(zone['tzid'])
    if not hits:
        return None
    # Simplified borders can overlap by a hair. Prefer the first stable name
    # only when every hit agrees; otherwise the smaller bbox is the tighter fit.
    unique = []
    for name in hits:
        if name not in unique:
            unique.append(name)
    if len(unique) == 1:
        return unique[0]
    tightest = None
    tight_area = None
    by_name = {z['tzid']: z for z in _loaded_zones()}
    for name in unique:
        minx, miny, maxx, maxy = by_name[name]['bbox']
        area = (maxx - minx) * (maxy - miny)
        if tight_area is None or area < tight_area:
            tight_area = area
            tightest = name
    return tightest
