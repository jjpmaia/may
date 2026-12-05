"""Fork (jjpmaia/may): station coordinates, map and geolocation policy."""

import pytest

from app import db
from app.fork.geo import parse_coordinates
from app.fork.i18n import ft
from app.models import FuelStation


@pytest.fixture
def located_station(app, test_user):
    station = FuelStation(
        user_id=test_user.id, name='Galp Taveiro', brand='Galp',
        latitude=40.1902, longitude=-8.4823, is_favorite=True,
    )
    db.session.add(station)
    db.session.commit()
    return station


class TestParseCoordinates:
    def test_both_empty_means_no_location(self):
        assert parse_coordinates('', '  ') == (None, None)
        assert parse_coordinates(None, None) == (None, None)

    def test_parses_period_and_comma_decimals(self):
        assert parse_coordinates('40.2033', '-8.4103') == (40.2033, -8.4103)
        assert parse_coordinates('40,2033', '-8,4103') == (40.2033, -8.4103)

    def test_rounds_to_seven_places(self):
        assert parse_coordinates('40.123456789', '-8.1') == (40.1234568, -8.1)

    @pytest.mark.parametrize('lat, lon', [
        ('91', '0'), ('-90.5', '0'), ('0', '180.1'), ('0', '-181'),
        ('abc', '0'), ('0', 'x'), ('40', ''), ('', '-8'),
    ])
    def test_rejects_invalid(self, lat, lon):
        with pytest.raises(ValueError):
            parse_coordinates(lat, lon)

    def test_accepts_limits(self):
        assert parse_coordinates('-90', '180') == (-90.0, 180.0)


class TestStationCoordinatesRoutes:
    def test_create_with_coordinates(self, auth_client):
        resp = auth_client.post('/stations/new', data={
            'name': 'Repsol Coimbra', 'latitude': '40.2110', 'longitude': '-8.4291',
        }, follow_redirects=True)
        assert resp.status_code == 200
        s = FuelStation.query.filter_by(name='Repsol Coimbra').one()
        assert (s.latitude, s.longitude) == (40.211, -8.4291)

    def test_create_rejects_out_of_range(self, auth_client):
        resp = auth_client.post('/stations/new', data={
            'name': 'Bad', 'latitude': '140', 'longitude': '-8',
        })
        assert resp.status_code == 400
        assert FuelStation.query.filter_by(name='Bad').first() is None

    def test_create_rejects_half_a_pair(self, auth_client):
        resp = auth_client.post('/stations/new', data={
            'name': 'Half', 'latitude': '40.1',
        })
        assert resp.status_code == 400
        assert FuelStation.query.filter_by(name='Half').first() is None

    def test_edit_rejects_invalid_and_keeps_station(self, auth_client, located_station):
        resp = auth_client.post(f'/stations/{located_station.id}/edit', data={
            'name': 'Renamed', 'latitude': 'abc', 'longitude': '-8',
        })
        assert resp.status_code == 400
        db.session.refresh(located_station)
        assert located_station.name == 'Galp Taveiro'
        assert located_station.latitude == 40.1902

    def test_edit_can_clear_location(self, auth_client, located_station):
        resp = auth_client.post(f'/stations/{located_station.id}/edit', data={
            'name': 'Galp Taveiro', 'latitude': '', 'longitude': '',
        }, follow_redirects=True)
        assert resp.status_code == 200
        db.session.refresh(located_station)
        assert located_station.latitude is None
        assert located_station.longitude is None

    def test_form_shows_visible_coordinate_fields(self, auth_client, located_station):
        html = auth_client.get(f'/stations/{located_station.id}/edit').get_data(as_text=True)
        assert 'id="station-map"' in html
        assert 'name="latitude"' in html and 'type="hidden" name="latitude"' not in html
        assert 'value="40.190200"' in html
        assert 'value="-8.482300"' in html


class TestStationsMap:
    def test_map_shown_when_a_station_has_coordinates(self, auth_client, located_station):
        html = auth_client.get('/stations/').get_data(as_text=True)
        assert 'id="stations-map"' in html
        assert 'Galp Taveiro' in html

    def test_map_hidden_without_coordinates(self, auth_client, test_user):
        db.session.add(FuelStation(user_id=test_user.id, name='No coords'))
        db.session.commit()
        html = auth_client.get('/stations/').get_data(as_text=True)
        assert 'id="stations-map"' not in html

    def test_station_name_is_escaped_in_map_data(self, auth_client, test_user):
        db.session.add(FuelStation(user_id=test_user.id, name='</script><b>x',
                                   latitude=1.0, longitude=2.0))
        db.session.commit()
        html = auth_client.get('/stations/').get_data(as_text=True)
        assert '</script><b>x' not in html


class TestGeolocationPolicy:
    def test_geolocation_allowed_for_same_origin(self, client):
        policy = client.get('/health').headers['Permissions-Policy']
        assert 'geolocation=(self)' in policy
        assert 'geolocation=()' not in policy
        # Camera and microphone stay disabled.
        assert 'camera=()' in policy and 'microphone=()' in policy


class TestForkTranslations:
    def test_portuguese(self, app):
        with app.test_request_context(headers={'Accept-Language': 'pt'}):
            assert ft('Use my location') == 'Usar a minha localização'
            assert ft('Accuracy: %(m)s m', m=5) == 'Precisão: 5 m'

    def test_english_fallback(self, app):
        with app.test_request_context(headers={'Accept-Language': 'de'}):
            assert ft('Use my location') == 'Use my location'
