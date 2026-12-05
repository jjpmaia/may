"""Coordinate parsing and validation for fork features."""

from app.fork.i18n import ft
from app.utils import parse_decimal


def parse_coordinates(lat_raw, lon_raw):
    """Return ``(lat, lon)`` from form strings, or raise ``ValueError``.

    Both empty means "no location" and returns ``(None, None)``. One without
    the other, a non-number or an out-of-range value raises ``ValueError``
    with a user-facing (translated) message.
    """
    lat_raw = (lat_raw or '').strip()
    lon_raw = (lon_raw or '').strip()
    if not lat_raw and not lon_raw:
        return None, None
    if not lat_raw or not lon_raw:
        raise ValueError(ft('Enter both latitude and longitude, or neither.'))

    try:
        lat = parse_decimal(lat_raw)
    except ValueError:
        raise ValueError(ft('Latitude must be between -90 and 90.'))
    try:
        lon = parse_decimal(lon_raw)
    except ValueError:
        raise ValueError(ft('Longitude must be between -180 and 180.'))

    if not -90 <= lat <= 90:
        raise ValueError(ft('Latitude must be between -90 and 90.'))
    if not -180 <= lon <= 180:
        raise ValueError(ft('Longitude must be between -180 and 180.'))
    return round(lat, 7), round(lon, 7)
