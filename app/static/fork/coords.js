/* Fork (jjpmaia/may): parse coordinates typed or pasted by the user.
 *
 * MayCoords.parse(text) returns {lat, lon} or null. Accepts:
 *   "40.2033, -8.4103"  "40.2033 -8.4103"  "40,2033; -8,4103"
 *   "40°12'11.9\"N 8°24'37.1\"W"  "N 40° 12.198' W 8° 24.618'"
 *   geo:40.2033,-8.4103
 *   Google Maps links with @lat,lon  ?q=lat,lon  ll=lat,lon  !3dLAT!4dLON
 *   OpenStreetMap links with #map=zoom/lat/lon or mlat=..&mlon=..
 * MayCoords.isShortLink(text) flags maps.app.goo.gl / goo.gl links, which
 * only resolve through a redirect and cannot be parsed locally.
 */
(function (global) {
  'use strict';

  var NUM = '[-+]?\\d{1,3}(?:[.,]\\d+)?';

  function valid(lat, lon) {
    return isFinite(lat) && isFinite(lon) &&
      Math.abs(lat) <= 90 && Math.abs(lon) <= 180;
  }

  function num(s) { return parseFloat(String(s).replace(',', '.')); }

  function result(lat, lon) {
    lat = num(lat); lon = num(lon);
    return valid(lat, lon) ? { lat: lat, lon: lon } : null;
  }

  function fromUrl(text) {
    var m;
    // Google: !3dLAT!4dLON is the actual place; prefer it over @ (map centre).
    if ((m = text.match(/!3d(-?\d+\.\d+)!4d(-?\d+\.\d+)/))) return result(m[1], m[2]);
    if ((m = text.match(/[?&](?:q|query|ll|destination|center)=(-?\d+\.\d+)(?:,|%2C)\s*(-?\d+\.\d+)/i))) return result(m[1], m[2]);
    if ((m = text.match(/@(-?\d+\.\d+),(-?\d+\.\d+)/))) return result(m[1], m[2]);
    // OpenStreetMap
    if ((m = text.match(/mlat=(-?\d+\.\d+).*?mlon=(-?\d+\.\d+)/))) return result(m[1], m[2]);
    if ((m = text.match(/#map=\d+\/(-?\d+\.\d+)\/(-?\d+\.\d+)/))) return result(m[1], m[2]);
    return null;
  }

  // One DMS / DM / D component with optional hemisphere letter before or after.
  var DMS = new RegExp(
    '([NSEWOL])?\\s*(\\d{1,3}(?:[.,]\\d+)?)\\s*[°º:d]\\s*' +
    '(?:(\\d{1,2}(?:[.,]\\d+)?)\\s*[\'′’m:]\\s*)?' +
    '(?:(\\d{1,2}(?:[.,]\\d+)?)\\s*(?:"|″|”|\'\'|s)?\\s*)?' +
    '([NSEWOL])?', 'gi');

  function fromDms(text) {
    var parts = [], m;
    DMS.lastIndex = 0;
    while ((m = DMS.exec(text)) !== null) {
      if (m[0].trim() === '') { DMS.lastIndex++; continue; }
      if (m[1] && m[5]) {
        // "N 40° 12' W 8° 24'": the trailing letter belongs to the next value.
        DMS.lastIndex -= m[0].length - m[0].search(/[NSEWOL]\s*$/i);
      }
      var hemi = (m[1] || m[5] || '').toUpperCase();
      var v = num(m[2]) + (m[3] ? num(m[3]) / 60 : 0) + (m[4] ? num(m[4]) / 3600 : 0);
      // O = Oeste (pt), L = Leste (pt)
      if (hemi === 'S' || hemi === 'W' || hemi === 'O') v = -v;
      parts.push({ v: v, hemi: hemi });
    }
    if (parts.length !== 2) return null;
    var a = parts[0], b = parts[1];
    if ('EWOL'.indexOf(a.hemi) !== -1 && a.hemi && 'NS'.indexOf(b.hemi) !== -1 && b.hemi) {
      return result(b.v, a.v);
    }
    return result(a.v, b.v);
  }

  function parse(text) {
    if (!text) return null;
    text = String(text).trim();
    if (!text) return null;

    if (/^https?:\/\//i.test(text) || /maps|openstreetmap/i.test(text)) {
      var u = fromUrl(text);
      if (u) return u;
    }
    var m = text.match(/^geo:(-?\d+(?:\.\d+)?),(-?\d+(?:\.\d+)?)/i);
    if (m) return result(m[1], m[2]);

    if (/[°º′″]|\d\s*['"]/.test(text)) {
      var d = fromDms(text);
      if (d) return d;
    }

    // Plain pair. Comma-decimal pairs need a ; or whitespace separator.
    m = text.match(new RegExp('^(' + NUM + ')\\s*[;\\s]\\s*(' + NUM + ')$'));
    if (m) return result(m[1], m[2]);
    m = text.match(/^([-+]?\d{1,3}(?:\.\d+)?)\s*,\s*([-+]?\d{1,3}(?:\.\d+)?)$/);
    if (m) return result(m[1], m[2]);
    return null;
  }

  function isShortLink(text) {
    return /(?:maps\.app\.goo\.gl|goo\.gl\/maps)\//i.test(String(text || ''));
  }

  global.MayCoords = { parse: parse, isShortLink: isShortLink, valid: valid };
})(window);
