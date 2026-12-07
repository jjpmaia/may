/* Fork (jjpmaia/may): quick fill-up screen.
 *
 * Steps: [vehicle] → odometer → volume + full tank → price or total →
 * location/station → save. GPS starts on page load (high accuracy) and keeps
 * refining while the user types, so step 4 normally opens with a good fix.
 * Saves go to a JSON endpoint; with no connection the fill-up is kept in
 * localStorage and sent later (each carries a client_uuid, so a retry can
 * never create a duplicate).
 */
(function () {
  'use strict';

  var root = document.getElementById('qf');
  if (!root) return;

  var BOOT = JSON.parse(document.getElementById('qf-boot').textContent);
  var T = JSON.parse(document.getElementById('qf-i18n').textContent);
  var QUEUE_KEY = 'may.fork.quickFill.queue';
  var LAST_VEHICLE_KEY = 'may.fork.quickFill.vehicle';
  var lang = document.documentElement.lang || undefined;

  function $(sel, el) { return (el || root).querySelector(sel); }
  function $all(sel, el) { return Array.prototype.slice.call((el || root).querySelectorAll(sel)); }
  function tr(key, map) {
    var s = T[key] || key;
    Object.keys(map || {}).forEach(function (k) { s = s.split(k).join(map[k]); });
    return s;
  }
  function fmt(n, digits) {
    if (n === null || n === undefined || !isFinite(n)) return '';
    return new Intl.NumberFormat(lang, {
      minimumFractionDigits: digits || 0, maximumFractionDigits: digits === undefined ? 3 : digits
    }).format(n);
  }
  function money(n) { return BOOT.currencySymbol + ' ' + fmt(n, 2); }

  /* "1 234,5" / "1,234.5" / "1234.5" / "1234,5" → 1234.5 */
  function parseNum(s) {
    s = String(s || '').replace(/[\s  ]/g, '');
    if (!s) return null;
    var lastDot = s.lastIndexOf('.'), lastComma = s.lastIndexOf(',');
    if (lastDot !== -1 && lastComma !== -1) {
      var dec = lastDot > lastComma ? '.' : ',';
      var grp = dec === '.' ? ',' : '.';
      s = s.split(grp).join('').replace(dec, '.');
    } else if (lastComma !== -1) {
      s = s.replace(',', '.');
    }
    if (!/^\d*\.?\d+$|^\d+\.$/.test(s)) return null;
    var n = parseFloat(s);
    return isFinite(n) ? n : null;
  }

  function uuid() {
    if (window.crypto && crypto.randomUUID) return crypto.randomUUID();
    return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, function (c) {
      var r = Math.random() * 16 | 0;
      return (c === 'x' ? r : (r & 0x3 | 0x8)).toString(16);
    });
  }

  function localDate() {
    var d = new Date();
    return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' +
      String(d.getDate()).padStart(2, '0');
  }

  function showError(msg) {
    var el = $('#qf-error');
    el.textContent = msg || '';
    el.classList.toggle('hidden', !msg);
  }

  /* ---------------------------------------------------------------- state */
  var state = {
    vehicle: null, odometer: null, volume: null, full: true,
    price: null, total: null, fix: null, manualPos: null, station: null
  };

  var steps = [];
  var current = 0;

  function buildSteps() {
    steps = (BOOT.vehicles.length > 1 ? ['vehicle'] : [])
      .concat(['odometer', 'volume', 'price', 'location']);
  }

  function renderDots() {
    var dots = $('#qf-dots');
    dots.innerHTML = '';
    steps.forEach(function (_, i) {
      var d = document.createElement('span');
      d.className = 'block h-2.5 rounded-full ' + (i === current ? 'w-8 bg-primary-600' :
        i < current ? 'w-2.5 bg-primary-400' : 'w-2.5 bg-gray-300 dark:bg-gray-600');
      dots.appendChild(d);
    });
  }

  function show(name) {
    $all('section[data-step]').forEach(function (s) {
      s.classList.toggle('hidden', s.dataset.step !== name);
    });
    showError('');
    var focusable = { odometer: '#qf-odometer', volume: '#qf-volume', price: '#qf-price' }[name];
    if (focusable) setTimeout(function () { $(focusable).focus(); }, 50);
    if (name === 'location') enterLocation();
    if (name === 'price') applyDgegPrice();
  }

  function go(i) {
    current = Math.max(0, Math.min(i, steps.length - 1));
    renderDots();
    show(steps[current]);
    validate();
  }

  /* -------------------------------------------------------------- vehicle */
  function selectVehicle(v) {
    state.vehicle = v;
    if (v.currency_symbol) BOOT.currencySymbol = v.currency_symbol;
    $all('.qf-cur').forEach(function (el) { el.textContent = BOOT.currencySymbol; });
    try { localStorage.setItem(LAST_VEHICLE_KEY, String(v.id)); } catch (e) { /* private mode */ }
    $all('.qf-vehicle-name').forEach(function (el) {
      el.textContent = v.name + (v.reg ? ' · ' + v.reg : '');
    });
    $all('.qf-odo-unit').forEach(function (el) { el.textContent = v.odometer_unit; });
    $('#qf-price').placeholder = v.last_price ? fmt(v.last_price, 3) : '';
    $('#qf-odometer').placeholder = v.last_odometer ? fmt(v.last_odometer, 0) : '';
    state.dgegHere = null;
    dgegKey = null;
    dgegLookup();
  }

  function renderVehicles() {
    var box = $('#qf-vehicles');
    box.innerHTML = '';
    BOOT.vehicles.forEach(function (v) {
      var b = document.createElement('button');
      b.type = 'button';
      b.className = 'w-full text-left px-5 py-5 rounded-xl border-2 border-gray-300 dark:border-gray-600 ' +
        'bg-white dark:bg-gray-800 hover:border-primary-500';
      b.innerHTML = '<span class="block text-2xl font-semibold text-gray-900 dark:text-white"></span>' +
        '<span class="block text-base text-gray-500 dark:text-gray-400"></span>';
      b.firstChild.textContent = v.name;
      b.lastChild.textContent = [v.detail !== v.name ? v.detail : '', v.reg].filter(Boolean).join(' · ');
      b.addEventListener('click', function () { selectVehicle(v); go(current + 1); });
      box.appendChild(b);
    });
  }

  function initialVehicle() {
    var id = BOOT.preferredVehicleId;
    try {
      var stored = parseInt(localStorage.getItem(LAST_VEHICLE_KEY), 10);
      if (!new URLSearchParams(location.search).get('vehicle_id') && stored) id = stored;
    } catch (e) { /* ignore */ }
    return BOOT.vehicles.filter(function (v) { return v.id === id; })[0] || BOOT.vehicles[0];
  }

  /* ----------------------------------------------------------- validation */
  function validate() {
    var name = steps[current];
    var ok = false;
    var v = state.vehicle;

    if (name === 'odometer') {
      state.odometer = parseNum($('#qf-odometer').value);
      var last = v && v.last_odometer;
      var hint = last ? tr('last', { __V__: fmt(last, 0) + ' ' + v.odometer_unit }) : '';
      ok = state.odometer !== null && state.odometer > 0;
      if (ok && last && state.odometer < last) {
        ok = false;
        hint = tr('odoTooLow', { __V__: fmt(last, 0) });
      } else if (ok && last && state.odometer - last > 2000) {
        hint = tr('odoJump', { __V__: fmt(state.odometer - last, 0) + ' ' + v.odometer_unit });
      }
      $('#qf-odo-hint').textContent = hint;
    } else if (name === 'volume') {
      state.volume = parseNum($('#qf-volume').value);
      state.full = $('#qf-full').checked;
      ok = state.volume !== null && state.volume > 0;
    } else if (name === 'price') {
      var p = parseNum($('#qf-price').value), t = parseNum($('#qf-total').value);
      state.price = p; state.total = t;
      var hintP = '';
      if (p && state.volume) hintP = tr('computedTotal', { __V__: money(p * state.volume) });
      else if (t && state.volume) hintP = tr('computedPrice', { __V__: BOOT.currencySymbol + ' ' + fmt(t / state.volume, 3) });
      else if (v && v.last_price) hintP = tr('lastPrice', { __V__: BOOT.currencySymbol + ' ' + fmt(v.last_price, 3) });
      $('#qf-price-hint').textContent = hintP;
      ok = (p !== null && p > 0) || (t !== null && t > 0);
    } else {
      ok = true;
    }
    var section = $('section[data-step="' + name + '"]');
    var next = section && section.querySelector('[data-next]');
    if (next) next.disabled = !ok;
    return ok;
  }

  // Price and total are alternatives: typing in one clears the other.
  $('#qf-price').addEventListener('input', function () { if (this.value) $('#qf-total').value = ''; });
  $('#qf-total').addEventListener('input', function () { if (this.value) $('#qf-price').value = ''; });

  ['#qf-odometer', '#qf-volume', '#qf-price', '#qf-total'].forEach(function (sel) {
    $(sel).addEventListener('input', validate);
    $(sel).addEventListener('keydown', function (e) {
      if (e.key === 'Enter' && validate()) { e.preventDefault(); go(current + 1); }
    });
  });
  $('#qf-full').addEventListener('change', validate);
  $all('[data-next]').forEach(function (b) {
    b.addEventListener('click', function () { if (validate()) go(current + 1); });
  });
  $all('[data-back]').forEach(function (b) {
    b.addEventListener('click', function () { go(current - 1); });
  });

  /* ----------------------------------------------------------------- DGEG */
  var LITRES_PER_UNIT = { L: 1, gal: 4.54609, us_gal: 3.785411784 };
  var dgegKey = null;

  function dgegUsable() {
    var v = state.vehicle;
    return BOOT.dgegEnabled && v && v.dgeg_fuel && v.currency === 'EUR';
  }

  // Posted price at the station the phone is at (within 150 m), if any.
  function dgegLookup() {
    var p = position();
    if (!dgegUsable() || !p || !navigator.onLine) return;
    var key = state.vehicle.id + ':' + p.lat.toFixed(3) + ',' + p.lon.toFixed(3);
    if (key === dgegKey) return;
    dgegKey = key;
    fetch(BOOT.urls.dgeg + '?lat=' + p.lat + '&lon=' + p.lon + '&fuel=' + state.vehicle.dgeg_fuel + '&radius=150',
          { credentials: 'same-origin' })
      .then(function (r) { return r.ok ? r.json() : { stations: [] }; })
      .then(function (d) {
        var best = (d.stations || []).filter(function (s) { return !s.stale; })[0] || null;
        state.dgegHere = best ? { name: best.name, price: best.price, updated: best.updated_at, fuel: d.fuel_name } : null;
        if (steps[current] === 'price') applyDgegPrice();
      })
      .catch(function () { /* keep manual entry */ });
  }

  function applyDgegPrice() {
    var hint = $('#qf-dgeg-hint');
    var d = state.dgegHere;
    if (!d) { hint.textContent = ''; return; }
    var perUnit = d.price * (LITRES_PER_UNIT[BOOT.volumeUnit] || 1);
    if (!$('#qf-price').value && !$('#qf-total').value) {
      $('#qf-price').value = perUnit.toFixed(3);
      state.priceFromDgeg = true;
    }
    hint.textContent = tr('dgegHint', { __P__: perUnit.toFixed(3), __S__: d.name, __D__: d.updated || '' });
    validate();
  }

  /* ------------------------------------------------------------------ GPS */
  var watchId = null;

  function setGps(text) { $('#qf-gps').textContent = '📍 ' + text; }

  function startGps() {
    if (!('geolocation' in navigator)) { setGps(T.gpsOff); return; }
    setGps(T.gpsWaiting);
    watchId = navigator.geolocation.watchPosition(function (pos) {
      var c = pos.coords;
      var fresh = { lat: c.latitude, lon: c.longitude, accuracy: c.accuracy, at: Date.now() };
      // Keep the most accurate fix, but let a newer one win once the old one
      // is over a minute stale (the user may have driven to the pump).
      if (!state.fix || fresh.accuracy <= state.fix.accuracy || fresh.at - state.fix.at > 60000) {
        state.fix = fresh;
        setGps(tr('gpsAccuracy', { __M__: Math.round(fresh.accuracy) }));
        onFix();
        dgegLookup();
      }
    }, function (err) {
      setGps(T.gpsOff);
      if (err.code === 1) state.gpsDenied = true;
      if (steps[current] === 'location') updateLocStatus();
    }, { enableHighAccuracy: true, maximumAge: 0, timeout: 30000 });
  }

  /* ------------------------------------------------------- step 4: where */
  var map = null, marker = null, circle = null, nearbyFetchedFor = null;

  function position() { return state.manualPos || state.fix; }

  function distanceM(a, b, c, d) {
    var R = 6371000, toRad = Math.PI / 180;
    var dLat = (c - a) * toRad, dLon = (d - b) * toRad;
    var x = Math.sin(dLat / 2) * Math.sin(dLat / 2) +
      Math.cos(a * toRad) * Math.cos(c * toRad) * Math.sin(dLon / 2) * Math.sin(dLon / 2);
    return 2 * R * Math.asin(Math.sqrt(x));
  }

  function renderSummary() {
    var v = state.vehicle;
    var total = state.total || (state.price && state.volume ? state.price * state.volume : null);
    var unitPrice = state.price || (state.total && state.volume ? state.total / state.volume : null);
    var cells = [
      [fmt(state.odometer, 0), v.odometer_unit],
      [fmt(state.volume, 2), BOOT.volumeLabel + ' · ' + (state.full ? T.full : T.partial)],
      [total ? money(total) : '—',
        unitPrice ? BOOT.currencySymbol + ' ' + fmt(unitPrice, 3) + '/' + BOOT.volumeLabel : '']
    ];
    var box = $('#qf-summary');
    box.innerHTML = '';
    cells.forEach(function (c) {
      var d = document.createElement('div');
      d.className = 'p-2 rounded-lg bg-gray-100 dark:bg-gray-800';
      d.innerHTML = '<div class="text-lg font-semibold text-gray-900 dark:text-white"></div>' +
        '<div class="text-xs text-gray-500 dark:text-gray-400"></div>';
      d.firstChild.textContent = c[0];
      d.lastChild.textContent = c[1];
      box.appendChild(d);
    });
  }

  function ensureMap() {
    if (map || typeof L === 'undefined') return;
    L.Icon.Default.imagePath = document.querySelector('link[href*="vendor/leaflet/leaflet.css"]')
      .href.replace(/leaflet\.css.*$/, 'images/');
    map = L.map('qf-map', { zoomControl: true, attributionControl: true });
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 19,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
    }).addTo(map);
    map.setView([39.6, -8.0], 6);
    map.on('click', function (e) {
      state.manualPos = { lat: e.latlng.lat, lon: e.latlng.lng, accuracy: null, at: Date.now() };
      drawPosition(true);
    });
  }

  function drawPosition(fromUser) {
    var p = position();
    if (!map || !p) return;
    var ll = [p.lat, p.lon];
    if (!marker) {
      marker = L.marker(ll, { draggable: true }).addTo(map);
      marker.on('dragend', function () {
        var m = marker.getLatLng();
        state.manualPos = { lat: m.lat, lon: m.lng, accuracy: null, at: Date.now() };
        drawPosition(true);
      });
    } else {
      marker.setLatLng(ll);
    }
    if (circle) { map.removeLayer(circle); circle = null; }
    if (p.accuracy && !state.manualPos) {
      circle = L.circle(ll, { radius: p.accuracy, weight: 1, fillOpacity: 0.1 }).addTo(map);
    }
    if (!fromUser) map.setView(ll, 17);
    updateLocStatus();
    if (fromUser) refreshStations(true);
  }

  function updateLocStatus() {
    var p = position();
    var el = $('#qf-loc-status');
    if (p) el.textContent = p.accuracy ? tr('locFound', { __M__: Math.round(p.accuracy) }) : '';
    else el.textContent = state.gpsDenied ? T.gpsDenied : T.locNone;
  }

  function onFix() {
    if (steps[current] !== 'location' || state.manualPos) return;
    drawPosition(false);
    if (!nearbyFetchedFor) refreshStations(false);
  }

  function enterLocation() {
    renderSummary();
    ensureMap();
    setTimeout(function () { if (map) map.invalidateSize(); }, 100);
    if (position()) { drawPosition(false); refreshStations(false); }
    else { updateLocStatus(); renderStations(localStations(), [], null); }
  }

  function localStations() {
    var p = position();
    if (!p) return [];
    return BOOT.stations.map(function (s) {
      return Object.assign({}, s, { distance_m: Math.round(distanceM(p.lat, p.lon, s.lat, s.lon)) });
    }).filter(function (s) { return s.distance_m <= 250; })
      .sort(function (a, b) { return a.distance_m - b.distance_m; });
  }

  function refreshStations(force) {
    var p = position();
    if (!p) return;
    var key = p.lat.toFixed(4) + ',' + p.lon.toFixed(4);
    if (!force && nearbyFetchedFor === key) return;
    nearbyFetchedFor = key;

    var local = localStations();
    if (!navigator.onLine) { renderStations(local, [], 'offline'); return; }
    renderStations(local, [], 'searching');
    fetch(BOOT.urls.nearby + '?lat=' + p.lat + '&lon=' + p.lon + '&vehicle_id=' + state.vehicle.id,
          { credentials: 'same-origin' })
      .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then(function (data) {
        if (nearbyFetchedFor !== key) return; // superseded
        renderStations(data.saved, data.osm, data.osm_status, data.dgeg);
      })
      .catch(function () { renderStations(local, [], 'unavailable'); });
  }

  function stationOption(label, sub, value, checked) {
    var id = 'qf-st-' + Math.random().toString(36).slice(2);
    var wrap = document.createElement('label');
    wrap.htmlFor = id;
    wrap.className = 'flex items-center gap-3 px-4 py-3 rounded-xl border-2 cursor-pointer ' +
      'border-gray-300 dark:border-gray-600 has-[:checked]:border-primary-500 has-[:checked]:bg-primary-50 ' +
      'dark:has-[:checked]:bg-primary-900/30';
    wrap.innerHTML = '<input type="radio" name="qf-station" class="h-6 w-6 text-primary-600">' +
      '<span class="flex-1"><span class="block text-lg font-medium text-gray-900 dark:text-white"></span>' +
      '<span class="block text-sm text-gray-500 dark:text-gray-400"></span></span>';
    var input = wrap.querySelector('input');
    input.id = id;
    input.checked = !!checked;
    input.addEventListener('change', function () {
      state.station = value;
      $('#qf-other').classList.toggle('hidden', !(value && value.other));
      if (value && value.other) $('#qf-other-name').focus();
    });
    wrap.querySelector('.block.text-lg').textContent = label;
    wrap.querySelector('.block.text-sm').textContent = sub;
    if (checked) state.station = value;
    return wrap;
  }

  function priceLabel(o) {
    if (o.price === undefined || o.price === null) return '';
    return (o.price * (LITRES_PER_UNIT[BOOT.volumeUnit] || 1)).toFixed(3) + ' €/' + BOOT.volumeLabel +
      (o.price_stale ? ' (' + T.oldPrice + ')' : '');
  }

  function renderStations(saved, osm, status, dgegList) {
    var box = $('#qf-stations');
    box.innerHTML = '';
    state.station = null;
    $('#qf-other').classList.add('hidden');

    var preselected = false;
    (saved || []).forEach(function (s) {
      var pick = !preselected && s.distance_m <= BOOT.savedMatchRadius;
      if (pick) preselected = true;
      box.appendChild(stationOption(
        (s.fav ? '★ ' : '') + s.name,
        [s.brand, s.distance_m !== undefined ? s.distance_m + ' m' : '', priceLabel(s), T.saved].filter(Boolean).join(' · '),
        { id: s.id }, pick));
    });
    (dgegList || []).forEach(function (o) {
      var pick = !preselected && o.distance_m <= 80;
      if (pick) preselected = true;
      box.appendChild(stationOption(
        o.name,
        [o.brand !== o.name ? o.brand : '', o.distance_m + ' m', priceLabel(o), 'DGEG'].filter(Boolean).join(' · '),
        { dgeg: o }, pick));
    });
    (osm || []).forEach(function (o) {
      var pick = !preselected && o.distance_m <= 80;
      if (pick) preselected = true;
      box.appendChild(stationOption(
        o.name,
        [o.brand !== o.name ? o.brand : '', o.distance_m + ' m', T.fromOsm].filter(Boolean).join(' · '),
        { osm: o }, pick));
    });

    var msg = { searching: T.searching, unavailable: T.osmUnavailable }[status];
    if (status === 'ok' && !(saved || []).length && !(osm || []).length && !(dgegList || []).length) msg = T.osmNothing;
    if (msg) {
      var p = document.createElement('p');
      p.className = 'text-sm text-gray-500 dark:text-gray-400';
      p.textContent = msg;
      box.appendChild(p);
    }
    box.appendChild(stationOption(T.otherStation, '', { other: true }, false));
    box.appendChild(stationOption(T.noStation, '', null, !preselected));
  }

  /* ----------------------------------------------------------------- save */
  function payload() {
    var p = position();
    var choice = state.station;
    var station = null;
    if (choice && choice.id) station = { id: choice.id };
    else if (choice && choice.osm) station = { osm: choice.osm };
    else if (choice && choice.dgeg) station = { dgeg: choice.dgeg };
    else if (choice && choice.other) {
      var name = $('#qf-other-name').value.trim();
      station = name ? { name: name } : null;
    }
    // Saved while offline without a choice: let the server match the nearest
    // saved station when the fill-up is finally sent.
    if (!station && !navigator.onLine) station = { auto: true };
    return {
      client_uuid: uuid(),
      vehicle_id: state.vehicle.id,
      date: localDate(),
      odometer: state.odometer,
      volume: state.volume,
      is_full_tank: state.full,
      price_per_unit: state.price,
      total_cost: state.price ? null : state.total,
      location: p ? { lat: p.lat, lon: p.lon, accuracy: p.accuracy } : null,
      station: station
    };
  }

  function send(data) {
    return fetch(BOOT.urls.save, {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'Accept': 'application/json' },
      body: JSON.stringify(data)
    }).then(function (r) {
      // An expired session answers with a redirect to the login page (HTML).
      // That must never count as "saved": report it as 401 so the fill-up
      // stays queued until the user signs in again.
      var isJson = (r.headers.get('Content-Type') || '').indexOf('application/json') !== -1;
      if (r.redirected) return { status: 401, body: {} };
      if (!isJson) return { status: r.status >= 400 ? r.status : 500, body: {} };
      return r.json().catch(function () { return {}; }).then(function (body) {
        var status = r.status;
        if (status >= 200 && status < 300 && !(body && body.ok)) status = 500;
        return { status: status, body: body };
      });
    });
  }

  function readQueue() {
    try { return JSON.parse(localStorage.getItem(QUEUE_KEY) || '[]'); } catch (e) { return []; }
  }
  function writeQueue(q) {
    try { localStorage.setItem(QUEUE_KEY, JSON.stringify(q)); return true; } catch (e) { return false; }
  }

  function renderQueue() {
    var q = readQueue();
    var box = $('#qf-queue');
    box.innerHTML = '';
    box.classList.toggle('hidden', !q.length);
    if (!q.length) return;
    var p = document.createElement('p');
    p.textContent = tr('queueCount', { __N__: q.length });
    box.appendChild(p);
    q.forEach(function (item, i) {
      if (!item.error) return;
      var row = document.createElement('div');
      row.className = 'mt-2 flex items-center justify-between gap-2';
      var t = document.createElement('span');
      t.textContent = tr('queueFailed', { __E__: item.error }) + ' (' + fmt(item.data.odometer, 0) + ')';
      var b = document.createElement('button');
      b.type = 'button';
      b.className = 'underline';
      b.textContent = T.discard;
      b.addEventListener('click', function () {
        var qq = readQueue(); qq.splice(i, 1); writeQueue(qq); renderQueue();
      });
      row.appendChild(t); row.appendChild(b);
      box.appendChild(row);
    });
    var send = document.createElement('button');
    send.type = 'button';
    send.className = 'mt-2 font-semibold underline';
    send.textContent = T.sendNow;
    send.addEventListener('click', flushQueue);
    box.appendChild(send);
  }

  var flushing = false;
  function flushQueue() {
    if (flushing || !navigator.onLine) return;
    var q = readQueue();
    if (!q.length) return;
    flushing = true;
    var i = 0;
    (function next() {
      if (i >= q.length) {
        writeQueue(q.filter(function (x) { return !x.sent; }));
        flushing = false;
        renderQueue();
        return;
      }
      var item = q[i++];
      if (item.error) return next(); // waits for the user to discard it
      send(item.data).then(function (res) {
        if (res.status >= 200 && res.status < 300) item.sent = true;
        else if (res.status >= 400 && res.status < 500 && res.status !== 401 && res.status !== 408) {
          item.error = (res.body && res.body.error) || ('HTTP ' + res.status);
        }
        next();
      }).catch(function () { flushing = false; writeQueue(q.filter(function (x) { return !x.sent; })); renderQueue(); });
    })();
  }

  function done(result) {
    current = steps.length; // past the last step
    renderDots();
    if (watchId !== null) { navigator.geolocation.clearWatch(watchId); watchId = null; }
    $all('section[data-step]').forEach(function (s) { s.classList.toggle('hidden', s.dataset.step !== 'done'); });
    var box = $('#qf-result');
    box.innerHTML = '';
    if (result.queued) {
      $('#qf-done-title').textContent = T.queuedTitle;
      $('#qf-done-text').textContent = result.reason === 'auth' ? T.queuedAuthText : T.queuedText;
      // Offline: what was entered; the averages come once it reaches the server.
      var tiles = $('#qf-summary').cloneNode(true);
      tiles.removeAttribute('id');
      box.appendChild(tiles);
    } else if (result.summaryHtml) {
      // Server-rendered (Jinja-escaped) summary of the saved fill-up.
      $('#qf-done-title').textContent = T.done;
      $('#qf-done-text').textContent = '';
      box.innerHTML = result.summaryHtml;
    } else {
      $('#qf-done-title').textContent = T.done;
      $('#qf-done-text').textContent = result.station ? tr('doneStation', { __S__: result.station }) : '';
    }
    $('#qf-done-edit-wrap').classList.toggle('hidden', !result.editUrl);
    if (result.editUrl) $('#qf-done-edit').href = result.editUrl;
    $('#qf-done-vehicle').href = BOOT.urls.vehicle.replace('__ID__', state.vehicle.id);
    renderQueue();
  }

  $('#qf-save').addEventListener('click', function () {
    var btn = this;
    var data = payload();
    btn.disabled = true;
    var label = btn.textContent;
    btn.textContent = T.saving;

    function queueIt(reason) {
      var q = readQueue();
      q.push({ data: data, queuedAt: Date.now() });
      writeQueue(q);
      done({ queued: true, reason: reason });
    }

    if (!navigator.onLine) { queueIt(); return; }
    send(data).then(function (res) {
      btn.disabled = false; btn.textContent = label;
      if (res.status >= 200 && res.status < 300) {
        done({ station: res.body.station, summaryHtml: res.body.summary_html, editUrl: res.body.edit_url });
      } else if (res.status >= 500 || res.status === 0 || res.status === 401) {
        queueIt(res.status === 401 ? 'auth' : 'server');
      } else {
        showError((res.body && res.body.error) || ('HTTP ' + res.status));
        window.scrollTo(0, 0);
      }
    }).catch(function () {
      btn.disabled = false; btn.textContent = label;
      queueIt();
    });
  });

  $('#qf-again').addEventListener('click', function () {
    window.location.href = window.location.pathname + '?vehicle_id=' + state.vehicle.id;
  });

  window.addEventListener('online', flushQueue);

  /* ----------------------------------------------------------------- init */
  buildSteps();
  renderVehicles();
  selectVehicle(initialVehicle());
  startGps();
  renderQueue();
  flushQueue();
  go(0);
})();
