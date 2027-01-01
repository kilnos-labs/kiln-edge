# kiln-edge: the page's API as plain functions. The Moonraker component
# (moonraker/components/kiln_edge.py) calls these with the printer's status
# (Klipper objects, as Moonraker's objects/query returns them) and the
# saved records; it does the database, file and G-code work itself.
#
# This file may be distributed under the terms of the GNU GPLv3 license.

import re

from . import VERSION, gcode, materials, store

# Happy Hare's printer.mmu fields the plugin reads (gates 0-3 are the IFS's
# slots 1-4; filament "Loaded": a strand in the nozzle from gate `gate`)
MMU_FIELDS = ["gate", "filament", "action", "num_gates", "gate_status",
              "gate_material", "gate_color", "gate_temperature", "gate_vendor",
              "gate_filament_name", "gate_spool_id"]

STATUS_OBJECTS = {
    "ifs": ["channel", "inserted", "colors", "busy", "connected", "tool_map",
            "loaded_channels", "loaded_source", "tune"],
    # with the IFS: is there filament in the toolhead
    "filament_switch_sensor toolhead": ["enabled", "filament_detected"],
    "ifs_materials": None,
    # Happy Hare driving the IFS instead of Kiln's [ifs] (its own status;
    # printer.ifs and printer.ifs_materials are not there then)
    "mmu": MMU_FIELDS,
    "ad5x_nozzle": ["size"],
    "print_stats": ["state", "filename", "message"],
    "extruder": ["pressure_advance", "temperature", "target"],
    "ad5x_plugins": ["enabled", "api_version", "host"],
    "gcode_macro _KILN_EDGE_APPLY": None,
    # G10/G11's length now, and whether it was set by hand in this print
    "firmware_retraction": ["retract_length"],
    "gcode_macro _KILN_EDGE_RETRACT": ["last", "held"],
    # the Z offset (first layer test): Kiln's saved one, its fallback, the
    # range Kiln's SET_GCODE_OFFSET accepts, the drift a print start added
    "save_variables": ["variables"],
    "gcode_macro _AD5X_UNIT": ["z_offset"],
    "gcode_macro SET_GCODE_OFFSET": ["min_z", "max_z"],
    "gcode_macro _CHECK_Z_APPLY": ["drift"],
    "ad5x_setup": ["state", "step"],
    # the same three on a printer that isn't the AD5X (ALIASES)
    "kiln_nozzle": ["size"],
    "kiln_plugins": ["enabled", "api_version", "host"],
    "kiln_setup": ["state", "step"],
}
ALIASES = {"ad5x_nozzle": "kiln_nozzle", "ad5x_plugins": "kiln_plugins",
           "ad5x_setup": "kiln_setup"}

GCODE_DIR = "kiln-edge"
MIN_API = (1, 14)


class ServiceError(ValueError):
    """code: the HTTP status the API answers with (409: the printer is
    busy, try again later)."""

    def __init__(self, msg, code=400):
        super().__init__(msg)
        self.code = code


def parse_api(v):
    try:
        major, minor = str(v).strip().strip('"').split(".")[:2]
        return int(major), int(minor)
    except (TypeError, ValueError):
        return None


def present(status):
    """The status without the objects the printer doesn't have: Klipper
    answers for those too, with every asked field None. Kiln's own names on
    other printers are put under the AD5X's."""
    out = {k: v for k, v in (status or {}).items()
           if not isinstance(v, dict) or any(x is not None for x in v.values())}
    for name, other in ALIASES.items():
        if name not in out and other in out:
            out[name] = out[other]
    return out


# ---------- a printer with one filament and no changer ----------

# What a PRINT_START may call its temperatures, Kiln's own names first
START_BED = ("BED", "BED_TEMP", "BED_TEMPERATURE")
START_NOZZLE = ("EXTRUDER", "EXTRUDER_TEMP", "EXTRUDER_TEMPERATURE", "HOTEND", "NOZZLE")
TEXT_MAX = 60


def start_names(cfg):
    """The names the printer's own PRINT_START reads the bed's and the
    nozzle's temperature from (params.BED, p['BED_TEMP'], ...); None when it
    has no PRINT_START that takes both."""
    text = str(((cfg or {}).get("gcode_macro print_start") or {}).get("gcode") or "")

    def first(names):
        return next((n for n in names if re.search(
            r"(?:\.|\[\s*['\"])%s\b" % n, text)), None)
    bed, noz = first(START_BED), first(START_NOZZLE)
    return (bed, noz) if bed and noz else None


def add_single(status, cfg, filament):
    """The status with "single", the filament the user picked, on a printer
    with one hotend and no changer; with "refused", why, when a test can't
    be started there. As it is with the IFS or Happy Hare, or when Klipper
    doesn't answer. filament: the saved record (clean_filament)."""
    cfg = cfg or {}
    if engine(status) or not status.get("extruder"):
        return status
    if any(cfg.get(k) is not None for k in ("extruder1", "kiln_tools", "toolchanger")):
        why = ("This printer has several tools. Kiln Edge can't tune those yet: it works "
               "with one hotend, or with the AD5X's IFS.")
    elif not start_names(cfg):
        why = ("Kiln Edge starts its tests with the printer's PRINT_START, and there is none "
               "here that takes the bed and nozzle temperature (BED= or BED_TEMP=, EXTRUDER= "
               "or EXTRUDER_TEMP=).")
    else:
        return dict(status, single=filament or {})
    return dict(status, refused=why)


def clean_filament(body):
    """The filament the user picked, as it is saved: {material, vendor,
    name, color, filament_id, spool_id, temp, bed_temp}. The names end up in
    G-code comments: one line, no control characters."""
    def text(k):
        return re.sub(r"[\s\x00-\x1f;]+", " ", str(body.get(k) or "")).strip()[:TEXT_MAX]

    def degrees(k, lo, hi, what):
        if body.get(k) in (None, "", 0):
            return 0
        v = _finite(body[k])
        if v is None or not lo <= v <= hi:
            raise ServiceError("The %s temperature must be %d to %d °C, or empty" % (what, lo, hi))
        return int(round(v))
    out = {k: text(k) for k in ("material", "vendor", "name", "filament_id", "spool_id")}
    if not out["material"]:
        raise ServiceError("Name the material first, for example PLA or PETG")
    out["color"] = re.sub(r"[^0-9A-Fa-f]", "", str(body.get("color") or ""))[:6]
    out["temp"] = degrees("temp", *store.LIMITS["temp"], "nozzle")
    out["bed_temp"] = degrees("bed_temp", 20, 150, "bed")
    return out


def spool_filament(spool):
    """clean_filament() of Spoolman's record of a spool; {} when the
    filament names no material."""
    fil = spool.get("filament") or {}
    if not str(fil.get("material") or "").strip():
        return {}
    temp = _num(fil.get("settings_extruder_temp"), int)
    bed = _num(fil.get("settings_bed_temp"), int)
    lo, hi = store.LIMITS["temp"]
    return clean_filament({
        "material": fil["material"], "vendor": (fil.get("vendor") or {}).get("name"),
        "name": fil.get("name"), "color": fil.get("color_hex"),
        "filament_id": fil.get("id"), "spool_id": spool.get("id"),
        "temp": temp if lo <= temp <= hi else 0, "bed_temp": bed if 20 <= bed <= 150 else 0})


def tests_for(status):
    """The tests this printer can do. The first layer test needs Kiln's
    saved Z offset and the SET_GCODE_OFFSET that saves it and that
    PRINT_END puts back; a printer without them has no such test."""
    if engine(status) == "one" and (
            saved_z(status)[0] is None or
            (status.get("gcode_macro SET_GCODE_OFFSET") or {}).get("min_z") is None):
        return [t for t in materials.TESTS if t != "first_layer"]
    return list(materials.TESTS)


def engine(status):
    """Which plugin drives the IFS: "ifs" (Kiln's [ifs] module, also with
    the afc plugin, which loads through it), "mmu" (Happy Hare, owns_ifs);
    "one": no changer, one filament (add_single); "" (none of them)."""
    status = status or {}
    if status.get("ifs") is not None:
        return "ifs"
    if status.get("mmu") is not None:
        return "mmu"
    if status.get("single") is not None:
        return "one"
    return ""


def loaded_slot(status):
    """The slot in the nozzle; 0 none or not known. Kiln Edge tunes slots
    1-4; 5 and up (a splitter) only get the printer's own values. Without
    a changer the picked filament is slot 1."""
    eng = engine(status)
    if eng == "ifs":
        return _num(status["ifs"].get("channel"), int)
    if eng == "mmu":
        mmu = status["mmu"]
        gate = _num(mmu.get("gate", -1), int) if mmu.get("gate") is not None else -1
        if mmu.get("filament") == "Loaded" and gate >= 0:
            return gate + 1
    if eng == "one" and status["single"].get("material"):
        return 1
    return 0


def ifs_busy(status):
    """A load, unload or swap is running."""
    eng = engine(status)
    if eng == "ifs":
        return bool(status["ifs"].get("busy"))
    if eng == "mmu":
        return str(status["mmu"].get("action") or "Idle") != "Idle"
    return False


def at_ifs(status, n):
    """Filament of slot n at the IFS: True, False, or None when not known
    (no answer from the IFS, Happy Hare's gate status unknown)."""
    eng = engine(status)
    if eng == "ifs":
        there = status["ifs"].get("loaded_channels")
        if there is None or status["ifs"].get("connected") is False:
            return None
        return n in there
    if eng == "mmu":
        gates = status["mmu"].get("gate_status") or []
        known = _num(gates[n - 1], int) if n - 1 < len(gates) else -1
        return None if known < 0 else known > 0
    return None


def head_empty(status):
    """The toolhead sensor is on and sees no filament."""
    head = status.get("filament_switch_sensor toolhead") or {}
    return bool(head.get("enabled")) and head.get("filament_detected") is False


def on_strand(status, n):
    """Slot n's spool has run out (its end is past the IFS), the rest of
    its filament is still in the toolhead."""
    return loaded_slot(status) == n and at_ifs(status, n) is False and not head_empty(status)


NOZZLE_MM = 50.0   # from the toolhead sensor down to the nozzle, about


def strand_max(status, cfg, n):
    """The most (mm) that can be left of a strand whose end has passed the
    IFS: the slot's way to the toolhead (measured by the IFS tuning, else
    [ifs] load_length, its upper limit). None: not known."""
    ifs = status.get("ifs")
    if ifs is None:
        return None
    way = _finite(((ifs.get("tune") or {}).get("load_dist") or {}).get(str(n))) or \
        _finite(((cfg or {}).get("ifs") or {}).get("load_length"))
    return way + NOZZLE_MM if way else None


def _metres(mm):
    return "%.2f m" % (mm / 1000.0) if mm < 1000 else "%.1f m" % (mm / 1000.0)


def filament_check(status, cfg, n, need):
    """(block, warning) for a test of slot n that needs need mm: block says
    why it would stop, "" if it can start; warning what the user should
    know first."""
    loaded = loaded_slot(status) == n
    if at_ifs(status, n) is not False:
        return "", ""
    if not loaded:
        if engine(status) == "mmu":
            return "", ""     # Happy Hare looks for itself when it loads
        return "Slot %d is empty at the IFS. Put a spool in first." % n, ""
    if head_empty(status):
        return ("Slot %d has run out: there is no filament at the IFS and none in the "
                "toolhead. Put a spool in first." % n), ""
    if engine(status) == "ifs" and status["ifs"].get("loaded_source") == "adopted":
        return ("Slot %d is empty at the IFS, and the printer only guesses that the filament "
                "in the toolhead is from it. Put a spool in first." % n), ""
    what = ("The spool of slot %d has run out: its end is past the IFS, and only the rest "
            "is still in the toolhead" % n)
    most = strand_max(status, cfg, n)
    if most is not None and need > most:
        return ("%s, %s at most. This test needs about %s. Put a new spool in first."
                % (what, _metres(most), _metres(need))), ""
    return "", ("%s%s. This test needs about %s and prints with that rest. If it ends before the "
                "test does, the printer pauses or goes on with another slot (auto-refill), and "
                "the test doesn't count. A new spool is safer."
                % (what, ", %s at most, less if you have printed since" % _metres(most)
                   if most is not None else "", _metres(need)))


def load_first(status, n, temp):
    """The command that loads slot n before a test starts, or None when it
    is loaded already. Run outside a print, the IFS swap flushes the old
    filament in the purge box whatever the purge mode (nopoop's
    use_trash_on_print 0 or 2 only skips that in a print), so the test
    lines start in the slot's own filament; the user's purge mode is left
    as it is. With Happy Hare, its tool change to the slot's gate (GATE=:
    the gate itself, whatever its tool map says); it heats and homes as
    it needs (the plugin's _MMU_AUTO_HOME)."""
    if loaded_slot(status) == n:
        return None
    if engine(status) == "mmu":
        return "M104 S%d\nMMU_CHANGE_TOOL GATE=%d" % (int(temp), n - 1)
    return "IFS_SWAP CHANNEL=%d TEMP=%d HOME=1" % (n, int(temp))


def is_printing(status):
    return (status.get("print_stats") or {}).get("state") in ("printing", "paused")


def is_test_print(status):
    """A Kiln Edge test print is running or paused."""
    ps = status.get("print_stats") or {}
    return is_printing(status) and str(ps.get("filename") or "").startswith(GCODE_DIR + "/")


def nozzle(status, cfg=None):
    n = (status.get("ad5x_nozzle") or {}).get("size")
    if not n:
        n = ((cfg or {}).get("extruder") or {}).get("nozzle_diameter")
    try:
        return float(n) if n else 0.4
    except (TypeError, ValueError):
        return 0.4


def _num(v, cast=float):
    try:
        return cast(v)
    except (TypeError, ValueError):
        return 0


def _pair(v):
    """A config value of two numbers, as Klipper reports it; None if not."""
    if isinstance(v, str):
        v = v.split(",")
    try:
        x, y = (float(i) for i in v)
        return x, y
    except (TypeError, ValueError):
        return None


MESH_HALF = 90.0    # mm: a smaller mesh is somebody's choice, not the bed


def bed_centre(cfg):
    """The middle of the printer's bed (X, Y): of its bed mesh, when that
    covers the bed; else 0, 0 on a printer that counts from the middle
    (a delta, the Adventurer 5M), and the AD5X's 110, 110."""
    cfg = cfg or {}
    mesh = cfg.get("bed_mesh") or {}
    if _num(mesh.get("mesh_radius"), float) >= MESH_HALF:
        return _pair(mesh.get("mesh_origin")) or (0.0, 0.0)
    lo, hi = _pair(mesh.get("mesh_min")), _pair(mesh.get("mesh_max"))
    if lo and hi and min(hi[0] - lo[0], hi[1] - lo[1]) >= 2 * MESH_HALF:
        return (lo[0] + hi[0]) / 2.0, (lo[1] + hi[1]) / 2.0
    kin = str((cfg.get("printer") or {}).get("kinematics") or "")
    x = cfg.get("stepper_x") or {}
    if "delta" in kin or _num(x.get("position_min"), float) < -MESH_HALF:
        return 0.0, 0.0
    return gcode.BED / 2, gcode.BED / 2


MESH_EDGE = 5.0     # mm past the bed mesh still count as bed (as Taglet)


def bed_radius(cfg):
    """The radius of a delta's round bed: its print_radius, and no more than
    MESH_EDGE past the mesh; 0 when the bed isn't round."""
    pr = (cfg or {}).get("printer") or {}
    if "delta" not in str(pr.get("kinematics") or ""):
        return 0.0
    r = _num(pr.get("print_radius"), float) or _num(pr.get("delta_radius"), float)
    mesh = _num(((cfg or {}).get("bed_mesh") or {}).get("mesh_radius"), float)
    return min(r, mesh + MESH_EDGE) if r and mesh >= MESH_HALF else r


def slots(status):
    """The four slots as the page and the store use them:
    {1: {n, material, color, temp, bed_temp, vendor, name, filament_id,
    spool_id, inserted, loaded}}."""
    if engine(status) == "mmu":
        return _mmu_slots(status)
    if engine(status) == "one":
        f = status["single"]
        return {1: dict({"n": 1, "inserted": True, "loaded": loaded_slot(status) == 1},
                        **{k: f.get(k) or "" for k in ("material", "color", "vendor", "name",
                                                       "filament_id", "spool_id")},
                        **{k: _num(f.get(k), int) for k in ("temp", "bed_temp")})}
    mats = ((status.get("ifs_materials") or {}).get("slots") or {})
    ifs = status.get("ifs") or {}
    inserted = ifs.get("inserted") or [0, 0, 0, 0]
    colors = ifs.get("colors") or ["", "", "", ""]
    loaded = _num(ifs.get("channel"), int)
    out = {}
    for n in (1, 2, 3, 4):
        m = mats.get(str(n)) or mats.get(n) or {}
        colour = str(m.get("color") or (colors[n - 1] if n - 1 < len(colors) else "") or "")
        out[n] = {
            "n": n,
            "material": str(m.get("type") or m.get("material") or ""),
            "color": colour.lstrip("#"),
            "temp": _num(m.get("temp"), int),
            "bed_temp": _num(m.get("bed_temp"), int),
            "vendor": str(m.get("vendor") or ""),
            "name": str(m.get("name") or ""),
            "filament_id": str(m.get("filament_id") or ""),
            "spool_id": str(m.get("spool_id") or ""),
            "inserted": bool(inserted[n - 1]) if n - 1 < len(inserted) else False,
            "loaded": loaded == n,
        }
    return out


def _mmu_slots(status):
    """slots() from Happy Hare's gate map (printer.mmu): gates 0-3 are slots
    1-4. Happy Hare has no Spoolman filament id per gate (only the spool
    id), so a record is found by vendor and name, else by type; no bed
    temperature either (0: the family's)."""
    mmu = status.get("mmu") or {}
    loaded = loaded_slot(status)

    def at(key, i, default=None):
        v = mmu.get(key)
        return v[i] if isinstance(v, (list, tuple)) and i < len(v) else default

    out = {}
    for n in (1, 2, 3, 4):
        i = n - 1
        spool = _num(at("gate_spool_id", i, -1), int)
        out[n] = {
            "n": n,
            "material": str(at("gate_material", i, "") or ""),
            "color": str(at("gate_color", i, "") or "").lstrip("#"),
            "temp": _num(at("gate_temperature", i, 0), int),
            "bed_temp": 0,
            "vendor": str(at("gate_vendor", i, "") or ""),
            "name": str(at("gate_filament_name", i, "") or ""),
            "filament_id": "",
            "spool_id": str(spool) if spool > 0 else "",
            # gate_status: -1 not known, 0 empty, 1 / 2 filament there
            "inserted": _num(at("gate_status", i, -1), int) > 0,
            "loaded": loaded == n,
        }
    return out


# ---------- the Z offset (first layer test) ----------

Z_LIMITS = (-1.0, 1.0)   # Kiln's SET_GCODE_OFFSET min_z/max_z defaults
Z_PICK_MAX = 0.2         # a pick further off than this isn't from the test
Z_HISTORY = 10


def _finite(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f - f == 0 else None


def saved_z(status):
    """(z, source): Kiln's saved Z offset (save_variables zoffset.z), else
    unit.cfg's z_offset it starts from; (None, None) when neither is
    readable (not Kiln OS, or Klipper not ready)."""
    zo = ((status.get("save_variables") or {}).get("variables") or {}).get("zoffset")
    z = _finite(zo.get("z")) if isinstance(zo, dict) else None
    if z is not None:
        return z, "saved"
    z = _finite((status.get("gcode_macro _AD5X_UNIT") or {}).get("z_offset"))
    if z is not None:
        return z, "unit.cfg"
    return None, None


def z_limits(status):
    m = status.get("gcode_macro SET_GCODE_OFFSET") or {}
    lo, hi = _finite(m.get("min_z")), _finite(m.get("max_z"))
    return (Z_LIMITS[0] if lo is None else lo, Z_LIMITS[1] if hi is None else hi)


def zoffset_state(status, record=None):
    z, src = saved_z(status)
    lo, hi = z_limits(status)
    return {"saved": z, "source": src, "min": lo, "max": hi,
            "last": (record or {}).get("last")}


def zoffset_save(status, body, nozzle_mm, record=None, now=None):
    """The first layer test's pick saved as the printer's Z offset:
    (gcode, new_z, record). body: {delta, tile?, layer_height?}. The new
    offset is the saved one plus the picked tile's delta; only while the
    printer is idle (Kiln's SET_GCODE_OFFSET saves a Z= then; in a print
    it would not), and only inside SET_GCODE_OFFSET's range (+-1 mm unless
    local.cfg changes it). The Z= sent includes _CHECK_Z_APPLY's drift
    (0 after PRINT_END), since Kiln saves the value without it."""
    ps = (status.get("print_stats") or {}).get("state")
    if is_printing(status):
        raise ServiceError("A print is running: save the Z offset when it has finished", 409)
    if ps not in ("standby", "complete", "cancelled", "error"):
        raise ServiceError("The printer is not ready (%s): save the Z offset when it is idle" % ps, 409)
    if ifs_busy(status):
        raise ServiceError("The IFS is busy: wait for it to finish", 409)
    wiz = status.get("ad5x_setup") or {}
    if wiz.get("state") in ("running", "waiting_user"):
        raise ServiceError("The setup wizard is running: finish it first", 409)
    delta = _finite(body.get("delta"))
    if delta is None:
        raise ServiceError("delta must be a number (mm)")
    if abs(delta) > Z_PICK_MAX:
        raise ServiceError("%+.3f mm is more than the test tries (+-%.1f mm)" % (delta, Z_PICK_MAX))
    base, src = saved_z(status)
    if base is None:
        raise ServiceError("The printer's saved Z offset can't be read (Kiln OS 1.14 needed)")
    new = round(base + delta, 4)
    lo, hi = z_limits(status)
    if not lo <= new <= hi:
        raise ServiceError("%.3f mm %+.3f mm = %.3f mm is outside the %.2f to %.2f mm the "
                           "printer takes: the print start finds the bed with the probe, "
                           "the offset is only a small correction" % (base, delta, new, lo, hi))
    drift = _finite((status.get("gcode_macro _CHECK_Z_APPLY") or {}).get("drift")) or 0.0
    script = "SET_GCODE_OFFSET Z=%.4f" % (new + drift)
    tile = body.get("tile")
    entry = {"z": new, "before": round(base, 4), "before_source": src,
             "delta": round(delta, 4), "tile": int(tile) if isinstance(tile, int) else None,
             "nozzle": nozzle_mm, "layer_height": _finite(body.get("layer_height")),
             "updated": store.stamp(now), "by": "kiln-edge %s" % VERSION}
    rec = dict(record or {})
    hist = [entry] + list(rec.get("history") or [])
    rec["last"] = entry
    rec["history"] = hist[:Z_HISTORY]
    return script, new, rec


def default_pa(cfg):
    try:
        return float(((cfg or {}).get("extruder") or {}).get("pressure_advance", 0.0))
    except (TypeError, ValueError):
        return 0.0


def retraction_state(status, cfg, on):
    """The page's Retraction card. available: Klipper has
    [firmware_retraction] (G10/G11); live and configured: mm; by_hand: set
    by someone else in this print, kept until the next one."""
    live = _finite((status.get("firmware_retraction") or {}).get("retract_length"))
    fr = (cfg or {}).get("firmware_retraction") or {}
    held = (status.get("gcode_macro _KILN_EDGE_RETRACT") or {}).get("held")
    return {"available": live is not None, "on": bool(on) and live is not None, "live": live,
            "configured": _finite(fr.get("retract_length", 0.0)) if fr else None,
            "speed": _finite(fr.get("retract_speed")),
            "by_hand": bool(_num(held, int)) and is_printing(status)}


def print_state(status):
    """What the printer prints now, for the page's line under a test."""
    ps = status.get("print_stats") or {}
    name = str(ps.get("filename") or "")
    return {"state": str(ps.get("state") or ""), "file": name,
            "test": name.startswith(GCODE_DIR + "/"), "message": str(ps.get("message") or "")}


def filament_state(status, n):
    """Where slot n's filament is: "ok", "empty", "strand" (only the rest in
    the toolhead), "gone" (loaded last, nothing there now), "" not known."""
    there = at_ifs(status, n)
    if there is None:
        return ""
    if there:
        return "ok"
    if on_strand(status, n):
        return "strand"
    return "gone" if loaded_slot(status) == n else "empty"


def state(status, cfg, records, z_record=None, retraction_on=False, spool=None):
    """Everything the page shows at start. spool: Spoolman's active spool
    as a filament (spool_filament), None without one."""
    noz = nozzle(status, cfg)
    sl = slots(status)
    plugins = (status.get("ad5x_plugins") or {})
    api = parse_api(plugins.get("api_version"))
    enabled = plugins.get("enabled") or []
    out_slots = []
    for n, s in sl.items():
        fam = materials.family(s["material"]) if s["material"] else None
        key, vals = store.lookup(records, s, noz) if s["material"] else (None, {})
        exact = bool(key) and not key.startswith("type:")
        out_slots.append(dict(s, family=fam, filament=filament_state(status, n),
                              family_title=materials.FAMILIES[fam]["title"] if fam else "",
                              note=materials.note(s["material"]) if s["material"] else "",
                              saved=vals, saved_key=key, saved_exact=exact,
                              save_key=(store.save_key(s) if s["material"] else None)))
    return {
        "version": VERSION,
        "nozzle": noz,
        "engine": engine(status),
        "refused": status.get("refused") or "",
        "spool": spool,
        "follows_spool": bool((status.get("single") or {}).get("spoolman")),
        "slots": out_slots,
        "printing": is_printing(status),
        "print": print_state(status),
        "ifs_busy": ifs_busy(status),
        "pressure_advance": (status.get("extruder") or {}).get("pressure_advance"),
        "default_pa": default_pa(cfg),
        "api": "%d.%d" % api if api else None,
        "api_ok": bool(api and api >= MIN_API),
        "webslicer": "webslicer" in enabled,
        "host": plugins.get("host") or "",
        "families": {k: {"title": v["title"], "express": list(v["express"]),
                         "note": v["note"]} for k, v in materials.FAMILIES.items()},
        "tests": [{"id": t, "title": materials.TEST_TITLES[t],
                   "printer": t in materials.PRINTER_TESTS} for t in tests_for(status)],
        "zoffset": zoffset_state(status, z_record),
        "retraction": retraction_state(status, cfg, retraction_on),
        "limits": {k: list(v) for k, v in store.LIMITS.items()},
    }


def plan(material, mode, status=None):
    try:
        return [t for t in materials.plan(material, mode) if t in tests_for(status)]
    except ValueError as e:
        raise ServiceError(str(e))


def make_test(status, cfg, body, retraction_on=False):
    """(filename, gcode, layout) for one test of one slot (without a
    changer: slot 1, the picked filament).
    body: {slot, test, values?, centre?, material?}. retraction_on: the
    printer sets the saved retraction, so the retraction test prints with
    G10/G11, as the files it is for do."""
    if status.get("refused"):
        raise ServiceError(status["refused"])
    try:
        n = int(body.get("slot"))
    except (TypeError, ValueError):
        raise ServiceError("slot must be 1-4")
    sl = slots(status).get(n)
    if not sl:
        raise ServiceError("slot must be 1-4")
    one = engine(status) == "one"
    material = sl["material"] or str(body.get("material") or "")
    if not material and one:
        raise ServiceError("Pick the filament on the page first")
    if not material:
        raise ServiceError("slot %d names no material: load filament with a "
                           "material set, or pick one on the page" % n)
    test = body.get("test")
    if test not in materials.TESTS:
        raise ServiceError("unknown test %r" % test)
    if test not in tests_for(status):
        raise ServiceError("This printer's Z offset isn't kept by Kiln OS, so the first layer "
                           "test can't save it here")
    values = store.clean_values(body.get("values") or {})
    ext = (cfg or {}).get("extruder") or {}
    pr = (cfg or {}).get("printer") or {}
    title = " ".join(x for x in (sl["vendor"], sl["name"]) if x) or material
    job = gcode.Job(n, material, nozzle(status, cfg), temp=sl["temp"],
                    bed=sl["bed_temp"], values=values,
                    max_temp=_num(ext.get("max_temp"), float) or 300.0,
                    max_velocity=_num(pr.get("max_velocity"), float) or 600.0,
                    title=title, engine=engine(status) or "ifs",
                    firmware_retraction=retraction_state(status, cfg, retraction_on)["on"],
                    strand=on_strand(status, n), centre=bed_centre(cfg),
                    radius=bed_radius(cfg),
                    bed_max=_num(((cfg or {}).get("heater_bed") or {}).get("max_temp"), float),
                    start=(start_names(cfg) if one else None) or ("BED", "EXTRUDER"))
    kw = {}
    if body.get("centre") is not None and test in ("flow", "temperature", "retraction"):
        kw["centre"] = _finite(body["centre"])
        if kw["centre"] is None:
            raise ServiceError("centre must be a number")
    if body.get("range") and test in ("pressure_advance", "retraction", "max_flow"):
        r = body["range"]
        kw.update(start=float(r[0]), end=float(r[1]), step=float(r[2]))
    try:
        text, layout = gcode.make(test, job, **kw)
    except gcode.GcodeError as e:
        raise ServiceError(str(e))
    safe = re.sub(r"[^A-Za-z0-9_-]+", "-", "%s-%s" % (material, test)).strip("-")
    fname = "%s/%s%s.gcode" % (GCODE_DIR, "" if one else "slot%d-" % n, safe.lower())
    layout.update(temp=job.temp, bed=job.bed, nozzle=job.nozzle, material=material,
                  family=job.prof["family"], filament_mm=round(gcode.filament_used(text)))
    return fname, text, layout


def apply_lines(pa_by_slot, current, retract_by_slot=None, retraction_on=False):
    """The SET_GCODE_VARIABLE lines that bring _KILN_EDGE_APPLY's per-slot
    values (pa1-pa4, retract1-retract4, -1 = nothing saved) and its switch
    (retraction) up to date; [] when they already match. A variable the
    macro doesn't have (Klipper still runs an older plugin.cfg: restart
    pending) is left out, or the whole script would fail."""
    current = current or {}
    want = [("pa%d" % n, pa_by_slot.get(n)) for n in (1, 2, 3, 4)]
    want += [("retract%d" % n, (retract_by_slot or {}).get(n)) for n in (1, 2, 3, 4)]
    want = [(k, -1.0 if v is None else round(float(v), 4)) for k, v in want]
    want.append(("retraction", 1.0 if retraction_on else 0.0))
    out = []
    for name, v in want:
        if not name.startswith("pa") and name not in current:
            continue
        try:
            have = round(float(current.get(name)), 4)
        except (TypeError, ValueError):
            have = None
        if have != v:
            out.append("SET_GCODE_VARIABLE MACRO=_KILN_EDGE_APPLY VARIABLE=%s VALUE=%s" % (
                name, "%d" % v if name == "retraction" else "%.4f" % v if v >= 0 else "-1"))
    return out
