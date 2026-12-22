#!/usr/bin/env python3
"""The firmware retraction length changed in the middle of prints, on
Klipper itself (klippy in its test mode, a print from the virtual SD card)
and, when given, on kiln-host: at every extrusion the filament must be
exactly where the file expects it. SET_RETRACTION makes Klipper forget that
the filament is retracted, and a colour change of a file with firmware
retraction sits between its G10 and its G11: a plain SET_RETRACTION there
leaves the filament retracted for the rest of the print (shown by
test_the_trap).

The filament movement comes from Klipper itself: MARK (a macro of the test
config) logs the extruder's position (gcode_move's, all G10/G11 moves in
it) before each extrusion.

Needs KLIPPY, KLIPPY_PYTHON and KLIPPY_DICT as tests/test_klippy.py, else
skipped. KILN_HOST=<kiln-host binary> (x86) and KILN_CONFIG_DUMP=<its source
tree>/tools/edge-oracle/config_dump.py run all of it on kiln-host too.

usage: KLIPPY=... KLIPPY_DICT=... python3 tests/test_retraction_klippy.py
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

import kedge

ENV = ("KLIPPY", "KLIPPY_DICT")

# A printer with X, Y, Z, an extruder and nothing of Kiln's but the plugin's
# plugin.cfg. T1 is an IFS swap as far as the filament goes (Kiln's ifs.cfg
# templates: 5 mm back at the cut, 60 back at the unload, a 90 mm flush, 3
# back; the whole in a saved G-code state), T2 one that only primes.
CONFIG = """
[mcu]
serial: /dev/null

[printer]
kinematics: cartesian
max_velocity: 300
max_accel: 3000

[stepper_x]
step_pin: PA0
dir_pin: PA1
enable_pin: !PA2
microsteps: 16
rotation_distance: 40
endstop_pin: ^PA3
position_endstop: 0
position_max: 220

[stepper_y]
step_pin: PA4
dir_pin: PA5
enable_pin: !PA6
microsteps: 16
rotation_distance: 40
endstop_pin: ^PA7
position_endstop: 0
position_max: 220

[stepper_z]
step_pin: PB0
dir_pin: PB1
enable_pin: !PB2
microsteps: 16
rotation_distance: 8
endstop_pin: ^PB3
position_endstop: 0
position_max: 220

[extruder]
step_pin: PB4
dir_pin: PB5
enable_pin: !PB6
microsteps: 16
rotation_distance: 8
nozzle_diameter: 0.4
filament_diameter: 1.75
heater_pin: PB7
sensor_type: ATC Semitec 104GT-2
sensor_pin: PC0
control: watermark
min_temp: 0
max_temp: 300
pressure_advance: 0.04
max_extrude_only_distance: 200

[virtual_sdcard]
path: %(tmp)s/gcodes

[force_move]
enable_force_move: True

[gcode_macro IFS_MAP_TOOL]
gcode:
[gcode_macro PRINT_START]
gcode:
  SET_KINEMATIC_POSITION X=100 Y=100 Z=10
[gcode_macro PRINT_END]
gcode:
  MARK N=end
[gcode_macro M106]
gcode:

[pause_resume]
[respond]
[display_status]
%(fr)s

[gcode_macro MARK]
gcode:
  {action_respond_info("MARK %%s e=%%.5f len=%%.4f last=%%s held=%%s state=%%s abs=%%s speed=%%.2f ge=%%.5f" %% (
    params.N, printer.gcode_move.position.e, printer.firmware_retraction.retract_length,
    printer['gcode_macro _KILN_EDGE_RETRACT'].last, printer['gcode_macro _KILN_EDGE_RETRACT'].held,
    printer.print_stats.state, printer.gcode_move.absolute_extrude, printer.gcode_move.speed,
    printer.gcode_move.gcode_position.e))}

[gcode_macro T1]
gcode:
  SAVE_GCODE_STATE NAME=ifs_swap
  M83
  G1 E-5 F600
  G1 E-60 F600
  G1 E60 F300
  G1 E90 F300
  G1 E-3 F300
  RESTORE_GCODE_STATE NAME=ifs_swap MOVE=1 MOVE_SPEED=200

[gcode_macro T2]
gcode:
  SAVE_GCODE_STATE NAME=ifs_swap
  M83
  G1 E-5 F600
  G1 E-60 F600
  G1 E77 F300
  RESTORE_GCODE_STATE NAME=ifs_swap MOVE=1 MOVE_SPEED=200

[include %(plugin)s]
%(side)s
"""
SWAP = {"T1": 82.0, "T2": 12.0}   # mm of filament each swap leaves pushed in
FR = """[firmware_retraction]
retract_length: 0.7
retract_speed: 35
unretract_speed: 35
"""
START = ["SET_KINEMATIC_POSITION X=100 Y=100 Z=10", "G90", "M83"]
VALUES = ["SET_GCODE_VARIABLE MACRO=_KILN_EDGE_APPLY VARIABLE=%s VALUE=%s" % kv for kv in (
    ("retract1", "0.35"), ("retract2", "1.1"), ("retract3", "-1"), ("retraction", "1"))]


class Host:
    """One run: a config, print files, and G-code that runs beside the print
    (side: [delayed_gcode side1], ... started from the file). The input is
    a pipe that stays open, so the print goes on."""

    def __init__(self, tmp, files, binary=None, fr=FR, side=()):
        os.makedirs(os.path.join(tmp, "gcodes"))
        cfg = os.path.join(tmp, "printer.cfg")
        with open(cfg, "w") as f:
            f.write(CONFIG % {"tmp": tmp, "fr": fr,
                              "side": "\n".join("[delayed_gcode side%d]\ngcode:\n  %s" % (
                                  i + 1, "\n  ".join(lines)) for i, lines in enumerate(side)),
                              "plugin": os.path.join(kedge.PLUGIN, "plugin.cfg")})
        for name, lines in files.items():
            with open(os.path.join(tmp, "gcodes", name), "w") as f:
                f.write("\n".join(lines) + "\n")
        self.log = os.path.join(tmp, "klippy.log")
        fifo = os.path.join(tmp, "in")
        os.mkfifo(fifo)
        if binary:
            # its batch mode takes the boards' set-up commands from klippy
            dump = os.path.join(tmp, "dump.json")
            empty = os.path.join(tmp, "empty")
            open(empty, "w").close()
            subprocess.run([os.environ.get("KLIPPY_PYTHON") or sys.executable,
                            os.environ["KILN_CONFIG_DUMP"], dump,
                            os.path.join(os.environ["KLIPPY"], "klippy.py"), cfg, "-i", empty,
                            "-o", os.path.join(tmp, "dump.serial"), "-d", os.environ["KLIPPY_DICT"]],
                           check=True, capture_output=True, timeout=60)
            cmd = [binary, cfg, "--mcu-config", dump]
        else:
            cmd = [os.environ.get("KLIPPY_PYTHON") or sys.executable,
                   os.path.join(os.environ["KLIPPY"], "klippy.py"), cfg]
        self.proc = subprocess.Popen(
            cmd + ["-i", fifo, "-o", os.path.join(tmp, "out.serial"), "-d",
                   os.environ["KLIPPY_DICT"], "-l", self.log],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
            env=dict(os.environ, KILN_KLIPPY_DIR=os.environ["KLIPPY"]))
        self.pipe = open(fifo, "w")

    def send(self, *lines):
        self.pipe.write("\n".join(lines) + "\n")
        self.pipe.flush()

    def text(self):
        try:
            with open(self.log, encoding="utf-8", errors="replace") as f:
                return f.read()
        except OSError:
            return ""

    def wait(self, what, timeout=60):
        end = time.time() + timeout
        while time.time() < end:
            if re.search(what, self.text(), re.M):
                return
            if self.proc.poll() is not None:
                break
            time.sleep(0.02)
        raise AssertionError("no %r; log ends:\n%s\n%s" % (
            what, self.text()[-3000:], "" if self.proc.poll() is None else self.proc.stdout.read()[-2000:]))

    def close(self):
        try:
            self.pipe.close()
        except BrokenPipeError:
            pass   # it stopped by itself: wait() has said so
        try:
            self.proc.wait(20)
        except subprocess.TimeoutExpired:
            self.proc.terminate()
            self.proc.wait(20)
        self.proc.stdout.close()

    def marks(self):
        out = {}
        for m in re.finditer(r"MARK (\S+) (e=-?\d.*)", self.text()):
            out.setdefault(m.group(1), dict(kv.split("=") for kv in m.group(2).split()))
        return out


class File:
    """A print file and where the filament must be at each mark."""

    def __init__(self):
        self.lines, self.want, self.e, self.n = list(START), {}, 0.0, 0

    def add(self, *lines):
        self.lines += lines

    def swap(self, t):
        self.add(t)
        self.e += SWAP[t]

    def mark(self, name=None):
        """The file's own moves so far are all paid back here."""
        self.n += 1
        name = name or "m%d" % self.n
        self.want[name] = self.e
        self.add("MARK N=%s" % name)
        return name

    def print_(self, mm=2.0):
        self.mark()
        self.add("G1 X%d Y100 E%.3f F3000" % (100 + self.n % 2 * 10, mm))
        self.e += mm


@unittest.skipUnless(all(os.environ.get(k) for k in ENV),
                     "needs %s (see the docstring)" % ", ".join(ENV))
class Klippy(unittest.TestCase):
    binary = None

    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def host(self, files, **kw):
        h = Host(self.tmp, files, self.binary, **kw)
        self.addCleanup(h.close)
        return h

    def run_file(self, f, setup=VALUES, **kw):
        f.add("MARK N=end")
        h = self.host({"p.gcode": f.lines}, **kw)
        h.send(*setup)
        h.send("SDCARD_PRINT_FILE FILENAME=p.gcode")
        h.wait("MARK end ")
        return h.marks()

    def check(self, f, marks):
        """Nothing missing and nothing extra at any extrusion."""
        for name, e in f.want.items():
            self.assertAlmostEqual(float(marks[name]["e"]), e, delta=0.001, msg="%s: %s" % (name, marks[name]))

    def orca_change(self, f, t, then):
        """OrcaSlicer's colour change with firmware retraction (GCode.cpp
        set_extruder): G10, the change G-code (T[next_extruder]), travel,
        G11. THEN: what the plugin sends, right after the swap."""
        f.add("G10 ; retract", "G1 Z10.4 F600")
        f.swap(t)
        f.add(*then)
        f.add("G1 X150 Y100 F9000", "G1 Z10 F600", "G11 ; unretract", "G92 E0")

    def test_the_trap(self):
        # SET_RETRACTION between the G10 and the G11: 0.7 mm short from there
        f = File()
        f.print_()
        self.orca_change(f, "T1", ["SET_RETRACTION RETRACT_LENGTH=0.35"])
        f.print_()
        m = self.run_file(f, setup=[])
        self.assertAlmostEqual(float(m["m1"]["e"]), 0)
        self.assertAlmostEqual(float(m["m2"]["e"]), f.want["m2"] - 0.7, delta=0.001)

    def test_change_between_g10_and_g11(self):
        f = File()
        f.add("_KILN_EDGE_APPLY CHANNEL=1 RESET=1")
        lengths = []
        for ch, t, length in ((1, "T1", .35), (2, "T1", 1.1), (3, "T2", .7), (2, "T2", 1.1),
                              (1, "T1", .35), (1, "T2", .35)):
            f.print_()
            self.orca_change(f, t, ["_KILN_EDGE_APPLY CHANNEL=%d" % ch])
            lengths.append((f.mark(), length))
            f.print_()
            # a travel: the next G10 pulls the new length, its G11 brings it
            f.add("G10", "MARK N=r%s" % len(lengths), "G1 X90 F9000", "G11")
        f.print_()
        m = self.run_file(f)
        self.check(f, m)
        for i, (name, length) in enumerate(lengths):
            self.assertAlmostEqual(float(m[name]["len"]), length)
            self.assertAlmostEqual(float(m["r%d" % (i + 1)]["e"]),
                                   float(m[name]["e"]) + 2 - length, delta=0.001)

    def test_change_without_retraction(self):
        # a slicer's own retraction (G1 E) or none around the T
        f = File()
        f.add("_KILN_EDGE_APPLY CHANNEL=1 RESET=1")
        for ch, own in ((2, 0), (1, 0.8), (3, 0.8), (1, 0)):
            f.print_()
            if own:
                f.add("G1 E-%.2f F2100" % own)
            f.swap("T1")
            f.add("_KILN_EDGE_APPLY CHANNEL=%d" % ch)
            if own:
                f.add("G1 E%.2f F2100" % own)
            f.print_()
        self.check(f, self.run_file(f))

    def test_command_lands_anywhere(self):
        # The Moonraker part's command may come a few lines later than the
        # swap: before each line of the change, in turn, the value changing
        # every time; with M82 and M83, and with a flow factor
        for mode in ("M83", "M82", "M221 S93"):
            f = File()
            f.add(mode)
            self.e_abs = mode == "M82"
            ch, factor = 1, 0.93 if "S93" in mode else 1.0
            block = ["G10", "G1 Z10.4 F600", "T2", "G1 X150 F9000", "G11", "G92 E0", "P", "G10",
                     "G10", "G11", "P", "G11"]
            for at in range(len(block)):
                for i, line in enumerate(block):
                    if i == at:
                        ch = 3 - ch
                        f.add("_KILN_EDGE_APPLY CHANNEL=%d" % ch)
                    if line == "T2":
                        f.swap("T2")
                        f.e -= SWAP["T2"] * (1 - factor)
                    elif line == "P":
                        f.mark()
                        f.add("G1 X100 E%d F3000" % (2 if self.e_abs else 1), "G92 E%d" % (1 if self.e_abs else 0))
                        f.e += (2 if self.e_abs and block[i - 1] == "G92 E0" else 1) * factor
                    else:
                        f.add(line)
            m = self.run_file(f, setup=["_KILN_EDGE_APPLY CHANNEL=1"] + VALUES)
            self.check(f, m)
            self.tearDown()
            self.setUp()

    def test_print_continues_as_it_was(self):
        # mode, speed and the file's E count are the file's after the command
        f = File()
        f.add("M82", "G92 E0", "G1 X120 E5 F2400", "G10", "MARK N=a", "_KILN_EDGE_APPLY CHANNEL=2",
              "MARK N=b", "G11", "G1 X100 E6", "_KILN_EDGE_APPLY CHANNEL=1", "MARK N=c")
        m = self.run_file(f)
        for n, ge in (("a", 5), ("b", 5), ("c", 6)):
            self.assertEqual(m[n]["abs"], "True")
            self.assertAlmostEqual(float(m[n]["speed"]), 2400)
            self.assertAlmostEqual(float(m[n]["ge"]), ge, delta=0.001)
        self.assertAlmostEqual(float(m["c"]["e"]), 6, delta=0.001)

    def test_never_pushed_out_while_retracted(self):
        # between the file's G10 and G11 the filament never goes past where
        # the print left it (no blob on the part)
        f = File()
        f.add("G1 X120 E5 F2400", "G10", "_KILN_EDGE_APPLY CHANNEL=2", "_KILN_EDGE_APPLY CHANNEL=1",
              "_KILN_EDGE_APPLY CHANNEL=3", "MARK N=a")
        m = self.run_file(f)
        self.assertAlmostEqual(float(m["a"]["e"]), 5 - 0.7, delta=0.001)

    def test_first_load(self):
        # the first slot loaded inside the print start, no G10 yet
        f = File()
        f.swap("T1")
        f.add("_KILN_EDGE_APPLY CHANNEL=1 RESET=1")
        f.add("G10", "G1 X50 F9000", "G11")
        f.print_()
        m = self.run_file(f)
        self.check(f, m)
        self.assertAlmostEqual(float(m["end"]["len"]), 0.35)

    def pause(self, f, n):
        """PAUSE in the file; side N then acts (a load, RESUME, a cancel)."""
        f.add("UPDATE_DELAYED_GCODE ID=side%d DURATION=0.2" % n, "PAUSE")

    def pause_file(self):
        f = File()
        f.add("_KILN_EDGE_APPLY CHANNEL=1 RESET=1")
        f.print_()
        f.add("G10")
        self.pause(f, 1)
        f.add("G1 X150 F9000", "G11")
        return f

    def test_refill_in_a_pause(self):
        # The toolhead sensor's runout pauses the print, retracted or not;
        # another slot is loaded, the print resumes (IFS_RUNOUT)
        f = self.pause_file()
        f.e += SWAP["T1"]
        f.print_()
        self.pause(f, 2)
        f.e += SWAP["T1"]
        f.print_()
        m = self.run_file(f, side=(
            ["MARK N=p1", "T1", "_KILN_EDGE_APPLY CHANNEL=2", "MARK N=p2", "RESUME"],
            ["T1", "_KILN_EDGE_APPLY CHANNEL=1", "RESUME"]))
        self.assertEqual(m["p1"]["state"], "paused")
        self.assertAlmostEqual(float(m["p2"]["len"]), 1.1)
        self.check(f, m)

    def test_pause_and_resume(self):
        f = self.pause_file()
        f.print_()
        # the Moonraker part's command at the resume (PA=0): nothing changed
        self.check(f, self.run_file(f, side=(
            ["_KILN_EDGE_APPLY CHANNEL=1 PA=0", "RESUME", "_KILN_EDGE_APPLY CHANNEL=1 PA=0"],)))

    def test_cancel_while_retracted(self):
        # Cancelled between a G10 and its G11, then another print with
        # another filament: the new print's own pairs all match
        f = self.pause_file()
        g = File()
        g.add("MARK N=start", "_KILN_EDGE_APPLY CHANNEL=2 RESET=1", "G10", "G1 X90 F9000", "G11")
        g.print_()
        g.add("G10", "G11")
        g.print_()
        h = self.host({"p.gcode": f.lines, "q.gcode": g.lines + ["MARK N=end2"]}, side=(
            ["CANCEL_PRINT", "MARK N=cancelled", "_KILN_EDGE_APPLY CHANNEL=2",
             "SDCARD_PRINT_FILE FILENAME=q.gcode"],))
        h.send(*VALUES)
        h.send("SDCARD_PRINT_FILE FILENAME=p.gcode")
        h.wait("MARK end2 ")
        text = h.text()
        marks = [dict(kv.split("=") for kv in x.split()) for x in
                 re.findall(r"MARK (?:start|m1|m2|end2) (e=-?\d.*)", text)]
        self.assertEqual(h.marks()["cancelled"]["state"], "cancelled")
        start, m1, m2 = [float(x["e"]) for x in marks[1:4]]
        self.assertAlmostEqual(m1 - start, 0, delta=0.001)
        self.assertAlmostEqual(m2 - start, 2, delta=0.001)
        self.assertAlmostEqual(float(marks[1]["len"]), 1.1)

    def test_a_value_set_by_hand_stays_for_the_print(self):
        f = File()
        f.add("_KILN_EDGE_APPLY CHANNEL=1 RESET=1")
        f.print_()
        # the screen sends all four values
        f.add("SET_RETRACTION RETRACT_LENGTH=0.9 RETRACT_SPEED=30 UNRETRACT_EXTRA_LENGTH=0 UNRETRACT_SPEED=30")
        self.orca_change(f, "T1", ["_KILN_EDGE_APPLY CHANNEL=2"])
        a = f.mark()
        f.print_()
        self.orca_change(f, "T1", ["_KILN_EDGE_APPLY CHANNEL=1"])
        b = f.mark()
        f.print_()
        f.add("_KILN_EDGE_APPLY CHANNEL=1 RESET=1")
        c = f.mark()
        m = self.run_file(f)
        self.check(f, m)
        for n in (a, b):
            self.assertAlmostEqual(float(m[n]["len"]), 0.9)
            self.assertEqual(m[n]["held"], "1")
        self.assertAlmostEqual(float(m[c]["len"]), 0.35)

    def test_switched_off(self):
        # off: nothing sent; switched off while its value is set: the
        # printer's own back, the filament where it was
        f = File()
        f.add("SET_RETRACTION RETRACT_LENGTH=0.5", "_KILN_EDGE_APPLY CHANNEL=1", "MARK N=a",
              VALUES[-1], "_KILN_EDGE_APPLY CHANNEL=1 RESET=1", "MARK N=b", "G10",
              VALUES[-1][:-1] + "0", "_KILN_EDGE_APPLY CHANNEL=1", "MARK N=c", "G11")
        f.print_()
        m = self.run_file(f, setup=VALUES[:-1])
        self.assertAlmostEqual(float(m["a"]["len"]), 0.5)
        self.assertEqual(float(m["a"]["last"]), -1)
        self.assertAlmostEqual(float(m["b"]["len"]), 0.35)
        self.assertAlmostEqual(float(m["c"]["len"]), 0.7)
        self.assertEqual(float(m["c"]["last"]), -1)
        self.check(f, m)

    def test_the_retraction_test_print(self):
        # Edge's own tower with the switch on, as the page starts it: all
        # plastic there, the slot's value back at the end
        from kiln_edge_lib import gcode
        text, lay = gcode.retraction(gcode.Job(1, "PLA", firmware_retraction=True), centre=0.35)
        f = File()
        f.lines = text.rstrip("\n").split("\n")
        want = sum(float(x) for x in re.findall(r"^G1 X\S+ Y\S+ E(\S+)", text, re.M))
        last = float(re.findall(r"^G1 E-(\S+)", text, re.M)[-1])
        n = f.lines.index("SET_RETRACTION RETRACT_LENGTH=0.350")
        f.lines.insert(n + 1, "MARK N=mid")
        done = sum(float(x) for ln in f.lines[:n] for x in re.findall(r"^G1 X\S+ Y\S+ E(\S+)", ln))
        h = self.host({"p.gcode": f.lines})
        h.send(*VALUES)
        h.send("SDCARD_PRINT_FILE FILENAME=p.gcode")
        h.wait("MARK end ")
        m = h.marks()
        self.assertAlmostEqual(float(m["mid"]["e"]), done, delta=0.05)
        self.assertAlmostEqual(float(m["mid"]["len"]), 0.35)
        self.assertAlmostEqual(float(m["end"]["e"]), want - last, delta=0.05)
        self.assertAlmostEqual(float(m["end"]["len"]), 0.35)
        self.assertEqual(m["end"]["held"], "0")

    def test_lengths_of_zero_and_extra(self):
        # a saved 0 (TPU), and an unretract_extra_length in local.cfg: each
        # file G11 brings the extra once, as without the plugin
        f = File()
        f.add("SET_GCODE_VARIABLE MACRO=_KILN_EDGE_APPLY VARIABLE=retract2 VALUE=0",
              "_KILN_EDGE_APPLY CHANNEL=1 RESET=1")
        for ch in (2, 1, 3):
            f.print_()
            self.orca_change(f, "T1", ["_KILN_EDGE_APPLY CHANNEL=%d" % ch])
            f.print_()
            f.add("G10", "G11")
        f.print_()
        self.check(f, self.run_file(f))
        self.tearDown()
        self.setUp()
        f = File()
        f.add("_KILN_EDGE_APPLY CHANNEL=1 RESET=1")
        for ch in (2, 1, 3):
            f.print_()
            self.orca_change(f, "T1", ["_KILN_EDGE_APPLY CHANNEL=%d" % ch])
            f.e += 0.1
            f.print_()
            f.add("_KILN_EDGE_APPLY CHANNEL=%d" % (ch % 3 + 1), "G10", "G11")
            f.e += 0.1
        f.print_()
        self.check(f, self.run_file(f, fr=FR + "unretract_extra_length: 0.1\n"))


HOST_ENV = ENV + ("KILN_HOST", "KILN_CONFIG_DUMP")


@unittest.skipUnless(all(os.environ.get(k) for k in HOST_ENV), "needs %s" % ", ".join(HOST_ENV))
class KilnHost(Klippy):
    """The same on kiln-host."""
    @property
    def binary(self):
        return os.environ["KILN_HOST"]


if __name__ == "__main__":
    unittest.main()
