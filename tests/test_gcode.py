#!/usr/bin/env python3
"""The test prints: every move on the bed, the heaters inside their limits,
the swept values right, the start and end as Kiln's slicer profiles make
them."""
import math
import os
import re
import unittest

import kedge  # noqa: F401
from kiln_edge_lib import gcode as g
from kiln_edge_lib import materials as m

MATERIALS = ("PLA", "PLA+", "Silk PLA", "Matte PLA", "PLA-CF", "PETG", "PETG-CF",
             "ABS", "ASA", "PC", "TPU", "TPU 95A", "PA-CF", "Nylon", "HIPS", "")
NOZZLES = (0.2, 0.25, 0.4, 0.6, 0.8)
MOVE = re.compile(r"^G1 (?:X(?P<x>[-\d.]+) Y(?P<y>[-\d.]+))?(?: ?Z(?P<z>[-\d.]+))?"
                  r"(?: ?E(?P<e>[-\d.]+))?(?: F(?P<f>\d+))?$")


_ALL = []


def every():
    if not _ALL:
        _ALL.extend(_make_all())
    return _ALL


def _make_all():
    for test in m.TESTS:
        for mat in MATERIALS:
            for noz in NOZZLES:
                job = g.Job(3, mat or "PLA", noz)
                text, layout = g.make(test, job)
                yield test, mat, noz, job, text, layout


class Bounds(unittest.TestCase):
    def test_moves_on_the_bed(self):
        for test, mat, noz, job, text, layout in every():
            z_max = 0
            for ln in text.splitlines():
                if not ln.startswith("G1 "):
                    continue
                mm = MOVE.match(ln)
                self.assertIsNotNone(mm, (test, ln))
                if mm.group("x"):
                    x, y = float(mm.group("x")), float(mm.group("y"))
                    self.assertTrue(g.MARGIN <= x <= g.BED - g.MARGIN, (test, mat, noz, ln))
                    self.assertTrue(g.MARGIN <= y <= g.BED - g.MARGIN, (test, mat, noz, ln))
                if mm.group("z"):
                    z_max = max(z_max, float(mm.group("z")))
                if mm.group("f"):
                    self.assertLessEqual(int(mm.group("f")) / 60.0, 600.0 + 1e-6)
            self.assertLess(z_max, 80, (test, mat, noz))
            self.assertGreater(z_max, 0)

    def test_extrusion_sane(self):
        for test, mat, noz, job, text, layout in every():
            total = 0.0
            for ln in text.splitlines():
                mm = MOVE.match(ln)
                if mm and mm.group("e") and mm.group("x"):
                    e = float(mm.group("e"))
                    self.assertGreater(e, 0, ln)
                    total += e
            # some, and under 5 m of filament for any single test
            self.assertTrue(5 < total < 5000, (test, mat, noz, total))

    def test_outside_bed_refused(self):
        w = g.Writer(g.Job(1, "PLA"), "x", 1)
        with self.assertRaises(g.GcodeError):
            w.travel(5, 100)
        with self.assertRaises(g.GcodeError):
            w.travel(100, 216)


class StartEnd(unittest.TestCase):
    def test_kiln_start_and_end(self):
        for test, mat, noz, job, text, layout in every():
            lines = text.splitlines()
            i_map = lines.index("IFS_MAP_TOOL TOOL=0 SLOT=3")
            i_start = [i for i, ln in enumerate(lines) if ln.startswith("PRINT_START ")]
            self.assertEqual(len(i_start), 1)
            self.assertLess(i_map, i_start[0])
            self.assertRegex(lines[i_start[0]], r"^PRINT_START BED=\d+ EXTRUDER=\d+ TOOL=0 MATERIAL=")
            self.assertTrue(lines[i_start[0]].endswith(' MATERIAL="%s"' % (mat or "PLA")), mat)
            self.assertEqual(lines[-1], "PRINT_END")
            self.assertEqual(lines[-2], "_KILN_EDGE_APPLY CHANNEL=3 RESET=1")
            self.assertIn("M83", lines[:12])
            # nothing extrudes before PRINT_START (it heats, homes, purges)
            for ln in lines[:i_start[0]]:
                self.assertFalse(ln.startswith("G1"), ln)
            n = int(re.search(r"TOTAL_LAYER=(\d+)", text).group(1))
            self.assertEqual(n, text.count("CURRENT_LAYER="), test)

    def test_slot_checked(self):
        for bad in (0, 5, "1"):
            with self.assertRaises(g.GcodeError):
                g.Job(bad, "PLA")
        with self.assertRaises(g.GcodeError):
            g.Job(1, "PLA", nozzle=2.0)


class SettingsLeftAlone(unittest.TestCase):
    def test_no_saved_variables_changed(self):
        # a test print must not change the user's saved settings (purge mode etc.)
        for test, mat, noz, _job, text, _layout in every():
            self.assertNotIn("SAVE_VARIABLE", text, (test, mat, noz))


class Temperatures(unittest.TestCase):
    def temps(self, text):
        out = [int(x) for x in re.findall(r"EXTRUDER=(\d+)", text)]
        out += [int(x) for x in re.findall(r"^M104 S(\d+)", text, re.M)]
        return out

    def test_inside_limits(self):
        for test, mat, noz, job, text, layout in every():
            for t in self.temps(text):
                self.assertTrue(170 <= t <= 290, (test, mat, t))
            b = int(re.search(r"BED=(\d+)", text).group(1))
            self.assertTrue(40 <= b <= 110, (mat, b))

    def test_hot_end_max_temp(self):
        job = g.Job(1, "PC", max_temp=280)
        text, layout = g.temperature(job)
        self.assertLessEqual(max(self.temps(text)), 270)
        self.assertEqual(layout["items"][0]["value"], 270)

    def test_tower_hottest_first_five_apart(self):
        text, layout = g.temperature(g.Job(1, "PETG"))
        vals = [it["value"] for it in layout["items"]]
        self.assertEqual(vals, list(range(260, 215, -5)))
        self.assertEqual([int(x) for x in re.findall(r"^M104 S(\d+)", text, re.M)], vals)
        self.assertIn("EXTRUDER=260", text)

    def test_tower_centred_on_slot_temp(self):
        text, layout = g.temperature(g.Job(1, "PLA"), centre=220)
        vals = [it["value"] for it in layout["items"]]
        self.assertEqual((vals[0], vals[-1]), (240, 200))

    def test_tower_keeps_the_sweep_with_a_saved_temp(self):
        def ends(mat, temp):
            items = g.temperature(g.Job(1, mat, values={"temp": temp}))[1]["items"]
            return items[0]["value"], items[-1]["value"]
        self.assertEqual(ends("PLA", 220), (230, 190))
        self.assertEqual(ends("PLA", 190), (230, 190))
        self.assertEqual(ends("PETG", 235), (260, 220))
        self.assertEqual(ends("PLA", 240), (260, 220))   # outside: moved there

    def test_slot_temp_and_tuned_temp(self):
        self.assertEqual(g.Job(1, "PLA", temp=205).temp, 205)
        self.assertEqual(g.Job(1, "PLA", temp=205, values={"temp": 215}).temp, 215)
        self.assertEqual(g.Job(1, "PLA").temp, 210)
        self.assertEqual(g.Job(1, "PLA", temp=400, max_temp=300).temp, 290)


def moves(text):
    """(x0, y0, x1, y1, z, E or None for a travel, F mm/s) per G1 X line."""
    out, x, y, z = [], None, None, 0.0
    for ln in text.splitlines():
        mm = MOVE.match(ln)
        if not mm:
            continue
        if mm.group("z"):
            z = float(mm.group("z"))
        if mm.group("x"):
            nx, ny = float(mm.group("x")), float(mm.group("y"))
            out.append((x, y, nx, ny, z, float(mm.group("e")) if mm.group("e") else None,
                        int(mm.group("f")) / 60.0))
            x, y = nx, ny
    return out


def distance(px, py, seg):
    """From a point to a move's line."""
    x0, y0, x1, y1 = seg[:4]
    n = (x1 - x0) ** 2 + (y1 - y0) ** 2
    t = min(1.0, max(0.0, ((px - x0) * (x1 - x0) + (py - y0) * (y1 - y0)) / n)) if n else 0.0
    return math.hypot(px - x0 - t * (x1 - x0), py - y0 - t * (y1 - y0))


def points(seg, step=0.4):
    n = max(1, int(math.hypot(seg[2] - seg[0], seg[3] - seg[1]) / step))
    return [(seg[0] + (seg[2] - seg[0]) * i / n, seg[1] + (seg[3] - seg[1]) * i / n)
            for i in range(n + 1)]


class Extrusion(unittest.TestCase):
    def test_amounts_are_the_lines_own(self):
        # tower and pressure advance: every line has its section's filament,
        # and nothing melts faster than the family's safe flow
        for test in ("temperature", "pressure_advance"):
            for mat in ("PLA", "ABS", "TPU"):
                for noz in NOZZLES:
                    job = g.Job(1, mat, noz)
                    wd, h = g.line_width(noz), g.layer_height(noz)
                    for x0, y0, x1, y1, _z, e, v in moves(g.make(test, job)[0]):
                        if e is None:
                            continue
                        length = math.hypot(x1 - x0, y1 - y0)
                        self.assertAlmostEqual(e, g.extrusion(length, wd, h), delta=0.0005)
                        self.assertLessEqual(v * wd * h, job.safe_flow() + 1e-6)

    def test_travels_miss_what_is_printed(self):
        # down at the layer, a travel crosses nothing printed in that layer,
        # apart from the line it leaves or the one it goes to
        for test in ("temperature", "pressure_advance"):
            for noz in NOZZLES:
                wd, h = g.line_width(noz), g.layer_height(noz)
                printed, layer, crossed = [], None, []
                for mv in moves(g.make(test, g.Job(1, "PLA", noz))[0]):
                    if mv[5] is not None:
                        if mv[4] != layer:
                            printed, layer = [], mv[4]
                        printed.append(mv)
                    elif mv[4] == layer and mv[0] is not None:
                        for px, py in points(mv):
                            if min(math.hypot(px - mv[0], py - mv[1]),
                                   math.hypot(px - mv[2], py - mv[3])) > 2 * wd \
                                    and any(distance(px, py, s) < wd / 2 for s in printed):
                                crossed.append(mv)
                                break
                    if len(printed) > 400:
                        break       # two bands of the tower are enough
                self.assertEqual(crossed, [], (test, noz))


class TemperatureTower(unittest.TestCase):
    def bands(self, noz, mat="PLA"):
        """(the lines per layer height, layout, layers in a band)"""
        text, lay = g.temperature(g.Job(1, mat, noz))
        layers = {}
        for mv in moves(text):
            if mv[5] is not None:
                layers.setdefault(round(mv[4], 3), []).append(mv)
        per = int(round(lay["band_mm"] / g.layer_height(noz)))
        self.assertEqual(len(layers), 1 + per * len(lay["items"]))
        return [layers[z] for z in sorted(layers)], lay, per

    def test_prints_without_supports(self):
        # every line rests on the layer below (at least a third of its
        # width), except the bridges of a band's first solid layer: across
        # the inside of a post, and 12 mm from post to post
        for noz in NOZZLES:
            wd = g.line_width(noz)
            layers, _lay, per = self.bands(noz)
            longest = 0.0
            for i in range(1, 1 + 6 * per):   # the marked fifth band and the next
                below = layers[i - 1]
                bridge = (i - 1) % per == per - 2
                if bridge and i > per:
                    continue    # the same in every band
                for seg in layers[i]:
                    run = 0.0
                    pts = points(seg)
                    step = math.hypot(seg[2] - seg[0], seg[3] - seg[1]) / (len(pts) - 1)
                    held = [any(distance(px, py, s) <= wd * 0.67 for s in below) for px, py in pts]
                    if not bridge:
                        self.assertTrue(all(held), (noz, i, seg))
                        continue
                    self.assertTrue(held[0] and held[-1], (noz, i, seg))
                    for ok in held:
                        run = 0.0 if ok else run + step
                        longest = max(longest, run)
            self.assertGreater(longest, 9.0, noz)
            self.assertLess(longest, 12.5, noz)

    def test_lip_gap_and_bridge_in_every_band(self):
        for noz in NOZZLES:
            layers, lay, per = self.bands(noz)
            for b in range(len(lay["items"])):
                rows = layers[1 + b * per:1 + (b + 1) * per]
                left = [min(min(s[0], s[2]) for s in r) for r in rows]
                right = [max(max(s[0], s[2]) for s in r) for r in rows]
                self.assertAlmostEqual(left[0], 85.0)
                self.assertAlmostEqual(left[-1], 85.0 - g.lean(5.0), 2)
                self.assertGreater(left[0] - left[-1], 4.0)
                # a mark on the fifth band, to count by
                self.assertAlmostEqual(max(right), 144.0 if b % 5 == 4 else 142.0)
                for i, r in enumerate(rows):
                    # nothing is ever printed in the gap the strings show in
                    self.assertFalse([s for s in r if max(s[0], s[2]) > 95.01
                                      and min(s[0], s[2]) < 114.99], (noz, b, i))
                    across = [s for s in r if min(s[0], s[2]) < 125 and max(s[0], s[2]) > 137]
                    self.assertEqual(bool(across), i >= per - 2, (noz, b, i))

    def test_speed_and_fan(self):
        for mat, fans in (("PLA", [0, 255, 0]), ("ABS", [0, 40] + [204, 40] * 9 + [0])):
            for noz in NOZZLES:
                job = g.Job(1, mat, noz)
                text, lay = g.temperature(job)
                seen = [int(x) for x in re.findall(r"^M106 S(\d+)", text, re.M)]
                self.assertEqual(seen, fans, (mat, noz))
                layers, _, per = self.bands(noz, mat)
                for i, r in enumerate(layers[1:1 + per]):
                    t = sum(math.hypot(s[2] - s[0], s[3] - s[1]) / s[6] for s in r)
                    self.assertGreater(t, 5.0, (mat, noz, i))   # time to cool
                    if i >= per - 2:
                        self.assertLessEqual(max(s[6] for s in r), 25.0)
                    for s in r:
                        if s[0] == s[2] and s[0] < 86:   # the overhanging side
                            self.assertLessEqual(s[6], 25.0 if i >= per - 2 else 20.0)


class PressureAdvanceEdge(unittest.TestCase):
    def test_joins_every_line_at_its_end(self):
        for noz in NOZZLES:
            wd, h = g.line_width(noz), g.layer_height(noz)
            text, lay = g.pressure_advance(g.Job(1, "PLA", noz))
            e0, e1 = lay["edge"]
            self.assertAlmostEqual(e1 - e0 + wd, 2.0, delta=0.35)
            lines = [m for m in moves(text) if m[5] is not None]
            strip = [m for m in lines if m[0] == m[2] and m[0] >= e0 - 1e-6]
            xs = sorted({m[0] for m in strip})
            self.assertEqual((xs[0], xs[-1]), (e0, e1))
            for a, b in zip(xs, xs[1:]):
                self.assertAlmostEqual(b - a, g.line_spacing(wd, h), 2)
            fy0, fy1 = lay["frame"][1], lay["frame"][3]
            for it in lay["items"]:
                own = [m for m in lines if m[1] == m[3] == it["y"] and m[0] >= lay["x"][0]]
                self.assertEqual([m[0] for m in own] + [own[-1][2]],
                                 [60.0, 80.0, 140.0, 160.0])
                self.assertTrue(fy0 < it["y"] < fy1)
                # touches the strip at its very end only: the round end of
                # the line, half a width, lies in it; the measured part
                # (speed changes at 80 and 140 mm) is 19 mm and more away
                self.assertAlmostEqual(e0 - own[-1][2], wd / 2, 3)
                self.assertGreater(e0 - wd / 2 - lay["slow"][1], 19.0)
            for m in strip:
                self.assertTrue(fy0 <= min(m[1], m[3]) and max(m[1], m[3]) <= fy1)
            # the strip lies before the first line ends in it
            self.assertLess(max(lines.index(m) for m in strip),
                            min(i for i, m in enumerate(lines) if m[2] == 160.0))

    def test_marks_hang_on_the_frame(self):
        for noz in NOZZLES:
            wd = g.line_width(noz)
            text, lay = g.pressure_advance(g.Job(1, "PLA", noz))
            marks = [m for m in moves(text) if m[5] is not None and m[2] == 57.0]
            self.assertEqual(len(marks), len(lay["items"]) // 5)
            for m in marks:
                self.assertAlmostEqual(m[0], lay["frame"][0] + wd / 2, 2)


class Material(unittest.TestCase):
    def test_every_printer_gets_it(self):
        """Kiln's fan after the print stays off for ABS: each kind of
        printer's start line names the material."""
        for engine in ("ifs", "mmu", "one"):
            text, _ = g.pressure_advance(g.Job(1, "ABS-GF", engine=engine))
            self.assertRegex(text, r'(?m)^PRINT_START .* MATERIAL="ABS-GF"$', engine)

    def test_nothing_ends_the_line(self):
        for given, sent in (("PC ABS", "PC ABS"), ('ABS"; M112 #1*', "ABS M112 1"),
                            ("PLA\nM112", "PLAM112")):
            self.assertEqual(g.material_word(given), sent)


class Strand(unittest.TestCase):
    def test_own_tool(self):
        # empty at the IFS: only the slot's own tool passes IFS_MAP_TOOL
        text, _ = g.pressure_advance(g.Job(3, "PLA", strand=True))
        lines = text.splitlines()
        self.assertIn("IFS_MAP_TOOL TOOL=2 SLOT=3", lines)
        self.assertRegex(text, r'(?m)^PRINT_START BED=60 EXTRUDER=210 TOOL=2 MATERIAL="PLA"$')
        # Happy Hare: no map either way
        text, _ = g.pressure_advance(g.Job(3, "PLA", strand=True, engine="mmu"))
        self.assertNotIn("TOOL=", text)

    def test_filament_used(self):
        for test in m.TESTS:
            text, _ = g.make(test, g.Job(1, "PLA"))
            lines = sum(mv[5] or 0 for mv in moves(text))
            self.assertAlmostEqual(g.filament_used(text), lines + g.START_MM, 3)


class Values(unittest.TestCase):
    def test_pa_lines(self):
        text, layout = g.pressure_advance(g.Job(2, "PLA"))
        ks = [it["value"] for it in layout["items"]]
        self.assertEqual(ks[0], 0.0)
        self.assertEqual(ks[-1], 0.08)
        self.assertEqual(len(ks), 17)
        for a, b in zip(ks, ks[1:]):
            self.assertAlmostEqual(b - a, 0.005, places=9)
        sent = [float(x) for x in re.findall(r"SET_PRESSURE_ADVANCE ADVANCE=([\d.]+)", text)]
        self.assertEqual(sent[1:], ks)   # the first sets it for the frame
        ys = [it["y"] for it in layout["items"]]
        self.assertEqual(ys, sorted(ys))

    def test_pa_range_and_cap(self):
        _, lay = g.pressure_advance(g.Job(2, "PLA"), start=0.02, end=0.06, step=0.002)
        ks = [it["value"] for it in lay["items"]]
        self.assertEqual((ks[0], ks[-1], len(ks)), (0.02, 0.06, 21))
        _, lay = g.pressure_advance(g.Job(2, "PLA"), start=0, end=0.5, step=0.001)
        self.assertLessEqual(len(lay["items"]), 31)

    def test_pa_fast_speed_capped_by_flow(self):
        job = g.Job(2, "TPU")
        _, lay = g.pressure_advance(job)
        slow, fast = lay["speeds"]
        self.assertLessEqual(fast, 30)
        self.assertLessEqual(fast * g.line_width(0.4) * g.layer_height(0.4), job.safe_flow() + 1e-9)

    def test_flow_tiles(self):
        text, lay = g.flow(g.Job(1, "PLA"))
        self.assertEqual([t["value"] for t in lay["items"]],
                         [90.0, 92.5, 95.0, 97.5, 100.0, 102.5, 105.0, 107.5, 110.0])
        _, lay = g.flow(g.Job(1, "PLA"), centre=102.5)
        self.assertEqual([t["value"] for t in lay["items"]],
                         [100.5, 101.0, 101.5, 102.0, 102.5, 103.0, 103.5, 104.0, 104.5])

    def test_flow_changes_extrusion(self):
        # the same tile path: E grows with the multiplier
        a = g.extrusion(10, 0.45, 0.2, 0.9)
        b = g.extrusion(10, 0.45, 0.2, 1.1)
        self.assertAlmostEqual(b / a, 1.1 / 0.9)

    def test_retraction_bands(self):
        text, lay = g.retraction(g.Job(1, "PETG"))
        vals = [it["value"] for it in lay["items"]]
        self.assertEqual(vals[0], 0.4)
        self.assertEqual(vals[-1], 2.4)
        self.assertIn("G1 E-2.400", text)
        self.assertNotIn("G1 E-2.600", text)
        # no Z hop on the stringing towers (after the base)
        body = text.split("retraction 0.40 mm")[1]
        self.assertNotRegex(body, r"G1 Z[\d.]+ F600\nG1 X")

    def test_retraction_finer_pass(self):
        def vals(material, centre):
            return [it["value"] for it in g.retraction(g.Job(1, material), centre=centre)[1]["items"]]
        # PLA's 0.2 mm steps can't show 0.35: the finer pass does
        self.assertNotIn(0.35, [it["value"] for it in g.retraction(g.Job(1, "PLA"))[1]["items"]])
        self.assertEqual(vals("PLA", 0.4), [0.2, 0.25, 0.3, 0.35, 0.4, 0.45, 0.5, 0.55, 0.6])
        # around a typed value, that one among them; never below 0
        self.assertIn(0.33, vals("PLA", 0.33))
        self.assertEqual(vals("TPU", 0.1), [0.0, 0.05, 0.1, 0.15, 0.2, 0.25, 0.3])
        self.assertEqual(vals("TPU", 0)[0], 0.0)
        with self.assertRaises(g.GcodeError):
            vals("PLA", -1)

    def test_retraction_with_g10(self):
        # the printer sets the retraction: the bands are G10/G11 at each
        # length, set only while the filament is not retracted
        text, lay = g.retraction(g.Job(2, "PLA", firmware_retraction=True), centre=0.4)
        self.assertTrue(lay["firmware"])
        tower = text.split("; retraction 0.20 mm")[1]
        self.assertNotRegex(tower.split("_KILN_EDGE_APPLY")[0].rsplit("G1 E-", 1)[0], r"\nG1 E")
        retracted, sets = False, []
        for ln in text.split("\n"):
            if ln in ("G10", "G11"):
                self.assertNotEqual(retracted, ln == "G10")
                retracted = ln == "G10"
            elif ln.startswith("SET_RETRACTION"):
                self.assertFalse(retracted)
                sets.append(float(ln.split("RETRACT_LENGTH=")[1]))
            elif " E" in ln and ln.startswith("G1 X"):
                self.assertFalse(retracted, ln)
        self.assertFalse(retracted)     # the next print starts with a clean state
        self.assertEqual(sets, [it["value"] for it in lay["items"]])
        # only this test: the others keep their plain moves
        for test in ("flow", "pressure_advance", "temperature", "max_flow", "first_layer"):
            self.assertNotIn("G10", g.make(test, g.Job(2, "PLA", firmware_retraction=True))[0])
        self.assertNotIn("G10", g.retraction(g.Job(2, "PLA"))[0])

    def test_max_flow_bands(self):
        job = g.Job(1, "PLA")
        text, lay = g.max_flow(job)
        for it in lay["items"]:
            w, h = 0.48, 0.3
            # Orca's volumetric speed: its round-ended section x speed
            want = min(it["value"] / ((w - h) * h + 3.14159265 * h * h / 4), 600)
            self.assertAlmostEqual(it["speed"], round(want))
        self.assertTrue(lay["items"][-1]["capped"] is False)
        self.assertEqual([it["value"] for it in lay["items"]][:3], [8, 10, 12])

    def test_tuned_values_used(self):
        text, _ = g.flow(g.Job(1, "PLA", values={"pa": 0.035}))
        self.assertIn("SET_PRESSURE_ADVANCE ADVANCE=0.0350", text)
        text, _ = g.flow(g.Job(1, "PLA", values={"retract": 0.6}))
        self.assertIn("G1 E-0.600", text)


class OrcaFill(unittest.TestCase):
    """Solid areas filled the way OrcaSlicer fills them, so 100 % on a flow
    tile is 100 % in Orca."""

    class Sum(g.Writer):
        """A Writer that adds up the extruded volume and keeps the lines."""

        def __init__(self):
            g.Writer.__init__(self, g.Job(1, "PLA"), "x", 1)
            self.volume = 0.0
            self.lines = []

        def extrude(self, x, y, width, height, speed, flow=1.0):
            x0, y0 = self.x, self.y
            g.Writer.extrude(self, x, y, width, height, speed, flow)
            length = ((x - x0) ** 2 + (y - y0) ** 2) ** 0.5
            self.volume += g.extrusion(length, width, height, flow) * g.FILAMENT_AREA
            self.lines.append(((x0, y0), (x, y)))

    def test_spacing_is_orcas(self):
        # Flow::spacing(): width - height * (1 - pi/4)
        self.assertAlmostEqual(g.line_spacing(0.45, 0.2), 0.45 - 0.2 * (1 - 3.14159265 / 4), 6)
        # the section at that pitch is exactly pitch x height
        for w, h in ((0.45, 0.2), (0.225, 0.1), (0.9, 0.4), (0.48, 0.3)):
            self.assertAlmostEqual(g.section(w, h), g.line_spacing(w, h) * h, 9)

    def test_fill_pitch_is_orca_spacing(self):
        for noz in NOZZLES:
            wd, h = g.line_width(noz), g.layer_height(noz)
            s = g.line_spacing(wd, h)
            for horizontal in (True, False):
                w = self.Sum()
                g.solid_fill(w, 60, 60, 82, 82, wd, h, 30, 1.0, horizontal)
                k = 1 if horizontal else 0
                rows = sorted({round(a[k], 6) for a, b in w.lines if a[k] == b[k]})
                pitches = [b - a for a, b in zip(rows, rows[1:])]
                for p in pitches:
                    self.assertAlmostEqual(p, s, delta=s * 0.02, msg=(noz, p, s))

    def test_tile_volume_one_layer_height(self):
        # one flow tile, one layer at 100 %: the loop centred on the
        # outline plus the fill, over the area they cover (the outline
        # grown by half a line spacing), is one layer height of plastic
        for noz in NOZZLES:
            wd, h = g.line_width(noz), g.layer_height(noz)
            s = g.line_spacing(wd, h)
            for size in (22.0, 25.0, 48.0):
                for horizontal in (True, False):
                    w = self.Sum()
                    g.looped_fill(w, 60, 60, 60 + size, 60 + size, wd, h, 20, 30,
                                  1.0, horizontal)
                    per_area = w.volume / (size + s) ** 2
                    self.assertAlmostEqual(per_area / h, 1.0, delta=0.01,
                                           msg=(noz, size, per_area / h))

    def test_flow_tile_at_100_is_full(self):
        # the flow test's own tiles: at 100 % the plastic per tile and
        # layer is one layer height over the tile (within 1 %)
        job = g.Job(1, "PLA")
        wd, h = g.line_width(0.4), g.layer_height(0.4)
        s = g.line_spacing(wd, h)
        text, lay = g.flow(job)
        tile = lay["items"][0]["size"]
        layer = text.split("CURRENT_LAYER=2\n")[1].split("CURRENT_LAYER=3")[0]
        e = sum(float(x) for x in re.findall(r"^G1 X\S+ Y\S+ E([\d.]+)", layer, re.M))
        per_tile = e / len(lay["items"])
        mean_flow = sum(it["value"] for it in lay["items"]) / 100.0 / len(lay["items"])
        vol = per_tile / mean_flow * g.FILAMENT_AREA
        self.assertAlmostEqual(vol / (tile + s) ** 2 / h, 1.0, delta=0.01)


class FirstLayer(unittest.TestCase):
    def tiles(self, text):
        """(delta, the G1 lines printed at it) per tile, in file order."""
        out, cur = [], None
        for ln in text.splitlines():
            mm = re.match(r"^_KILN_EDGE_Z DELTA=([-\d.]+)$", ln)
            if mm:
                cur = [float(mm.group(1)), []]
                out.append(cur)
            elif cur and ln.startswith("G1 X") and " E" in ln:
                cur[1].append(ln)
        return out

    def test_tiles_furthest_first(self):
        text, lay = g.first_layer(g.Job(1, "PLA"))
        vals = [t["value"] for t in lay["items"]]
        self.assertEqual(len(vals), 17)
        self.assertEqual((vals[0], vals[10], vals[-1]), (0.125, 0.0, -0.075))
        self.assertTrue(all(abs(a - b - 0.0125) < 1e-9 for a, b in zip(vals, vals[1:])))
        self.assertEqual([d for d, _ in self.tiles(text)], vals)
        self.assertTrue(all(lines for _, lines in self.tiles(text)))
        self.assertEqual(lay["kind"], "tiles")
        self.assertIsNone(lay["clamped"])
        self.assertEqual(lay["layer_height"], 0.2)
        # tile 1 front left, numbered left to right, front to back
        first, second, back = lay["items"][0], lay["items"][1], lay["items"][6]
        self.assertLess(first["x"], second["x"])
        self.assertEqual(first["y"], second["y"])
        self.assertLess(first["y"], back["y"])

    def test_one_layer_at_the_offset(self):
        text, _ = g.first_layer(g.Job(1, "PLA"))
        lines = text.splitlines()
        self.assertIn("TOTAL_LAYER=1", text)
        self.assertEqual(text.count("CURRENT_LAYER="), 1)
        # the start offset is kept before the first tile changes it
        i_rec = lines.index("_KILN_EDGE_Z RECORD=1")
        i_first = [i for i, ln in enumerate(lines) if ln.startswith("_KILN_EDGE_Z DELTA=")][0]
        self.assertLess(i_rec, i_first)
        self.assertTrue(all(not ln.startswith("G1 X") or " E" not in ln
                            for ln in lines[:i_first]))
        # every extrusion at the layer height; the offset itself is Kiln's
        zs = {float(z) for z in re.findall(r"^G1 Z([\d.]+) F600$", text, re.M)}
        self.assertEqual(min(zs), 0.2)
        self.assertNotIn("SET_GCODE_OFFSET", text)
        self.assertNotIn("SAVE_VARIABLE", text)

    def test_offset_changes_lifted(self):
        # the nozzle is up when the offset changes, and comes down after
        text, _ = g.first_layer(g.Job(1, "PLA"))
        lines = text.splitlines()
        n = 0
        for i, ln in enumerate(lines):
            if ln.startswith("_KILN_EDGE_Z DELTA="):
                n += 1
                after = lines[i + 1:i + 6]
                # no extrusion before: retract, up, across, down
                self.assertEqual([a.split()[0] + " " + a.split()[1][0] for a in after[:4]],
                                 ["G1 E", "G1 Z", "G1 X", "G1 Z"], after)
                self.assertEqual(after[1], "G1 Z0.600 F600")
                self.assertEqual(after[3], "G1 Z0.200 F600")
        self.assertEqual(n, 17)

    def test_clamped_for_thin_layers(self):
        # 0.25 mm nozzle: 0.125 mm layer, never closer than 0.05 mm
        text, lay = g.first_layer(g.Job(1, "PLA", nozzle=0.25))
        vals = [t["value"] for t in lay["items"]]
        self.assertEqual((len(vals), vals[0], vals[-2], vals[-1]), (15, 0.125, -0.0375, -0.05))
        self.assertEqual(lay["clamped"], -0.05)
        self.assertIn("-0.050 mm", lay["note"])
        self.assertIn("40 %", lay["note"])
        # 0.2 mm nozzle: 0.1 mm layer, -0.04 mm
        _, lay = g.first_layer(g.Job(1, "PLA", nozzle=0.2))
        self.assertEqual([t["value"] for t in lay["items"]][-2:], [-0.025, -0.04])   # -0.0375 gave way
        for noz in NOZZLES:
            _, lay = g.first_layer(g.Job(1, "PLA", nozzle=noz))
            h = g.layer_height(noz)
            self.assertGreaterEqual(min(t["value"] for t in lay["items"]), -0.4 * h - 1e-9)

    def test_marker_in_front_of_tile_one(self):
        text, lay = g.first_layer(g.Job(1, "PLA"))
        t1 = lay["items"][0]
        self.assertIn("G1 X%.3f Y%.3f F" % (t1["x"], t1["y"] - 4), text)
        self.assertIn("tile 1", lay["marker"])

    def test_slot_material_temps(self):
        text, _ = g.first_layer(g.Job(2, "PETG", temp=235, bed=75))
        self.assertIn("PRINT_START BED=75 EXTRUDER=235 TOOL=0", text)
        self.assertIn("IFS_MAP_TOOL TOOL=0 SLOT=2", text)


class Families(unittest.TestCase):
    def test_family(self):
        cases = {"PLA": "PLA", "PLA+": "PLA", "pla": "PLA", "Silk PLA": "SPECIAL_PLA",
                 "PLA Matte": "SPECIAL_PLA", "PLA-CF": "SPECIAL_PLA", "PETG": "PETG",
                 "PETG-CF": "PETG", "PCTG": "PETG", "ABS": "ABS", "ASA": "ABS", "PC": "ABS",
                 "TPU": "TPU", "TPU 95A": "TPU", "TPE": "TPU", "PA-CF": "OTHER",
                 "Nylon": "OTHER", "PVA": "OTHER", "": "PLA", None: "PLA",
                 "PEBA": "TPU", "PET-CF": "OTHER", "Wood": "SPECIAL_PLA", "PHA": "SPECIAL_PLA",
                 "PP": "OTHER", "PPA-CF": "OTHER", "PC-CF": "ABS"}
        for t, fam in cases.items():
            self.assertEqual(m.family(t), fam, t)

    def test_type_temps(self):
        def ends(t, top=360.0):
            v = m.temp_range(t, top)
            return v[-1], v[0]
        for t, want in {"PVA": (190, 220), "BVOH": (190, 220), "Wood": (190, 220),
                        "PLA Wood": (190, 220), "PHA": (185, 210), "PP": (210, 250),
                        "PEBA": (220, 250), "PET-CF": (260, 300), "PET CF": (260, 300),
                        "PA6-CF": (270, 300), "PAHT-CF": (260, 290), "PC-ABS": (240, 280),
                        "PETG-CF": (225, 265), "PA-CF": (250, 290)}.items():
            self.assertEqual(ends(t), want, t)
        # a hot end that stops at 300: never above 290
        self.assertEqual(ends("PA6-CF", 300.0), (270, 290))
        readme = open(os.path.join(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))), "README.md"), encoding="utf-8").read()
        for t, (default, lo, hi) in m.TYPE_TEMPS.items():
            self.assertTrue(lo <= default <= hi and lo % 5 == 0 and hi % 5 == 0, t)
            self.assertIn("%d-%d °C" % (lo, hi), readme, t)
        # every tower prints on a hot end that stops at 300, all bands different
        for t in m.TYPE_TEMPS:
            self.assertGreaterEqual(len(m.temp_range(t)), 5, t)
            g.temperature(g.Job(1, t))
        self.assertEqual(ends("PPS", 300.0), (270, 290))

    def test_notes(self):
        self.assertIn("burns", m.note("PVA"))
        self.assertIn("clogs", m.note("PLA Wood"))
        self.assertIn("300 °C", m.note("PPS-CF"))
        self.assertEqual(m.note("PLA"), "")
        self.assertEqual(m.note("PETG"), m.FAMILIES["PETG"]["note"])

    def test_express_picks(self):
        self.assertEqual(m.plan("PLA", "express"), ["pressure_advance", "flow"])
        self.assertEqual(m.plan("Silk PLA", "express"), ["temperature", "pressure_advance", "flow"])
        self.assertEqual(m.plan("PETG", "express"), ["pressure_advance", "flow", "retraction"])
        self.assertEqual(m.plan("ASA", "express"), ["pressure_advance", "flow"])
        self.assertEqual(m.plan("TPU", "express"), ["max_flow", "flow", "retraction"])
        self.assertEqual(m.plan("PA-CF", "express"), ["pressure_advance", "flow"])
        self.assertEqual(m.plan("PLA", "full"), list(m.TESTS))
        self.assertEqual(m.plan("PLA", "full")[:2], ["first_layer", "temperature"])
        # the first layer is the printer's: in every Full, in no Express
        for fam, p in m.FAMILIES.items():
            self.assertNotIn("first_layer", p["express"], fam)
        for mat in MATERIALS:
            self.assertIn("first_layer", m.plan(mat, "full"))
        with self.assertRaises(ValueError):
            m.plan("PLA", "quick")

    def test_table_complete(self):
        for fam, p in m.FAMILIES.items():
            d, lo, hi = p["temp"]
            self.assertTrue(lo < d < hi, fam)
            self.assertTrue(set(p["express"]) <= set(m.TESTS), fam)
            for k in ("pa", "retract", "max_flow"):
                s, e, st = p[k]
                self.assertTrue(0 <= s < e and st > 0, (fam, k))
        self.assertIn("enclosure", m.FAMILIES["ABS"]["note"])

    def test_readme_table_matches(self):
        with open(os.path.join(kedge.PLUGIN, "README.md")) as f:
            readme = f.read()
        for fam, p in m.FAMILIES.items():
            row = [ln for ln in readme.splitlines() if ln.startswith("| " + p["title"] + " |")]
            self.assertEqual(len(row), 1, p["title"])
            cells = [c.strip() for c in row[0].strip("|").split("|")]
            self.assertEqual(cells[1], ", ".join(m.TEST_TITLES[t].lower() if i else m.TEST_TITLES[t]
                                                   for i, t in enumerate(p["express"])), fam)
            self.assertEqual(cells[2], "%d-%d °C" % p["temp"][1:], fam)
            self.assertEqual(cells[3], "%g-%g" % p["pa"][:2], fam)
            self.assertEqual(cells[4], "%g-%g mm" % p["retract"][:2], fam)
            self.assertEqual(cells[5], "%g-%g mm³/s" % p["max_flow"][:2], fam)


if __name__ == "__main__":
    unittest.main()
