"""Kiln OS's own printer configs on Klipper itself (klippy in its test
mode, no printer), for tests/test_onespool_klippy.py: the printer's whole
config as Kiln installs it (klipper/<printer>/ with what it includes) and
the plugin's plugin.cfg, Kiln's Klipper modules beside Klipper's own.

Needs (else skipped):
  KLIPPY, KLIPPY_PYTHON, KLIPPY_DICT   as tests/test_klippy.py
  KILN_TOOLS     <kiln-os>/tools (default: the kiln-os KLIPPY_DICT is in)
"""
import glob
import os
import shutil
import subprocess
import sys
import time

import kedge

# printer: (its folders in klipper/, its MCUs besides [mcu])
PRINTERS = {
    "neptune4max": (("neptune4max",), ("rpi",)),
    "ad5m": (("ad5m",), ("eboard",)),
    "flsunt1": (("flsun", "flsunt1"), ()),
    "flsunv400": (("flsun", "flsunv400"), ()),
}
# Hardware the test has no MCU data for, left out or put on other pins:
# the Neptune's two lights on the Linux board
PINS = (("rpi:gpiochip2/gpio2\n", "rpi:PA2\n"), ("rpi:gpiochip2/gpio15", "rpi:PA15"))
# nobody answers for the AD5M's load cell here: tares and probing go through
NO_LOAD_CELL = """

class NoLoadCell(AD5MWeight):
    def _handle_connect(self):
        self.fd = -1
    def _request(self, cmd, attempts=None, timeout=None):
        self.reply_value = 0
        self.reply = ("ok", "", 0)
        return ""
    def _probe_begin(self, hmove):
        pass
def load_config(config):
    return NoLoadCell(config)
"""
# Where the head really goes, the Z offset included, from EDGE_TRACE ON=1 to
# ON=0: the moves in X and Y (how far from 0, 0, and their range), the
# lowest Z of all moves and of those that push filament out
TRACE = """
class EdgeTrace:
    def __init__(self, config):
        self.printer = config.get_printer()
        self.seen = None
        self.printer.register_event_handler("klippy:connect", self.connect)
        self.printer.lookup_object("gcode").register_command("EDGE_TRACE", self.cmd)
    def connect(self):
        self.toolhead = self.printer.lookup_object("toolhead")
        self.move, self.toolhead.move = self.toolhead.move, self.traced
    def traced(self, pos, speed):
        old = self.toolhead.get_position()
        self.move(pos, speed)
        if self.seen is not None:
            xy = (pos[0], pos[1]) != (old[0], old[1])
            self.seen.append((pos[0], pos[1], pos[2], xy, xy and pos[3] > old[3], speed))
    def cmd(self, gcmd):
        if gcmd.get_int("ON"):
            self.seen = []
            return
        s, self.seen = self.seen, None
        xy = [m for m in s if m[3]]
        gcmd.respond_info("EDGE_TRACE radius=%.2f x=%.2f..%.2f y=%.2f..%.2f z=%.4f line_z=%.4f "
                          "speed=%.1f accel=%.0f" % (
            max((m[0] ** 2 + m[1] ** 2) ** .5 for m in xy), min(m[0] for m in xy),
            max(m[0] for m in xy), min(m[1] for m in xy), max(m[1] for m in xy),
            min(m[2] for m in s), min(m[2] for m in xy if m[4]), max(m[5] for m in s),
            self.toolhead.max_accel))
def load_config(config):
    return EdgeTrace(config)
"""
# the bed heat soak is waited for in real time; the probe finds no bed here
NO_SOAK = ("\n[gcode_macro PRINT_START]\nvariable_soak_per_degree: 0\n"
           "[gcode_macro _KILN_PROBE]\nvariable_enabled: False\n")


def kiln_dir():
    """kiln-os's klipper/ folder, or None."""
    for d in (os.path.join(os.environ.get("KILN_TOOLS") or "/none", "..", "klipper"),
              os.path.join(os.path.dirname(os.environ.get("KLIPPY_DICT") or "/none"), "..", "..")):
        if os.path.isfile(os.path.join(d, "flsun", "flsun.cfg")):
            return os.path.abspath(d)
    return None


def ready():
    return bool(os.environ.get("KLIPPY") and os.environ.get("KLIPPY_DICT") and kiln_dir())


def _copy_cfg(src, dst, swaps):
    with open(src, encoding="utf-8") as f:
        text = f.read()
    for a, b in swaps:
        text = text.replace(a, b)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    with open(dst, "w", encoding="utf-8") as f:
        f.write(text)


def install(tmp, printer, extra=""):
    """The printer's config folder and Klipper in tmp; the printer.cfg's
    path. extra: more config, as the owner's own lines at the end."""
    kiln = kiln_dir()
    folders, _ = PRINTERS[printer]
    share, home = os.path.join(tmp, "share"), os.path.join(tmp, "home")
    config = os.path.join(home, "printer_data", "config")
    os.makedirs(config)
    os.makedirs(os.path.join(home, "printer_data", "gcodes"))
    swaps = (("/usr/share/kiln/klipper", share), ("/home/klipper", home),
             ("~/printer_data", home + "/printer_data")) + PINS
    for d in folders:
        for root, _, files in os.walk(os.path.join(kiln, d)):
            for fn in files:
                if fn.endswith(".cfg"):
                    p = os.path.join(root, fn)
                    _copy_cfg(p, os.path.join(share, os.path.relpath(p, kiln)), swaps)
    for fn in ("kiln.cfg", "kiln-macros.cfg"):
        _copy_cfg(os.path.join(kiln, "common", fn), os.path.join(share, fn), swaps)
    # what the first boot puts in the config folder
    shutil.copy(os.path.join(share, printer, "printer.cfg"), config)
    if "flsun" in folders:
        shutil.copytree(os.path.join(share, "flsun", "macros"), os.path.join(config, "macros"))
        shutil.copy(os.path.join(share, "flsun", "defaults", "local.cfg"), config)
        with open(os.path.join(config, "variables.cfg"), "w", encoding="utf-8") as f:
            f.write("[Variables]\nzoffset = {'z': 0.04}\n")   # the owner's saved one
    if printer == "neptune4max":
        shutil.copy(os.path.join(share, printer, "probe-stock.cfg"),
                    os.path.join(config, "probe-active.cfg"))
    shutil.copy(os.path.join(kedge.PLUGIN, "plugin.cfg"),
                os.path.join(config, "plugins-active.cfg"))
    cfg = os.path.join(config, "printer.cfg")
    with open(cfg, encoding="utf-8") as f:
        text = f.read()
    head, mark, saved = text.partition("#*# <-")
    with open(cfg, "w", encoding="utf-8") as f:
        f.write(head + (NO_SOAK if "flsun" in folders else "") + "\n[edge_trace]\n" + extra + "\n" + mark + saved)
    klippy = os.path.join(tmp, "klipper", "klippy")
    shutil.copytree(os.environ["KLIPPY"], klippy, ignore=shutil.ignore_patterns("__pycache__"))
    for d in ("common",) + folders:
        src = os.path.join(kiln, d, "extras")
        if os.path.isdir(src):
            shutil.copytree(src, os.path.join(klippy, "extras"), dirs_exist_ok=True,
                            ignore=shutil.ignore_patterns("__pycache__"))
    with open(os.path.join(klippy, "extras", "edge_trace.py"), "w", encoding="utf-8") as f:
        f.write(TRACE)
    if printer == "ad5m":
        with open(os.path.join(klippy, "extras", "ad5m_weight.py"), "a", encoding="utf-8") as f:
            f.write(NO_LOAD_CELL)
    if "flsun" in folders:
        for fn in glob.glob(os.path.join(kiln, "..", "buildroot", "package", "kiln-flsun-mcu",
                                         "src", "klippy", "*.py")):
            shutil.copy(fn, os.path.join(klippy, "extras"))
    return cfg


def dicts(printer):
    """The MCU data: the AD5M's own; the AD5X's for the others."""
    d = os.environ["KLIPPY_DICT"]
    if printer == "ad5m":
        base = os.path.join(kiln_dir(), "mcu-dicts")
        with open(os.path.join(base, "FLASHED_AD5M"), encoding="utf-8") as f:
            base = os.path.join(base, "ad5m", f.read().strip())
        return os.path.join(base, "mainboard.dict"), {"eboard": os.path.join(base, "eboard.dict")}
    return d, {m: d for m in PRINTERS[printer][1]}


def run(tmp, printer, cfg, setup, gcode, timeout=200):
    """(exit code, Klipper's output and log): the setup lines from the
    console, then gcode printed as a file from the virtual SD card."""
    fifo, log = os.path.join(tmp, "console"), os.path.join(tmp, "klippy.log")
    out = os.path.join(tmp, "klippy.out")
    for p in (fifo, log):
        if os.path.exists(p):
            os.remove(p)
    with open(os.path.join(tmp, "home", "printer_data", "gcodes", "test.gcode"), "w",
              encoding="utf-8") as f:
        f.write(gcode)
    os.mkfifo(fifo)
    main, more = dicts(printer)
    args = ["-d", main]
    for m, d in more.items():
        args += ["-d", "%s=%s" % (m, d)]
    with open(out, "w", encoding="utf-8") as o:
        proc = subprocess.Popen(
            [os.environ.get("KLIPPY_PYTHON") or sys.executable,
             os.path.join(tmp, "klipper", "klippy", "klippy.py"), cfg, "-i", fifo,
             "-o", os.path.join(tmp, "out.serial"), "-l", log] + args,
            stdout=o, stderr=subprocess.STDOUT)
    end = time.time() + timeout
    try:
        with open(fifo, "w", encoding="utf-8") as console:
            console.write(setup + "SDCARD_PRINT_FILE FILENAME=test.gcode\n")
            console.flush()
            while proc.poll() is None and time.time() < end and \
                    "Exiting SD card print" not in _read(log):
                time.sleep(0.1)
        proc.wait(30)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
    return proc.returncode, _read(out) + _read(log)


def _read(path):
    if not os.path.exists(path):
        return ""
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.read()
