#!/usr/bin/env python3
"""Tests for printers with one filament and no changer, on Klipper itself
with each printer's own Kiln OS config (tests/kprinters.py: the Neptune 4
Max, the Adventurer 5M, the FLSUN T1 and V400): Kiln Edge reads the names
that printer's PRINT_START takes from Klipper, makes the tests, and Klipper
runs each whole file: the start heats to the test's own temperatures, every
move is one the printer can do, on the plate and above it, no command is unknown, and at the end the
picked filament's pressure advance (and, on the FLSUNs, the saved Z offset)
is back. The multi-tool printers' configs are only read: refused.

Needs what tests/kprinters.py says, else skipped.

usage: KLIPPY=... KLIPPY_DICT=... KLIPPY_PYTHON=... \\
       python3 tests/test_onespool_klippy.py
"""
import json
import os
import re
import shutil
import tempfile
import unittest

import kedge
import kprinters

from kiln_edge_lib import service as sv  # noqa: E402

FILAMENT = {"material": "PETG", "vendor": "Acme", "name": "Clear", "temp": 235, "bed_temp": 75}
CFG_KEYS = ("extruder", "printer", "heater_bed", "firmware_retraction", "ifs", "bed_mesh",
            "stepper_x", "extruder1", "kiln_tools", "toolchanger", "gcode_macro print_start")
# What Klipper has, as the Moonraker part asks for it, and marks in a file
MACROS = """
[gcode_macro EDGE_DUMP]
gcode:
  {%% set out = {'cfg': {}, 'status': {}} %%}
  {%% for k in %s %%}
    {%% if k in printer.configfile.settings %%}
      {%% set _ = out.cfg.update({k: printer.configfile.settings[k]}) %%}
    {%% endif %%}
  {%% endfor %%}
  {%% for k in %s %%}
    {%% if k in printer %%}
      {%% set _ = out.status.update({k: printer[k]}) %%}
    {%% endif %%}
  {%% endfor %%}
  {action_respond_info("EDGE_DUMP " ~ (out|tojson))}

[gcode_macro EDGE_MARK]
gcode:
  {action_respond_info("EDGE_MARK %%s nozzle=%%.0f bed=%%.0f pa=%%.4f z=%%.4f" %% (params.N,
    printer.extruder.target, printer.heater_bed.target, printer.extruder.pressure_advance,
    printer.gcode_move.homing_origin.z))}
""" % (list(CFG_KEYS), list(sv.STATUS_OBJECTS))


@unittest.skipUnless(kprinters.ready(), "needs KLIPPY, KLIPPY_DICT and a kiln-os")
class OneSpool(unittest.TestCase):
    def klipper(self, printer):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        cfg = kprinters.install(tmp, printer, MACROS)

        def run(text, setup=""):
            rc, log = kprinters.run(tmp, printer, cfg, setup, text)
            self.assertEqual(rc, 0, log[-3000:])
            self.assertNotIn("Unknown command", log)
            return log
        return run

    def printer(self, printer, first_layer, plate):
        """plate: the half of a square one's side and its centre, or the
        radius of a round one (centre 0, 0)."""
        run = self.klipper(printer)
        dump = json.loads(re.search(r"EDGE_DUMP (\{.*\})", run("EDGE_DUMP\n")).group(1))
        cfg = dump["cfg"]
        # the objects it doesn't have, as Klipper's API answers for them
        status = {k: dump["status"].get(k) or {f: None for f in fields or ()}
                  for k, fields in sv.STATUS_OBJECTS.items()}
        status = sv.present(status)
        self.assertEqual(sv.engine(status), "")
        status = sv.add_single(status, cfg, FILAMENT)
        self.assertEqual(sv.engine(status), "one", status.get("refused"))
        self.assertEqual(sv.start_names(cfg), ("BED", "EXTRUDER"))
        self.assertEqual("first_layer" in sv.tests_for(status), first_layer)
        saved = sv.saved_z(status)[0] or 0.0
        for test in sv.tests_for(status):
            with self.subTest(printer=printer, test=test):
                _, text, lay = sv.make_test(status, cfg, {"slot": 1, "test": test,
                                                          "values": {"pa": 0.03}})
                self.assertNotRegex(text, r"(?m)^\s*(IFS_|MMU_|T\d)")
                start = 'PRINT_START BED=75 EXTRUDER=%d MATERIAL="PETG"\n' % lay["temp"]
                self.assertEqual(text.count(start), 1)
                # (the mesh goes: there is no bed here, the probe found one
                # at the lowest Z)
                text = text.replace(start, start + "EDGE_MARK N=start\nBED_MESH_CLEAR\n"
                                    "EDGE_TRACE ON=1\n")
                text = text.replace("\nPRINT_END\n", "\nEDGE_TRACE ON=0\nPRINT_END\n")
                log = run(text + "EDGE_MARK N=end\n", "SET_GCODE_VARIABLE "
                          "MACRO=_KILN_EDGE_APPLY VARIABLE=pa1 VALUE=0.05\n")
                marks = re.findall(r"EDGE_MARK (start|end) nozzle=(\S+) bed=(\S+) pa=(\S+) "
                                   r"z=(\S+)", log)
                self.assertEqual([m[0] for m in marks], ["start", "end"], log[-3000:])
                self.assertEqual(marks[0][1:3], ("%d" % lay["temp"], "75"))
                self.assertEqual(marks[1][1:4], ("0", "0", "0.0500"))
                self.assertAlmostEqual(float(marks[1][4]), saved, places=4)
                t = re.search(r"EDGE_TRACE radius=(\S+) x=(\S+)\.\.(\S+) y=(\S+)\.\.(\S+) "
                              r"z=(\S+) line_z=(\S+) speed=(\S+) accel=(\S+)", log)
                radius, x0, x1, y0, y1, z, line_z, speed, accel = map(float, t.groups())
                if os.environ.get("EDGE_SHOW"):
                    print(printer, test, t.group(0))
                if isinstance(plate, tuple):
                    half, cx, cy = plate
                    self.assertLess(max(cx - x0, x1 - cx, cy - y0, y1 - cy), half - 10)
                else:
                    self.assertLess(radius, plate - 10)
                self.assertGreater(z, 0.05)
                self.assertGreater(line_z, 0.05)
                limits = cfg["printer"]
                self.assertLessEqual(speed, limits["max_velocity"])
                self.assertLessEqual(accel, limits["max_accel"])

    def test_neptune4max(self):
        self.printer("neptune4max", False, (210, 210, 210))

    def test_ad5m(self):
        self.printer("ad5m", False, (110, 0, 0))

    def test_flsunt1(self):
        self.printer("flsunt1", True, 130)

    def test_flsunv400(self):
        self.printer("flsunv400", True, 152)

    def test_several_tools_refused(self):
        for printer, files in (("creator5", ("creator5.cfg", "print.cfg")),
                               ("snapmakeru1", ("snapmakeru1.cfg", "snapmakeru1-macros.cfg"))):
            text = ""
            for fn in files:
                with open(os.path.join(kprinters.kiln_dir(), printer, fn), encoding="utf-8") as f:
                    text += f.read() + "\n"
            cp = kedge.read_cfg(text)
            cfg = {k.lower(): dict(cp.items(k)) for k in cp.sections()}
            st = sv.add_single({"extruder": {"target": 0}}, cfg, FILAMENT)
            self.assertIn("several tools", st["refused"], printer)


if __name__ == "__main__":
    unittest.main()
