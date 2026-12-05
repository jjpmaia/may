"""Find fuel stations near a point in OpenStreetMap (Overpass API).

Free and keyless. Results are cached briefly per ~100 m cell so that moving
between wizard steps or retrying does not hit the public Overpass servers
again.
"""

import logging
import math
import time

import requests
from flask import current_app

log = logging.getLogger(__name__)

DEFAULT_OVERPASS_URL = 'https://overpass-api.de/api/interpreter'
USER_AGENT = 'May vehicle tracker (self-hosted; github.com/jjpmaia/may)'
CACHE_SECONDS = 600
_cache = {}


def haversine_m(lat1, lon1, lat2, lon2):
    """Great-circle distance in metres."""
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def _address(tags):
    street = tags.get('addr:street')
    number = tags.get('addr:housenumber')
    if street and number:
        return f'{street}, {number}'
    return street or None


def _parse(elements, lat, lon):
    stations = []
    for el in elements:
        tags = el.get('tags') or {}
        if el.get('type') == 'node':
            s_lat, s_lon = el.get('lat'), el.get('lon')
        else:
            centre = el.get('center') or {}
            s_lat, s_lon = centre.get('lat'), centre.get('lon')
        if s_lat is None or s_lon is None:
            continue
        brand = tags.get('brand') or tags.get('operator')
        name = tags.get('name') or brand
        if not name:
            continue
        stations.append({
            'osm_id': f"{el.get('type')}/{el.get('id')}",
            'name': name[:100],
            'brand': (brand or '')[:50] or None,
            'address': (_address(tags) or '')[:255] or None,
            'city': (tags.get('addr:city') or '')[:100] or None,
            'postcode': (tags.get('addr:postcode') or '')[:20] or None,
            'lat': round(float(s_lat), 7),
            'lon': round(float(s_lon), 7),
            'distance_m': round(haversine_m(lat, lon, s_lat, s_lon)),
        })
    stations.sort(key=lambda s: s['distance_m'])
    return stations


def nearby_fuel_stations(lat, lon, radius_m=250, limit=8):
    """Return OSM fuel stations within ``radius_m``, nearest first.

    Never raises: on any network or parsing problem it logs and returns
    ``None`` so the caller can tell "nothing found" (``[]``) from "could not
    ask" (``None``).
    """
    cell = (round(lat, 3), round(lon, 3), radius_m)
    hit = _cache.get(cell)
    now = time.monotonic()
    if hit and now - hit[0] < CACHE_SECONDS:
        return [dict(s, distance_m=round(haversine_m(lat, lon, s['lat'], s['lon'])))
                for s in hit[1]][:limit]

    query = (
        f'[out:json][timeout:8];'
        f'nwr(around:{int(radius_m)},{lat:.6f},{lon:.6f})[amenity=fuel];'
        f'out center tags;'
    )
    url = current_app.config.get('FORK_OVERPASS_URL', DEFAULT_OVERPASS_URL)
    try:
        resp = requests.post(url, data={'data': query}, timeout=10,
                             headers={'User-Agent': USER_AGENT})
        resp.raise_for_status()
        stations = _parse(resp.json().get('elements', []), lat, lon)
    except (requests.RequestException, ValueError) as e:
        log.warning('Overpass lookup failed: %s', e)
        return None

    _cache[cell] = (now, stations)
    if len(_cache) > 500:
        for k in sorted(_cache, key=lambda k: _cache[k][0])[:100]:
            _cache.pop(k, None)
    return stations[:limit]
