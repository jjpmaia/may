"""Fork (jjpmaia/may): quick fill-up screen, its JSON API and OSM lookup."""

import json
import uuid
from datetime import date, timedelta

import pytest

from app import db
from app.fork import osm as osm_mod
from app.fork import quick_fill as qf
from app.fork.models import fill_up_location
from app.models import (FuelLog, FuelPriceHistory, FuelStation, User, Vehicle,
                        ROLE_VIEWER)

ORIGIN = {'Origin': 'http://localhost'}


@pytest.fixture
def car(app, test_user):
    v = Vehicle(owner_id=test_user.id, name='Peugeot 406 SW', vehicle_type='car',
                make='Peugeot', model='406', fuel_type='diesel', is_active=True,
                registration='12-AB-34')
    db.session.add(v)
    db.session.flush()
    db.session.add(FuelLog(vehicle_id=v.id, user_id=test_user.id,
                           date=date.today() - timedelta(days=10), odometer=1000,
                           volume=40, price_per_unit=1.6, total_cost=64, is_full_tank=True))
    db.session.commit()
    return v


@pytest.fixture
def sold_car(app, test_user):
    v = Vehicle(owner_id=test_user.id, name='Toyota Sienna', vehicle_type='car',
                fuel_type='petrol', is_active=False)
    db.session.add(v)
    db.session.commit()
    return v


@pytest.fixture
def ev(app, test_user):
    v = Vehicle(owner_id=test_user.id, name='Leaf', vehicle_type='car',
                fuel_type='electric', is_active=True)
    db.session.add(v)
    db.session.commit()
    return v


@pytest.fixture
def galp(app, test_user):
    s = FuelStation(user_id=test_user.id, name='Galp Taveiro', brand='Galp',
                    latitude=40.1902, longitude=-8.4823)
    db.session.add(s)
    db.session.commit()
    return s


@pytest.fixture
def no_osm(monkeypatch):
    calls = []

    def fake(lat, lon, radius_m=250, limit=8):
        calls.append((lat, lon))
        return []
    monkeypatch.setattr(qf, 'nearby_fuel_stations', fake)
    return calls


def post(client, payload, headers=ORIGIN):
    return client.post('/fork/api/fill-up', data=json.dumps(payload),
                       content_type='application/json', headers=headers)


def base_payload(vehicle, **kw):
    p = {'client_uuid': str(uuid.uuid4()), 'vehicle_id': vehicle.id,
         'odometer': 1500, 'volume': 45.5, 'is_full_tank': True,
         'price_per_unit': 1.659, 'total_cost': None,
         'location': {'lat': 40.19025, 'lon': -8.48222, 'accuracy': 6}}
    p.update(kw)
    return p


def location_row(log_id):
    return db.session.execute(fill_up_location.select().where(
        fill_up_location.c.fuel_log_id == log_id)).first()


# ---------------------------------------------------------------- screen

class TestScreen:
    def test_quick_entry_opens_new_screen(self, auth_client, car):
        html = auth_client.get('/fuel/quick').get_data(as_text=True)
        assert 'id="qf-boot"' in html
        boot = json.loads(html.split('id="qf-boot">', 1)[1].split('</script>', 1)[0])
        assert [v['name'] for v in boot['vehicles']] == ['Peugeot 406 SW']
        assert boot['vehicles'][0]['last_odometer'] == 1000

    def test_only_active_fuel_vehicles(self, auth_client, car, sold_car, ev):
        html = auth_client.get('/fuel/quick').get_data(as_text=True)
        assert 'Peugeot 406 SW' in html
        assert 'Toyota Sienna' not in html
        assert '"Leaf"' not in html

    def test_legacy_screen_still_reachable(self, auth_client, car):
        html = auth_client.get('/fuel/quick?legacy=1').get_data(as_text=True)
        assert 'id="qf-boot"' not in html
        assert 'name="odometer"' in html

    def test_empty_state(self, auth_client, sold_car):
        resp = auth_client.get('/fuel/quick')
        assert resp.status_code == 200
        assert 'id="qf-boot"' not in resp.get_data(as_text=True)

    def test_requires_login(self, client):
        resp = client.get('/fuel/quick')
        assert resp.status_code in (302, 401)

    def test_manifest_has_shortcuts(self, client):
        data = json.loads(client.get('/static/manifest.json').get_data(as_text=True))
        urls = [s['url'] for s in data['shortcuts']]
        assert urls == ['/fuel/quick', '/fuel/new', '/fork/trips/quick']
        assert data['name']  # upstream fields kept


# ---------------------------------------------------------------- saving

class TestSave:
    def test_saves_fill_up_with_location_and_station(self, auth_client, car, galp):
        resp = post(auth_client, base_payload(car, station={'id': galp.id}))
        body = resp.get_json()
        assert resp.status_code == 200 and body['ok'] and body['station'] == 'Galp Taveiro'
        log = db.session.get(FuelLog, body['id'])
        assert (log.odometer, log.volume, log.price_per_unit) == (1500, 45.5, 1.659)
        assert log.total_cost == round(45.5 * 1.659, 2)
        assert log.is_full_tank and log.station == 'Galp Taveiro'
        assert log.date == date.today()
        row = location_row(log.id)
        assert (row.latitude, row.longitude, row.accuracy_m) == (40.19025, -8.48222, 6)
        assert FuelPriceHistory.query.filter_by(fuel_log_id=log.id).count() == 1
        db.session.refresh(galp)
        assert galp.times_used == 1

    def test_total_only_derives_price(self, auth_client, car):
        body = post(auth_client, base_payload(car, price_per_unit=None,
                                              total_cost='79,10', volume='48,72')).get_json()
        log = db.session.get(FuelLog, body['id'])
        assert log.total_cost == 79.10
        assert log.price_per_unit == round(79.10 / 48.72, 3)

    def test_partial_fill(self, auth_client, car):
        body = post(auth_client, base_payload(car, is_full_tank=False)).get_json()
        assert db.session.get(FuelLog, body['id']).is_full_tank is False

    def test_rejects_lower_odometer(self, auth_client, car):
        resp = post(auth_client, base_payload(car, odometer=999))
        assert resp.status_code == 400
        assert not resp.get_json()['ok']

    @pytest.mark.parametrize('field, value', [
        ('odometer', None), ('odometer', 'abc'), ('volume', None), ('volume', 0),
        ('volume', 20000),
    ])
    def test_rejects_bad_numbers(self, auth_client, car, field, value):
        assert post(auth_client, base_payload(car, **{field: value})).status_code == 400

    def test_requires_price_or_total(self, auth_client, car):
        resp = post(auth_client, base_payload(car, price_per_unit=None, total_cost=None))
        assert resp.status_code == 400

    def test_same_client_uuid_saved_once(self, auth_client, car):
        payload = base_payload(car)
        first = post(auth_client, payload).get_json()
        second = post(auth_client, payload).get_json()
        assert second['id'] == first['id'] and second.get('duplicate')
        assert FuelLog.query.filter_by(odometer=1500).count() == 1

    def test_without_location(self, auth_client, car):
        body = post(auth_client, base_payload(car, location=None)).get_json()
        row = location_row(body['id'])
        assert row.latitude is None and row.client_uuid

    def test_offline_date_is_kept(self, auth_client, car):
        yesterday = (date.today() - timedelta(days=1)).isoformat()
        body = post(auth_client, base_payload(car, date=yesterday)).get_json()
        assert db.session.get(FuelLog, body['id']).date.isoformat() == yesterday

    def test_rejects_future_date(self, auth_client, car):
        future = (date.today() + timedelta(days=5)).isoformat()
        assert post(auth_client, base_payload(car, date=future)).status_code == 400

    def test_other_users_vehicle(self, auth_client, app):
        other = User(username='other', email='o@example.com')
        other.set_password('x' * 12)
        db.session.add(other)
        db.session.flush()
        v = Vehicle(owner_id=other.id, name='Not mine', vehicle_type='car', fuel_type='petrol')
        db.session.add(v)
        db.session.commit()
        assert post(auth_client, base_payload(v)).status_code == 404

    def test_rejects_no_fuel_vehicle(self, auth_client, test_user):
        trailer = Vehicle(owner_id=test_user.id, name='Trailer', vehicle_type='trailer',
                          fuel_type='none', is_active=True)
        db.session.add(trailer)
        db.session.commit()
        assert post(auth_client, base_payload(trailer)).status_code == 400
        assert FuelLog.query.filter_by(vehicle_id=trailer.id).count() == 0

    def test_rejects_cross_site(self, auth_client, car):
        assert post(auth_client, base_payload(car),
                    headers={'Origin': 'https://evil.example'}).status_code == 403
        assert post(auth_client, base_payload(car), headers={}).status_code == 403

    def test_rejects_form_encoded(self, auth_client, car):
        resp = auth_client.post('/fork/api/fill-up', data={'vehicle_id': car.id},
                                headers=ORIGIN)
        assert resp.status_code == 403

    def test_viewer_cannot_save(self, client, test_user, car):
        test_user.role = ROLE_VIEWER
        db.session.commit()
        client.post('/auth/login', data={'username': 'testuser', 'password': 'TestPass123!'})
        resp = post(client, base_payload(car))
        assert resp.status_code in (302, 403)
        assert FuelLog.query.filter_by(odometer=1500).count() == 0

    def test_deleting_log_removes_location(self, auth_client, car):
        body = post(auth_client, base_payload(car)).get_json()
        log = db.session.get(FuelLog, body['id'])
        db.session.delete(log)
        db.session.commit()
        assert location_row(body['id']) is None


class TestStationChoice:
    def test_osm_pick_creates_station_once(self, auth_client, car):
        osm = {'osm_id': 'node/111', 'name': 'Repsol Coimbra Norte', 'brand': 'Repsol',
               'lat': 40.21065, 'lon': -8.4294, 'address': 'Av. Fernão de Magalhães',
               'city': 'Coimbra'}
        post(auth_client, base_payload(car, station={'osm': osm}))
        post(auth_client, base_payload(car, odometer=1600,
                                       station={'osm': dict(osm, lat=40.21066)}))
        stations = FuelStation.query.filter_by(name='Repsol Coimbra Norte').all()
        assert len(stations) == 1
        s = stations[0]
        assert (s.latitude, s.longitude, s.brand, s.city) == (40.21065, -8.4294, 'Repsol', 'Coimbra')
        assert 'node/111' in s.notes
        assert s.times_used == 2

    def test_osm_pick_next_to_saved_station_uses_it(self, auth_client, car, galp):
        osm = {'name': 'GALP', 'lat': 40.19022, 'lon': -8.48228}
        body = post(auth_client, base_payload(car, station={'osm': osm})).get_json()
        assert body['station'] == 'Galp Taveiro'
        assert FuelStation.query.count() == 1

    def test_typed_name_creates_station_at_location(self, auth_client, car):
        body = post(auth_client, base_payload(car, station={'name': ' Bomba da aldeia '})).get_json()
        s = FuelStation.query.filter_by(name='Bomba da aldeia').one()
        assert body['station'] == 'Bomba da aldeia'
        assert (s.latitude, s.longitude) == (40.19025, -8.48222)

    def test_typed_name_leaves_another_accounts_station_alone(self, auth_client, car, admin_user):
        # Upstream 0.54.3: only a station's owner or an administrator may change it.
        s = FuelStation(user_id=admin_user.id, name='Bomba da aldeia')
        db.session.add(s)
        db.session.commit()
        body = post(auth_client, base_payload(car, station={'name': 'Bomba da aldeia'})).get_json()
        assert body['station'] == 'Bomba da aldeia'
        db.session.refresh(s)
        assert (s.latitude, s.longitude) == (None, None)

    def test_typed_name_fills_own_station_location(self, auth_client, car, test_user):
        s = FuelStation(user_id=test_user.id, name='Bomba da aldeia')
        db.session.add(s)
        db.session.commit()
        post(auth_client, base_payload(car, station={'name': 'Bomba da aldeia'}))
        db.session.refresh(s)
        assert (s.latitude, s.longitude) == (40.19025, -8.48222)

    def test_auto_matches_nearest_saved_station(self, auth_client, car, galp):
        body = post(auth_client, base_payload(car, station={'auto': True})).get_json()
        assert body['station'] == 'Galp Taveiro'

    def test_auto_far_from_saved_station(self, auth_client, car, galp):
        body = post(auth_client, base_payload(car, station={'auto': True}, location={
            'lat': 41.15, 'lon': -8.61, 'accuracy': 5})).get_json()
        assert body['station'] is None


class TestNearbyApi:
    def test_saved_station_close_skips_osm(self, auth_client, galp, no_osm):
        data = auth_client.get('/fork/api/stations/nearby?lat=40.19025&lon=-8.48222').get_json()
        assert data['saved'][0]['name'] == 'Galp Taveiro'
        assert data['saved'][0]['distance_m'] < 20
        assert data['osm_status'] == 'skipped' and no_osm == []

    def test_queries_osm_and_drops_duplicates(self, auth_client, galp, monkeypatch):
        monkeypatch.setattr(qf, 'nearby_fuel_stations', lambda *a, **k: [
            {'osm_id': 'node/1', 'name': 'Galp', 'lat': 40.19021, 'lon': -8.48231, 'distance_m': 1},
            {'osm_id': 'node/2', 'name': 'BP', 'lat': 40.1910, 'lon': -8.4800, 'distance_m': 5},
        ])
        # 200 m from Galp: saved station listed but not close enough to skip OSM.
        data = auth_client.get('/fork/api/stations/nearby?lat=40.1920&lon=-8.4823').get_json()
        assert data['osm_status'] == 'ok'
        assert [o['name'] for o in data['osm']] == ['BP']

    def test_osm_unavailable(self, auth_client, monkeypatch):
        monkeypatch.setattr(qf, 'nearby_fuel_stations', lambda *a, **k: None)
        data = auth_client.get('/fork/api/stations/nearby?lat=40&lon=-8').get_json()
        assert data['osm_status'] == 'unavailable'

    def test_bad_coordinates(self, auth_client):
        assert auth_client.get('/fork/api/stations/nearby?lat=95&lon=0').status_code == 400
        assert auth_client.get('/fork/api/stations/nearby').status_code == 400


class TestOsmParsing:
    def test_parse_nodes_and_ways(self):
        out = osm_mod._parse([
            {'type': 'node', 'id': 1, 'lat': 40.0, 'lon': -8.0,
             'tags': {'amenity': 'fuel', 'name': 'Galp Centro', 'brand': 'Galp',
                      'addr:street': 'Rua A', 'addr:housenumber': '5'}},
            {'type': 'way', 'id': 2, 'center': {'lat': 40.001, 'lon': -8.0},
             'tags': {'amenity': 'fuel', 'brand': 'Prio'}},
            {'type': 'node', 'id': 3, 'lat': 40.0, 'lon': -8.0, 'tags': {'amenity': 'fuel'}},
        ], 40.0, -8.0)
        assert [s['name'] for s in out] == ['Galp Centro', 'Prio']
        assert out[0]['address'] == 'Rua A, 5' and out[0]['osm_id'] == 'node/1'
        assert out[1]['distance_m'] == 111

    def test_network_failure_returns_none(self, app, monkeypatch):
        import requests

        def boom(*a, **k):
            raise requests.ConnectionError('offline')
        monkeypatch.setattr(osm_mod.requests, 'post', boom)
        osm_mod._cache.clear()
        assert osm_mod.nearby_fuel_stations(10.0, 10.0) is None
