"""Fork (jjpmaia/may): quick trips, trip fuel/cost and the Dawarich route."""

import json
from datetime import date, timedelta

import pytest

from app import db
from app.fork import dawarich, trips as trips_mod
from app.fork.models import ensure_tables, trip_meta, trip_route, user_settings
from app.fork.trip_fuel import trip_fuel
from app.models import FuelLog, Trip, User, Vehicle
from app.utils import utcnow

ORIGIN = {'Origin': 'http://localhost'}


@pytest.fixture(autouse=True)
def no_geocoder(monkeypatch):
    monkeypatch.setattr(trips_mod, 'place_name', lambda lat, lon: 'Taveiro, Coimbra')


@pytest.fixture
def car(app, test_user):
    test_user.volume_unit = 'L'
    test_user.consumption_unit = 'L/100km'
    v = Vehicle(owner_id=test_user.id, name='Peugeot 406 SW', vehicle_type='car',
                fuel_type='diesel', is_active=True, odometer_unit='km')
    db.session.add(v)
    db.session.commit()
    ensure_tables()
    return v


def fill(vehicle, user, odo, volume, cost, full=True, days_ago=0, missed=False):
    log = FuelLog(vehicle_id=vehicle.id, user_id=user.id, date=date.today() - timedelta(days=days_ago),
                  odometer=odo, volume=volume, total_cost=cost, price_per_unit=cost / volume,
                  is_full_tank=full, is_missed=missed)
    db.session.add(log)
    db.session.commit()
    return log


def post(client, url, payload, headers=ORIGIN):
    return client.post(url, data=json.dumps(payload), content_type='application/json',
                       headers=headers)


def meta(trip_id):
    return db.session.execute(trip_meta.select().where(trip_meta.c.trip_id == trip_id)).first()


def start(client, vehicle, odo=1000, location=(40.19, -8.48)):
    return post(client, '/fork/trips/api/start', {
        'vehicle_id': vehicle.id, 'odometer': odo, 'date': date.today().isoformat(),
        'location': {'lat': location[0], 'lon': location[1], 'accuracy': 5} if location else None})


# ----------------------------------------------------------------- start/end

class TestStartEnd:
    def test_start_creates_open_personal_trip(self, auth_client, car):
        body = start(auth_client, car).get_json()
        assert body['ok'] and body['start_location'] == 'Taveiro, Coimbra'
        trip = db.session.get(Trip, body['trip_id'])
        assert trip.purpose == 'personal' and trip.end_odometer is None
        assert trip.start_odometer == 1000 and trip.date == date.today()
        m = meta(trip.id)
        assert m.started_at is not None and (m.start_lat, m.start_lon) == (40.19, -8.48)

    def test_start_without_gps(self, auth_client, car):
        body = start(auth_client, car, location=None).get_json()
        trip = db.session.get(Trip, body['trip_id'])
        assert trip.start_location is None and meta(trip.id).start_lat is None

    def test_one_open_trip_per_vehicle(self, auth_client, car):
        first = start(auth_client, car).get_json()
        resp = start(auth_client, car, odo=1001)
        assert resp.status_code == 409 and resp.get_json()['trip_id'] == first['trip_id']

    def test_end_trip(self, auth_client, car):
        trip_id = start(auth_client, car).get_json()['trip_id']
        body = post(auth_client, '/fork/trips/api/end', {
            'trip_id': trip_id, 'odometer': '1121,5',
            'location': {'lat': 39.74, 'lon': -8.81}}).get_json()
        assert body['ok'] and body['distance'] == 121.5
        trip = db.session.get(Trip, trip_id)
        assert trip.end_odometer == 1121.5 and trip.end_location == 'Taveiro, Coimbra'
        assert meta(trip_id).ended_at >= meta(trip_id).started_at

    def test_end_lower_than_start_refused(self, auth_client, car):
        trip_id = start(auth_client, car).get_json()['trip_id']
        resp = post(auth_client, '/fork/trips/api/end', {'trip_id': trip_id, 'odometer': 999})
        assert resp.status_code == 400
        assert db.session.get(Trip, trip_id).end_odometer is None

    def test_end_twice_refused(self, auth_client, car):
        trip_id = start(auth_client, car).get_json()['trip_id']
        post(auth_client, '/fork/trips/api/end', {'trip_id': trip_id, 'odometer': 1100})
        resp = post(auth_client, '/fork/trips/api/end', {'trip_id': trip_id, 'odometer': 1200})
        assert resp.status_code == 409

    def test_cross_site_refused(self, auth_client, car):
        assert start_cross(auth_client, car).status_code == 403

    def test_other_users_vehicle(self, auth_client, app):
        other = User(username='other', email='o@example.com')
        other.set_password('x' * 12)
        db.session.add(other)
        db.session.flush()
        v = Vehicle(owner_id=other.id, name='Not mine', vehicle_type='car', fuel_type='petrol')
        db.session.add(v)
        db.session.commit()
        assert start(auth_client, v).status_code == 404


def start_cross(client, vehicle):
    return post(client, '/fork/trips/api/start', {'vehicle_id': vehicle.id, 'odometer': 1},
                headers={'Origin': 'https://evil.example'})


class TestScreens:
    def test_quick_screen_lists_active_vehicles(self, auth_client, car, test_user):
        db.session.add(Vehicle(owner_id=test_user.id, name='Toyota Sienna', vehicle_type='car',
                               fuel_type='petrol', is_active=False))
        db.session.commit()
        html = auth_client.get('/fork/trips/quick').get_data(as_text=True)
        assert 'Peugeot 406 SW' in html and 'Toyota Sienna' not in html

    def test_quick_screen_shows_open_trip(self, auth_client, car):
        trip_id = start(auth_client, car).get_json()['trip_id']
        html = auth_client.get('/fork/trips/quick').get_data(as_text=True)
        boot = json.loads(html.split('id="tq-boot">', 1)[1].split('</script>', 1)[0])
        assert boot['vehicles'][0]['open_trip']['id'] == trip_id

    def test_dashboard_banner(self, auth_client, car):
        start(auth_client, car)
        html = auth_client.get('/dashboard').get_data(as_text=True)
        assert 'Trip in progress' in html and '/fork/trips/quick?vehicle_id=' in html

    def test_trips_index_links(self, auth_client, car):
        trip_id = start(auth_client, car).get_json()['trip_id']
        html = auth_client.get('/trips/').get_data(as_text=True)
        assert f'/fork/trips/{trip_id}' in html and 'In progress' in html
        assert '/fork/trips/quick' in html

    def test_trip_page_without_dawarich(self, auth_client, car):
        trip_id = start(auth_client, car).get_json()['trip_id']
        html = auth_client.get(f'/fork/trips/{trip_id}').get_data(as_text=True)
        assert 'Connect Dawarich' in html


# -------------------------------------------------------------- fuel / cost

class TestTripFuel:
    def make_trip(self, car, user, a, b):
        t = Trip(vehicle_id=car.id, user_id=user.id, date=date.today(), start_odometer=a,
                 end_odometer=b, purpose='personal')
        db.session.add(t)
        db.session.commit()
        return t

    def test_final_from_fills_around_and_during(self, app, car, test_user):
        fill(car, test_user, 1000, 40, 64, days_ago=10)
        fill(car, test_user, 1200, 6, 9.6, full=False, days_ago=5)     # partial during
        fill(car, test_user, 1500, 24, 38.4, days_ago=1)                # 30 L / 500 km
        t = self.make_trip(car, test_user, 1100, 1300)
        r = trip_fuel(t, test_user)
        assert r['final']
        assert r['volume'] == pytest.approx(12.0)          # 200 km × 6 L/100 km
        assert r['cost'] == pytest.approx(12.0 * 48 / 30)  # stretch price 1.60
        assert r['consumption'] == pytest.approx(6.0) and r['consumption_unit'] == 'L/100 km'

    def test_trip_across_two_stretches(self, app, car, test_user):
        fill(car, test_user, 1000, 40, 60, days_ago=10)
        fill(car, test_user, 1100, 5, 10, days_ago=5)      # 5 L/100 km at 2.00
        fill(car, test_user, 1200, 10, 10, days_ago=1)     # 10 L/100 km at 1.00
        t = self.make_trip(car, test_user, 1050, 1150)
        r = trip_fuel(t, test_user)
        assert r['final']
        assert r['volume'] == pytest.approx(2.5 + 5.0)
        assert r['cost'] == pytest.approx(5.0 + 5.0)

    def test_estimate_after_last_full_tank(self, app, car, test_user):
        fill(car, test_user, 1000, 40, 60, days_ago=10)
        fill(car, test_user, 1500, 30, 48, days_ago=5)
        t = self.make_trip(car, test_user, 1500, 1600)
        r = trip_fuel(t, test_user)
        assert not r['final'] and r['estimated_distance'] == pytest.approx(100)
        assert r['volume'] == pytest.approx(6.0)
        assert r['cost'] == pytest.approx(6.0 * 1.6)        # last price

    def test_missed_fill_stretch_is_not_used(self, app, car, test_user):
        fill(car, test_user, 1000, 40, 60, days_ago=20)
        fill(car, test_user, 1200, 10, 15, days_ago=15, missed=True)
        fill(car, test_user, 1400, 20, 30, days_ago=10)
        fill(car, test_user, 1600, 12, 18, days_ago=5)
        # 1000→1200 ends on the missed fill-up: unusable. 1200→1400 is usable
        # (10 L/100 km), 1400→1600 too (6 L/100 km); overall usable 8 L/100 km.
        t = self.make_trip(car, test_user, 1100, 1300)
        r = trip_fuel(t, test_user)
        assert not r['final'] and r['estimated_distance'] == pytest.approx(100)
        assert r['volume'] == pytest.approx(10.0 + 8.0)

    def test_needs_two_full_tanks(self, app, car, test_user):
        fill(car, test_user, 1000, 40, 60)
        assert trip_fuel(self.make_trip(car, test_user, 1000, 1100), test_user) is None

    def test_open_trip(self, app, car, test_user):
        t = Trip(vehicle_id=car.id, user_id=test_user.id, date=date.today(),
                 start_odometer=1, purpose='personal')
        db.session.add(t)
        db.session.commit()
        assert trip_fuel(t, test_user) is None

    def test_shown_on_trip_page(self, auth_client, car, test_user):
        fill(car, test_user, 1000, 40, 64, days_ago=10)
        fill(car, test_user, 1500, 30, 48, days_ago=1)
        t = self.make_trip(car, test_user, 1100, 1300)
        html = auth_client.get(f'/fork/trips/{t.id}').get_data(as_text=True)
        assert '12.00 L' in html and '19.20' in html and 'Worked out from' in html


# ------------------------------------------------------------------ Dawarich

class FakeResp:
    def __init__(self, rows, pages=1, status=200):
        self.rows, self.status_code = rows, status
        self.headers = {'X-Total-Pages': str(pages)}

    def json(self):
        return self.rows


class TestDawarichClient:
    def test_fetch_follows_pages_with_bearer(self, monkeypatch):
        calls = []

        def fake_get(url, headers=None, params=None, timeout=None):
            calls.append((url, headers, params))
            page = params['page']
            return FakeResp([{'latitude': '40.0', 'longitude': f'-8.{page}', 'timestamp': 100 + page}], pages=2)
        monkeypatch.setattr(dawarich.requests, 'get', fake_get)
        start_dt = utcnow().replace(microsecond=0)
        pts = dawarich.fetch_points('http://dw:3000/', 'k', start_dt, start_dt + timedelta(hours=1))
        assert len(pts) == 2 and pts[0][2] == 101
        url, headers, params = calls[0]
        assert url == 'http://dw:3000/api/v1/points'
        assert headers['Authorization'] == 'Bearer k' and 'api_key' not in params
        assert params['order'] == 'asc' and params['start_at'].endswith('Z')

    def test_unauthorised(self, monkeypatch):
        monkeypatch.setattr(dawarich.requests, 'get', lambda *a, **k: FakeResp([], status=401))
        with pytest.raises(dawarich.DawarichError):
            dawarich.fetch_points('http://dw', 'bad', utcnow(), utcnow())

    def test_route_summary_drops_glitches_and_thins(self):
        pts = [(40.0 + i * 0.001, -8.0, i * 10) for i in range(4000)]
        pts.insert(2000, (10.0, 10.0, pts[1999][2] + 1))      # teleport
        distance, thinned = dawarich.route_summary(pts)
        assert distance == pytest.approx(3999 * 111.2, rel=0.01)
        assert len(json.loads(thinned)) <= dawarich.MAP_POINTS + 1


class TestRouteOnTripPage:
    def configure(self, user_id):
        db.session.execute(user_settings.insert().values(
            user_id=user_id, dawarich_url='http://dw:3000', dawarich_api_key='k'))
        db.session.commit()

    def closed_trip(self, car, user, minutes_ago):
        t = Trip(vehicle_id=car.id, user_id=user.id, date=date.today(), start_odometer=1000,
                 end_odometer=1050, purpose='personal')
        db.session.add(t)
        db.session.flush()
        end = utcnow().replace(microsecond=0) - timedelta(minutes=minutes_ago)
        db.session.execute(trip_meta.insert().values(
            trip_id=t.id, started_at=end - timedelta(hours=1), ended_at=end))
        db.session.commit()
        return t

    def test_route_drawn_and_cached_once_settled(self, auth_client, car, test_user, monkeypatch):
        self.configure(test_user.id)
        calls = []
        monkeypatch.setattr(trips_mod, 'fetch_points', lambda *a: calls.append(a) or [
            (40.0, -8.0, 0), (40.01, -8.0, 60), (40.02, -8.0, 120)])
        t = self.closed_trip(car, test_user, minutes_ago=120)
        html = auth_client.get(f'/fork/trips/{t.id}').get_data(as_text=True)
        assert 'id="trip-map"' in html and '3 points' in html and '2.2 km' in html
        auth_client.get(f'/fork/trips/{t.id}')
        assert len(calls) == 1                                  # cached
        auth_client.post(f'/fork/trips/{t.id}/route/refresh')
        assert len(calls) == 2

    def test_recent_trip_not_cached(self, auth_client, car, test_user, monkeypatch):
        self.configure(test_user.id)
        monkeypatch.setattr(trips_mod, 'fetch_points', lambda *a: [(40.0, -8.0, 0), (40.01, -8.0, 60)])
        t = self.closed_trip(car, test_user, minutes_ago=5)
        auth_client.get(f'/fork/trips/{t.id}')
        assert db.session.execute(trip_route.select()).first() is None

    def test_dawarich_error_shown(self, auth_client, car, test_user, monkeypatch):
        self.configure(test_user.id)

        def boom(*a):
            raise dawarich.DawarichError('unauthorised')
        monkeypatch.setattr(trips_mod, 'fetch_points', boom)
        t = self.closed_trip(car, test_user, minutes_ago=120)
        html = auth_client.get(f'/fork/trips/{t.id}').get_data(as_text=True)
        assert 'Could not read the route from Dawarich (unauthorised)' in html

    def test_set_times_clears_cache(self, auth_client, car, test_user, monkeypatch):
        self.configure(test_user.id)
        monkeypatch.setattr(trips_mod, 'fetch_points', lambda *a: [(40.0, -8.0, 0), (40.01, -8.0, 60)])
        t = self.closed_trip(car, test_user, minutes_ago=120)
        auth_client.get(f'/fork/trips/{t.id}')
        assert db.session.execute(trip_route.select()).first() is not None
        auth_client.post(f'/fork/trips/{t.id}/times', data={
            'started_at_utc': '2026-01-01T10:00:00Z', 'ended_at_utc': '2026-01-01T11:30:00Z'})
        m = meta(t.id)
        assert (m.started_at.hour, m.ended_at.minute) == (10, 30)
        assert db.session.execute(trip_route.select()).first() is None

    def test_set_times_rejects_end_before_start(self, auth_client, car, test_user):
        t = self.closed_trip(car, test_user, minutes_ago=120)
        before = meta(t.id).started_at
        auth_client.post(f'/fork/trips/{t.id}/times', data={
            'started_at_utc': '2026-01-01T12:00:00Z', 'ended_at_utc': '2026-01-01T11:00:00Z'})
        assert meta(t.id).started_at == before

    def test_delete_trip_cleans_up(self, auth_client, car, test_user):
        t = self.closed_trip(car, test_user, minutes_ago=120)
        trip_id = t.id
        db.session.delete(t)
        db.session.commit()
        assert meta(trip_id) is None


class TestSettings:
    def row(self, user_id):
        return db.session.execute(user_settings.select().where(
            user_settings.c.user_id == user_id)).first()

    def test_save_and_keep_key(self, auth_client, test_user, car):
        auth_client.post('/fork/trips/settings', data={
            'dawarich_url': 'http://192.168.1.10:3000/', 'dawarich_api_key': 'abc', 'action': 'save'})
        assert (self.row(test_user.id).dawarich_url, self.row(test_user.id).dawarich_api_key) == \
            ('http://192.168.1.10:3000', 'abc')
        auth_client.post('/fork/trips/settings', data={
            'dawarich_url': 'http://192.168.1.10:3001', 'dawarich_api_key': '', 'action': 'save'})
        assert self.row(test_user.id).dawarich_api_key == 'abc'
        html = auth_client.get('/fork/trips/settings').get_data(as_text=True)
        assert 'abc' not in html                               # key never echoed

    def test_rejects_bad_url(self, auth_client, test_user, car):
        auth_client.post('/fork/trips/settings', data={'dawarich_url': 'dawarich.local', 'action': 'save'})
        assert self.row(test_user.id) is None

    def test_connection_test(self, auth_client, test_user, car, monkeypatch):
        monkeypatch.setattr(trips_mod, 'check_connection', lambda url, key: None)
        resp = auth_client.post('/fork/trips/settings', data={
            'dawarich_url': 'http://dw:3000', 'dawarich_api_key': 'k', 'action': 'test'},
            follow_redirects=True)
        assert 'Connected to Dawarich' in resp.get_data(as_text=True)


# ------------------------------------------------------ shared garages (0.49)

class TestGarageViewer:
    """A read-only garage member must not start or end trips through the
    fork's JSON endpoints, whose ids upstream's permission guard cannot see."""

    @pytest.fixture
    def viewer_car(self, app, test_user, car):
        from app.models import Garage, GarageMember
        owner = User(username='garage-owner', email='garage-owner@example.com')
        owner.set_password('Password123!')
        db.session.add(owner)
        db.session.flush()
        garage = Garage(owner_id=owner.id, name='Family')
        db.session.add(garage)
        db.session.flush()
        car.garage = garage
        db.session.add(GarageMember(garage_id=garage.id, user_id=test_user.id, role='viewer'))
        db.session.commit()
        return car, owner

    def test_viewer_cannot_start(self, auth_client, viewer_car):
        car, _ = viewer_car
        resp = start(auth_client, car)
        assert resp.status_code in (302, 403, 404)  # upstream's guard redirects
        assert Trip.query.filter_by(vehicle_id=car.id).count() == 0

    def test_viewer_cannot_end(self, auth_client, viewer_car):
        car, owner = viewer_car
        trip = Trip(vehicle_id=car.id, user_id=owner.id, date=date.today(),
                    start_odometer=1000, purpose='personal')
        db.session.add(trip)
        db.session.commit()
        resp = post(auth_client, '/fork/trips/api/end', {'trip_id': trip.id, 'odometer': 1100})
        assert resp.status_code in (403, 404)
        assert db.session.get(Trip, trip.id).end_odometer is None
