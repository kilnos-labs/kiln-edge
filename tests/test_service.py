#!/usr/bin/env python3
"""The page's API as the component calls it: slots read from the IFS
status, the page's state, a test print made for a slot, and the variables
sent to _KILN_EDGE_APPLY."""
import math
import re
import unittest

import kedge  # noqa: F401
from kiln_edge_lib import gcode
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


def ifs(channel=2, there=(1, 2, 4), head=True, **more):
    """STATUS as the printer reports it, with the IFS's own sensors."""
    return dict(STATUS, **{
        "ifs": dict(STATUS["ifs"], channel=channel, connected=True, loaded_channels=list(there),
                    **dict({"loaded_source": "kiln"}, **more)),
        "filament_switch_sensor toolhead": {"enabled": True, "filament_detected": head}})


class SpoolRunOut(unittest.TestCase):
    """The loaded slot empty at the IFS, the rest of it in the toolhead."""

    CFG = dict(CFG, ifs={"load_length": 1000.0})

    def test_filament_state(self):
        st = sv.state(ifs(there=(1, 4)), CFG, {})
        self.assertEqual([s["filament"] for s in st["slots"]], ["ok", "strand", "empty", "ok"])
        self.assertEqual(sv.filament_state(ifs(there=(1, 4), head=False), 2), "gone")
        # no answer from the IFS, or an IFS object without the list
        off = ifs(there=())
        off["ifs"]["connected"] = False
        for status in (off, STATUS, {}):
            self.assertEqual(sv.filament_state(status, 2), "")
            self.assertEqual(sv.filament_check(status, self.CFG, 2, 5000), ("", ""))
        # a toolhead sensor that is off says nothing: the slot counts as there
        st = ifs(there=(1, 4), head=False)
        st["filament_switch_sensor toolhead"]["enabled"] = False
        self.assertEqual(sv.filament_state(st, 2), "strand")

    def test_short_test_warned_long_one_stopped(self):
        st = ifs(there=(1, 4))
        block, warning = sv.filament_check(st, self.CFG, 2, 130)
        self.assertEqual(block, "")
        for text in ("slot 2 has run out", "1.1 m at most", "about 0.13 m", "doesn't count"):
            self.assertIn(text, warning)
        block, warning = sv.filament_check(st, self.CFG, 2, 2400)
        self.assertIn("needs about 2.4 m", block)
        self.assertEqual(warning, "")
        # the way measured by the IFS tuning wins
        st = ifs(there=(1, 4), tune={"load_dist": {"2": 640.0}})
        self.assertIn("0.69 m at most", sv.filament_check(st, self.CFG, 2, 130)[1])
        self.assertTrue(sv.filament_check(st, self.CFG, 2, 700)[0])
        # not known how much: warned only
        block, warning = sv.filament_check(ifs(there=(1, 4)), CFG, 2, 2400)
        self.assertEqual(block, "")
        self.assertIn("needs about 2.4 m", warning)

    def test_nothing_to_print_with(self):
        for status, n, text in ((ifs(), 3, "Slot 3 is empty at the IFS"),
                                (ifs(there=(1, 4), head=False), 2, "none in the toolhead"),
                                (ifs(there=(1, 4), loaded_source="adopted"), 2, "only guesses")):
            block, warning = sv.filament_check(status, self.CFG, n, 130)
            self.assertIn(text, block)
            self.assertEqual(warning, "")
        self.assertEqual(sv.filament_check(ifs(), self.CFG, 2, 5000), ("", ""))

    def test_file_uses_the_slots_own_tool(self):
        body = {"slot": 2, "test": "pressure_advance"}
        _, text, layout = sv.make_test(ifs(there=(1, 4)), CFG, body)
        self.assertIn("IFS_MAP_TOOL TOOL=1 SLOT=2\n", text)
        self.assertRegex(text, r"PRINT_START BED=\d+ EXTRUDER=\d+ TOOL=1 MATERIAL=")
        self.assertTrue(60 < layout["filament_mm"] < 300)
        for status in (ifs(), STATUS, ifs(channel=1, there=(1, 4)), ifs(there=(1, 4), head=False)):
            self.assertIn("IFS_MAP_TOOL TOOL=0 SLOT=2\n", sv.make_test(status, CFG, body)[1])

    def test_happy_hare(self):
        st = dict(HH_STATUS, mmu=dict(HH_STATUS["mmu"], gate_status=[1, 0, 0, -1]))
        self.assertEqual([sv.filament_state(st, n) for n in (1, 2, 3, 4)],
                         ["ok", "strand", "empty", ""])
        block, warning = sv.filament_check(st, CFG, 2, 130)
        self.assertEqual(block, "")
        self.assertIn("slot 2 has run out", warning)
        self.assertEqual(sv.filament_check(st, CFG, 3, 130), ("", ""))   # its own check

    def test_print_state(self):
        st = dict(STATUS, print_stats={"state": "error", "filename": "kiln-edge/x.gcode",
                                       "message": "no"})
        self.assertEqual(sv.state(st, CFG, {})["print"],
                         {"state": "error", "file": "kiln-edge/x.gcode", "test": True,
                          "message": "no"})
        self.assertFalse(sv.print_state(dict(st, print_stats={"filename": "a.gcode"}))["test"])
        self.assertEqual(sv.print_state({}), {"state": "", "file": "", "test": False, "message": ""})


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


# Happy Hare driving the IFS: no printer.ifs / ifs_materials, its gate map
HH_STATUS = {k: v for k, v in STATUS.items() if k not in ("ifs", "ifs_materials")}
HH_STATUS["mmu"] = {
    "gate": 1, "filament": "Loaded", "action": "Idle", "num_gates": 4,
    "gate_status": [1, 2, 0, -1],
    "gate_material": ["PLA", "PETG", "", "TPU"],
    "gate_color": ["ff0000", "#00ff00", "", "blue"],
    "gate_temperature": [215, 240, 200, 225],
    "gate_vendor": ["", "Acme", "", ""],
    "gate_filament_name": ["", "Clear", "", ""],
    "gate_spool_id": [-1, 40, -1, 7]}


class HappyHare(unittest.TestCase):
    def status(self, **mmu):
        import copy
        st = copy.deepcopy(HH_STATUS)
        st["mmu"].update(mmu)
        return st

    def test_engine(self):
        self.assertEqual(sv.engine(STATUS), "ifs")
        self.assertEqual(sv.engine(HH_STATUS), "mmu")
        self.assertEqual(sv.engine({}), "")
        # both there (never on a printer): Kiln's IFS wins
        self.assertEqual(sv.engine(dict(STATUS, mmu=HH_STATUS["mmu"])), "ifs")

    def test_loaded_slot(self):
        self.assertEqual(sv.loaded_slot(STATUS), 2)
        self.assertEqual(sv.loaded_slot(HH_STATUS), 2)
        self.assertEqual(sv.loaded_slot(self.status(gate=0)), 1)
        for gate, fil in ((1, "Unloaded"), (1, "Unknown"), (-1, "Loaded"),
                          (-2, "Loaded"), (None, "Loaded")):
            self.assertEqual(sv.loaded_slot(self.status(gate=gate, filament=fil)), 0,
                             (gate, fil))
        # a gate past the four Kiln Edge tunes is a slot all the same: the
        # change to it has to be seen
        self.assertEqual(sv.loaded_slot(self.status(gate=4)), 5)
        self.assertEqual(sv.loaded_slot({}), 0)

    def test_slots(self):
        sl = sv.slots(HH_STATUS)
        self.assertEqual([sl[n]["material"] for n in (1, 2, 3, 4)], ["PLA", "PETG", "", "TPU"])
        self.assertEqual(sl[2]["color"], "00ff00")
        self.assertEqual((sl[2]["vendor"], sl[2]["name"], sl[2]["spool_id"]),
                         ("Acme", "Clear", "40"))
        self.assertEqual(sl[1]["spool_id"], "")
        self.assertEqual(sl[2]["filament_id"], "")
        self.assertEqual(sl[1]["temp"], 215)
        self.assertEqual([sl[n]["inserted"] for n in (1, 2, 3, 4)], [True, True, False, False])
        self.assertEqual([sl[n]["loaded"] for n in (1, 2, 3, 4)], [False, True, False, False])
        # a short or missing list: empty slots, no error
        st = self.status(gate_material=["PLA"], gate_color=None)
        self.assertEqual(sv.slots(st)[4]["material"], "")

    def test_saved_result_found(self):
        # a record saved under brand and name (or type) is found for the gate
        self.assertEqual(store.keys_for(sv.slots(HH_STATUS)[2]),
                         ["name:acme|clear|petg", "type:PETG"])

    def test_busy(self):
        self.assertFalse(sv.ifs_busy(HH_STATUS))
        self.assertTrue(sv.ifs_busy(self.status(action="Loading")))
        self.assertTrue(sv.ifs_busy(dict(STATUS, ifs=dict(STATUS["ifs"], busy=True))))
        self.assertFalse(sv.ifs_busy({}))
        self.assertTrue(sv.state(self.status(action="Purging"), CFG, {})["ifs_busy"])

    def test_load_first(self):
        self.assertIsNone(sv.load_first(HH_STATUS, 2, 240))
        # the gate itself (GATE=, not the tool map), heated first
        self.assertEqual(sv.load_first(HH_STATUS, 4, 225), "M104 S225\nMMU_CHANGE_TOOL GATE=3")
        self.assertEqual(sv.load_first(self.status(filament="Unloaded"), 2, 240),
                         "M104 S240\nMMU_CHANGE_TOOL GATE=1")

    def test_test_print_header(self):
        _, text, _ = sv.make_test(HH_STATUS, CFG, {"slot": 2, "test": "flow"})
        head = text.split("\n")[:6]
        self.assertNotIn("IFS_MAP_TOOL", text)
        start = [ln for ln in head if ln.startswith("PRINT_START")]
        self.assertEqual(len(start), 1)
        self.assertTrue(start[0].endswith(' EXTRUDER=240 MATERIAL="PETG"'), start[0])
        self.assertIn("_KILN_EDGE_APPLY CHANNEL=2", text)
        # Kiln's IFS: as before
        _, text, _ = sv.make_test(STATUS, CFG, {"slot": 2, "test": "flow"})
        self.assertIn("IFS_MAP_TOOL TOOL=0 SLOT=2\nPRINT_START BED=", text)
        self.assertIn("EXTRUDER=240 TOOL=0", text)

    def test_status_objects(self):
        self.assertEqual(sv.STATUS_OBJECTS["mmu"], sv.MMU_FIELDS)
        for f in ("gate", "filament", "action", "gate_material", "gate_status"):
            self.assertIn(f, sv.MMU_FIELDS)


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

    def test_apply_lines_retraction(self):
        cur = {"pa1": -1, "pa2": -1, "pa3": -1, "pa4": -1, "retract1": -1, "retract2": 0.5,
               "retract3": -1, "retract4": -1, "retraction": 0}
        none = dict.fromkeys((1, 2, 3, 4))
        self.assertEqual(sv.apply_lines(none, cur, {1: 0.35, 2: None}, True), [
            "SET_GCODE_VARIABLE MACRO=_KILN_EDGE_APPLY VARIABLE=retract1 VALUE=0.3500",
            "SET_GCODE_VARIABLE MACRO=_KILN_EDGE_APPLY VARIABLE=retract2 VALUE=-1",
            "SET_GCODE_VARIABLE MACRO=_KILN_EDGE_APPLY VARIABLE=retraction VALUE=1"])
        # Klipper not restarted since the update: only what its macro has
        old = {k: v for k, v in cur.items() if k.startswith("pa")}
        self.assertEqual(sv.apply_lines(none, old, {1: 0.35}, True), [])

    def test_retraction_state(self):
        cfg = {"firmware_retraction": {"retract_length": 0.7, "retract_speed": 35}}
        st = {"firmware_retraction": {"retract_length": 0.35}, "print_stats": {"state": "printing"},
              "gcode_macro _KILN_EDGE_RETRACT": {"last": 0.7, "held": 1}}
        self.assertEqual(sv.retraction_state(st, cfg, True), {
            "available": True, "on": True, "live": 0.35, "configured": 0.7, "speed": 35,
            "by_hand": True})
        self.assertFalse(sv.retraction_state(st, cfg, False)["on"])
        # no [firmware_retraction]: never on
        self.assertEqual(sv.retraction_state({}, {}, True)["on"], False)
        self.assertEqual(sv.retraction_state({}, {}, True)["available"], False)

    def test_printing(self):
        self.assertFalse(sv.is_printing(STATUS))
        self.assertTrue(sv.is_printing({"print_stats": {"state": "paused"}}))


class Beds(unittest.TestCase):
    """Every printer's bed (bed_mesh, limits as Kiln OS's configs have them)."""
    BEDS = {
        "ad5x": (dict(mesh_min=[0, 0], mesh_max=[215, 215]), "corexy", -20, 130, (107.5, 107.5)),
        "creator5": (dict(mesh_min=[0, 0], mesh_max=[242, 250]), "corexy", -5, 120, (121, 125)),
        "neptune4max": (dict(mesh_min="10,21", mesh_max="397,404"), "cartesian", -2, 120, (203.5, 212.5)),
        "snapmakeru1": (dict(mesh_min=[3, 3], mesh_max=[267, 267]), "corexy", 0, 100, (135, 135)),
        "ad5m": (dict(mesh_min=[-105, -105], mesh_max=[105, 105]), "corexy", -125, 130, (0, 0)),
        "flsunt1": (dict(mesh_radius=125, mesh_origin=[0, 0]), "delta", None, 130, (0, 0)),
        "flsunv400": (dict(mesh_radius=148.0), "delta", None, 120, (0, 0)),
    }

    def cfg(self, name):
        mesh, kin, xmin, bed, _ = self.BEDS[name]
        c = {"bed_mesh": mesh, "printer": {"kinematics": kin}, "heater_bed": {"max_temp": bed}}
        if xmin is not None:
            c["stepper_x"] = {"position_min": xmin}
        return c

    def test_centre(self):
        for name, row in self.BEDS.items():
            self.assertEqual(sv.bed_centre(self.cfg(name)), row[4], name)
        # no mesh, or one over a part of the bed
        self.assertEqual(sv.bed_centre({}), (110, 110))
        self.assertEqual(sv.bed_centre({"bed_mesh": {"mesh_min": [100, 100],
                                                          "mesh_max": [210, 210]}}), (110, 110))
        self.assertEqual(sv.bed_centre({"stepper_x": {"position_min": -125}}), (0, 0))
        self.assertEqual(sv.bed_centre({"printer": {"kinematics": "delta"}}), (0, 0))

    def test_every_test_stays_on_every_bed(self):
        for name, row in self.BEDS.items():
            cx, cy = sv.bed_centre(self.cfg(name))
            for test in gcode.GENERATORS:
                for mat in ("PLA", "ABS", "TPU"):
                    job = gcode.Job(1, mat, centre=(cx, cy), bed_max=row[3])
                    text, _ = gcode.make(test, job)
                    pts = [(float(a), float(b)) for a, b in
                           re.findall(r"^G1 X(\S+) Y(\S+) ", text, re.M)]
                    self.assertTrue(pts)
                    for x, y in pts:
                        if "mesh_radius" in row[0]:
                            self.assertLess(math.hypot(x, y), row[0]["mesh_radius"], (name, test))
                        else:
                            self.assertLess(max(abs(x - cx), abs(y - cy)), 100, (name, test))
                    self.assertLessEqual(job.bed, row[3] - 5, (name, mat))
                    self.assertIn("PRINT_START BED=%d " % job.bed, text)

    def test_round(self):
        def cfg(mesh, **pr):
            return {"bed_mesh": mesh, "printer": dict({"kinematics": "delta"}, **pr)}
        t1 = cfg({"mesh_radius": 125}, print_radius=133.0)
        v400 = cfg({"mesh_radius": 148.0}, print_radius=152.0)
        self.assertEqual(sv.bed_radius(t1), 130)
        self.assertEqual(sv.bed_radius(v400), 152)
        self.assertEqual(sv.bed_radius(cfg({}, delta_radius=140)), 140)
        self.assertEqual(sv.bed_radius(cfg({"mesh_radius": 50}, print_radius=133)), 133)
        for name in ("ad5x", "ad5m", "neptune4max"):
            self.assertEqual(sv.bed_radius(self.cfg(name)), 0, name)
        # every test at every nozzle fits both FLSUNs, 15 mm from the edge
        for c in (t1, v400):
            r = sv.bed_radius(c)
            for test in gcode.GENERATORS:
                for nozzle in (0.25, 0.4, 0.6, 0.8):
                    text, _ = gcode.make(test, gcode.Job(1, "PLA", nozzle, centre=(0, 0), radius=r))
                    for x, y in re.findall(r"^G1 X(\S+) Y(\S+) ", text, re.M):
                        self.assertLessEqual(math.hypot(float(x), float(y)), r - gcode.MARGIN + 0.01)
        # a small delta: no print past the plate, and a reason
        with self.assertRaisesRegex(gcode.GcodeError, "round bed"):
            gcode.make("pressure_advance", gcode.Job(1, "PLA", centre=(0, 0), radius=80))

    def test_moved_only(self):
        # another bed changes where a test prints, not what
        a = gcode.make("flow", gcode.Job(1, "PLA"))[0]
        b = gcode.make("flow", gcode.Job(1, "PLA", centre=(0, 0)))[0]
        self.assertEqual(re.findall(r" E\S+", a), re.findall(r" E\S+", b))
        self.assertNotEqual(a, b)


if __name__ == "__main__":
    unittest.main()
