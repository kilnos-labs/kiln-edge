#!/usr/bin/env python3
"""The page's API as the component calls it: slots read from the IFS
status, the page's state, a test print made for a slot, and the variables
sent to _KILN_EDGE_APPLY."""
import unittest

import kedge  # noqa: F401
from kiln_edge_lib import service as sv
from kiln_edge_lib import store

STATUS = {
    "ifs": {"channel": 2, "inserted": [1, 1, 0, 1], "colors": ["FF0000", "", "", ""],
            "busy": False},
    "ifs_materials": {"slots": {
        "1": {"type": "PLA", "color": "", "temp": 215, "bed_temp": 55},
        "2": {"type": "PETG", "color": "#00FF00", "temp": 240, "vendor": "Acme",
              "name": "Clear", "filament_id": 12, "spool_id": 40},
        "3": {"type": "", "temp": 0},
        "4": {"type": "TPU", "temp": 225}}},
    "ad5x_nozzle": {"size": 0.4},
    "print_stats": {"state": "standby"},
    "extruder": {"pressure_advance": 0.04},
    "ad5x_plugins": {"enabled": ["edge", "webslicer"], "api_version": "1.14",
                     "host": "klippy"},
    "gcode_macro _KILN_EDGE_APPLY": {"pa1": -1, "pa2": -1, "pa3": -1, "pa4": -1},
}
CFG = {"extruder": {"pressure_advance": 0.04, "max_temp": 350.0},
       "printer": {"max_velocity": 600.0}}


class LoadFirst(unittest.TestCase):
    def test_loaded_slot_needs_nothing(self):
        self.assertIsNone(sv.load_first(STATUS, 2, 240))

    def test_other_slot_swapped_with_box_flush(self):
        self.assertEqual(sv.load_first(STATUS, 1, 215), "IFS_SWAP CHANNEL=1 TEMP=215 HOME=1")


class Slots(unittest.TestCase):
    def test_read(self):
        sl = sv.slots(STATUS)
        self.assertEqual(sl[1]["material"], "PLA")
        self.assertEqual(sl[1]["color"], "FF0000")      # from ifs.colors
        self.assertEqual(sl[2]["color"], "00FF00")
        self.assertEqual(sl[2]["filament_id"], "12")
        self.assertTrue(sl[2]["loaded"])
        self.assertFalse(sl[3]["inserted"])
        self.assertEqual(sl[3]["material"], "")

    def test_missing(self):
        sl = sv.slots({})
        self.assertEqual([s["material"] for s in sl.values()], ["", "", "", ""])

    def test_nozzle(self):
        self.assertEqual(sv.nozzle(STATUS), 0.4)
        self.assertEqual(sv.nozzle({}, {"extruder": {"nozzle_diameter": 0.6}}), 0.6)
        self.assertEqual(sv.nozzle({}), 0.4)


class State(unittest.TestCase):
    def test_state(self):
        recs = {"type:PLA": store.merge(None, {"material": "PLA"}, 0.4, {"pa": 0.03}, [])}
        st = sv.state(STATUS, CFG, recs)
        self.assertTrue(st["api_ok"])
        self.assertTrue(st["webslicer"])
        s1, s2, s3, s4 = st["slots"]
        self.assertEqual(s1["saved"]["pa"], 0.03)
        self.assertFalse(s1["saved_exact"])
        self.assertEqual(s1["save_key"], "type:PLA")
        self.assertEqual(s2["save_key"], "id:12")
        self.assertEqual(s2["family"], "PETG")
        self.assertIsNone(s3["family"])
        self.assertEqual(s4["family_title"], "TPU or other flexible")
        self.assertEqual(st["default_pa"], 0.04)

    def test_old_kiln(self):
        st = sv.state(dict(STATUS, ad5x_plugins={"api_version": "1.13"}), CFG, {})
        self.assertFalse(st["api_ok"])
        self.assertFalse(st["webslicer"])


class MakeTest(unittest.TestCase):
    def test_file(self):
        fn, text, lay = sv.make_test(STATUS, CFG, {"slot": 2, "test": "pressure_advance"})
        self.assertEqual(fn, "kiln-edge/slot2-petg-pressure_advance.gcode")
        self.assertIn("IFS_MAP_TOOL TOOL=0 SLOT=2", text)
        self.assertIn("PRINT_START BED=80 EXTRUDER=240 TOOL=0", text)
        self.assertEqual(lay["family"], "PETG")
        self.assertEqual(lay["temp"], 240)

    def test_slot_temps(self):
        _, text, _ = sv.make_test(STATUS, CFG, {"slot": 1, "test": "flow"})
        self.assertIn("PRINT_START BED=55 EXTRUDER=215 TOOL=0", text)
        _, text, _ = sv.make_test(STATUS, CFG, {"slot": 1, "test": "flow",
                                                "values": {"temp": 205}})
        self.assertIn("EXTRUDER=205", text)

    def test_options(self):
        _, _, lay = sv.make_test(STATUS, CFG, {"slot": 1, "test": "flow", "centre": 97.5})
        self.assertEqual(lay["items"][4]["value"], 97.5)
        _, _, lay = sv.make_test(STATUS, CFG, {"slot": 1, "test": "pressure_advance",
                                               "range": [0.02, 0.04, 0.005]})
        self.assertEqual([i["value"] for i in lay["items"]], [0.02, 0.025, 0.03, 0.035, 0.04])

    def test_refused(self):
        for body in ({"slot": 3, "test": "flow"}, {"slot": 5, "test": "flow"},
                     {"slot": "x", "test": "flow"}, {"slot": 1, "test": "nope"}):
            with self.assertRaises(sv.ServiceError, msg=body):
                sv.make_test(STATUS, CFG, body)
        with self.assertRaises(store.StoreError):
            sv.make_test(STATUS, CFG, {"slot": 1, "test": "flow", "values": {"pa": 3}})

    def test_empty_slot_with_material(self):
        _, text, _ = sv.make_test(STATUS, CFG, {"slot": 3, "test": "flow", "material": "ABS"})
        self.assertIn("BED=100", text)


class Apply(unittest.TestCase):
    def test_lines(self):
        cur = STATUS["gcode_macro _KILN_EDGE_APPLY"]
        self.assertEqual(sv.apply_lines({1: 0.035, 2: None, 3: None, 4: 0.0}, cur), [
            "SET_GCODE_VARIABLE MACRO=_KILN_EDGE_APPLY VARIABLE=pa1 VALUE=0.0350",
            "SET_GCODE_VARIABLE MACRO=_KILN_EDGE_APPLY VARIABLE=pa4 VALUE=0.0000"])
        cur = {"pa1": 0.035, "pa2": 0.05, "pa3": -1, "pa4": -1}
        self.assertEqual(sv.apply_lines({1: 0.035, 2: None, 3: None, 4: None}, cur), [
            "SET_GCODE_VARIABLE MACRO=_KILN_EDGE_APPLY VARIABLE=pa2 VALUE=-1"])
        self.assertEqual(sv.apply_lines({1: 0.035, 2: 0.05}, cur), [])

    def test_printing(self):
        self.assertFalse(sv.is_printing(STATUS))
        self.assertTrue(sv.is_printing({"print_stats": {"state": "paused"}}))


if __name__ == "__main__":
    unittest.main()
