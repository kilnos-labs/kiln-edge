/* kiln-edge: the pictures. Each test has a "what it prints" animation and
   good / bad examples of what to look for, drawn here as SVG (no images,
   nothing from the internet). GPLv3 like the rest of the plugin. */
(function () {
  'use strict';

  var C = {bed: '#3b4252', line: '#4c566a', fil: '#f2994a', good: '#a3be8c',
           bad: '#bf616a', text: '#d8dee9', muted: '#a9b1c1'};

  function svg(w, h, body, cls) {
    return '<svg class="art ' + (cls || '') + '" viewBox="0 0 ' + w + ' ' + h +
      '" role="img">' + body + '</svg>';
  }
  function label(x, y, t, col, anchor) {
    return '<text x="' + x + '" y="' + y + '" fill="' + (col || C.text) +
      '" font-size="11" text-anchor="' + (anchor || 'middle') + '">' + t + '</text>';
  }
  function nozzle(id) {
    // a nozzle that rides along the path with id
    return '<g class="nozzle"><path d="M-6,-22 h12 v8 l-4,8 h-4 l-4,-8 z" fill="#d8dee9"/>' +
      '<animateMotion dur="3.2s" repeatCount="indefinite" rotate="0">' +
      '<mpath href="#' + id + '"/></animateMotion></g>';
  }
  function draw(id, d, col, wdt) {
    return '<path id="' + id + '" d="' + d + '" fill="none" stroke="' + (col || C.fil) +
      '" stroke-width="' + (wdt || 5) + '" stroke-linecap="round" class="draw"/>';
  }

  // ---------- pressure advance ----------
  function paPrint() {
    var b = '<rect x="0" y="0" width="300" height="120" rx="8" fill="' + C.bed + '"/>';
    b += '<path d="M30,40 H90" stroke="' + C.muted + '" stroke-width="2" stroke-dasharray="3 3"/>';
    b += draw('pa1', 'M30,60 H80 L230,60 H270', C.fil, 6);
    b += '<path d="M274,20 V100" stroke="' + C.fil + '" stroke-width="7" opacity=".6"/>';
    b += label(55, 90, 'slow', C.muted) + label(155, 90, 'fast', C.muted) + label(250, 90, 'slow', C.muted);
    b += nozzle('pa1');
    return svg(300, 120, b, 'anim');
  }
  function paExamples() {
    function lineAt(y, kind) {
      var s = '';
      if (kind === 'low') {
        // blobs where it speeds up, thin where it slows
        s += '<path d="M20,' + y + ' H70" stroke="' + C.fil + '" stroke-width="6"/>';
        s += '<ellipse cx="72" cy="' + y + '" rx="7" ry="6" fill="' + C.fil + '"/>';
        s += '<path d="M78,' + y + ' H200" stroke="' + C.fil + '" stroke-width="4"/>';
        s += '<path d="M200,' + y + ' H232" stroke="' + C.fil + '" stroke-width="2.5"/>';
        s += '<ellipse cx="236" cy="' + y + '" rx="6" ry="5.5" fill="' + C.fil + '"/>';
        s += '<path d="M242,' + y + ' H280" stroke="' + C.fil + '" stroke-width="6"/>';
      } else if (kind === 'high') {
        // gaps where it speeds up, bulge where it slows
        s += '<path d="M20,' + y + ' H66" stroke="' + C.fil + '" stroke-width="6"/>';
        s += '<path d="M82,' + y + ' H226" stroke="' + C.fil + '" stroke-width="6" stroke-dasharray="40 3"/>';
        s += '<path d="M226,' + y + ' H280" stroke="' + C.fil + '" stroke-width="8"/>';
      } else {
        s += '<path d="M20,' + y + ' H280" stroke="' + C.fil + '" stroke-width="6" stroke-linecap="round"/>';
      }
      return s;
    }
    var b = '<rect x="0" y="0" width="300" height="160" rx="8" fill="' + C.bed + '"/>';
    b += lineAt(30, 'low') + label(150, 52, 'Too low: blob where it speeds up, thin in the middle', C.bad);
    b += lineAt(80, 'good') + label(150, 102, 'Right: the same width all along', C.good);
    b += lineAt(128, 'high') + label(150, 150, 'Too high: gaps where it speeds up, bulge at the end', C.bad);
    return svg(300, 160, b);
  }

  // ---------- flow ----------
  function flowPrint() {
    var b = '<rect x="0" y="0" width="300" height="140" rx="8" fill="' + C.bed + '"/>';
    var d = '';
    for (var i = 0; i < 7; i++) {
      var y = 30 + i * 12;
      d += (i === 0 ? 'M' : 'L') + (i % 2 ? 190 : 110) + ',' + y + ' L' + (i % 2 ? 110 : 190) + ',' + y + ' ';
    }
    b += '<rect x="104" y="24" width="92" height="84" fill="none" stroke="' + C.fil + '" stroke-width="5" rx="2"/>';
    b += draw('fl1', d, C.fil, 9);
    b += nozzle('fl1');
    b += label(150, 130, 'nine small squares, each a little more filament', C.muted);
    return svg(300, 140, b, 'anim');
  }
  function flowExamples() {
    function tile(x, kind) {
      var s = '<rect x="' + x + '" y="20" width="80" height="80" rx="3" fill="' + C.fil + '"/>';
      for (var i = 0; i < 8; i++) {
        var y = 26 + i * 9.5;
        if (kind === 'under') {
          s += '<rect x="' + (x + 4) + '" y="' + (y + 5) + '" width="72" height="3" fill="' + C.bed + '"/>';
        } else if (kind === 'over') {
          s += '<path d="M' + (x + 4) + ',' + y + ' h72" stroke="#ffbf80" stroke-width="2.5"/>';
        } else {
          s += '<path d="M' + (x + 4) + ',' + y + ' h72" stroke="#f5a75f" stroke-width="1"/>';
        }
      }
      return s;
    }
    var b = '<rect x="0" y="0" width="300" height="140" rx="8" fill="' + C.bed + '"/>';
    b += tile(10, 'under') + label(50, 120, 'Gaps: too little', C.bad);
    b += tile(110, 'good') + label(150, 120, 'Smooth: right', C.good);
    b += tile(210, 'over') + label(250, 120, 'Ridges: too much', C.bad);
    return svg(300, 140, b);
  }

  // ---------- towers (temperature, retraction, max flow) ----------
  function towerPrint(text) {
    var b = '<rect x="0" y="0" width="300" height="160" rx="8" fill="' + C.bed + '"/>';
    b += '<rect x="60" y="140" width="180" height="8" fill="' + C.fil + '" opacity=".7"/>';
    for (var i = 0; i < 5; i++) {
      var y = 140 - (i + 1) * 22;
      b += '<rect class="grow" style="animation-delay:' + (i * 0.6) + 's" x="80" y="' + y +
        '" width="40" height="20" fill="' + C.fil + '" opacity="' + (0.55 + i * 0.09) + '"/>';
      b += '<rect class="grow" style="animation-delay:' + (i * 0.6) + 's" x="180" y="' + y +
        '" width="40" height="20" fill="' + C.fil + '" opacity="' + (0.55 + i * 0.09) + '"/>';
    }
    b += label(150, 20, text, C.muted);
    return svg(300, 160, b, 'anim');
  }
  // one post that leans out, a gap, two posts with a bridge: from the front
  function tempPost(x, y, h, sag, col) {
    // the leaning post's band: its lip curls up when too hot
    return '<path d="M' + x + ',' + (y + h) + ' h22 v-' + h + ' h-32 ' +
      (sag ? 'q-4,-4 -5,-5 q0,8 5,9' : 'v4') + ' z" fill="' + (col || C.fil) + '"/>';
  }
  function tempPrint() {
    var b = '<rect x="0" y="0" width="300" height="160" rx="8" fill="' + C.bed + '"/>', i, y;
    b += '<rect x="50" y="142" width="200" height="6" fill="' + C.fil + '" opacity=".7"/>';
    for (i = 0; i < 5; i++) {
      y = 142 - (i + 1) * 22;
      b += '<g class="grow" style="animation-delay:' + (i * 0.6) + 's" opacity="' + (0.55 + i * 0.09).toFixed(2) + '">' +
        tempPost(76, y, 22) +
        '<path d="M150,' + y + ' h80 v22 h-16 v-17 h-36 v17 h-28 z" fill="' + C.fil + '"/></g>';
    }
    b += label(150, 16, '5 °C cooler every band', C.muted);
    b += label(34, 70, 'lip', C.muted) + label(124, 70, 'strings', C.muted) + label(196, 157, 'bridge', C.muted);
    return svg(300, 160, b, 'anim');
  }
  function tempExamples() {
    function one(x, kind) {
      var s = tempPost(x + 12, 46, 56, kind === 'hot'), i;
      // the bridge, seen from the front between its two posts
      s += '<path d="M' + (x + 52) + ',46 h38 v56 h-7 v-46 ' +
        (kind === 'hot' ? 'q-10,16 -20,0' : 'h-20') + ' v46 h-11 z" fill="' + C.fil + '"/>';
      if (kind === 'hot') {
        for (i = 0; i < 3; i++) {
          s += '<path d="M' + (x + 34) + ',' + (60 + i * 13) + ' q9,' + (6 + i * 2) + ' 18,0" stroke="#ffd0a0" stroke-width="1" fill="none"/>';
        }
      }
      if (kind === 'cold') {
        for (i = 0; i < 5; i++) {
          s += '<path d="M' + (x + 12) + ',' + (58 + i * 9) + ' h' + (10 + (i * 7) % 12) + ' M' + (x + 52) + ',' + (62 + i * 9) +
            ' h9" stroke="' + C.bed + '" stroke-width="2"/>';
        }
      }
      return s;
    }
    var b = '<rect x="0" y="0" width="300" height="150" rx="8" fill="' + C.bed + '"/>';
    b += one(4, 'hot') + label(50, 122, 'Too hot: lip curls,', C.bad) + label(50, 136, 'bridge sags, strings', C.bad);
    b += one(104, 'good') + label(150, 122, 'Right: clean lip,', C.good) + label(150, 136, 'straight bridge', C.good);
    b += one(204, 'cold') + label(250, 122, 'Too cold: dull,', C.bad) + label(250, 136, 'layers split', C.bad);
    return svg(300, 150, b);
  }
  function retractExamples() {
    var b = '<rect x="0" y="0" width="300" height="140" rx="8" fill="' + C.bed + '"/>';
    function pair(x, strings) {
      var s = '<rect x="' + x + '" y="30" width="24" height="80" fill="' + C.fil + '"/>' +
        '<rect x="' + (x + 76) + '" y="30" width="24" height="80" fill="' + C.fil + '"/>';
      for (var i = 0; i < strings; i++) {
        var y = 40 + i * 13;
        s += '<path d="M' + (x + 24) + ',' + y + ' q26,' + (8 + i % 3 * 4) + ' 52,0" stroke="#ffd0a0" stroke-width="1" fill="none"/>';
      }
      return s;
    }
    b += pair(20, 6) + label(80, 130, 'Strings: more', C.bad);
    b += pair(170, 0) + label(230, 130, 'Clean: this one', C.good);
    return svg(300, 140, b);
  }
  function maxFlowExamples() {
    var b = '<rect x="0" y="0" width="300" height="150" rx="8" fill="' + C.bed + '"/>';
    b += '<rect x="110" y="30" width="80" height="100" fill="none" stroke="' + C.fil + '" stroke-width="4"/>';
    b += '<path d="M110,30 h80" stroke="' + C.bed + '" stroke-width="5" stroke-dasharray="6 5"/>';
    b += '<path d="M110,45 h80" stroke="' + C.bed + '" stroke-width="3" stroke-dasharray="3 9"/>';
    b += label(250, 38, 'gaps, rough:', C.bad, 'middle') + label(250, 52, 'too fast', C.bad);
    b += label(250, 110, 'smooth wall:', C.good) + label(250, 124, 'fine', C.good);
    b += label(55, 70, 'faster', C.muted) + '<path d="M55,80 v40 M50,85 l5,-6 5,6" stroke="' + C.muted + '" fill="none"/>';
    return svg(300, 150, b);
  }

  // ---------- first layer (Z offset) ----------
  function zPrint() {
    // the tiles appear one after the other, tile 1 front left, each a
    // little closer to the bed
    var b = '<rect x="0" y="0" width="300" height="150" rx="8" fill="' + C.bed + '"/>';
    for (var i = 0; i < 17; i++) {
      var r = Math.floor(i / 6), c = i % 6;
      var x = 88 + c * 21, y = 98 - r * 42;
      b += '<rect class="grow" style="animation-delay:' + (i * 0.19).toFixed(2) + 's" x="' + x +
        '" y="' + y + '" width="16" height="36" rx="2" fill="' + C.fil + '" opacity="' +
        (0.5 + i * 0.027).toFixed(2) + '"/>';
      b += label(x + 8, y + 22, String(i + 1), '#1f232b');
    }
    b += '<path d="M88,140 h8" stroke="' + C.fil + '" stroke-width="3"/>';
    b += label(44, 120, '1: furthest', C.muted) + label(256, 36, '17: closest', C.muted);
    b += label(150, 147, 'front', C.muted);
    return svg(300, 150, b, 'anim');
  }
  function zExamples() {
    // each: the lines seen from the side (round, flat, squashed) and from above
    function side(x, kind) {
      var s = '<path d="M' + x + ',62 h80" stroke="' + C.line + '" stroke-width="3"/>', i;
      for (i = 0; i < 5; i++) {
        var cx = x + 8 + i * 16;
        if (kind === 'far') {
          s += '<circle cx="' + cx + '" cy="53" r="6" fill="' + C.fil + '"/>';
        } else if (kind === 'good') {
          s += '<rect x="' + (cx - 8) + '" y="51" width="16.5" height="10" rx="4" fill="' + C.fil + '"/>';
        } else {
          s += '<rect x="' + (cx - 8) + '" y="57" width="16.5" height="4" rx="1" fill="' + C.fil + '" opacity=".75"/>';
          s += '<path d="M' + (cx + 6) + ',57 q2,-6 4,0" fill="' + C.fil + '"/>';
        }
      }
      return s;
    }
    function top(x, kind) {
      var s = '<rect x="' + x + '" y="72" width="80" height="44" rx="2" fill="' +
        (kind === 'close' ? C.fil : C.bed) + '" opacity="' + (kind === 'close' ? '.55' : '1') + '"/>', i;
      for (i = 0; i < 6; i++) {
        var y = 76 + i * 7;
        if (kind === 'far') {
          s += '<path d="M' + (x + 3) + ',' + y + ' h74" stroke="' + C.fil + '" stroke-width="3.5" stroke-linecap="round"/>';
        } else if (kind === 'good') {
          s += '<path d="M' + (x + 2) + ',' + y + ' h76" stroke="' + C.fil + '" stroke-width="7.2"/>';
        } else {
          s += '<path d="M' + (x + 2) + ',' + y + ' h76" stroke="#ffbf80" stroke-width="1.5" stroke-dasharray="5 2 1 3"/>';
        }
      }
      return s;
    }
    var b = '<rect x="0" y="0" width="300" height="150" rx="8" fill="' + C.bed + '"/>';
    b += label(150, 20, 'from the side, then from above', C.muted);
    b += side(10, 'far') + top(10, 'far') + label(50, 135, 'Too far: gaps', C.bad);
    b += side(110, 'good') + top(110, 'good') + label(150, 135, 'Right: flat', C.good);
    b += side(210, 'close') + top(210, 'close') + label(250, 135, 'Too close: rough', C.bad);
    return svg(300, 150, b);
  }

  window.EdgeArt = {
    first_layer: {print: zPrint, look: zExamples,
                  how: 'Seventeen tiles of one layer, each at a different Z offset: tile 1 (front left, a short line in front of it) furthest from the bed, the last one closest. Run a finger over them when cool. Pick the one where the lines are flat and joined with no gaps, and the surface is smooth without ridges, rough patches or see-through thin spots. Between two, take the further one.'},
    temperature: {print: tempPrint,
                  look: tempExamples,
                  how: 'Hottest at the bottom. Compare the bands in three places: the lip that leans out on the left (its underside smooth, its corners not curled up), the gap in the middle (no strings), and the small bridge on the right (straight, no threads hanging down). Too cold shows as dull, rough walls and layers that split when you bend the tower. Of the bands that look clean, take the hotter one: its layers hold better.'},
    pressure_advance: {print: paPrint, look: paExamples,
                  how: 'Each line goes slow, fast, slow with a different value. Pick the line that stays the same width all along: no blob or thin start where it speeds up, no gap or bulge where it slows. Judge the lines on the bed; the strip on the right joins them all, so lift it there and they come off in one piece.'},
    flow: {print: flowPrint, look: flowExamples,
                  how: 'Look at the top of each square with a light from the side. Pick the smoothest one: no gaps between lines, no raised ridges. Tile 1 is the front left one (a short line in front of it).'},
    retraction: {print: function () { return towerPrint('two pillars, a longer retraction every band'); },
                  look: retractExamples,
                  how: 'Pick the lowest band where the gap between the pillars is clean. If the last clean one is hard to tell from the next, type a value between two bands, or print the finer pass (0.05 mm steps). More retraction than needed only slows the print.'},
    max_flow: {print: function () { return towerPrint('one thin wall, faster every band'); },
                  look: maxFlowExamples,
                  how: 'Find the first band where the wall gets rough, gappy or thin, and pick the one below it.'}
  };
})();
