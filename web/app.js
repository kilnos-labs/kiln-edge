/* kiln-edge: the tuning page. Pick a slot, quick or full, then one test at
   a time: the pictures, print it (after a confirm), pick the best one on a
   drawing of the print, next. At the end the results are saved for the
   filament. Plain browser JavaScript, no libraries, nothing from the
   internet. GPLv3 like the rest of the plugin. */
(function () {
  'use strict';

  var BASE = '/server/kiln_edge/';
  var S = {state: null, slot: null, mode: null, tests: [], i: 0,
           values: {}, done: [], layout: null, pickValue: null, savedKey: null,
           zSaved: null, started: null};

  function $(id) { return document.getElementById(id); }
  function show(id, on) { $(id).classList.toggle('hidden', !on); }
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c];
    });
  }

  function api(path, body) {
    var opt = body === undefined ? {} : {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(body)
    };
    return fetch(BASE + path, opt).then(function (r) {
      return r.text().then(function (t) {
        var j = null;
        try { j = JSON.parse(t); } catch (e) { /* not JSON */ }
        if (!r.ok) {
          var m = j && j.error ? (j.error.message || j.error) : (t || r.statusText);
          throw new Error(typeof m === 'string' ? m : JSON.stringify(m));
        }
        return j && j.result !== undefined ? j.result : j;
      });
    });
  }
  function say(text, level) {
    var m = $('msg');
    m.textContent = text || '';
    m.className = 'msg ' + (level || '');
  }

  // ---------- units ----------
  var UNIT = {temperature: ' °C', pressure_advance: '', flow: ' %',
              retraction: ' mm', max_flow: ' mm³/s'};
  var KEY = {temperature: 'temp', pressure_advance: 'pa', flow: 'flow',
             retraction: 'retract', max_flow: 'max_flow'};
  function fmt(test, v) {
    if (v == null) return '–';
    if (test === 'first_layer') return (v > 0 ? '+' : '') + Number(v).toFixed(4).replace(/0$/, '') + ' mm';
    if (test === 'pressure_advance') return Number(v).toFixed(3);
    if (test === 'flow') return Number(v).toFixed(1) + UNIT.flow;
    return Number(v) + UNIT[test];
  }
  // the stored value for a picked one (flow: 102.5 % -> 1.025)
  function toStore(test, v) { return test === 'flow' ? Math.round(v * 10) / 1000 : v; }
  function fromStore(key, v) { return key === 'flow' ? v * 100 : v; }

  // a retraction length: 0.35, 0.4, 1 (no rounding to 0.1)
  function len(v) { return v == null ? '–' : Number(Number(v).toFixed(3)) + ' mm'; }
  function mm(v) { return v == null ? '–' : Number(v).toFixed(3) + ' mm'; }
  function isPrinterTest(id) {
    return S.state.tests.some(function (t) { return t.id === id && t.printer; });
  }

  // no changer: one filament, picked here
  function one() { return S.state.engine === 'one'; }

  // ---------- header ----------
  function renderChips() {
    var st = S.state, c = [];
    document.body.classList.toggle('one', one());
    $('refused-text').textContent = st.refused;
    show('refused', !!st.refused);
    show('step-slot', !st.refused);
    show('retract-card', !st.refused);
    show('z-card', !st.refused && st.tests.some(function (t) { return t.printer; }));
    c.push('<span class="chip">Nozzle ' + st.nozzle + ' mm</span>');
    if (st.pressure_advance != null) {
      c.push('<span class="chip">PA now ' + Number(st.pressure_advance).toFixed(3) + '</span>');
    }
    if (st.retraction.on) {
      c.push('<span class="chip">Retraction now ' + len(st.retraction.live) + '</span>');
    }
    if (st.printing) {
      c.push('<span class="chip warn">' + (st.print.state === 'paused' ? 'Print paused' : 'Printing') + '</span>');
    }
    if (!st.api_ok) c.push('<span class="chip warn">Needs Kiln OS plugin API 1.14</span>');
    if (st.webslicer) c.push('<span class="chip ok">Kiln Fire</span>');
    $('chips').innerHTML = c.join('');
    $('ver').textContent = st.version;
  }

  // ---------- what the printer does now ----------
  function renderPrint() {
    var p = S.state.print, t = '';
    if (p.state === 'printing') {
      t = p.test ? 'The test is printing. The next one can start when it has finished.' :
        'The printer is printing ' + p.file + '. A test can start when it has finished.';
    } else if (p.state === 'paused') {
      t = 'The print is paused (' + p.file + '). Resume or cancel it on the printer: until then no test can start.';
    } else if (S.started && p.file === S.started.file && Date.now() - S.started.at > 10000) {
      // (just started, the printer may still show how the last print ended)
      if (p.state === 'complete') t = 'The test is finished. When it has cooled, pick the best one below. ' +
        'The next test starts only when you press "Print this test".';
      else if (p.state === 'cancelled') t = 'The test was cancelled. You can print it again.';
      else if (p.state === 'error') t = 'The test stopped with an error: ' + (p.message || 'see the console') + '.';
      if (t && !S.started.over) { S.started.over = true; say(''); }
    }
    $('print-now').textContent = t;
    show('print-now', !!t);
    $('print-btn').disabled = $('confirm-yes').disabled = S.state.printing;
  }
  // the printer's side of the page, kept up to date
  function refresh() {
    if (document.hidden || !S.state) return;
    api('state').then(function (st) {
      S.state = st;
      renderChips(); renderSlots(); renderPrint(); renderPicked();
      if (one() && S.slot && S.key !== slotInfo().save_key) {
        // picked elsewhere, or Spoolman's active spool changed: these
        // results aren't that filament's
        S.slot = S.key = null;
        ['step-mode', 'step-test', 'step-save'].forEach(function (id) { show(id, false); });
        fillForm();
        say('Another filament was picked: start its tuning again above.');
      }
    }).catch(function () { /* the next one */ });
  }

  // ---------- 1: slots ----------
  var FILAMENT = {
    empty: 'No filament at the IFS',
    strand: 'Spool run out: its end is past the IFS, the rest is still in the toolhead',
    gone: 'Run out: no filament at the IFS or in the toolhead'
  };
  function renderSlots() {
    var html = S.state.slots.map(function (s) {
      var col = s.color ? '#' + s.color : 'transparent';
      var name = [s.vendor, s.name].filter(Boolean).join(' ');
      var saved = Object.keys(s.saved || {}).filter(function (k) {
        return ['pa', 'flow', 'temp', 'retract', 'max_flow'].indexOf(k) >= 0;
      });
      var note = s.material ? (saved.length ?
        (s.saved_exact ? 'Tuned: ' : 'Tuned for ' + esc(s.material) + ' in general: ') +
          saved.map(function (k) { return k === 'pa' ? 'PA ' + s.saved.pa :
            k === 'flow' ? 'flow ' + (s.saved.flow * 100).toFixed(1) + ' %' :
            k === 'temp' ? s.saved.temp + ' °C' : k === 'retract' ? 'retract ' + s.saved.retract + ' mm' :
            'max ' + s.saved.max_flow + ' mm³/s'; }).join(', ')
        : 'Not tuned yet') : 'No material set';
      var there = s.filament === 'ok' || s.filament === 'strand';
      return '<button class="slot' + (S.slot === s.n ? ' sel' : '') + '" data-slot="' + s.n + '"' +
        (s.material ? '' : ' disabled') + '>' +
        '<span class="swatch" style="background:' + esc(col) + '"></span>' +
        '<span class="sl-n">' + (one() ? 'Loaded now' : 'Slot ' + s.n + (s.loaded ? ' · loaded' : '')) + '</span>' +
        '<b>' + esc(s.material || (one() ? 'not picked yet' : there ? 'unknown' : 'empty')) + '</b>' +
        (FILAMENT[s.filament] && (s.material || s.loaded) ?
          '<span class="small warn">' + FILAMENT[s.filament] + '</span>' : '') +
        (name ? '<span class="small">' + esc(name) + '</span>' : '') +
        '<span class="small muted">' + note + '</span>' +
        (s.material ? '<span class="small">' + printerSets(s.saved || {}) + '</span>' : '') + '</button>';
    }).join('');
    if (html === S.slotsHtml) return;   // a tap on them isn't lost to a refresh
    S.slotsHtml = html;
    $('slots').innerHTML = html;
    Array.prototype.forEach.call($('slots').querySelectorAll('.slot'), function (b) {
      b.onclick = function () { pickSlot(Number(b.dataset.slot)); };
    });
  }

  // ---------- the filament of a printer without a changer ----------
  var FORM = {'f-material': 'material', 'f-vendor': 'vendor', 'f-name': 'name',
              'f-temp': 'temp', 'f-bed': 'bed_temp'};
  function fillForm() {
    if (!one()) return;
    Object.keys(FORM).forEach(function (id) { $(id).value = S.state.slots[0][FORM[id]] || ''; });
  }
  function renderPicked() {
    var sp = S.state.spool;
    show('f-follow', S.state.follows_spool);
    show('f-spool', !!(sp && sp.material) && !S.state.follows_spool);
    if (sp) $('f-spool').textContent = 'Use Spoolman\'s active spool: ' +
      [sp.vendor, sp.name, '(' + sp.material + ')'].filter(Boolean).join(' ');
  }
  function useFilament(body) {
    api('filament', body).then(function () { say(''); return load(); }).then(function () {
      pickSlot(1);
    }).catch(function (e) { say(e.message, 'error'); });
  }
  function useForm() {
    var b = {};
    Object.keys(FORM).forEach(function (id) { b[FORM[id]] = $(id).value.trim(); });
    useFilament(b);
  }

  // what the printer sets when this slot is loaded
  function printerSets(v) {
    var st = S.state, r = st.retraction, own = ' (the printer\'s own)';
    return 'The printer sets: PA ' + (v.pa != null ? v.pa : st.default_pa + own) +
      (r.on ? ', retraction ' + (v.retract != null ? len(v.retract) : len(r.configured) + own) : '');
  }

  // ---------- the retraction switch ----------
  function renderRetraction() {
    var r = S.state.retraction, t;
    $('retract-on').checked = r.on;
    $('retract-on').disabled = !r.available;
    if (!r.available) t = 'Klipper has no [firmware_retraction] on this printer.';
    else {
      t = 'Now: <b>' + len(r.live) + '</b>' + (r.by_hand ?
        ' (set by hand or by the file, kept for this print)' : '') +
        '. The printer\'s configured length: ' + len(r.configured) + '.' +
        (r.on ? '' : ' Switched off: Kiln Edge leaves the retraction alone.');
    }
    $('retract-now').innerHTML = t;
  }
  function switchRetraction() {
    var on = $('retract-on').checked;
    $('retract-on').disabled = true;
    api('retraction', {on: on}).then(function () {
      say(on ? 'On: files sliced with "Use firmware retraction" get each filament\'s own retraction. ' +
        'Several colours: with a prime tower.' :
        'Off: the printer\'s configured retraction is used again.', 'ok');
    }).catch(function (e) { say(e.message, 'error'); }).then(load);
  }
  function retractNote() {
    var on = S.state.retraction.on, tuned = S.values.retract != null;
    show('retract-note', tuned && S.state.retraction.available);
    $('retract-note').textContent = on ?
      'The retraction is set by the printer too, in files sliced with "Use firmware retraction" ' +
      '(OrcaSlicer: Printer settings > Basic information > Advanced). A filament profile can\'t switch that on: ' +
      'set it once in the printer profile. The OrcaSlicer profile has the same length; Orca ignores it then.' :
      'The retraction counts only once it is in the slicer. Or let the printer set it, as it does the pressure ' +
      'advance: "Set the retraction too" below.';
  }

  function slotInfo() {
    return S.state.slots.filter(function (s) { return s.n === S.slot; })[0];
  }
  function pickSlot(n) {
    S.slot = n; S.mode = null; S.savedKey = null;
    var s = slotInfo();
    S.key = s.save_key;
    S.values = {};
    Object.keys(s.saved || {}).forEach(function (k) {
      if (['pa', 'flow', 'temp', 'retract', 'max_flow'].indexOf(k) >= 0) S.values[k] = s.saved[k];
    });
    renderSlots();
    var fam = S.state.families[s.family];
    $('family-note').innerHTML = '<b>' + esc(s.material) + '</b> tunes like ' + esc(fam.title) +
      '.' + (s.note ? ' ' + esc(s.note) : '');
    $('express-list').textContent = fam.express.map(title).join(', ');
    $('full-list').textContent = S.state.tests.map(function (t) { return t.title; }).join(', ');
    show('step-mode', true); show('step-test', false); show('step-save', false);
    $('step-mode').scrollIntoView({behavior: 'smooth'});
  }
  function title(id) {
    return S.state.tests.filter(function (t) { return t.id === id; })[0].title;
  }

  // ---------- the first layer card (the printer's Z offset) ----------
  function renderZ() {
    var z = S.state.zoffset || {}, last = z.last;
    var txt = z.saved == null ? 'The printer\'s saved Z offset can\'t be read.' :
      'Saved Z offset: <b>' + mm(z.saved) + '</b>' +
      (z.source === 'unit.cfg' ? ' (the printer\'s starting value)' : '') + '.';
    if (last) {
      txt += ' Last set here ' + esc(String(last.updated || '').replace('T', ' ').replace('Z', ' UTC')) +
        ': from ' + mm(last.before) + ' by ' + fmt('first_layer', last.delta) +
        (last.tile ? ' (tile ' + last.tile + ')' : '') + '.';
    }
    $('z-now').innerHTML = txt;
    var opts = S.state.slots.filter(function (s) { return s.material; }).map(function (s) {
      return '<option value="' + s.n + '"' + (s.loaded ? ' selected' : '') + '>' +
        (one() ? esc(s.material) : 'Slot ' + s.n + ': ' + esc(s.material) + (s.loaded ? ' (loaded)' : '')) + '</option>';
    });
    $('z-slot').innerHTML = opts.join('');
    $('z-btn').disabled = !opts.length || z.saved == null;
  }
  function startZ() {
    S.slot = Number($('z-slot').value); S.mode = 'single';
    S.key = slotInfo().save_key;
    S.tests = ['first_layer']; S.i = 0; S.done = [];
    renderSlots();
    show('step-mode', false); show('step-save', false);
    startTest();
  }

  // ---------- 2: mode ----------
  function pickMode(mode) {
    api('plan?slot=' + S.slot + '&mode=' + mode).then(function (p) {
      S.mode = mode; S.tests = p.tests; S.i = 0; S.done = [];
      show('step-save', false);
      startTest();
    }).catch(function (e) { say(e.message, 'error'); });
  }

  // ---------- 3: one test ----------
  function startTest(centre) {
    var t = S.tests[S.i];
    S.layout = null; S.pickValue = null; S.centre = centre;
    $('progress').innerHTML = S.tests.map(function (x, i) {
      return '<span class="' + (i < S.i ? 'done' : i === S.i ? 'now' : '') + '">' +
        (i + 1) + '. ' + esc(title(x)) + '</span>';
    }).join('');
    $('test-title').textContent = title(t) + (centre != null ? ' (finer pass)' : '');
    var art = window.EdgeArt[t];
    $('art-print').innerHTML = art.print();
    $('art-look').innerHTML = art.look();
    $('test-how').textContent = art.how;
    $('test-info').textContent = '';
    show('confirm', false); show('pick', false); show('fine-btn', false);
    $('pick-manual').value = ''; $('chosen').textContent = '';
    $('next-btn').disabled = true;
    $('next-btn').textContent = t === 'first_layer' ?
      (S.i + 1 < S.tests.length ? 'Save this Z offset, next' : 'Save this Z offset') :
      'Use this, next';
    S.started = null;
    renderPrint();
    show('step-test', true);
    $('step-test').scrollIntoView({behavior: 'smooth'});
  }

  function testBody(start) {
    var b = {slot: S.slot, test: S.tests[S.i], values: S.values, start: !!start};
    if (S.centre != null) b.centre = S.centre;
    return b;
  }

  function askPrint() {
    // make the file first (nothing starts), then confirm with its details
    api('test', testBody(false)).then(function (r) {
      S.layout = r.layout;
      var l = r.layout;
      $('confirm-text').innerHTML = 'Print <code>' + esc(r.filename) + '</code>' +
        (one() ? ' with ' + esc(l.material) : ' from slot ' + S.slot) +
        ': nozzle ' + l.temp + ' °C, bed ' + l.bed + ' °C. The printer heats, homes and purges as for ' +
        'any print. It needs about ' + (l.filament_mm / 1000).toFixed(2) + ' m of filament. ' +
        (one() ? 'Check that this filament is loaded and the bed is clear.' : 'Check the bed is clear.');
      // no start that would stop at once; the drawing below still works
      $('confirm-warn').textContent = r.block || r.warning;
      show('confirm-warn', !!(r.block || r.warning));
      show('confirm-yes', !r.block);
      $('confirm-no').textContent = r.block ? 'Close' : 'Not now';
      show('confirm', true);
      showPick();
    }).catch(function (e) { say(e.message, 'error'); });
  }
  function doPrint() {
    show('confirm', false);
    say('Starting the test.' + (one() ? '' : ' If the slot has to be loaded first, this takes a few minutes.'));
    api('test', testBody(true)).then(function (r) {
      S.layout = r.layout;
      S.started = {file: r.filename, at: Date.now(), over: false};
      say('Printing ' + r.filename + '. When it has finished and cooled, pick the best one below.', 'ok');
      refresh();
    }).catch(function (e) { say(e.message, 'error'); });
  }

  // ---------- the picker: a drawing of the print ----------
  function showPick() {
    var t = S.tests[S.i], l = S.layout;
    show('pick', true);
    var help = {lines: 'Lines are numbered from the front (1 is nearest you); every fifth has a short mark on its left.',
                tiles: 'Seen from above, front at the bottom: tile 1 is the front left one (a short line in front of it).',
                bands: 'Bands are counted from the bottom (1 is on the bed).' +
                  (l.marks_every ? ' Band ' + l.marks_every + ' stands out on the narrow post, to count by.' : '')};
    $('pick-help').textContent = help[l.kind] + ' Tap the best one.';
    $('pick-art').innerHTML = drawPick(l);
    Array.prototype.forEach.call($('pick-art').querySelectorAll('[data-v]'), function (el) {
      el.onclick = function () { choose(Number(el.dataset.v)); };
    });
    $('test-info').textContent = info(t, l);
    if (S.pickValue != null) choose(S.pickValue);
  }
  function info(t, l) {
    var n = l.items.length, a = l.items[0].value, b = l.items[n - 1].value;
    var s = n + ' ' + (l.kind === 'tiles' ? 'tiles' : l.kind === 'lines' ? 'lines' : 'bands') +
      ', ' + fmt(t, a) + ' to ' + fmt(t, b) + '.';
    if (t === 'first_layer') {
      var z = S.state.zoffset || {};
      s = n + ' tiles, ' + fmt(t, a) + ' (furthest) to ' + fmt(t, b) + ' (closest) on top of the ' +
        'saved Z offset' + (z.saved != null ? ' (' + mm(z.saved) + ')' : '') + '.';
      if (l.note) s += ' ' + l.note;
    }
    if (t === 'retraction') {
      s += l.firmware ? ' Printed with G10/G11, at the printer\'s own retraction speed, as your prints will be.' :
        ' Printed with the retraction in the file, as slicers do.';
    }
    if (t === 'max_flow' && l.items.some(function (x) { return x.capped; })) {
      s += ' The top bands reach the printer\'s top speed: they show its limit, not the filament\'s.';
    }
    return s;
  }
  function drawPick(l) {
    var t = S.tests[S.i], out = '', w = 320, h, i;
    if (l.kind === 'lines') {
      h = 24 + l.items.length * 16;
      for (i = 0; i < l.items.length; i++) {
        var it = l.items[i], y = h - 16 - i * 16;
        out += '<g class="pk" data-v="' + it.value + '"><rect x="0" y="' + (y - 8) + '" width="' + w +
          '" height="16" fill="transparent"/>' +
          '<text x="4" y="' + (y + 4) + '" font-size="10">' + it.n + '</text>' +
          ((it.n % 5 === 0) ? '<path d="M24,' + y + ' h8" class="tick"/>' : '') +
          '<path d="M40,' + y + ' H260" class="ln"/>' +
          '<text x="268" y="' + (y + 4) + '" font-size="10">' + fmt(t, it.value) + '</text></g>';
      }
      // the strip that joins their ends
      if (l.edge) out += '<rect x="259" y="8" width="6" height="' + (h - 16) + '" class="edge"/>';
    } else if (l.kind === 'tiles') {
      var cols = l.cols, rows = Math.ceil(l.items.length / cols), sz = 86, gap = cols > 3 ? 6 : 14,
        wd = (300 - cols * gap) / cols;
      h = rows * (sz + gap) + 18 - gap;
      for (i = 0; i < l.items.length; i++) {
        var tl = l.items[i], r = Math.floor(i / cols), c = i % cols;
        var x = 20 + c * (wd + gap), yy = (rows - 1 - r) * (sz + gap) + 4;
        out += '<g class="pk" data-v="' + tl.value + '"><rect x="' + x + '" y="' + yy + '" width="' + wd +
          '" height="' + sz + '" rx="4" class="tile"/>' +
          '<text x="' + (x + wd / 2) + '" y="' + (yy + sz / 2) + '" font-size="15" text-anchor="middle" class="ontile">' + tl.n + '</text>' +
          '<text x="' + (x + wd / 2) + '" y="' + (yy + sz / 2 + 18) + '" font-size="' + (cols > 3 ? 10 : 11) + '" text-anchor="middle" class="ontile">' +
          (cols > 3 ? fmt(t, tl.value).replace(' mm', '') : fmt(t, tl.value)) + '</text></g>';
      }
      out += '<text x="20" y="' + (h - 1) + '" font-size="9" class="muted">front</text>';
    } else {
      var bh = 22;
      h = 10 + l.items.length * bh + 12;
      for (i = 0; i < l.items.length; i++) {
        var bd = l.items[i], by = h - 12 - (i + 1) * bh;
        out += '<g class="pk" data-v="' + bd.value + '">' + (t === 'temperature' ? tempBand(by, bh - 2, bd.n % l.marks_every === 0) :
          '<rect x="60" y="' + by + '" width="60" height="' + (bh - 2) +
          '" class="tile"/><rect x="160" y="' + by + '" width="60" height="' + (bh - 2) + '" class="tile"/>') +
          '<text x="20" y="' + (by + 15) + '" font-size="11">' + bd.n + '</text>' +
          '<text x="236" y="' + (by + 15) + '" font-size="11">' + fmt(t, bd.value) + '</text></g>';
      }
      out += '<rect x="50" y="' + (h - 12) + '" width="180" height="6" class="base"/>';
    }
    return '<svg class="pickart" viewBox="0 0 ' + w + ' ' + h + '">' + out + '</svg>';
  }
  // one band of the temperature tower from the front: the leaning post,
  // the gap for strings, two posts with the bridge between them
  function tempBand(y, h, mark) {
    var b = y + h;
    return '<rect x="50" y="' + y + '" width="180" height="' + h + '" fill="transparent"/>' +
      '<path class="tile" d="M66,' + b + ' H92 V' + y + ' H54 v4 z"/>' +
      '<path class="tile" d="M138,' + y + ' H' + (mark ? 219 : 212) + ' v5 L212,' + (b - 4) + ' V' + b +
      ' h-13 V' + (y + 4) + ' h-33 V' + b + ' H138 z"/>';
  }
  // the printed ones a typed value lies between: [below, above]
  function between(items, v) {
    var lo = null, hi = null;
    items.forEach(function (x) {
      if (x.value < v && (!lo || x.value > lo.value)) lo = x;
      if (x.value > v && (!hi || x.value < hi.value)) hi = x;
    });
    return lo && hi ? [lo, hi] : [];
  }
  function choose(v) {
    var t = S.tests[S.i], items = S.layout ? S.layout.items : [];
    var lim = S.state.limits[KEY[t]], sv = toStore(t, v);
    if (lim && (sv < lim[0] || sv > lim[1])) {
      return unchoose(fmt(t, v) + ' is outside ' + fmt(t, fromStore(KEY[t], lim[0])) + ' to ' +
        fmt(t, fromStore(KEY[t], lim[1])));
    }
    var hit = items.some(function (x) { return x.value === v; });
    var near = hit ? [] : between(items, v);
    S.pickValue = v;
    Array.prototype.forEach.call($('pick-art').querySelectorAll('[data-v]'), function (el) {
      var x = Number(el.dataset.v);
      el.classList.toggle('sel', x === v);
      el.classList.toggle('near', near.some(function (i) { return i.value === x; }));
    });
    $('chosen').textContent = 'Chosen: ' + fmt(t, v) +
      (near.length ? ' (between ' + near[0].n + ' and ' + near[1].n + ')' : '');
    $('next-btn').disabled = false;
    show('fine-btn', (t === 'flow' || t === 'retraction') && S.centre == null);
  }
  function unchoose(why) {
    S.pickValue = null;
    Array.prototype.forEach.call($('pick-art').querySelectorAll('[data-v]'), function (el) {
      el.classList.remove('sel', 'near');
    });
    $('chosen').textContent = why || '';
    $('next-btn').disabled = true;
    show('fine-btn', false);
  }

  function saveZ() {
    // the printer's, saved at once (filament results wait for the end)
    var v = S.pickValue;
    var tile = (S.layout && S.layout.items || []).filter(function (x) { return x.value === v; })[0];
    $('next-btn').disabled = true;
    return api('zoffset', {delta: v, tile: tile ? tile.n : null,
                           layer_height: S.layout ? S.layout.layer_height : null}).then(function (r) {
      S.zSaved = r;
      say('Z offset saved: ' + mm(r.z) + ' (was ' + mm(r.before) + '). Every print starts with it.', 'ok');
      return true;
    }).catch(function (e) {
      $('next-btn').disabled = false;
      say(e.message, 'error');
      return false;
    });
  }

  function next() {
    var t = S.tests[S.i];
    if (t === 'first_layer' && S.pickValue != null) {
      saveZ().then(function (ok) {
        if (!ok) return;
        if (S.done.indexOf(t) < 0) S.done.push(t);
        S.pickValue = null;
        advance(true);
      });
      return;
    }
    if (S.pickValue != null) {
      S.values[KEY[t]] = toStore(t, S.pickValue);
      if (S.done.indexOf(t) < 0) S.done.push(t);
    }
    advance(false);
  }
  function advance(keepMsg) {
    S.i += 1;
    if (!keepMsg) say('');
    if (S.i < S.tests.length) startTest();
    else finish();
  }

  // ---------- 4: results ----------
  function finish() {
    show('step-test', false);
    if (S.mode === 'single') {
      // the first layer on its own: saved already, nothing for a filament
      $('z-card').scrollIntoView({behavior: 'smooth'});
      return load();
    }
    var rows = S.state.tests.map(function (x) {
      if (x.printer) {
        return '<tr><td>' + esc(x.title) + '</td><td>' + (S.zSaved && S.done.indexOf(x.id) >= 0 ?
          mm(S.zSaved.z) + ' <span class="new">saved</span>' : '<span class="muted">not changed</span>') +
          '</td></tr>';
      }
      var k = KEY[x.id], v = S.values[k];
      return '<tr><td>' + esc(x.title) + '</td><td>' + (v == null ? '<span class="muted">not tuned</span>' :
        fmt(x.id, fromStore(k, v))) + (S.done.indexOf(x.id) >= 0 ? ' <span class="new">new</span>' : '') +
        '</td></tr>';
    }).join('');
    $('results').innerHTML = rows;
    retractNote();
    show('webslicer-row', S.state.webslicer);
    show('fire-link', false);
    show('step-save', true);
    $('step-save').scrollIntoView({behavior: 'smooth'});
  }
  function save() {
    api('save', {slot: S.slot, values: S.values,
                 tests: S.done.filter(function (t) { return !isPrinterTest(t); }),
                 webslicer: S.state.webslicer && $('to-webslicer').checked}).then(function (r) {
      S.savedKey = r.key;
      say('Saved for this filament' + (r.also.length ? ' (also in ' + r.also.join(' and ') + ')' : '') + '.', 'ok');
      if (S.state.webslicer) {
        var a = $('fire-link');
        a.href = location.protocol + '//' + location.hostname + ':8484/?model=edge-benchmark&slot=' +
          S.slot + '&edge=' + encodeURIComponent(r.key);
        show('fire-link', true);
      }
      return load();
    }).catch(function (e) { say(e.message, 'error'); });
  }
  function orca() { exportOrca('slot=' + S.slot, true); }
  // a slot's profile, or a saved filament's
  function exportOrca(which, hint) {
    api('orca?' + which).then(function (r) {
      var blob = new Blob([JSON.stringify(r.profile, null, 2)], {type: 'application/json'});
      var a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = r.profile.name.replace(/[^A-Za-z0-9 ()+-]+/g, '') + '.json';
      document.body.appendChild(a); a.click(); a.remove();
      say('Import it in OrcaSlicer: File, Import, Import Configs.' + (hint ? ' Save the results first if you haven\'t.' : '') +
        (S.state.retraction.on ? ' For the printer\'s retraction, also switch on "Use firmware retraction" in the ' +
          'printer profile (Basic information > Advanced): a filament profile can\'t.' : ''), 'ok');
    }).catch(function (e) { say(e.message, 'error'); });
  }

  // ---------- saved list ----------
  function renderSaved(recs) {
    var keys = Object.keys(recs || {}).sort();
    if (!keys.length) { $('saved').innerHTML = '<p class="muted small">Nothing saved yet.</p>'; return; }
    $('saved').innerHTML = keys.map(function (k) {
      var r = recs[k], m = r.meta || {};
      var noz = Object.keys(r.nozzles || {}).map(function (n) {
        var v = r.nozzles[n];
        return n + ' mm: ' + ['pa', 'flow', 'temp', 'retract', 'max_flow'].filter(function (x) {
          return v[x] != null; }).map(function (x) {
          return x === 'flow' ? 'flow ' + (v.flow * 100).toFixed(1) + ' %' :
            x === 'retract' ? 'retraction ' + len(v[x]) : x === 'pa' ? 'PA ' + v[x] : x + ' ' + v[x]; }).join(', ');
      }).join('; ');
      var name = [m.vendor, m.name].filter(Boolean).join(' ') || ('any ' + m.material);
      return '<div class="saved"><div><b>' + esc(name) + '</b> <span class="muted small">' + esc(m.material) +
        ' · ' + esc(k) + '</span><div class="small">' + esc(noz) + '</div></div>' +
        '<div class="row">' + (one() ? '<button class="btn ghost small" data-use="' + esc(k) + '">Use</button>' : '') +
        Object.keys(r.nozzles || {}).map(function (n, i, all) {
          return '<button class="btn ghost small" data-orca="' + esc(k) + '" data-nozzle="' + esc(n) + '">OrcaSlicer profile' +
            (all.length > 1 ? ' (' + esc(n) + ' mm)' : '') + '</button>'; }).join('') +
        '<button class="btn ghost small" data-forget="' + esc(k) + '">Forget</button></div></div>';
    }).join('');
    Array.prototype.forEach.call($('saved').querySelectorAll('[data-use]'), function (b) {
      b.onclick = function () {
        var m = recs[b.dataset.use].meta || {};
        useFilament({material: m.material, vendor: m.vendor, name: m.name, color: m.colour,
                     filament_id: m.filament_id, spool_id: m.spool_id});
      };
    });
    Array.prototype.forEach.call($('saved').querySelectorAll('[data-orca]'), function (b) {
      b.onclick = function () {
        exportOrca('key=' + encodeURIComponent(b.dataset.orca) + '&nozzle=' + encodeURIComponent(b.dataset.nozzle));
      };
    });
    Array.prototype.forEach.call($('saved').querySelectorAll('[data-forget]'), function (b) {
      b.onclick = function () {
        if (b.dataset.armed) {
          api('forget', {key: b.dataset.forget}).then(load).catch(function (e) { say(e.message, 'error'); });
        } else {
          b.dataset.armed = '1'; b.textContent = 'Tap again to forget';
        }
      };
    });
  }

  function load() {
    return Promise.all([api('state'), api('records')]).then(function (res) {
      S.state = res[0];
      renderChips(); renderSlots(); renderPrint(); renderZ(); renderRetraction(); renderSaved(res[1].records);
      renderPicked(); fillForm();
    }).catch(function (e) { say(e.message, 'error'); });
  }

  // ---------- wiring ----------
  Array.prototype.forEach.call(document.querySelectorAll('.mode'), function (b) {
    b.onclick = function () { pickMode(b.dataset.mode); };
  });
  $('print-btn').onclick = askPrint;
  $('confirm-yes').onclick = doPrint;
  $('confirm-no').onclick = function () { show('confirm', false); };
  $('skip-btn').onclick = function () { S.pickValue = null; next(); };
  $('next-btn').onclick = next;
  $('fine-btn').onclick = function () { startTest(S.pickValue); };
  $('pick-manual').oninput = function () {
    var v = parseFloat($('pick-manual').value);
    if (isNaN(v)) unchoose(); else choose(v);
  };
  $('f-use').onclick = useForm;
  $('f-spool').onclick = function () { useFilament({spoolman: true}); };
  $('save-btn').onclick = save;
  $('retract-on').onchange = switchRetraction;
  $('z-btn').onclick = startZ;
  $('orca-btn').onclick = orca;
  setInterval(refresh, 4000);
  document.addEventListener('visibilitychange', refresh);
  load();
})();
