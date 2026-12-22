# kiln-edge: what each kind of filament is tuned for, and the ranges each
# test sweeps. README.md has the same tables in words.
#
# Families: the material types Kiln OS's IFS slots carry (printer.
# ifs_materials type: PLA, PETG, ABS, ...; free text from a slicer or the
# setup wizard) sorted into groups that tune alike.
#
# This file may be distributed under the terms of the GNU GPLv3 license.

import re

TESTS = ("first_layer", "temperature", "pressure_advance", "flow", "retraction",
         "max_flow")

# Tests whose result belongs to the printer, not to a filament: saved on
# their own (the Z offset), never in a filament's record.
PRINTER_TESTS = ("first_layer",)

TEST_TITLES = {
    "first_layer": "First layer (Z offset)",
    "temperature": "Temperature",
    "pressure_advance": "Pressure advance",
    "flow": "Flow",
    "retraction": "Retraction",
    "max_flow": "Max volumetric speed",
}

# The order a full tuning runs in: the first layer first (the pressure
# advance lines and the tiles are one layer: a nozzle too far or too close
# spoils them), then temperature (every other test prints at the chosen
# one), max volumetric speed last. Express never has the first layer: it
# is the printer's, tuned once, not per filament.
FULL = TESTS

# Per family:
#   title       shown on the page
#   express     the tests the quick tuning runs, in order
#   temp        (default nozzle °C when the slot names none, sweep low, high)
#   bed         bed °C when the slot names none
#   fan         part fan 0-255 after the first layer
#   pa          (start, end, step) for the pressure advance lines
#   pa_speed    (slow, fast) mm/s of the pressure advance lines
#   retract     (start, end, step) mm; retract_speed mm/s
#   max_flow    (start, end, step) mm³/s
#   note        a line for the page (enclosure, drying, ...)
FAMILIES = {
    "PLA": dict(
        title="PLA", express=("pressure_advance", "flow"),
        temp=(210, 190, 230), bed=60, fan=255,
        pa=(0.0, 0.08, 0.005), pa_speed=(20, 120),
        retract=(0.2, 2.0, 0.2), retract_speed=35,
        max_flow=(8, 30, 2), note=""),
    "SPECIAL_PLA": dict(
        title="Silk, matte or specialty PLA",
        express=("temperature", "pressure_advance", "flow"),
        temp=(215, 195, 235), bed=60, fan=255,
        pa=(0.0, 0.08, 0.005), pa_speed=(20, 100),
        retract=(0.2, 2.0, 0.2), retract_speed=35,
        max_flow=(6, 22, 2),
        note="Silk and matte PLA change a lot with temperature: the "
             "temperature test comes first."),
    "PETG": dict(
        title="PETG", express=("pressure_advance", "flow", "retraction"),
        temp=(240, 220, 260), bed=80, fan=128,
        pa=(0.0, 0.12, 0.005), pa_speed=(20, 100),
        retract=(0.4, 2.4, 0.2), retract_speed=35,
        max_flow=(6, 24, 2),
        note="PETG strings easily: the retraction test is part of the "
             "quick tuning."),
    "ABS": dict(
        title="ABS, ASA or PC", express=("pressure_advance", "flow"),
        temp=(250, 230, 270), bed=100, fan=40,
        pa=(0.0, 0.08, 0.005), pa_speed=(20, 100),
        retract=(0.2, 2.0, 0.2), retract_speed=35,
        max_flow=(8, 26, 2),
        note="ABS, ASA and PC shrink as they cool: close the door or use "
             "an enclosure, and let the bed heat up fully, or the tests "
             "can lift and warp."),
    "TPU": dict(
        title="TPU or other flexible",
        express=("max_flow", "flow", "retraction"),
        temp=(225, 200, 240), bed=50, fan=200,
        pa=(0.0, 0.1, 0.005), pa_speed=(10, 30),
        retract=(0.0, 1.2, 0.2), retract_speed=20,
        max_flow=(2, 12, 1),
        note="Flexible filament jams when pushed fast: the quick tuning "
             "finds its melt limit first, and every test prints slowly."),
    "OTHER": dict(
        title="Nylon, carbon fibre or other", express=("pressure_advance", "flow"),
        temp=(250, 230, 270), bed=80, fan=60,
        pa=(0.0, 0.1, 0.005), pa_speed=(20, 80),
        retract=(0.4, 2.4, 0.2), retract_speed=35,
        max_flow=(6, 20, 2),
        note="Nylon and most fibre-filled filaments take in moisture: dry "
             "the spool first, or the tests show the water, not the "
             "settings. Carbon or glass fibre wears a brass nozzle: use a "
             "hardened one."),
}

# Overrides by exact type (still in the family above)
TYPE_TEMPS = {
    "ASA": (255, 235, 275), "PC": (270, 250, 290), "PA": (260, 240, 280),
    "NYLON": (260, 240, 280), "PA-CF": (270, 250, 290),
    "PETG-CF": (245, 225, 265), "PLA-CF": (215, 195, 235),
}
TYPE_BEDS = {"PC": 105, "ASA": 100}

# Flow tiles: the extrusion multiplier sweep, coarse and the fine pass
# around a pick (percent).
FLOW_COARSE = (90.0, 110.0, 2.5)
FLOW_FINE_SPAN = 2.0
FLOW_FINE_STEP = 0.5

# Retraction towers: the finer pass around a pick (mm); the family's own
# sweep above is the coarse one.
RETRACT_FINE_SPAN = 0.2
RETRACT_FINE_STEP = 0.05

TEMP_STEP = 5


def family(material_type):
    """The family a material type belongs to (PLA if nothing fits better:
    the safest temperatures)."""
    t = re.sub(r"[^A-Z0-9+]+", " ", str(material_type or "").upper()).strip()
    words = t.split()
    if not t:
        return "PLA"
    if any(w in ("TPU", "TPE", "FLEX", "FLEXIBLE", "TPC") or w.startswith("TPU")
           for w in words):
        return "TPU"
    if t.startswith("PETG") or "PET" in words or "PCTG" in words:
        return "PETG"
    if any(w in ("ABS", "ASA", "PC", "HIPS") or w.startswith(("ABS", "ASA"))
           for w in words) or t.startswith("PC "):
        return "ABS"
    if t.startswith("PLA") or "PLA" in words or t.startswith("PLA+"):
        if any(w in ("SILK", "MATTE", "MARBLE", "WOOD", "GLOW", "GALAXY",
                     "SPARKLE", "METAL", "CF", "SILKPLA") for w in words) or \
                "SILK" in t or "MATTE" in t or "-CF" in str(material_type).upper():
            return "SPECIAL_PLA"
        return "PLA"
    if "SILK" in words or "MATTE" in words:
        return "SPECIAL_PLA"
    return "OTHER"


def exact_type(material_type):
    return re.sub(r"\s+", "", str(material_type or "").upper())


def profile(material_type):
    """The family's values with the exact type's own temperatures."""
    fam = family(material_type)
    p = dict(FAMILIES[fam])
    p["family"] = fam
    t = exact_type(material_type)
    if t in TYPE_TEMPS:
        p["temp"] = TYPE_TEMPS[t]
    if t in TYPE_BEDS:
        p["bed"] = TYPE_BEDS[t]
    return p


def steps(start, end, step):
    """start..end inclusive, rounded so 0.005 steps stay exact."""
    out = []
    n = int(round((end - start) / step))
    for i in range(n + 1):
        out.append(round(start + i * step, 6))
    return out


def plan(material_type, mode):
    """The tests a tuning runs: 'express' (the family's own) or 'full'."""
    if mode == "full":
        return list(FULL)
    if mode == "express":
        return list(profile(material_type)["express"])
    raise ValueError("mode is express or full")


def temp_range(material_type, max_temp=300.0, centre=None):
    """The temperature tower's bands, hottest first: the family's sweep,
    moved to centre on the slot's own temperature when it names one, kept
    10 °C under the hot end's max_temp."""
    lo, hi = profile(material_type)["temp"][1:]
    if centre:
        half = (hi - lo) / 2.0
        lo, hi = centre - half, centre + half
        lo = TEMP_STEP * round(lo / TEMP_STEP)
        hi = TEMP_STEP * round(hi / TEMP_STEP)
    hi = min(hi, max_temp - 10)
    lo = max(lo, 170)
    return list(reversed(steps(lo, hi, TEMP_STEP)))
