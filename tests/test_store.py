#!/usr/bin/env python3
"""Saved results: the keys, merging, the fallback to the material type,
the limits, and the records written for HelixScreen, Kiln Fire and
OrcaSlicer."""
import json
import unittest

import kedge  # noqa: F401
from kiln_edge_lib import gcode, store as s

SPOOL = {"material": "PETG", "vendor": "Acme", "name": "Basic  Black",
         "filament_id": "12", "spool_id": "40", "color": "112233", "temp": 240}


class Keys(unittest.TestCase):
    def test_order(self):
        self.assertEqual(s.keys_for(SPOOL),
                         ["id:12", "name:acme|basic black|petg", "type:PETG"])
        self.assertEqual(s.save_key(SPOOL), "id:12")

    def test_no_id(self):
        sl = dict(SPOOL, filament_id="")
        self.assertEqual(s.save_key(sl), "name:acme|basic black|petg")
        self.assertEqual(s.save_key(dict(sl, filament_id="0")), "name:acme|basic black|petg")

    def test_type_only(self):
        self.assertEqual(s.keys_for({"material": "pla "}), ["type:PLA"])
        self.assertEqual(s.keys_for({"type": "Silk PLA"}), ["type:SILKPLA"])

    def test_none(self):
        self.assertEqual(s.keys_for({}), [])
        with self.assertRaises(s.StoreError):
            s.save_key({})

    def test_name_cleaned(self):
        k = s.save_key({"material": "PLA", "vendor": 'A|B"', "name": "x;y#z"})
        self.assertEqual(k, "name:ab|xyz|pla")

    def test_no_dots(self):
        """Moonraker's database reads 'a.b' as record a, field b."""
        k = s.keys_for({"material": "PA6.6", "vendor": "X 1.0", "name": "v2.1", "filament_id": "3.5"})
        self.assertEqual(k, ["id:3_5", "name:x 1_0|v2_1|pa6_6", "type:PA6_6"])
        for key in k:
            self.assertNotIn(".", key)

    def test_nozzle_key(self):
        self.assertEqual(s.nozzle_key(0.4), "0.4")
        self.assertEqual(s.nozzle_key("0.40"), "0.4")
        self.assertEqual(s.nozzle_key(0.25), "0.25")
        self.assertEqual(s.nozzle_key(1), "1")


class Values(unittest.TestCase):
    def test_clean(self):
        self.assertEqual(s.clean_values({"pa": "0.04", "flow": 1.025, "temp": 239.6,
                                         "x": 5, "retract": None}),
                         {"pa": 0.04, "flow": 1.025, "temp": 240})

    def test_limits(self):
        for bad in ({"pa": -0.1}, {"pa": 1.5}, {"flow": 102.5}, {"temp": 400},
                    {"retract": 11}, {"max_flow": 0}, {"pa": "abc"}):
            with self.assertRaises(s.StoreError, msg=bad):
                s.clean_values(bad)


class Records(unittest.TestCase):
    def test_merge_keeps_untested(self):
        r = s.merge(None, SPOOL, 0.4, {"pa": 0.05, "flow": 0.98}, ["pressure_advance", "flow"], now=0)
        r = s.merge(r, SPOOL, 0.4, {"retract": 0.8}, ["retraction"], now=0)
        e = r["nozzles"]["0.4"]
        self.assertEqual((e["pa"], e["flow"], e["retract"]), (0.05, 0.98, 0.8))
        self.assertEqual(e["tests"], ["pressure_advance", "flow", "retraction"])
        self.assertEqual(e["updated"], "1970-01-01T00:00:00Z")
        self.assertEqual(r["meta"]["vendor"], "Acme")

    def test_merge_per_nozzle(self):
        r = s.merge(None, SPOOL, 0.4, {"pa": 0.05}, [])
        r = s.merge(r, SPOOL, 0.6, {"pa": 0.03}, [])
        self.assertEqual(r["nozzles"]["0.4"]["pa"], 0.05)
        self.assertEqual(r["nozzles"]["0.6"]["pa"], 0.03)

    def test_lookup_fallback(self):
        recs = {"type:PETG": s.merge(None, {"material": "PETG"}, 0.4, {"pa": 0.06}, [])}
        self.assertEqual(s.lookup(recs, SPOOL, 0.4), ("type:PETG", s.lookup(recs, SPOOL, 0.4)[1]))
        self.assertEqual(s.lookup(recs, SPOOL, 0.4)[1]["pa"], 0.06)
        recs["name:acme|basic black|petg"] = s.merge(None, SPOOL, 0.4, {"pa": 0.045}, [])
        self.assertEqual(s.lookup(recs, dict(SPOOL, filament_id=""), 0.4)[1]["pa"], 0.045)
        recs["id:12"] = s.merge(None, SPOOL, 0.4, {"pa": 0.041}, [])
        self.assertEqual(s.lookup(recs, SPOOL, 0.4), ("id:12", recs["id:12"]["nozzles"]["0.4"]))
        self.assertEqual(s.lookup(recs, SPOOL, 0.6), (None, {}))
        self.assertEqual(s.lookup(recs, {"material": "PLA"}, 0.4), (None, {}))

    def test_slot_values(self):
        recs = {"type:PLA": s.merge(None, {"material": "PLA"}, 0.4, {"pa": 0.03}, []),
                "type:PETG": s.merge(None, {"material": "PETG"}, 0.4, {"flow": 0.97}, [])}
        slots = {1: {"material": "PLA"}, 2: {"material": "PETG"}, 3: {"material": ""}, 4: {}}
        self.assertEqual(s.slot_values(recs, slots, 0.4, "pa"), {1: 0.03, 2: None, 3: None, 4: None})
        self.assertEqual(s.slot_values(recs, slots, 0.4, "retract"), dict.fromkeys((1, 2, 3, 4)))


class Helix(unittest.TestCase):
    def test_shape(self):
        old = {"version": 1, "extruders": {"extruder1": {"k": 0.1}},
               "filaments": {"7": {"k": 0.02}}, "other": True}
        out = s.helix_merge(old, SPOOL, 0.0412, 240, now=0)
        self.assertEqual(out["version"], 1)
        self.assertEqual(out["last"]["k"], 0.0412)
        self.assertEqual(out["last"]["filament_id"], 12)
        self.assertEqual(out["last"]["spool_id"], 40)
        self.assertEqual(out["last"]["material"], "PETG")
        self.assertEqual(out["last"]["filament_name"], "Acme Basic  Black")
        self.assertEqual(out["last"]["nozzle_temp"], 240)
        self.assertEqual(out["extruders"]["extruder"]["k"], 0.0412)
        self.assertEqual(out["extruders"]["extruder1"], {"k": 0.1})
        self.assertEqual(set(out["filaments"]), {"7", "12"})
        self.assertTrue(out["other"])
        self.assertEqual(old["filaments"], {"7": {"k": 0.02}})  # not changed in place

    def test_no_spoolman(self):
        out = s.helix_merge(None, {"material": "PLA"}, 0.03, 210)
        self.assertEqual(out["filaments"], {})
        self.assertIsNone(out["last"]["filament_id"])


class Webslicer(unittest.TestCase):
    def test_merge(self):
        tune = {"material": {"PETG": {"fan": 40}, "PLA": {"flow": 99}},
                "nozzle": {"0.4": {"machine": {"zhop": 0.4}, "quality": {"x": 1}}},
                "quality": "fine"}
        out = s.webslicer_merge(tune, "PETG", 0.4, {"flow": 0.975, "retract": 0.8,
                                                   "max_flow": 14.4, "pa": 0.05})
        self.assertEqual(out["material"]["PETG"], {"fan": 40, "flow": 98})
        self.assertEqual(out["material"]["PLA"], {"flow": 99})
        self.assertEqual(out["nozzle"]["0.4"]["machine"], {"zhop": 0.4, "retract": 0.8, "maxFlow": 14})
        self.assertEqual(out["nozzle"]["0.4"]["quality"], {"x": 1})
        self.assertEqual(out["quality"], "fine")

    def test_out_of_range_left_out(self):
        out = s.webslicer_merge({}, "PLA", 0.4, {"flow": 0.7, "retract": 8, "max_flow": 50})
        self.assertEqual(out["material"]["PLA"], {})
        self.assertEqual(out["nozzle"]["0.4"]["machine"], {})

    def test_keys(self):
        self.assertEqual(s.webslicer_material("petg-cf"), "PETG-CF")
        self.assertEqual(s.webslicer_material("PETG HF"), "PETG")
        self.assertEqual(s.webslicer_material("Nylon"), "PLA")
        self.assertEqual(s.webslicer_nozzle(0.4), "0.4")
        self.assertEqual(s.webslicer_nozzle(0.3), "0.25")
        self.assertEqual(s.webslicer_nozzle(1.2), "1.0")


class Orca(unittest.TestCase):
    def test_profile(self):
        p = s.orca_profile(SPOOL, {"temp": 245, "flow": 0.975, "retract": 0.8,
                                   "max_flow": 14, "pa": 0.05}, bed=80)
        self.assertEqual(p["type"], "filament")
        self.assertEqual(p["name"], "Acme Basic Black (Kiln Edge)")   # spaces collapsed
        self.assertEqual(p["nozzle_temperature"], ["245"])
        self.assertEqual(p["filament_flow_ratio"], ["0.975"])
        self.assertEqual(p["filament_retraction_length"], ["0.80"])
        self.assertEqual(p["filament_max_volumetric_speed"], ["14"])
        self.assertEqual(p["enable_pressure_advance"], ["0"])
        self.assertEqual(p["hot_plate_temp"], ["80"])
        self.assertEqual(p["default_filament_colour"], ["#112233"])
        for k, v in p.items():
            if k not in ("type", "name", "from", "instantiation", "inherits", "version"):
                self.assertIsInstance(v, list, k)

    def test_temperature_without_the_test(self):
        # no temperature test: what the other tests ran at, never Orca's
        # default for the material (goldfinv, Discord #22)
        slot = {"material": "PLA", "vendor": "Acme", "temp": 205, "bed_temp": 55}
        p = s.orca_profile(slot, {"flow": 0.98})
        self.assertEqual(p["nozzle_temperature"], ["205"])
        self.assertEqual(p["nozzle_temperature_initial_layer"], ["205"])
        # a tested one wins
        self.assertEqual(s.orca_profile(slot, {"temp": 215})["nozzle_temperature"], ["215"])
        # none known: Kiln Edge's own for the material, as gcode.Job
        for mat in ("PLA", "PETG", "PVA", "PA-CF", "odd stuff"):
            job = gcode.Job(1, mat, 0.4)
            self.assertEqual(s.orca_profile({"material": mat}, {})["nozzle_temperature"],
                             [str(job.temp)], mat)
        # a saved filament remembers it, with the bed's
        rec = s.merge(None, slot, 0.4, {"flow": 0.98}, ["flow"])
        p = s.record_profile({"k": rec}, "k")
        self.assertEqual(p["nozzle_temperature"], ["205"])
        self.assertEqual(p["hot_plate_temp"], ["55"])
        # one saved before 0.5.2 has none: the material's
        old = dict(rec, meta={k: v for k, v in rec["meta"].items() if "temp" not in k})
        self.assertEqual(s.record_profile({"k": old}, "k")["nozzle_temperature"],
                         [str(gcode.Job(1, "PLA", 0.4).temp)])

    def test_orca_imports_it(self):
        # what OrcaSlicer's PresetBundle::import_json_presets needs: a
        # version Semver reads (else the file is skipped: "0 configs
        # imported"), filament_settings_id (how it knows a filament),
        # inherits naming one of its system filaments, a user preset
        p = s.orca_profile(SPOOL, {"flow": 0.975})
        self.assertRegex(p["version"], r"^\d+\.\d+\.\d+(\.\d+)?$")
        self.assertEqual(p["filament_settings_id"], [p["name"]])
        self.assertEqual(p["from"], "User")
        self.assertEqual(p["instantiation"], "true")
        self.assertEqual(p["inherits"], "Generic PETG @System")
        self.assertNotIn("filament_type", p)   # Generic PETG's own
        json.loads(json.dumps(p))

    def test_orca_bases(self):
        # names as in OrcaSlicer's resources/profiles/OrcaFilamentLibrary.json
        library = {"Generic %s @System" % n for n in (
            "ABS", "ASA", "BVOH", "CoPE", "EVA", "HIPS", "PA", "PA-CF", "PC",
            "PCTG", "PE", "PETG", "PHA", "PLA", "PLA High Speed", "PLA-CF", "PP",
            "PPA-CF", "PPA-GF", "PVA", "SBS", "TPU", "PE-CF", "PETG HF", "PETG-CF",
            "PLA Matte", "PLA Silk", "PP-CF", "PP-GF")}
        cases = {"PLA": "PLA", "PLA+": "PLA", "Silk PLA": "PLA Silk",
                 "PLA Matte": "PLA Matte", "PLA-CF": "PLA-CF", "PETG": "PETG",
                 "PETG HF": "PETG HF", "PETG-CF": "PETG-CF", "ABS": "ABS",
                 "ASA": "ASA", "PC": "PC", "TPU": "TPU", "TPU 95A": "TPU",
                 "Nylon": "PA", "PA-CF": "PA-CF", "HIPS": "HIPS", "": "PLA",
                 "PLA Wood": "PLA", "PVB": "PLA"}
        for mat, want in cases.items():
            base, _ = s.orca_base(mat)
            self.assertEqual(base, "Generic %s @System" % want, mat)
        for mat in list(cases) + ["Galaxy PLA", "Matte Something", "TPE", "PET"]:
            self.assertIn(s.orca_base(mat)[0], library, mat)
        # a type the generic one doesn't name keeps the slot's
        p = s.orca_profile({"material": "PVB"}, {})
        self.assertEqual(p["filament_type"], ["PVB"])
        self.assertEqual(p["inherits"], "Generic PLA @System")

    def test_orca_name_safe(self):
        # Orca refuses a name that leaves its preset folder
        p = s.orca_profile({"material": "PLA", "vendor": "A/B", "name": "..\\x: y"}, {})
        self.assertNotRegex(p["name"], r'[\\/:*?"<>|]')
        self.assertTrue(p["name"].endswith(" (Kiln Edge)"))

    def test_untuned(self):
        p = s.orca_profile({"material": "PLA"}, {})
        self.assertNotIn("filament_flow_ratio", p)
        self.assertNotIn("filament_retraction_length", p)
        self.assertEqual(p["name"], "PLA (Kiln Edge)")
        self.assertEqual(p["inherits"], "Generic PLA @System")


if __name__ == "__main__":
    unittest.main()
