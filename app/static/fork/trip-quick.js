/* Fork (jjpmaia/may): quick trip start / end. */
(function () {
  'use strict';
  var root = document.getElementById('tq');
  if (!root) return;
  var BOOT = JSON.parse(document.getElementById('tq-boot').textContent);
  var T = JSON.parse(document.getElementById('tq-i18n').textContent);
  var lang = document.documentElement.lang || undefined;
  var vehicle = null, fix = null, watchId = null;

  function $(s) { return root.querySelector(s); }
  function $all(s) { return Array.prototype.slice.call(root.querySelectorAll(s)); }
  function tr(k, m) { var s = T[k] || k; Object.keys(m || {}).forEach(function (x) { s = s.split(x).join(m[x]); }); return s; }
  function fmt(n, d) { return new Intl.NumberFormat(lang, { maximumFractionDigits: d === undefined ? 0 : d }).format(n); }
  function parseNum(s) {
    s = String(s || '').replace(/[\s  ]/g, '');
    if (!s) return null;
    var d = s.lastIndexOf('.'), c = s.lastIndexOf(',');
    if (d !== -1 && c !== -1) { var dec = d > c ? '.' : ','; s = s.split(dec === '.' ? ',' : '.').join('').replace(dec, '.'); }
    else if (c !== -1) s = s.replace(',', '.');
    var n = parseFloat(s);
    return /^\d*\.?\d+$/.test(s) && isFinite(n) ? n : null;
  }
  function localDate() {
    var d = new Date();
    return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0');
  }
  function error(msg) { var e = $('#tq-error'); e.textContent = msg || ''; e.classList.toggle('hidden', !msg); }
  function show(step) {
    $all('section[data-step]').forEach(function (s) { s.classList.toggle('hidden', s.dataset.step !== step); });
    error('');
    var f = { start: '#tq-start-odo', end: '#tq-end-odo' }[step];
    if (f) setTimeout(function () { $(f).focus(); }, 50);
  }

  /* GPS */
  function startGps() {
    if (!('geolocation' in navigator)) { $('#tq-gps').textContent = '📍 ' + T.gpsOff; return; }
    watchId = navigator.geolocation.watchPosition(function (p) {
      var c = p.coords;
      if (!fix || c.accuracy <= fix.accuracy || Date.now() - fix.at > 60000) {
        fix = { lat: c.latitude, lon: c.longitude, accuracy: c.accuracy, at: Date.now() };
        $('#tq-gps').textContent = '📍 ' + tr('gpsAccuracy', { __M__: Math.round(c.accuracy) });
      }
    }, function () { $('#tq-gps').textContent = '📍 ' + T.gpsOff; },
    { enableHighAccuracy: true, maximumAge: 0, timeout: 30000 });
  }
  function location() { return fix ? { lat: fix.lat, lon: fix.lon, accuracy: fix.accuracy } : null; }

  /* Vehicle */
  function choose(v) {
    vehicle = v;
    $all('.tq-vehicle-name').forEach(function (el) { el.textContent = v.name + (v.reg ? ' · ' + v.reg : ''); });
    $all('.tq-unit').forEach(function (el) { el.textContent = v.odometer_unit; });
    if (v.open_trip) {
      var t = v.open_trip;
      var when = t.started_at ? new Date(t.started_at).toLocaleString(lang, { dateStyle: 'short', timeStyle: 'short' }) : t.date;
      $('#tq-open-info').textContent = tr('startedAt', { __W__: when, __O__: fmt(t.start_odometer) + ' ' + v.odometer_unit }) +
        (t.start_location ? ' ' + tr('from', { __P__: t.start_location }) : '');
      $('#tq-end-odo').value = '';
      $('#tq-end-odo').placeholder = fmt(t.start_odometer);
      validateEnd();
      show('end');
    } else {
      $('#tq-start-odo').value = v.last_odometer ? Math.round(v.last_odometer) : '';
      $('#tq-start-hint').textContent = v.last_odometer ? tr('last', { __V__: fmt(v.last_odometer) + ' ' + v.odometer_unit }) : '';
      validateStart();
      show('start');
    }
  }
  function renderVehicles() {
    var box = $('#tq-vehicles'); box.innerHTML = '';
    BOOT.vehicles.forEach(function (v) {
      var b = document.createElement('button');
      b.type = 'button';
      b.className = 'w-full text-left px-5 py-5 rounded-xl border-2 bg-white dark:bg-gray-800 hover:border-primary-500 ' +
        (v.open_trip ? 'border-amber-400' : 'border-gray-300 dark:border-gray-600');
      b.innerHTML = '<span class="block text-2xl font-semibold text-gray-900 dark:text-white"></span><span class="block text-base text-gray-500 dark:text-gray-400"></span>';
      b.firstChild.textContent = v.name;
      b.lastChild.textContent = [v.reg, v.open_trip ? '⏱ ' + T.inProgress : ''].filter(Boolean).join(' · ');
      b.addEventListener('click', function () { choose(v); });
      box.appendChild(b);
    });
  }

  /* Validation */
  function validateStart() {
    var n = parseNum($('#tq-start-odo').value);
    $('#tq-start').disabled = !(n !== null && n >= 0);
  }
  function validateEnd() {
    var n = parseNum($('#tq-end-odo').value), s = vehicle.open_trip.start_odometer;
    var ok = n !== null && n >= s;
    $('#tq-end').disabled = !ok;
    $('#tq-end-hint').textContent = n === null ? '' : (n < s ? tr('tooLow', { __V__: fmt(s) }) :
      tr('distance', { __V__: fmt(n - s, 1) + ' ' + vehicle.odometer_unit }));
  }
  $('#tq-start-odo').addEventListener('input', validateStart);
  $('#tq-end-odo').addEventListener('input', validateEnd);

  /* Save */
  function post(url, data) {
    return fetch(url, {
      method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'Accept': 'application/json' },
      body: JSON.stringify(data)
    }).then(function (r) {
      if (r.redirected) { window.location.href = r.url; throw new Error('auth'); }
      return r.json().then(function (b) { return { status: r.status, body: b }; });
    });
  }
  function busy(btn, on) {
    if (on) { btn.dataset.label = btn.textContent; btn.textContent = T.saving; btn.disabled = true; }
    else { btn.textContent = btn.dataset.label; btn.disabled = false; }
  }
  function done(title, text, tripId) {
    if (watchId !== null) navigator.geolocation.clearWatch(watchId);
    $('#tq-done-title').textContent = title;
    $('#tq-done-text').textContent = text || '';
    var a = $('#tq-done-trip');
    a.classList.toggle('hidden', !tripId);
    if (tripId) a.href = BOOT.urls.trip.replace('__ID__', tripId);
    show('done');
  }

  $('#tq-start').addEventListener('click', function () {
    var btn = this; busy(btn, true);
    post(BOOT.urls.start, { vehicle_id: vehicle.id, odometer: parseNum($('#tq-start-odo').value),
                            location: location(), date: localDate() })
      .then(function (res) {
        busy(btn, false);
        if (res.body.ok) done(T.started, res.body.start_location || '', null);
        else error(res.body.error || ('HTTP ' + res.status));
      })
      .catch(function (e) { busy(btn, false); if (e.message !== 'auth') error(T.offline); });
  });
  $('#tq-end').addEventListener('click', function () {
    var btn = this; busy(btn, true);
    post(BOOT.urls.end, { trip_id: vehicle.open_trip.id, odometer: parseNum($('#tq-end-odo').value),
                          location: location() })
      .then(function (res) {
        busy(btn, false);
        if (res.body.ok) done(T.ended, tr('endedText', { __D__: fmt(res.body.distance, 1) + ' ' + vehicle.odometer_unit }), res.body.trip_id);
        else error(res.body.error || ('HTTP ' + res.status));
      })
      .catch(function (e) { busy(btn, false); if (e.message !== 'auth') error(T.offline); });
  });
  $all('[data-back]').forEach(function (b) { b.addEventListener('click', function () { show('vehicle'); }); });

  /* Init */
  startGps();
  renderVehicles();
  var vs = BOOT.vehicles;
  var pre = vs.filter(function (v) { return v.id === BOOT.preferredVehicleId; })[0];
  if (pre) choose(pre);
  else if (vs.length === 1) choose(vs[0]);
  else show('vehicle');
  if (vs.length > 1) $all('.tq-back').forEach(function (b) { b.classList.remove('hidden'); });
})();
