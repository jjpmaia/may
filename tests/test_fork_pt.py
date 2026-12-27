"""Fork (jjpmaia/may): Portuguese deadlines and DGEG fuel prices."""

import json
from datetime import date, datetime, timedelta

import pytest

from app import db
from app.fork import dgeg, pt_rules, quick_fill as qf
from app.fork.models import dgeg_price, ensure_tables, pt_deadline, station_dgeg
from app.models import FuelLog, FuelStation, Reminder, Vehicle
from app.utils import utcnow

ORIGIN = {'Origin': 'http://localhost'}


@pytest.fixture
def car(app, test_user):
    test_user.currency = 'EUR'
    v = Vehicle(owner_id=test_user.id, name='Peugeot 406 SW', vehicle_type='car',
                fuel_type='petrol', is_active=True)
    db.session.add(v)
    db.session.commit()
    ensure_tables()
    return v


def set_pt(vehicle, first=date(2001, 5, 14), category='M1', insurance=date(2026, 3, 1), fuel=None):
    pt_rules.save_country_info(vehicle.id, country='PT', first_registration=first,
                               category=category, insurance_renewal=insurance, dgeg_fuel=fuel)
    db.session.commit()


def managed(vehicle, kind=None):
    rows = db.session.execute(pt_deadline.select().where(pt_deadline.c.vehicle_id == vehicle.id)).all()
    out = {}
    for r in rows:
        m = db.session.get(Reminder, r.reminder_id)
        if kind is None or r.kind == kind:
            out.setdefault(r.kind, []).append(m)
    return out


# ----------------------------------------------------------------- date rules

class TestRules:
    def test_m1_inspection_schedule(self):
        d = pt_rules.inspection_deadlines(date(2020, 3, 10), 'M1', 2031)
        assert [x.year for x in d] == [2024, 2026, 2028, 2029, 2030, 2031]
        assert d[0] == date(2024, 3, 10)

    def test_n1_inspection_schedule(self):
        assert [x.year for x in pt_rules.inspection_deadlines(date(2023, 6, 1), 'N1', 2027)] == \
            [2025, 2026, 2027]

    def test_leap_day_registration(self):
        d = pt_rules.inspection_deadlines(date(2020, 2, 29), 'M1', 2029)
        assert d[1] == date(2026, 2, 28) and d[2] == date(2028, 2, 29)

    @pytest.mark.parametrize('year, expected', [
        (2001, None), (2002, date(2002, 5, 31)), (2026, date(2026, 5, 31)),
        (2027, date(2027, 10, 31)), (2028, date(2028, 4, 30)), (2035, date(2035, 4, 30)),
    ])
    def test_iuc_deadlines(self, year, expected):
        assert pt_rules.iuc_deadline(date(2001, 5, 14), year) == expected

    def test_iuc_february_registration(self):
        assert pt_rules.iuc_deadline(date(2010, 2, 3), 2024) == date(2024, 2, 29)

    def test_next_deadlines(self):
        info = {'first_registration': date(2001, 5, 14), 'category': 'M1',
                'insurance_renewal': date(2024, 3, 1)}
        after = date(2026, 12, 6)
        assert pt_rules.next_deadline('inspection', info, after) == date(2027, 5, 14)
        assert pt_rules.next_deadline('iuc', info, after) == date(2027, 10, 31)
        assert pt_rules.next_deadline('insurance', info, after) == date(2027, 3, 1)

    def test_months_before(self):
        assert pt_rules.months_before(date(2027, 5, 31), 3) == date(2027, 2, 28)
        assert pt_rules.months_before(date(2027, 2, 15), 3) == date(2026, 11, 15)


# ------------------------------------------------------------------- reminders

class TestDeadlineReminders:
    def test_sync_creates_three_reminders(self, app, car):
        set_pt(car)
        pt_rules.sync_vehicle(car, today=date(2026, 12, 6))
        m = managed(car)
        assert m['inspection'][0].due_date == date(2027, 5, 14)
        assert m['inspection'][0].reminder_type == 'mot'
        assert 'from 2027-02-14' in m['inspection'][0].description
        assert m['iuc'][0].due_date == date(2027, 10, 31) and m['iuc'][0].reminder_type == 'tax'
        assert m['insurance'][0].due_date == date(2027, 3, 1)
        assert all(r.notify_days_before == 30 for rs in m.values() for r in rs)

    def test_sync_is_idempotent(self, app, car):
        set_pt(car)
        pt_rules.sync_vehicle(car, today=date(2026, 12, 6))
        assert pt_rules.sync_vehicle(car, today=date(2026, 12, 6)) is False
        assert Reminder.query.count() == 3

    def test_completing_rolls_to_next(self, app, car):
        set_pt(car)
        pt_rules.sync_vehicle(car, today=date(2026, 12, 6))
        iuc = managed(car)['iuc'][0]
        iuc.is_completed = True
        db.session.commit()
        pt_rules.sync_vehicle(car, today=date(2026, 12, 7))
        due = sorted(r.due_date for r in managed(car)['iuc'] if not r.is_completed)
        assert due == [date(2028, 4, 30)]

    def test_overdue_reminder_kept(self, app, car):
        set_pt(car)
        pt_rules.sync_vehicle(car, today=date(2026, 12, 6))
        # Months later the inspection is overdue and not done: it must stay.
        pt_rules.sync_vehicle(car, today=date(2027, 6, 1))
        ins = managed(car)['inspection']
        assert len(ins) == 1 and ins[0].due_date == date(2027, 5, 14)

    def test_changing_data_moves_open_reminder(self, app, car):
        set_pt(car)
        pt_rules.sync_vehicle(car, today=date(2026, 12, 6))
        set_pt(car, insurance=date(2025, 7, 20))
        pt_rules.sync_vehicle(car, today=date(2026, 12, 6))
        ins = managed(car)['insurance']
        assert len(ins) == 1 and ins[0].due_date == date(2027, 7, 20)

    def test_leaving_portugal_removes_open_reminders(self, app, car):
        set_pt(car)
        pt_rules.sync_vehicle(car, today=date(2026, 12, 6))
        pt_rules.save_country_info(car.id, country=None, first_registration=None, category=None,
                                   insurance_renewal=None, dgeg_fuel=None)
        db.session.commit()
        pt_rules.sync_vehicle(car, today=date(2026, 12, 6))
        assert Reminder.query.count() == 0

    def test_deleted_reminder_recreated(self, app, car):
        set_pt(car)
        pt_rules.sync_vehicle(car, today=date(2026, 12, 6))
        db.session.delete(managed(car)['iuc'][0])
        db.session.commit()
        pt_rules.sync_vehicle(car, today=date(2026, 12, 6))
        assert len(managed(car)['iuc']) == 1

    def test_no_country_no_reminders(self, app, car):
        pt_rules.sync_vehicle(car, today=date(2026, 12, 6))
        assert Reminder.query.count() == 0

    def test_language_of_owner(self, app, car, test_user):
        test_user.language = 'pt'
        db.session.commit()
        set_pt(car)
        pt_rules.sync_vehicle(car, today=date(2026, 12, 6))
        assert managed(car)['inspection'][0].title == 'Inspeção periódica (IPO)'


class TestVehicleForm:
    def form(self, car, **kw):
        data = {'name': car.name, 'vehicle_type': 'car', 'fuel_type': 'petrol', 'is_active': 'on',
                'fork_country': 'PT', 'fork_first_registration': '2001-05-14',
                'fork_category': 'M1', 'fork_insurance_renewal': '2026-03-01', 'fork_dgeg_fuel': ''}
        data.update(kw)
        return data

    def test_edit_saves_and_creates_reminders(self, auth_client, car):
        auth_client.post(f'/vehicles/{car.id}/edit', data=self.form(car))
        info = pt_rules.country_info(car.id)
        assert info['country'] == 'PT' and info['first_registration'] == date(2001, 5, 14)
        assert {r.title for r in Reminder.query.all()} >= {'Periodic inspection (IPO)', 'Insurance renewal'}

    def test_create_vehicle_with_country(self, auth_client, test_user):
        ensure_tables()
        auth_client.post('/vehicles/new', data={
            'name': 'Opel Astra', 'vehicle_type': 'car', 'fuel_type': 'petrol',
            'fork_country': 'PT', 'fork_first_registration': '2004-09-01', 'fork_category': 'M1'})
        v = Vehicle.query.filter_by(name='Opel Astra').one()
        assert pt_rules.country_info(v.id)['country'] == 'PT'
        assert Reminder.query.filter_by(vehicle_id=v.id, reminder_type='tax').count() == 1

    def test_form_hides_pt_fields_without_country(self, auth_client, car):
        html = auth_client.get(f'/vehicles/{car.id}/edit').get_data(as_text=True)
        assert 'name="fork_country"' in html
        assert 'id="fork-pt-fields" class="grid grid-cols-1 gap-4 sm:grid-cols-3 hidden"' in html
        assert 'fork_dgeg_fuel' not in html   # DGEG off for this user

    def test_completing_from_reminders_page(self, auth_client, car):
        auth_client.post(f'/vehicles/{car.id}/edit', data=self.form(car))
        iuc = Reminder.query.filter_by(reminder_type='tax').one()
        auth_client.post(f'/reminders/{iuc.id}/complete')
        open_iuc = Reminder.query.filter_by(reminder_type='tax', is_completed=False).all()
        assert len(open_iuc) == 1 and open_iuc[0].id != iuc.id


class TestExtraNotifications:
    def test_window_and_eve(self, app, car, test_user, monkeypatch):
        sent = []
        from app.services import notifications
        monkeypatch.setattr(notifications.NotificationService, 'send_notification',
                            staticmethod(lambda user, title, msg, reminder=None: (sent.append(title) or (True, None))))
        test_user.email_reminders = True
        test_user.notification_method = 'email'
        db.session.commit()
        set_pt(car)
        pt_rules.sync_vehicle(car, today=date(2026, 12, 6))
        pt_rules.send_extra_notifications(today=date(2027, 2, 13))
        assert sent == []
        pt_rules.send_extra_notifications(today=date(2027, 2, 14))
        assert sent == ['You can now do the Periodic inspection (IPO)']
        pt_rules.send_extra_notifications(today=date(2027, 2, 20))
        assert len(sent) == 1                                  # not repeated
        pt_rules.send_extra_notifications(today=date(2027, 5, 13))
        assert 'Tomorrow: Periodic inspection (IPO)' in sent

    def test_no_channel_no_sending(self, app, car, test_user, monkeypatch):
        from app.services import notifications
        monkeypatch.setattr(notifications.NotificationService, 'send_notification',
                            staticmethod(lambda *a, **k: pytest.fail('should not send')))
        test_user.email_reminders = False
        db.session.commit()
        set_pt(car)
        pt_rules.sync_vehicle(car, today=date(2026, 12, 6))
        pt_rules.send_extra_notifications(today=date(2027, 5, 13))

    def test_scheduler_wrapper(self, app):
        from app.services import reminder_processor
        assert getattr(reminder_processor.process_due_reminders, '_fork_wrapped', False)


# ------------------------------------------------------------------------ DGEG

DGEG_ITEMS = [
    {'Id': 70001, 'Nome': 'Galp Taveiro', 'Marca': 'Galp', 'Preco': '1,769 €', 'Morada': 'EN 341',
     'Localidade': 'Taveiro', 'Municipio': 'Coimbra', 'CodPostal': '3045-504',
     'DataAtualizacao': '2026-12-06 08:00', 'Latitude': 40.19022, 'Longitude': -8.48228},
    {'Id': 70003, 'Nome': 'Prio Taveiro', 'Marca': 'Prio', 'Preco': '1,689 €', 'Morada': 'Rua',
     'Localidade': 'Taveiro', 'Municipio': 'Coimbra', 'CodPostal': '3045-500',
     'DataAtualizacao': '2026-12-06 08:00', 'Latitude': 40.18950, 'Longitude': -8.48050},
    {'Id': 70009, 'Nome': 'Far away', 'Marca': 'X', 'Preco': '1,500 €',
     'DataAtualizacao': '2026-01-01 08:00', 'Latitude': 41.15, 'Longitude': -8.61},
    {'Id': 70010, 'Nome': 'No coords', 'Preco': '1,500 €'},
]


class FakeResp:
    def __init__(self, items):
        self.items = items

    def raise_for_status(self):
        pass

    def json(self):
        return {'status': True, 'resultado': self.items}


@pytest.fixture
def dgeg_api(monkeypatch):
    calls = []

    def fake_get(url, params=None, timeout=None, headers=None):
        calls.append(params)
        return FakeResp(DGEG_ITEMS)
    monkeypatch.setattr(dgeg.requests, 'get', fake_get)
    return calls


@pytest.fixture
def dgeg_on(app, test_user):
    ensure_tables()
    dgeg.set_enabled(test_user.id, True)


class TestDgeg:
    def test_refresh_and_nearby(self, app, dgeg_api):
        with app.test_request_context():
            st = dgeg.nearby(40.19025, -8.48222, 3201, radius_m=1000)
        assert [s['name'] for s in st] == ['Galp Taveiro', 'Prio Taveiro']
        assert st[0]['price'] == 1.769 and st[0]['updated_at'] == datetime(2026, 12, 6, 8, 0)
        assert dgeg_api[0]['idsTiposComb'] == 3201
        assert db.session.execute(dgeg_price.select()).all().__len__() == 3   # no-coords row skipped

    def test_cached_for_a_few_hours(self, app, dgeg_api):
        with app.test_request_context():
            dgeg.nearby(40.19, -8.48, 3201)
            dgeg.nearby(40.19, -8.48, 3201)
        assert len(dgeg_api) == 1

    def test_stale_flag(self, app, dgeg_api):
        with app.test_request_context():
            st = dgeg.nearby(41.15, -8.61, 3201, radius_m=500)
        assert st[0]['stale']

    def test_failure_keeps_old_cache(self, app, dgeg_api, monkeypatch):
        import requests
        with app.test_request_context():
            dgeg.nearby(40.19, -8.48, 3201)
            from app.fork.models import dgeg_sync
            db.session.execute(dgeg_sync.update().values(fetched_at=utcnow() - timedelta(hours=10)))
            db.session.commit()

            def boom(*a, **k):
                raise requests.ConnectionError('down')
            monkeypatch.setattr(dgeg.requests, 'get', boom)
            assert dgeg.nearby(40.19025, -8.48222, 3201, radius_m=1000)

    def test_default_fuel_for_vehicle(self, app, car):
        assert dgeg.fuel_for_vehicle(car) == 3201
        set_pt(car, fuel=3205)
        assert dgeg.fuel_for_vehicle(car) == 3205
        car.fuel_type = 'electric'
        pt_rules.save_country_info(car.id, country=None, first_registration=None, category=None,
                                   insurance_renewal=None, dgeg_fuel=None)
        assert dgeg.fuel_for_vehicle(car) is None

    def test_prices_page_requires_opt_in(self, auth_client, car):
        resp = auth_client.get('/fork/fuel-prices')
        assert resp.status_code == 302
        assert auth_client.get('/fork/fuel-prices/api?lat=40&lon=-8&fuel=3201').status_code == 403

    def test_prices_api(self, auth_client, car, dgeg_on, dgeg_api):
        data = auth_client.get('/fork/fuel-prices/api?lat=40.19025&lon=-8.48222&fuel=3201&radius=1000').get_json()
        assert data['ok'] and [s['price'] for s in data['stations']] == [1.769, 1.689]
        assert 'DGEG' in data['attribution']
        assert auth_client.get('/fork/fuel-prices/api?lat=40&lon=-8&fuel=9999').status_code == 400

    def test_settings_toggle(self, auth_client, test_user, car):
        auth_client.post('/fork/settings', data={'dgeg_enabled': 'on'})
        assert dgeg.enabled_for(test_user)
        auth_client.post('/fork/settings', data={})
        assert not dgeg.enabled_for(test_user)


class TestDgegQuickFill:
    def test_boot_and_nearby(self, auth_client, car, dgeg_on, dgeg_api, monkeypatch):
        monkeypatch.setattr(qf, 'nearby_fuel_stations', lambda *a, **k: pytest.fail('no OSM call'))
        html = auth_client.get('/fuel/quick').get_data(as_text=True)
        boot = json.loads(html.split('id="qf-boot">', 1)[1].split('</script>', 1)[0])
        assert boot['dgegEnabled'] and boot['vehicles'][0]['dgeg_fuel'] == 3201
        data = auth_client.get(f'/fork/api/stations/nearby?lat=40.19025&lon=-8.48222&vehicle_id={car.id}').get_json()
        assert [d['name'] for d in data['dgeg']] == ['Galp Taveiro', 'Prio Taveiro']
        assert data['dgeg'][0]['price'] == 1.769

    def test_saved_station_gets_price(self, auth_client, car, test_user, dgeg_on, dgeg_api):
        db.session.add(FuelStation(user_id=test_user.id, name='Galp (saved)', latitude=40.19021,
                                   longitude=-8.48230))
        db.session.commit()
        data = auth_client.get(f'/fork/api/stations/nearby?lat=40.19025&lon=-8.48222&vehicle_id={car.id}').get_json()
        assert data['saved'][0]['price'] == 1.769
        assert [d['name'] for d in data['dgeg']] == ['Prio Taveiro']

    def test_dgeg_pick_creates_linked_station(self, auth_client, car, dgeg_on):
        pick = {'dgeg_id': 70003, 'name': 'Prio Taveiro', 'brand': 'Prio', 'address': 'Rua',
                'city': 'Taveiro', 'postcode': '3045-500', 'lat': 40.1895, 'lon': -8.4805}
        payload = {'vehicle_id': car.id, 'odometer': 1000, 'volume': 40, 'price_per_unit': 1.689,
                   'is_full_tank': True, 'station': {'dgeg': pick}}
        body = auth_client.post('/fork/api/fill-up', data=json.dumps(payload),
                                content_type='application/json', headers=ORIGIN).get_json()
        assert body['station'] == 'Prio Taveiro'
        s = FuelStation.query.filter_by(name='Prio Taveiro').one()
        link = db.session.execute(station_dgeg.select()).one()
        assert (link.station_id, link.dgeg_id) == (s.id, 70003)
        payload['odometer'] = 1100
        auth_client.post('/fork/api/fill-up', data=json.dumps(payload),
                         content_type='application/json', headers=ORIGIN)
        assert FuelStation.query.filter_by(name='Prio Taveiro').count() == 1

    def test_dgeg_pick_does_not_link_another_accounts_station(self, auth_client, car, dgeg_on,
                                                              admin_user):
        # Upstream 0.54.3: only a station's owner or an administrator may change it.
        s = FuelStation(user_id=admin_user.id, name='Prio (admin)', latitude=40.1895,
                        longitude=-8.4805)
        db.session.add(s)
        db.session.commit()
        pick = {'dgeg_id': 70003, 'name': 'Prio Taveiro', 'lat': 40.1895, 'lon': -8.4805}
        payload = {'vehicle_id': car.id, 'odometer': 1000, 'volume': 40, 'price_per_unit': 1.689,
                   'is_full_tank': True, 'station': {'dgeg': pick}}
        body = auth_client.post('/fork/api/fill-up', data=json.dumps(payload),
                                content_type='application/json', headers=ORIGIN).get_json()
        assert body['station'] == 'Prio (admin)'
        assert db.session.execute(station_dgeg.select()).first() is None

    def test_non_euro_vehicle_gets_no_prices(self, auth_client, car, test_user, dgeg_on, monkeypatch):
        monkeypatch.setattr(dgeg.requests, 'get', lambda *a, **k: pytest.fail('no DGEG call'))
        monkeypatch.setattr(qf, 'nearby_fuel_stations', lambda *a, **k: [])
        test_user.currency = 'CAD'
        db.session.commit()
        data = auth_client.get(f'/fork/api/stations/nearby?lat=40.19&lon=-8.48&vehicle_id={car.id}').get_json()
        assert data['dgeg'] == []

    def test_off_means_untouched(self, auth_client, car, monkeypatch):
        monkeypatch.setattr(dgeg.requests, 'get', lambda *a, **k: pytest.fail('no DGEG call'))
        monkeypatch.setattr(qf, 'nearby_fuel_stations', lambda *a, **k: [])
        data = auth_client.get(f'/fork/api/stations/nearby?lat=40.19&lon=-8.48&vehicle_id={car.id}').get_json()
        assert data['dgeg'] == []
        html = auth_client.get('/stations/').get_data(as_text=True)
        assert 'Fuel prices (DGEG)' not in html
