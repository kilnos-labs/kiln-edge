# kiln-edge: the saved results, per filament.
#
# Moonraker database, namespace "kiln_edge", one record per filament:
#   key   "id:<filament_id>"            the slot's FILAMENT_ID (Spoolman's
#                                       filament id or a slicer's), when it
#                                       has one
#         "name:<vendor>|<name>|<type>"  else brand, name and type, as the
#                                       slot names them (lower case, single
#                                       spaces)
#         "type:<TYPE>"                 else the material type only: then
#                                       it is used for every filament of
#                                       that type without its own record
#   ('.' becomes '_' in every key: Moonraker reads a dot as a nesting)
#   value {"meta": {material, vendor, name, filament_id, spool_id, colour},
#          "nozzles": {"0.4": {pa, flow, temp, retract, max_flow, updated,
#                              tests: [the tests that set them]}}}
# Values depend on the nozzle, so each nozzle size has its own.
# A slot's values: its own record (id, then name), else its type's.
#
# Also written, so the rest of the printer uses the results:
# - HelixScreen's pressure advance store (namespace "helix-screen", key
#   "pressure_advance", the shape its docs give: last, extruders, filaments
#   by Spoolman filament id; HelixScreen adds its own results to it, for
#   other programs to read, and doesn't show it)
# - Kiln Fire's tune (namespace "webslicer", key "tune": flow per material
#   type, retraction and max flow per nozzle), when the page asks for it
# and an OrcaSlicer filament profile to download.
#
# This file may be distributed under the terms of the GNU GPLv3 license.

import re
import time

from . import VERSION
from .materials import PRINTER_TESTS, exact_type, family, profile

NAMESPACE = "kiln_edge"
# The printer's own results (not a filament's), namespace kiln_edge_printer:
#   "first_layer"  {"last": {z, before, before_source, delta, tile, nozzle,
#                  layer_height, updated, by}, "history": [the last 10,
#                  newest first]}: the Z offsets the first layer test saved
#   "retraction"   {"on": bool}: the page's switch "Set the retraction too"
#                  (no record: off)
#   "filament"     a printer without a changer: the filament the user picked
#                  {material, vendor, name, color, filament_id, spool_id,
#                  temp, bed_temp}, "spoolman": true when it follows
#                  Spoolman's active spool
PRINTER_NAMESPACE = "kiln_edge_printer"
Z_KEY = "first_layer"
RETRACTION_KEY = "retraction"
FILAMENT_KEY = "filament"
VALUE_KEYS = ("pa", "flow", "temp", "retract", "max_flow")
LIMITS = {"pa": (0.0, 1.0), "flow": (0.5, 1.5), "temp": (150, 350),
          "retract": (0.0, 10.0), "max_flow": (0.5, 60.0)}


class StoreError(ValueError):
    pass


def norm(s):
    s = re.sub(r"\s+", " ", str(s or "")).strip().lower()
    return re.sub(r"[|#;*\"'\\]", "", s)


def nozzle_key(nozzle):
    return "%g" % round(float(nozzle), 2)


def keys_for(slot):
    """The record keys for a slot's filament, the most precise first.
    slot: {material, vendor, name, filament_id} (printer.ifs_materials)."""
    out = []
    fid = str(slot.get("filament_id") or "").strip()
    if fid and fid not in ("0", "None", "null"):
        out.append("id:" + norm(fid))
    vendor, name = norm(slot.get("vendor")), norm(slot.get("name"))
    typ = exact_type(slot.get("material") or slot.get("type"))
    if name:
        out.append("name:%s|%s|%s" % (vendor, name, typ.lower()))
    if typ:
        out.append("type:" + typ)
    return [_db_key(k) for k in out]


def _db_key(k):
    """Moonraker's database splits a key at '.' into nested records: none
    in ours."""
    return k.replace(".", "_")


def save_key(slot):
    k = keys_for(slot)
    if not k:
        raise StoreError("the slot names no material: set one first")
    return k[0]


def clean_values(values):
    """Only known values, as numbers, inside sane limits."""
    out = {}
    for k in VALUE_KEYS:
        if k not in values or values[k] is None or values[k] == "":
            continue
        try:
            v = float(values[k])
        except (TypeError, ValueError):
            raise StoreError("%s is not a number" % k)
        lo, hi = LIMITS[k]
        if not lo <= v <= hi:
            raise StoreError("%s %s is outside %s-%s" % (k, v, lo, hi))
        out[k] = round(v, 4) if k != "temp" else int(round(v))
    return out


def merge(record, slot, nozzle, values, tests, now=None):
    """The record with this tuning's values on top (values not tuned this
    time stay as they were)."""
    record = dict(record or {})
    meta = {"material": slot.get("material") or slot.get("type") or "",
            "vendor": slot.get("vendor") or "", "name": slot.get("name") or "",
            "filament_id": slot.get("filament_id") or "",
            "spool_id": slot.get("spool_id") or "",
            "colour": slot.get("color") or slot.get("colour") or ""}
    # the filament's own temperatures at the time: what the tests ran at
    # when no temperature test was done (record_profile)
    for k in ("temp", "bed_temp"):
        if slot.get(k):
            meta[k] = int(slot[k])
    record["meta"] = meta
    noz = dict(record.get("nozzles") or {})
    entry = dict(noz.get(nozzle_key(nozzle)) or {})
    entry.update(clean_values(values))
    done = list(entry.get("tests") or [])
    for t in tests:
        if t not in done and t not in PRINTER_TESTS:
            done.append(t)
    entry["tests"] = done
    entry["updated"] = stamp(now)
    entry["by"] = "kiln-edge %s" % VERSION
    noz[nozzle_key(nozzle)] = entry
    record["nozzles"] = noz
    return record


def stamp(now=None):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now))


def lookup(records, slot, nozzle):
    """(key, values) for a slot: its own record, else its type's; (None,
    {}) when nothing is saved for this nozzle."""
    nk = nozzle_key(nozzle)
    for k in keys_for(slot):
        rec = (records or {}).get(k)
        if rec and nk in (rec.get("nozzles") or {}):
            return k, dict(rec["nozzles"][nk])
    return None, {}


def slot_values(records, slots, nozzle, value):
    """{1: the saved value ("pa", "retract") or None, ...} for the slots."""
    out = {}
    for n in (1, 2, 3, 4):
        s = slots.get(n) or {}
        _, v = lookup(records, s, nozzle) if (s.get("material") or s.get("type")) else (None, {})
        out[n] = v.get(value)
    return out


# ---------- HelixScreen ----------

def helix_merge(store, slot, k, temp, extruder="extruder", now=None):
    """HelixScreen's pressure_advance record with this result added as the
    latest one (other extruders and filaments kept)."""
    store = dict(store or {})
    entry = {"k": round(float(k), 4), "extruder": extruder,
             "material": slot.get("material") or "", "nozzle_temp": int(temp or 0),
             "spool_id": _int_or_none(slot.get("spool_id")),
             "filament_id": _int_or_none(slot.get("filament_id")),
             "filament_name": " ".join(x for x in (slot.get("vendor"), slot.get("name")) if x),
             "updated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now))}
    store["version"] = 1
    store["last"] = entry
    ex = dict(store.get("extruders") or {})
    ex[extruder] = entry
    store["extruders"] = ex
    fils = dict(store.get("filaments") or {})
    if entry["filament_id"] is not None and entry["spool_id"] is not None:
        fils[str(entry["filament_id"])] = entry
    store["filaments"] = fils
    return store


def _int_or_none(v):
    try:
        i = int(str(v).strip())
        return i if i > 0 else None
    except (TypeError, ValueError):
        return None


# ---------- Kiln Fire ----------

WEBSLICER_MATERIALS = ("PLA", "SILK", "PLA-CF", "PETG", "PETG-CF", "ABS", "ASA", "TPU")


def webslicer_material(material):
    """Kiln Fire's material key (app/profile.js materialKey)."""
    t = str(material or "").upper()
    if t in WEBSLICER_MATERIALS:
        return t
    return "PETG" if t.startswith("PETG") else "PLA"


def webslicer_nozzle(nozzle):
    """Kiln Fire's preset key: the nearest of its nozzle sizes."""
    sizes = ("0.2", "0.25", "0.4", "0.6", "0.8", "1.0")
    return min(sizes, key=lambda s: abs(float(s) - float(nozzle)))


def webslicer_merge(tune, material, nozzle, values):
    """Kiln Fire's tune record with flow (per material type), retraction
    and max flow (per nozzle) set; everything else kept. Values outside
    Kiln Fire's own ranges are left out (its page would ignore them)."""
    tune = dict(tune or {})
    mat = dict(tune.get("material") or {})
    m = dict(mat.get(webslicer_material(material)) or {})
    if values.get("flow") is not None:
        f = int(round(float(values["flow"]) * 100))
        if 80 <= f <= 120:
            m["flow"] = f
    mat[webslicer_material(material)] = m
    tune["material"] = mat
    noz = dict(tune.get("nozzle") or {})
    n = dict(noz.get(webslicer_nozzle(nozzle)) or {})
    mach = dict(n.get("machine") or {})
    if values.get("retract") is not None and 0 <= float(values["retract"]) <= 6:
        mach["retract"] = round(float(values["retract"]), 2)
    if values.get("max_flow") is not None and 2 <= float(values["max_flow"]) <= 40:
        mach["maxFlow"] = round(float(values["max_flow"]))
    n["machine"] = mach
    noz[webslicer_nozzle(nozzle)] = n
    tune["nozzle"] = noz
    return tune


# ---------- OrcaSlicer ----------

# OrcaSlicer's own generic filaments (resources/profiles/OrcaFilamentLibrary,
# all printers): the profile inherits the one for its material, so what
# Kiln Edge doesn't tune (fan, density, temperature range, ...) has Orca's
# defaults for that material. Exact types first, then by family.
ORCA_BASES = {
    "PLA": "PLA", "PLA+": "PLA", "PLAPLUS": "PLA", "PLA-CF": "PLA-CF",
    "SILKPLA": "PLA Silk", "PLASILK": "PLA Silk", "SILK": "PLA Silk",
    "MATTEPLA": "PLA Matte", "PLAMATTE": "PLA Matte", "MATTE": "PLA Matte",
    "PETG": "PETG", "PET": "PETG", "PETG-CF": "PETG-CF", "PETGHF": "PETG HF",
    "PCTG": "PCTG", "ABS": "ABS", "ASA": "ASA", "PC": "PC", "HIPS": "HIPS",
    "PA": "PA", "NYLON": "PA", "PA-CF": "PA-CF", "TPU": "TPU", "PVA": "PVA",
    "PP": "PP", "PE": "PE", "BVOH": "BVOH", "SBS": "SBS", "PHA": "PHA",
    "EVA": "EVA",
}
ORCA_FAMILY_BASES = {"PLA": "PLA", "SPECIAL_PLA": "PLA", "PETG": "PETG",
                     "ABS": "ABS", "TPU": "TPU", "OTHER": "PLA"}
# What Orca reads the file as (its import refuses a file without a version)
ORCA_VERSION = "2.3.0.0"


def orca_base(material):
    """(system filament the profile inherits, exact) for a material type:
    exact False when only the family matched."""
    t = exact_type(material) or "PLA"
    if t in ORCA_BASES:
        return "Generic %s @System" % ORCA_BASES[t], True
    if t.startswith("TPU"):
        return "Generic TPU @System", True
    fam = family(material)
    if fam == "SPECIAL_PLA" and "SILK" in t:
        return "Generic PLA Silk @System", False
    if fam == "SPECIAL_PLA" and "MATTE" in t:
        return "Generic PLA Matte @System", False
    return "Generic %s @System" % ORCA_FAMILY_BASES[fam], False


def orca_name(slot):
    """The profile's name, also Orca's file name for it: no path
    characters (Orca refuses a name that leaves its folder)."""
    title = " ".join(x for x in (slot.get("vendor"), slot.get("name")) if x) or \
        (slot.get("material") or "Filament")
    title = re.sub(r'[\\/:*?"<>|]+', "-", title)
    title = re.sub(r"\s+", " ", title).strip(" .-") or "Filament"
    return "%s (Kiln Edge)" % title


def record_profile(records, key, nozzle=None):
    """orca_profile() of a saved record. nozzle: its size as saved ("0.4");
    without one the record must have only one. ValueError: not there."""
    rec = records.get(key) or {}
    sizes = rec.get("nozzles") or {}
    if nozzle is None and len(sizes) == 1:
        nozzle = next(iter(sizes))
    if nozzle not in sizes:
        raise ValueError("nothing saved under %s for this nozzle" % key)
    meta = rec.get("meta") or {}
    return orca_profile(dict(meta, color=meta.get("colour")), sizes[nozzle],
                        meta.get("bed_temp"))


def orca_profile(slot, values, bed=None):
    """A user filament profile OrcaSlicer imports (File > Import > Import
    Configs, a .json): the tuned values over Orca's generic filament for
    the material. Orca needs "version" (it skips the file without one) and
    "filament_settings_id" (how it tells a filament profile); "inherits"
    must name a profile it has, or be empty. The nozzle temperature is
    always in it: without a temperature test, the one the other tests ran
    at (gcode.Job: the filament's own, else Kiln Edge's for the material);
    left out, Orca's default for the material took its place."""
    name = orca_name(slot)
    material = slot.get("material") or "PLA"
    base, exact = orca_base(material)
    p = {"type": "filament", "name": name, "from": "User", "instantiation": "true",
         "inherits": base, "version": ORCA_VERSION,
         "filament_settings_id": [name],
         "filament_vendor": [slot.get("vendor") or "Generic"]}
    if not exact:
        # a type Orca's generic one doesn't name: keep the slot's
        p["filament_type"] = [material.upper()]
    t = str(int(values.get("temp") or slot.get("temp") or profile(material)["temp"][0]))
    p["nozzle_temperature"] = [t]
    p["nozzle_temperature_initial_layer"] = [t]
    if values.get("flow"):
        p["filament_flow_ratio"] = ["%.3f" % float(values["flow"])]
    if values.get("max_flow"):
        p["filament_max_volumetric_speed"] = ["%g" % float(values["max_flow"])]
    if values.get("retract") is not None:
        p["filament_retraction_length"] = ["%.2f" % float(values["retract"])]
    # Pressure advance stays off in the profile: Kiln OS applies the tuned
    # value itself when the filament is loaded, and a value in the profile
    # would win over a later tuning.
    p["enable_pressure_advance"] = ["0"]
    if bed:
        p["hot_plate_temp"] = [str(int(bed))]
        p["hot_plate_temp_initial_layer"] = [str(int(bed))]
    if slot.get("color"):
        p["default_filament_colour"] = [slot["color"] if str(slot["color"]).startswith("#")
                                        else "#" + str(slot["color"])]
    return p
