/* Fork (jjpmaia/may): currency / volume unit block on the fuel and expense
 * forms. Relabels the amount fields, shows the ECB rate, and on edit puts the
 * originally entered values back in the fields (the server converts on save).
 */
function forkMoneyInit() {
  'use strict';

  var box = document.getElementById('fork-money');
  if (!box) return;
  var D = JSON.parse(document.getElementById('fork-money-data').textContent);
  var T = JSON.parse(document.getElementById('fork-money-i18n').textContent);
  var isFuel = D.kind === 'fuel';

  var vehicleSel = document.getElementById('vehicle_id');
  var dateIn = document.getElementById('date');
  var curSel = document.getElementById('fork_currency');
  var unitSel = document.getElementById('fork_volume_unit');
  var rateBox = document.getElementById('fork_rate_box');
  var rateIn = document.getElementById('fork_rate');
  var ratePair = document.getElementById('fork_rate_pair');
  var hint = document.getElementById('fork_money_hint');
  var currencyTouched = false;

  function sub(s, map) {
    Object.keys(map).forEach(function (k) { s = s.split(k).join(map[k]); });
    return s;
  }
  function field(id) { return document.getElementById(id); }
  function base() {
    var id = vehicleSel ? vehicleSel.value : '';
    return D.vehicle_currencies[id] || D.default_currency;
  }
  function unitLabel() {
    var u = unitSel ? unitSel.value : D.user_unit;
    return D.unit_labels[u] || u;
  }
  function setLabel(id, text) {
    var l = document.querySelector('label[for="' + id + '"]');
    if (!l) return;
    // Keep a trailing " *" (required marker) if upstream had one.
    var star = /\*\s*$/.test(l.textContent) ? ' *' : '';
    l.textContent = text + star;
  }

  function relabel() {
    var c = curSel.value, u = unitLabel();
    if (isFuel) {
      setLabel('volume', T.volume + ' (' + u + ')');
      setLabel('price_per_unit', T.pricePer + ' ' + u + ' (' + c + ')');
      setLabel('discount_per_unit', T.discountPer + ' ' + u + ' (' + c + ')');
      setLabel('total_cost', T.totalCost + ' (' + c + ')');
      setLabel('sales_tax', T.salesTax + ' (' + c + ')');
    } else {
      setLabel('cost', T.cost + ' (' + c + ')');
    }
  }

  var rateRequest = 0;
  function refreshRate() {
    var c = curSel.value, b = base();
    var unitDiffers = isFuel && unitSel && unitSel.value !== D.user_unit;
    if (c === b) {
      rateBox.classList.add('hidden');
      rateIn.value = '';
      hint.textContent = unitDiffers ? sub(T.unitOnly, { __U__: D.unit_labels[D.user_unit] || D.user_unit }) : '';
      return;
    }
    rateBox.classList.remove('hidden');
    ratePair.textContent = sub(T.ratePair, { __F__: c, __T__: b });
    hint.textContent = T.rateLoading;
    var mine = ++rateRequest;
    var day = dateIn && dateIn.value ? dateIn.value : '';
    fetch('/fork/money/api/fx?date=' + encodeURIComponent(day) + '&from=' + c + '&to=' + b,
          { credentials: 'same-origin' })
      .then(function (r) { return r.json(); })
      .then(function (d) {
        if (mine !== rateRequest) return;
        var tail = ' ' + sub(T.saved, { __C__: b });
        if (d.ok) {
          rateIn.placeholder = d.rate.toFixed(4);
          hint.textContent = sub(T.rateAuto, {
            __D__: d.date, __F__: c, __T__: b, __R__: d.rate.toFixed(4)
          }) + tail;
        } else {
          rateIn.placeholder = '';
          hint.textContent = sub(T.rateNone, { __F__: c, __T__: b }) + tail;
        }
      })
      .catch(function () {
        if (mine === rateRequest) hint.textContent = sub(T.rateNone, { __F__: c, __T__: b });
      });
  }

  function update() { relabel(); refreshRate(); }

  // Edit: show the record as it was entered. Numbers first, selects last,
  // so the form never posts converted numbers labelled as the original
  // currency (which would convert them a second time).
  var o = D.original;
  if (o) {
    var put = function (id, v) {
      var el = field(id);
      if (el && v !== null && v !== undefined) el.value = v;
    };
    if (isFuel) {
      put('volume', o.volume);
      put('price_per_unit', o.price_per_unit);
      put('discount_per_unit', o.discount_per_unit);
      put('total_cost', o.total);
      put('sales_tax', o.sales_tax);
    } else {
      put('cost', o.total);
    }
    if (o.rate) rateIn.value = o.rate;
    if (unitSel && o.unit) unitSel.value = o.unit;
    if ([].some.call(curSel.options, function (op) { return op.value === o.currency; })) {
      curSel.value = o.currency;
    }
    currencyTouched = true;
  }

  curSel.addEventListener('change', function () { currencyTouched = true; update(); });
  if (unitSel) unitSel.addEventListener('change', update);
  if (dateIn) dateIn.addEventListener('change', refreshRate);
  if (vehicleSel) vehicleSel.addEventListener('change', function () {
    if (!currencyTouched) curSel.value = base();
    update();
  });

  update();
}

// The block sits above the amount fields in the form, so wait for the whole
// form before touching them.
if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', forkMoneyInit);
} else {
  forkMoneyInit();
}
