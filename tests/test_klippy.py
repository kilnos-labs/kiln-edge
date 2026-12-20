#!/usr/bin/env python3
"""Klipper itself (klippy in its test mode) reading plugin.cfg, alone and
together with the Happy Hare plugin's IFS macros: Klipper starts, with no
"Existing command 'IFS_SWAP' not found in gcode_macro rename" (0.2.1's
IFS_SWAP / IFS_LOAD wrappers stopped it at start with Happy Hare on). The
config is a stand-in printer with no hardware: the plugin's sections plus
every [gcode_macro] of Happy Hare's plugin.cfg and mmu-flashforge-ifs.cfg
(its IFS_SWAP, IFS_LOAD, T0-T3 ...), so Klipper's own config merge,
Jinja load and rename_existing check at connect run as on the printer.
Happy Hare's other sections need its hardware and modules and are left
out; Kiln's IFS module is off with Happy Hare, so it is left out too.

Needs (else skipped):
  KLIPPY         a klippy/ folder (Kiln OS's Klipper commit:
                 buildroot/package/klipper/klipper.mk KLIPPER_VERSION)
  KLIPPY_PYTHON  a Python with greenlet, cffi and jinja2 (default: this one)
  KLIPPY_DICT    an MCU data dictionary (kiln-os klipper/mcu-dicts/
                 <FLASHED>/mainboard.dict; any will do, no pins are used)
  HAPPY_HARE     a checkout of the happy-hare plugin (KilnOS-Plugins/
                 kiln-happy-hare)
  EDGE_OLD_CFG   optional: an older plugin.cfg (git show v0.2.1:plugin.cfg)
                 that must fail the same way the report said

usage: KLIPPY=... KLIPPY_DICT=... HAPPY_HARE=... python3 tests/test_klippy.py
"""
import os
import subprocess
import sys
import tempfile
import unittest

import kedge

ENV = ("KLIPPY", "KLIPPY_DICT", "HAPPY_HARE")
BASE = """[mcu]
serial: /dev/null

[printer]
kinematics: none
max_velocity: 1
max_accel: 1
"""


def hh_macros(hh):
    """Happy Hare's [gcode_macro ...] sections, as written in its files."""
    out = []
    for fn in ("plugin.cfg", "mmu-flashforge-ifs.cfg"):
        keep = False
        with open(os.path.join(hh, fn), encoding="utf-8") as f:
            for line in f:
                if line.startswith("["):
                    keep = line.startswith("[gcode_macro ")
                if keep:
                    out.append(line)
    return "".join(out)


def run_klippy(tmp, includes, gcode="M115\n"):
    """(exit code, log text) of klippy on a printer.cfg including the given
    files in that order."""
    cfg = os.path.join(tmp, "printer.cfg")
    with open(cfg, "w") as f:
        f.write(BASE + "".join("\n[include %s]\n" % p for p in includes))
    gc = os.path.join(tmp, "test.gcode")
    with open(gc, "w") as f:
        f.write(gcode)
    log = os.path.join(tmp, "klippy.log")
    if os.path.exists(log):
        os.remove(log)
    py = os.environ.get("KLIPPY_PYTHON") or sys.executable
    r = subprocess.run(
        [py, os.path.join(os.environ["KLIPPY"], "klippy.py"), cfg, "-i", gc,
         "-o", os.path.join(tmp, "test.serial"), "-d", os.environ["KLIPPY_DICT"],
         "-l", log],
        capture_output=True, text=True, timeout=120)
    text = r.stdout + r.stderr
    if os.path.exists(log):
        with open(log, encoding="utf-8", errors="replace") as f:
            text += f.read()
    return r.returncode, text


@unittest.skipUnless(all(os.environ.get(k) for k in ENV),
                     "needs %s (see the docstring)" % ", ".join(ENV))
class Klippy(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.hh = os.path.join(self.tmp, "happy-hare-macros.cfg")
        with open(self.hh, "w") as f:
            f.write(hh_macros(os.environ["HAPPY_HARE"]))
        self.edge = os.path.join(kedge.PLUGIN, "plugin.cfg")

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp)

    def assertStarts(self, rc, text):
        self.assertNotIn("not found in gcode_macro rename", text)
        self.assertNotIn("Config error", text)
        self.assertEqual(rc, 0, text[-3000:])

    def test_happy_hare_macros_cover_the_ifs_commands(self):
        with open(self.hh) as f:
            text = f.read()
        for name in ("IFS_SWAP", "IFS_LOAD", "T0"):
            self.assertIn("[gcode_macro %s]" % name, text)

    def test_edge_alone(self):
        self.assertStarts(*run_klippy(self.tmp, [self.edge]))

    def test_edge_with_happy_hare(self):
        # plugins.cfg order either way: edge first, or happy-hare first
        self.assertStarts(*run_klippy(self.tmp, [self.edge, self.hh]))
        self.assertStarts(*run_klippy(self.tmp, [self.hh, self.edge]))

    def test_apply_runs_without_an_ifs(self):
        # neither printer.ifs nor printer.mmu: nothing to set, no error
        rc, text = run_klippy(self.tmp, [self.edge, self.hh],
                              "_KILN_EDGE_APPLY\nSET_GCODE_VARIABLE MACRO=_KILN_EDGE_APPLY "
                              "VARIABLE=pa1 VALUE=0.05\n")
        self.assertStarts(rc, text)
        self.assertNotIn("Unknown command", text)

    def test_apply_runs_after_ready(self):
        # G-code runs once Klipper is ready: with a slot, the macro gets as
        # far as the printer's own pressure advance, which this stand-in
        # (no [extruder]) doesn't have; on a printer it is always there
        rc, text = run_klippy(self.tmp, [self.edge, self.hh], "_KILN_EDGE_APPLY CHANNEL=1\n")
        self.assertNotIn("not found in gcode_macro rename", text)
        self.assertIn("Error evaluating 'gcode_macro _KILN_EDGE_APPLY:gcode'", text)
        self.assertIn("has no attribute 'extruder'", text)

    def test_old_wrappers_fail_as_reported(self):
        old = os.environ.get("EDGE_OLD_CFG")
        if not old:
            self.skipTest("EDGE_OLD_CFG not set")
        rc, text = run_klippy(self.tmp, [old, self.hh])
        self.assertNotEqual(rc, 0)
        self.assertIn("Existing command 'IFS_SWAP' not found in gcode_macro rename", text)


if __name__ == "__main__":
    unittest.main()
