"""Read a trip's route from a self-hosted Dawarich (fork).

Uses ``GET /api/v1/points`` with ``start_at``/``end_at`` (ISO 8601, UTC),
``order=asc`` and ``slim=true``, authenticated with the user's API key as a
Bearer token (kept out of URLs and logs). Pages are followed through the
``X-Total-Pages`` header.
"""

import json
import logging
import math

import requests

log = logging.getLogger(__name__)

PER_PAGE = 5000
MAX_PAGES = 20          # 100k points is far beyond any car trip
MAP_POINTS = 1500       # points sent to the browser map
TIMEOUT = 15


class DawarichError(Exception):
    pass


def _iso(dt):
    return dt.strftime('%Y-%m-%dT%H:%M:%SZ')


def fetch_points(base_url, api_key, start_utc, end_utc):
    """[(lat, lon, timestamp)] between two naive-UTC datetimes, oldest first."""
    base_url = base_url.rstrip('/')
    headers = {'Authorization': f'Bearer {api_key}', 'Accept': 'application/json'}
    points = []
    page = 1
    while page <= MAX_PAGES:
        try:
            resp = requests.get(f'{base_url}/api/v1/points', headers=headers, timeout=TIMEOUT,
                                params={'start_at': _iso(start_utc), 'end_at': _iso(end_utc),
                                        'order': 'asc', 'slim': 'true',
                                        'per_page': PER_PAGE, 'page': page})
        except requests.RequestException as e:
            raise DawarichError(str(e)) from e
        if resp.status_code == 401:
            raise DawarichError('unauthorised')
        if resp.status_code >= 400:
            raise DawarichError(f'HTTP {resp.status_code}')
        try:
            rows = resp.json()
        except ValueError as e:
            raise DawarichError('not JSON') from e
        for r in rows:
            try:
                points.append((float(r['latitude']), float(r['longitude']), int(r['timestamp'])))
            except (KeyError, TypeError, ValueError):
                continue
        try:
            total_pages = int(resp.headers.get('X-Total-Pages', '1'))
        except ValueError:
            total_pages = 1
        if page >= total_pages or not rows:
            break
        page += 1
    points.sort(key=lambda p: p[2])
    return points


def check_connection(base_url, api_key):
    """Raise DawarichError unless the URL and key work."""
    from datetime import timedelta

    from app.utils import utcnow
    now = utcnow().replace(microsecond=0)
    fetch_points(base_url, api_key, now - timedelta(minutes=1), now)


def _haversine_m(a, b):
    r = 6371000.0
    p1, p2 = math.radians(a[0]), math.radians(b[0])
    dp, dl = p2 - p1, math.radians(b[1] - a[1])
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def route_summary(points):
    """(distance in metres, JSON list of [lat, lon] thinned for the map).

    Jumps that would need over 250 km/h between two points are treated as
    GPS glitches and left out of the distance.
    """
    distance = 0.0
    kept = []
    for p in points:
        if kept:
            d = _haversine_m(kept[-1], p)
            dt = max(p[2] - kept[-1][2], 1)
            if d / dt > 70:  # m/s
                continue
            distance += d
        kept.append(p)
    step = max(1, math.ceil(len(kept) / MAP_POINTS))
    thinned = kept[::step]
    if kept and thinned[-1] != kept[-1]:
        thinned.append(kept[-1])
    return distance, json.dumps([[round(p[0], 6), round(p[1], 6)] for p in thinned])
