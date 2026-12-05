/* Fork (jjpmaia/may): map picker on the fuel station form. */
(function () {
  'use strict';

  var root = document.getElementById('station-location');
  if (!root || typeof L === 'undefined') return;

  var msg = root.dataset;
  var latIn = document.getElementById('latitude');
  var lonIn = document.getElementById('longitude');
  var paste = document.getElementById('loc-paste');
  var status = document.getElementById('loc-status');
  var errorEl = document.getElementById('loc-error');
  var form = root.closest('form');

  L.Icon.Default.imagePath = (document.querySelector('link[href*="vendor/leaflet/leaflet.css"]').href
    .replace(/leaflet\.css.*$/, 'images/'));

  var DEFAULT_VIEW = { center: [39.6, -8.0], zoom: 6 }; // mainland Portugal
  var map = L.map('station-map', { scrollWheelZoom: false });
  L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
    maxZoom: 19,
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
  }).addTo(map);

  var marker = null;
  var accuracyCircle = null;

  function showError(text) {
    errorEl.textContent = text || '';
    errorEl.classList.toggle('hidden', !text);
  }

  function setStatus(text) { status.textContent = text || ''; }

  function placeMarker(lat, lon, opts) {
    opts = opts || {};
    var ll = L.latLng(lat, lon);
    if (!marker) {
      marker = L.marker(ll, { draggable: true, autoPan: true }).addTo(map);
      marker.on('dragend', function () {
        var p = marker.getLatLng();
        writeInputs(p.lat, p.lng);
        clearAccuracy();
      });
    } else {
      marker.setLatLng(ll);
    }
    if (opts.writeInputs !== false) writeInputs(lat, lon);
    if (opts.pan !== false) map.setView(ll, Math.max(map.getZoom() || 0, opts.zoom || 17));
    showError('');
  }

  function removeMarker() {
    if (marker) { map.removeLayer(marker); marker = null; }
    clearAccuracy();
  }

  function clearAccuracy() {
    if (accuracyCircle) { map.removeLayer(accuracyCircle); accuracyCircle = null; }
  }

  function writeInputs(lat, lon) {
    latIn.value = lat.toFixed(6);
    lonIn.value = lon.toFixed(6);
  }

  function readInputs() {
    var a = latIn.value.trim(), b = lonIn.value.trim();
    if (!a && !b) return { empty: true };
    if (!a || !b) return { error: msg.msgBoth };
    var lat = parseFloat(a.replace(',', '.')), lon = parseFloat(b.replace(',', '.'));
    if (!isFinite(lat) || Math.abs(lat) > 90) return { error: msg.msgLatRange };
    if (!isFinite(lon) || Math.abs(lon) > 180) return { error: msg.msgLonRange };
    return { lat: lat, lon: lon };
  }

  // Initial view
  var init = readInputs();
  if (init.lat !== undefined) {
    placeMarker(init.lat, init.lon, { writeInputs: false, zoom: 17 });
  } else {
    map.setView(DEFAULT_VIEW.center, DEFAULT_VIEW.zoom);
  }

  map.on('click', function (e) {
    placeMarker(e.latlng.lat, e.latlng.lng, { pan: false });
    clearAccuracy();
  });

  // Typing in the lat/lon boxes moves the pin once both are valid.
  function onInputsChanged() {
    var r = readInputs();
    if (r.empty) { removeMarker(); showError(''); return; }
    if (r.error) { showError(r.error); return; }
    placeMarker(r.lat, r.lon, { writeInputs: false });
  }
  latIn.addEventListener('change', onInputsChanged);
  lonIn.addEventListener('change', onInputsChanged);

  // Paste box: coordinates in any common format, or a map link.
  function onPaste() {
    var text = paste.value.trim();
    if (!text) return;
    if (MayCoords.isShortLink(text)) { showError(msg.msgShortLink); return; }
    var c = MayCoords.parse(text);
    if (!c) { showError(msg.msgNotRecognised); return; }
    placeMarker(c.lat, c.lon);
    clearAccuracy();
    paste.value = '';
  }
  paste.addEventListener('change', onPaste);
  paste.addEventListener('paste', function () { setTimeout(onPaste, 0); });
  paste.addEventListener('keydown', function (e) {
    if (e.key === 'Enter') { e.preventDefault(); onPaste(); }
  });

  document.getElementById('loc-clear').addEventListener('click', function () {
    latIn.value = ''; lonIn.value = '';
    removeMarker(); showError(''); setStatus('');
  });

  // "Use my location": real GPS fix, refined for a few seconds.
  document.getElementById('loc-mine').addEventListener('click', function () {
    if (!('geolocation' in navigator)) { showError(msg.msgNoGeo); return; }
    setStatus(msg.msgLocating);
    showError('');
    var best = null;
    var watchId = navigator.geolocation.watchPosition(function (pos) {
      if (best && pos.coords.accuracy >= best.coords.accuracy) return;
      best = pos;
      var lat = pos.coords.latitude, lon = pos.coords.longitude;
      placeMarker(lat, lon, { zoom: 17 });
      clearAccuracy();
      accuracyCircle = L.circle([lat, lon], {
        radius: pos.coords.accuracy, weight: 1, fillOpacity: 0.1
      }).addTo(map);
      setStatus(msg.msgAccuracy.replace('__M__', Math.round(pos.coords.accuracy)));
      if (pos.coords.accuracy <= 15) navigator.geolocation.clearWatch(watchId);
    }, function (err) {
      navigator.geolocation.clearWatch(watchId);
      setStatus('');
      showError(msg.msgGeoError.replace('__E__', err.message));
    }, { enableHighAccuracy: true, timeout: 20000, maximumAge: 0 });
    setTimeout(function () { navigator.geolocation.clearWatch(watchId); }, 20000);
  });

  // Block submit on invalid coordinates (server validates too).
  if (form) {
    form.addEventListener('submit', function (e) {
      var r = readInputs();
      if (r.error) { e.preventDefault(); showError(r.error); latIn.focus(); }
    });
  }

  // The map may be laid out before the container has its final size.
  setTimeout(function () { map.invalidateSize(); }, 200);
})();
