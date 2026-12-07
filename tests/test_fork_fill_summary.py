"""Fork (jjpmaia/may): summary after a quick fill-up."""

import json
import uuid
from datetime import date, timedelta

import pytest

from app import db
from app.fork import dgeg, pt_rules
from app.fork.models import ensure_tables
from app.models import FuelStation, Vehicle

ORIGIN = {'Origin': 'http://localhost'}
HERE = {'lat': 40.19025, 'lon': -8.48222, 'accuracy': 6}


@pytest.fixture
def car(app, test_user):
    test_user.currency = 'EUR'
    test_user.volume_unit = 'L'
    test_user.consumption_unit = 'L/100km'
    test_user.distance_unit = 'km'
    v = Vehicle(owner_id=test_user.id, name='Peugeot 406 SW', vehicle_type='car',
                fuel_type='petrol', is_active=True)
    db.session.add(v)
    db.session.commit()
    ensure_tables()
    return v


def fill(client, car, odometer, volume, price=1.7, full=True, location=None, station=None, **extra):
    payload = {'vehicle_id': car.id, 'odometer': odometer, 'volume': volume,
               'price_per_unit': price, 'is_full_tank': full, 'location': location,
               'station': station}
    payload.update(extra)
    resp = auth = client.post('/fork/api/fill-up', data=json.dumps(payload),
                              content_type='application/json', headers=ORIGIN)
    assert resp.status_code == 200, auth.get_json()
    return resp.get_json()


class TestConsumption:
    def test_first_full_tank_waits(self, auth_client, car):
        body = fill(auth_client, car, 1000, 40)
        html = body['summary_html']
        assert 'Consumption is available from the next full tank.' in html
        assert '1 fill-up' in html and '68.00' in html
        assert body['edit_url'] == f"/fuel/{body['id']}/edit"

    def test_interval_and_average(self, auth_client, car):
        fill(auth_client, car, 1000, 40)
        html = fill(auth_client, car, 1500, 30)['summary_html']
        assert '6.0 <span class="text-lg font-medium">L/100km</span>' in html
        assert '500 km since the last full tank' in html
        assert 'Same as your average (6.0)' in html
        assert '0.102/km' in html                      # 51.00 € / 500 km
        html = fill(auth_client, car, 2000, 40)['summary_html']
        assert '8.0 <span' in html
        assert '1.0 L/100km above your average (7.0)' in html
        assert 'text-amber-700' in html
        html = fill(auth_client, car, 2500, 25)['summary_html']
        assert '5.0 <span' in html and 'below your average (6.3)' in html

    def test_partial_counts_in_next_full(self, auth_client, car):
        fill(auth_client, car, 1000, 40)
        assert 'Partial fill-up' in fill(auth_client, car, 1200, 10, full=False)['summary_html']
        html = fill(auth_client, car, 1500, 20)['summary_html']
        assert '6.0 <span' in html                     # (10 + 20) L / 500 km
        assert '3 fill-ups' in html

    def test_missed_fill_up_gives_no_figure(self, auth_client, car):
        fill(auth_client, car, 1000, 40)
        from app.models import FuelLog
        mid = FuelLog(vehicle_id=car.id, user_id=car.owner_id, date=date.today(), odometer=1200,
                      volume=5, price_per_unit=1.7, total_cost=8.5, is_full_tank=False,
                      is_missed=True)
        db.session.add(mid)
        db.session.commit()
        html = fill(auth_client, car, 1500, 30)['summary_html']
        assert 'Consumption is available from the next full tank.' in html

    def test_portuguese(self, auth_client, car, test_user):
        test_user.language = 'pt'
        db.session.commit()
        from flask_babel import refresh
        refresh()   # the test app context outlives requests and caches the locale
        fill(auth_client, car, 1000, 40)
        html = fill(auth_client, car, 1500, 30)['summary_html']
        assert 'desde o último depósito cheio' in html and 'Este mês' in html

    def test_duplicate_resend_has_summary(self, auth_client, car):
        key = str(uuid.uuid4())
        first = fill(auth_client, car, 1000, 40, client_uuid=key)
        again = fill(auth_client, car, 1000, 40, client_uuid=key)
        assert again['duplicate'] and again['id'] == first['id']
        assert 'Consumption' in again['summary_html']


class TestDeadline:
    def test_shown_within_60_days(self, auth_client, car):
        due = date.today() + timedelta(days=20)
        pt_rules.save_country_info(car.id, country='PT', first_registration=date(2001, 5, 14),
                                   category='M1', insurance_renewal=due.replace(year=due.year - 1),
                                   dgeg_fuel=None)
        db.session.commit()
        pt_rules.sync_vehicle(car)
        html = fill(auth_client, car, 1000, 40)['summary_html']
        assert 'Insurance renewal' in html and 'in 20 days' in html

    def test_hidden_without_country(self, auth_client, car):
        assert 'data-summary="deadline"' not in fill(auth_client, car, 1000, 40)['summary_html']


DGEG_ITEMS = [
    {'Id': 1, 'Nome': 'Galp Taveiro', 'Marca': 'Galp', 'Preco': '1,769 €',
     'DataAtualizacao': '2099-01-01 08:00', 'Latitude': 40.19022, 'Longitude': -8.48228},
    {'Id': 2, 'Nome': 'Prio Taveiro', 'Marca': 'Prio', 'Preco': '1,689 €',
     'DataAtualizacao': '2099-01-01 08:00', 'Latitude': 40.18950, 'Longitude': -8.48050},
    {'Id': 3, 'Nome': 'Old price', 'Preco': '1,200 €',
     'DataAtualizacao': '2020-01-01 08:00', 'Latitude': 40.1900, 'Longitude': -8.4820},
    {'Id': 4, 'Nome': 'Porto', 'Preco': '1,100 €',
     'DataAtualizacao': '2099-01-01 08:00', 'Latitude': 41.15, 'Longitude': -8.61},
]


@pytest.fixture
def dgeg_on(app, test_user, monkeypatch):
    class Resp:
        def raise_for_status(self):
            pass

        def json(self):
            return {'status': True, 'resultado': DGEG_ITEMS}
    monkeypatch.setattr(dgeg.requests, 'get', lambda *a, **k: Resp())
    ensure_tables()
    dgeg.set_enabled(test_user.id, True)


class TestPriceCheck:
    def test_cheaper_nearby(self, auth_client, car, dgeg_on):
        html = fill(auth_client, car, 1000, 40, price=1.769, location=HERE)['summary_html']
        assert 'Prio Taveiro (0.2 km) was at € 1.689' in html
        assert '€ 0.080/L cheaper: € 3.20 on this fill-up' in html
        assert 'Old price' not in html and 'Porto' not in html

    def test_best_price(self, auth_client, car, dgeg_on):
        html = fill(auth_client, car, 1000, 40, price=1.689, location=HERE)['summary_html']
        assert 'Best price within 5 km.' in html

    def test_no_location_or_off(self, auth_client, car, dgeg_on, test_user):
        assert 'data-summary="price"' not in fill(auth_client, car, 1000, 40)['summary_html']
        dgeg.set_enabled(test_user.id, False)
        html = fill(auth_client, car, 1100, 40, location=HERE)['summary_html']
        assert 'data-summary="price"' not in html


class TestStationWithoutLocation:
    def test_typed_name_completes_saved_station(self, auth_client, car, test_user):
        db.session.add(FuelStation(user_id=test_user.id, name='Galp Taveiro'))
        db.session.commit()
        body = fill(auth_client, car, 1000, 40, location=HERE, station={'name': 'galp taveiro'})
        assert body['station'] == 'Galp Taveiro'
        s = FuelStation.query.one()
        assert (round(s.latitude, 5), round(s.longitude, 5)) == (40.19025, -8.48222)

    def test_existing_location_kept(self, auth_client, car, test_user):
        db.session.add(FuelStation(user_id=test_user.id, name='Galp', latitude=40.0, longitude=-8.0))
        db.session.commit()
        fill(auth_client, car, 1000, 40, location=HERE, station={'name': 'Galp'})
        assert FuelStation.query.one().latitude == 40.0

    def test_names_offered(self, auth_client, car, test_user):
        db.session.add(FuelStation(user_id=test_user.id, name='Repsol Antanhol'))
        db.session.commit()
        html = auth_client.get('/fuel/quick').get_data(as_text=True)
        assert '<option value="Repsol Antanhol">' in html
