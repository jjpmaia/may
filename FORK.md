# jjpmaia/may — fork notes

This fork tracks [dannymcc/may](https://github.com/dannymcc/may) and adds
João's own changes on top.

## Branches

- `main` — mirror of upstream `main`. Never commit here.
- `joao` — what runs in production. Upstream releases are merged into it,
  and every change of ours arrives as a pull request into it.

## Image

`.github/workflows/joao.yml` tests every pull request into `joao` and, on push
to `joao`, publishes `ghcr.io/jjpmaia/may:joao` (also tagged `latest` and
`joao-<sha>`), amd64 only (the server is a DS923+). Upstream's `docker.yml` is left untouched so that it never
conflicts on merge.

## Updating from upstream

1. Sync `main` with `dannymcc/may` (GitHub "Sync fork" button, or
   `git fetch upstream && git push origin upstream/main:main`).
2. Open a pull request `main` → `joao`, resolve conflicts if any, let the
   tests pass, merge.
3. Back up `/data/may.db` before pulling the new image: migrations run on
   start-up.

## Fork changes

Keep fork-only code in new files where possible (new templates, blueprints,
static files) so upstream merges stay clean. Schema changes go in their own
Alembic migrations.

| Change | Status | Offered upstream |
|---|---|---|
| Own image workflow (`joao.yml`) | done | no (fork-only) |
| Station location: map picker, paste coords/map links, "use my location", stations map, server-side validation | done | planned |
| Geolocation allowed on own origin (`Permissions-Policy: geolocation=(self)`) | done | planned |
| Quick fill-up: 4-step phone screen behind the "Quick Fuel Entry" button, GPS, nearby stations (saved + OpenStreetMap), offline queue, app-icon shortcuts | done | maybe |
| Per-vehicle currency; fuel logs and expenses entered in another currency / volume unit, converted at the ECB rate of the day, original kept and shown | done | maybe |
| Dashboard: active vehicles by default (toggle to all), totals converted to the account currency at the ECB rate of each record's date | done | maybe |
| Quick trips: start/end in two taps with time and GPS, fuel and cost from full-tank intervals, route and GPS distance from Dawarich | done | maybe |
| Portugal (opt-in): legal deadlines (IPO, IUC, insurance) as managed reminders with extra notices; DGEG fuel prices (map, quick fill-up price, saved stations) | done | no (country-specific) |
| Quick fill-up summary: interval consumption vs the vehicle average, cost per km, cheapest DGEG price within 5 km, month total, next legal deadline | done | maybe |

## Where fork code lives

- `app/fork/` — package with the single hook `init_app(app)`, called once from
  `app/__init__.py`. Fork strings are translated in `app/fork/i18n.py` (not in
  upstream's `.po` files, which upstream regenerates wholesale).
- `app/templates/fork/`, `app/static/fork/` — fork templates and scripts,
  pulled into upstream templates with one-line `{% include %}`s.
- `app/static/vendor/leaflet/` — Leaflet 1.9.4 (BSD-2-Clause), vendored.
- `tests/test_fork_*.py` — fork tests; they run with the upstream suite.

- `app/fork/money.py` — currency handling. Forms are converted in a
  `before_request` hook before upstream's view reads them, so upstream rows
  always hold the vehicle's currency and the user's volume unit and every
  upstream statistic stays correct. Originals live in `fork_entry_money`,
  vehicle currencies in `fork_vehicle_currency`, ECB rates (Frankfurter) in
  `fork_fx_rate`. On a single vehicle's pages the currency label is swapped
  on the loaded user object with `set_committed_value` (never persisted).
- `app/fork/dashboard.py` — dashboard scope and currency. For "active" the
  request's user object gets a `get_all_vehicles` without archived vehicles
  (removed again at teardown); a `before_render_template` handler corrects
  totals, cost per distance and both charts for foreign-currency vehicles.
  `FORK_DASHBOARD_DEFAULT` (config) sets the default scope.
- `app/fork/trips.py`, `trip_fuel.py`, `dawarich.py` — quick trips (stored as
  upstream `Trip` rows, open while `end_odometer` is empty, purpose
  `personal`), times/positions in `fork_trip_meta`, Dawarich route cache in
  `fork_trip_route`, Dawarich URL/key in `fork_user_settings`. Trip fuel uses
  full-tank to full-tank stretches with upstream's rules for missed
  fill-ups and unrecorded readings (it calls `Vehicle._other_fuel_odometers`,
  `_unknown_fuel_reading_dates` and `_has_unknown_reading_between`: check
  them on upstream merges).
- `app/fork/fill_summary.py` — the summary on the quick fill-up's done step
  (`fork/fill_summary.html`), built from upstream's `get_consumption` and
  `get_average_consumption` so the figures match the rest of May.
- `app/fork/pt.py`, `pt_rules.py`, `dgeg.py` — Portugal, all opt-in. Per
  vehicle "Country of registration" (`fork_vehicle_country`); with PT the
  rules in `pt_rules.py` keep one open reminder per kind (`fork_pt_deadline`)
  and add the window-opening and day-before notices by wrapping upstream's
  `reminder_processor.process_due_reminders`. Per user "DGEG prices"
  (`fork_user_flags`); prices cached in `fork_dgeg_price`, saved stations
  linked in `fork_station_dgeg`. IUC dates follow DL 161/2026 (2027
  transition, April from 2028): revisit if the law changes again.
- `app/fork/models.py` — fork tables (`fork_fill_up_location`,
  `fork_vehicle_currency`, `fork_entry_money`, `fork_fx_rate`) on their own
  `MetaData`, created on first use with `CREATE TABLE IF NOT EXISTS`. They are
  deliberately outside Alembic so upstream migrations never gain a second
  head. Only add tables there; column changes need a hand-written `ALTER`.
- `conftest.py` (repo root) — points upstream's old quick-entry tests at the
  legacy screen (still served for POSTs and `?legacy=1`), and gives one
  upstream dashboard test, which archives its vehicle, the all-vehicles view.

Runtime wiring done from `app/fork` without editing upstream files: the GET
of `fuel.quick` is answered by the quick fill-up screen (config
`FORK_QUICK_FILL`, default on); `/static/manifest.json` is served with
`shortcuts` added; `FORK_OVERPASS_URL` (env) selects the Overpass server;
`FORK_FX_URL` (env) the exchange-rate API; `FORK_DGEG_URL` (env) the DGEG API.

Upstream files touched (keep these edits small): `app/__init__.py` (hook call),
`app/routes/stations.py` (coordinate validation), `app/templates/stations/form.html`
and `index.html` (includes), `app/templates/fuel/form.html`,
`expenses/form.html`, `vehicles/form.html` (one include each),
`fuel/index.html`, `expenses/index.html` (currency label + original amount),
`vehicles/view.html` (original amount, two lines), `dashboard.html` (scope
include, currency labels in recent activity), `trips/index.html` (two
includes: quick trip/Dawarich buttons, row link), `auth/settings.html` (one
include: Extras link).
