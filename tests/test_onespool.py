#!/usr/bin/env python3
"""A printer with one filament and no changer: the names its PRINT_START
takes, the test print's start without any IFS or Happy Hare command, the
filament picked on the page or followed from Spoolman, its values set when
it is picked and when a print starts; several tools refused. Klipper's API
answers for objects a printer doesn't have, with every field None: they
don't count. tests/test_onespool_klippy.py has the printers' own configs.

usage: python3 tests/test_onespool.py
"""
import copy
import os
import shutil
import tempfile
import unittest

import kedge  # noqa: F401
from kiln_edge_lib import service as sv
from kiln_edge_lib import store
from test_component import ServerError, K, Config, Req, Server, run

START = """
{% set p = params %}
{% set bed = (p.BED_TEMP or p.BED or printer.heater_bed.target or 60)|float %}
{% set ext = (p.EXTRUDER_TEMP or p.EXTRUDER or printer.extruder.target or 200)|float %}
{% set mesh = p.BED_MESH|default('adaptive') %}
"""
CFG = {"extruder": {"pressure_advance": 0.027, "max_temp": 310, "nozzle_diameter": 0.4},
       "printer": {"max_velocity": 250, "kinematics": "cartesian"},
       "heater_bed": {"max_temp": 120},
       "bed_mesh": {"mesh_min": [10, 21], "mesh_max": [397, 404]},
       "firmware_retraction": {"retract_length": 0.0},
       "gcode_macro print_start": {"gcode": START}}
STATUS = {
    "print_stats": {"state": "standby", "filename": "", "message": ""},
    "extruder": {"pressure_advance": 0.027, "temperature": 20, "target": 0},
    "kiln_plugins": {"enabled": ["edge", "webslicer"], "api_version": "1.31", "host": "klippy"},
    "kiln_nozzle": {"size": 0.6},
    "gcode_macro _KILN_EDGE_APPLY": dict(
        {"pa%d" % n: -1 for n in (1, 2, 3, 4)}, retraction=0,
        **{"retract%d" % n: -1 for n in (1, 2, 3, 4)}),
    "gcode_macro _KILN_EDGE_RETRACT": {"last": -1, "held": 0},
    "firmware_retraction": {"retract_length": 0.0},
    "save_variables": {"variables": {}},
}
PETG = {"material": "PETG", "vendor": "Acme", "name": "Clear", "temp": 235, "bed_temp": 75}
SPOOL = {"id": 7, "filament": {
    "id": 3, "name": "Deep Red", "vendor": {"name": "Acme"}, "material": "PLA",
    "color_hex": "aa0000", "settings_extruder_temp": 215, "settings_bed_temp": 55}}


def asked(status, objects):
    """What Klipper's API answers: None for every field it doesn't know."""
    return {k: copy.deepcopy(status[k]) if k in status else {f: None for f in fields or ()}
            for k, fields in objects.items()}


def one(filament=None, cfg=None, **status):
    st = sv.present(asked(dict(STATUS, **status), sv.STATUS_OBJECTS))
    return sv.add_single(st, cfg or CFG, PETG if filament is None else filament)


class Service(unittest.TestCase):
    def test_objects_not_there(self):
        self.assertEqual(sv.engine(asked(STATUS, sv.STATUS_OBJECTS)), "ifs")   # the trap
        st = sv.present(asked(STATUS, sv.STATUS_OBJECTS))
        self.assertEqual(sv.engine(st), "")
        self.assertNotIn("ifs", st)
        self.assertEqual(st["ad5x_nozzle"], {"size": 0.6})
        # an idle IFS or Happy Hare is there
        for k, v in (("ifs", {"channel": 0, "busy": False}),
                     ("mmu", {"gate": -1, "filament": "Unloaded"})):
            st = sv.present(asked(dict(STATUS, **{k: v}), sv.STATUS_OBJECTS))
            self.assertEqual(sv.engine(st), k)
            self.assertIs(sv.add_single(st, CFG, PETG), st)

    def test_klipper_not_answering(self):
        self.assertEqual(sv.add_single({}, CFG, PETG), {})

    def test_start_names(self):
        def names(text):
            return sv.start_names({"gcode_macro print_start": {"gcode": text}})
        self.assertEqual(sv.start_names(CFG), ("BED", "EXTRUDER"))
        self.assertEqual(names("M140 S{params.BED_TEMP}\nM109 S{params.EXTRUDER_TEMP|float}"),
                         ("BED_TEMP", "EXTRUDER_TEMP"))
        self.assertEqual(names("M140 S{params['BED']}\nM109 S{params[\"HOTEND\"]}"),
                         ("BED", "HOTEND"))
        # BED_MESH= is no temperature, printer.extruder no parameter
        self.assertIsNone(names("{params.BED_MESH} {params.EXTRUDER}"))
        self.assertIsNone(names("M140 S{params.BED}\nM109 S{printer.extruder.target}"))
        self.assertIsNone(sv.start_names({}))

    def test_file(self):
        fn, text, lay = sv.make_test(one(), CFG, {"slot": 1, "test": "flow"})
        self.assertEqual(fn, "kiln-edge/petg-flow.gcode")
        self.assertIn('\nPRINT_START BED=75 EXTRUDER=235 MATERIAL="PETG"\n', text)
        self.assertNotRegex(text, r"IFS|MMU|TOOL=|slot 1")
        self.assertIn("_KILN_EDGE_APPLY CHANNEL=1 RESET=1\nPRINT_END\n", text)
        self.assertEqual(lay["nozzle"], 0.6)
        cfg = dict(CFG, **{"gcode_macro print_start": {
            "gcode": "{params.BED_TEMP} {params.EXTRUDER_TEMP}"}})
        _, text, _ = sv.make_test(one(cfg=cfg), cfg, {"slot": 1, "test": "flow"})
        self.assertIn('\nPRINT_START BED_TEMP=75 EXTRUDER_TEMP=235 MATERIAL="PETG"\n', text)

    def test_nothing_to_load_or_check(self):
        self.assertIsNone(sv.load_first(one(), 1, 235))
        self.assertEqual(sv.filament_check(one(), CFG, 1, 9999), ("", ""))
        self.assertFalse(sv.ifs_busy(one()))

    def test_not_picked(self):
        st = one({})
        self.assertEqual(sv.engine(st), "one")
        self.assertEqual(sv.loaded_slot(st), 0)
        self.assertEqual(sv.state(st, CFG, {})["slots"][0]["material"], "")
        with self.assertRaisesRegex(sv.ServiceError, "Pick the filament"):
            sv.make_test(st, CFG, {"slot": 1, "test": "flow"})

    def test_first_layer_only_with_kilns_z_offset(self):
        self.assertNotIn("first_layer", sv.plan("PLA", "full", one()))
        self.assertNotIn("first_layer", [t["id"] for t in sv.state(one(), CFG, {})["tests"]])
        with self.assertRaisesRegex(sv.ServiceError, "Z offset"):
            sv.make_test(one(), CFG, {"slot": 1, "test": "first_layer"})
        z = {"save_variables": {"variables": {"zoffset": {"z": 0.04}}},
             "gcode_macro SET_GCODE_OFFSET": {"min_z": -1.0, "max_z": 1.0}}
        self.assertEqual(sv.plan("PLA", "full", one(**z))[0], "first_layer")
        sv.make_test(one(**z), CFG, {"slot": 1, "test": "first_layer"})
        z.pop("gcode_macro SET_GCODE_OFFSET")     # Klipper's own: saves nothing
        self.assertNotIn("first_layer", sv.plan("PLA", "full", one(**z)))

    def test_refused(self):
        for k in ("extruder1", "kiln_tools", "toolchanger"):
            cfg = dict(CFG, **{k: {}})
            st = one(cfg=cfg)
            self.assertEqual(sv.engine(st), "")
            self.assertIn("several tools", sv.state(st, cfg, {})["refused"])
            with self.assertRaisesRegex(sv.ServiceError, "several tools"):
                sv.make_test(st, cfg, {"slot": 1, "test": "flow", "material": "PLA"})
        cfg = {k: v for k, v in CFG.items() if k != "gcode_macro print_start"}
        self.assertIn("PRINT_START", one(cfg=cfg)["refused"])

    def test_clean_filament(self):
        f = sv.clean_filament({"material": " PETG\nM112 ", "name": "a;b", "color": "#12ab34",
                               "temp": "235", "bed_temp": ""})
        self.assertEqual((f["material"], f["name"], f["color"], f["temp"], f["bed_temp"]),
                         ("PETG M112", "a b", "12ab34", 235, 0))
        for bad in ({}, {"material": " "}, {"material": "PLA", "temp": 900},
                    {"material": "PLA", "temp": "hot"}, {"material": "PLA", "bed_temp": 5}):
            with self.assertRaises(sv.ServiceError, msg=bad):
                sv.clean_filament(bad)

    def test_spool(self):
        f = sv.spool_filament(SPOOL)
        self.assertEqual((f["material"], f["vendor"], f["name"], f["filament_id"], f["spool_id"],
                          f["temp"], f["bed_temp"], f["color"]),
                         ("PLA", "Acme", "Deep Red", "3", "7", 215, 55, "aa0000"))
        self.assertEqual(sv.spool_filament({"id": 1, "filament": {"id": 2}}), {})
        self.assertEqual(sv.spool_filament({"id": 1, "filament": {"material": "PLA"}})["temp"], 0)


class Spoolman:
    """Moonraker's component as far as Kiln Edge uses it."""
    spoolman_url = "http://192.0.2.5:7912/api"

    def __init__(self, spools, active=None):
        self.spools, self.spool_id, self.http_client, self.asked = spools, active, self, 0

    async def get(self, url, **kw):
        self.asked += 1
        spool = self.spools.get(int(url.rsplit("/", 1)[1]))

        class Response:
            def raise_for_status(self):
                if spool is None:
                    raise OSError("404")

            def json(self):
                return spool
        assert url.startswith(Spoolman.spoolman_url + "/v1/spool/")
        return Response()


class Component(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        for d in ("config", "gcodes"):
            os.makedirs(os.path.join(self.tmp, d))
        self.status = copy.deepcopy(STATUS)
        self.status["configfile"] = {"settings": copy.deepcopy(CFG)}
        self.server = Server(self.tmp, self.status)
        self.kl = self.server.comps["klippy_apis"]
        self.db = self.server.comps["database"]

        async def query(objects, callback=None):
            self.kl.subs.append(callback)
            return asked(self.kl.status, objects)
        self.kl.query_objects = self.kl.subscribe_objects = query
        self.c = K.load_component(Config(self.server))

    def call(self, path, args=None):
        return run(self.server.endpoints["/server/kiln_edge/" + path]["cb"](Req(args)))

    def ready(self):
        run(self.server.events["server:klippy_ready"]())
        self.kl.gcode.clear()

    def test_pick_test_save_apply(self):
        run(self.server.events["server:klippy_ready"]())
        self.assertEqual(self.kl.gcode, [])       # nothing picked: nothing set
        run(self.c._on_update({"print_stats": {"state": "printing", "filename": "a.gcode"}}, 0))
        self.assertEqual(self.kl.gcode, [])
        run(self.c._on_update({"print_stats": {"state": "complete"}}, 0))
        self.assertEqual(self.call("filament", PETG)["filament"]["material"], "PETG")
        st = self.call("state")
        self.assertEqual((st["engine"], len(st["slots"]), st["slots"][0]["save_key"]),
                         ("one", 1, "name:acme|clear|petg"))
        self.assertTrue(st["api_ok"])
        self.kl.gcode.clear()
        r = self.call("test", {"slot": 1, "test": "pressure_advance", "start": True})
        self.assertEqual(self.kl.gcode, ['SDCARD_PRINT_FILE FILENAME="%s"' % r["filename"]])
        self.kl.gcode.clear()
        r = self.call("save", {"slot": 1, "values": {"pa": 0.05}, "tests": ["pressure_advance"]})
        self.assertEqual(list(r["saved"])[0], "pa")
        self.assertIn("0.6", self.db.ns[store.NAMESPACE]["name:acme|clear|petg"]["nozzles"])
        self.assertEqual(self.kl.gcode, [
            "SET_GCODE_VARIABLE MACRO=_KILN_EDGE_APPLY VARIABLE=pa1 VALUE=0.0500\n"
            "_KILN_EDGE_APPLY CHANNEL=1"])
        self.status["gcode_macro _KILN_EDGE_APPLY"]["pa1"] = 0.05
        # a print starts
        self.kl.gcode.clear()
        run(self.c._on_update({"print_stats": {"state": "printing", "filename": "a.gcode"}}, 0))
        self.assertEqual(self.kl.gcode, ["_KILN_EDGE_APPLY CHANNEL=1 RESET=1"])
        # another filament, nothing saved for it: the printer's own value
        self.kl.gcode.clear()
        self.call("filament", {"material": "ABS"})
        self.assertEqual(self.kl.gcode, [
            "SET_GCODE_VARIABLE MACRO=_KILN_EDGE_APPLY VARIABLE=pa1 VALUE=-1\n"
            "_KILN_EDGE_APPLY CHANNEL=1"])

    def test_retraction_switch(self):
        self.ready()
        self.call("filament", PETG)
        self.kl.gcode.clear()
        self.call("retraction", {"on": True})
        self.assertEqual(self.kl.gcode[-1], "_KILN_EDGE_APPLY CHANNEL=1 PA=0")

    def test_no_firmware_retraction(self):
        del self.status["firmware_retraction"]
        self.ready()
        with self.assertRaisesRegex(ServerError, "firmware_retraction"):
            self.call("retraction", {"on": True})

    def test_refused(self):
        self.status["configfile"]["settings"]["extruder1"] = {}
        self.ready()
        self.assertIn("several tools", self.call("state")["refused"])
        for path, args in (("filament", PETG), ("test", {"slot": 1, "test": "flow", "start": True})):
            with self.assertRaisesRegex(ServerError, "several tools"):
                self.call(path, args)
        run(self.c._on_update({"print_stats": {"state": "printing", "filename": "a.gcode"}}, 0))
        self.assertEqual(self.kl.gcode, [])

    def test_not_for_the_ifs(self):
        self.status["ifs"] = {"channel": 1, "busy": False}
        self.ready()
        with self.assertRaisesRegex(ServerError, "slots"):
            self.call("filament", PETG)

    def test_spoolman(self):
        self.ready()
        with self.assertRaisesRegex(ServerError, "no active spool"):
            self.call("filament", {"spoolman": True})
        petg = copy.deepcopy(SPOOL)
        petg["filament"].update(id=4, material="PETG")
        sm = self.server.comps["spoolman"] = Spoolman({7: SPOOL, 8: petg}, 7)
        st = self.call("state")
        self.assertEqual((st["spool"]["material"], st["follows_spool"]), ("PLA", False))
        self.call("state")
        self.assertEqual(sm.asked, 1)             # not at every refresh of the page
        changed = self.server.events["spoolman:active_spool_set"]
        run(changed({"spool_id": 7}))             # not followed: nothing
        self.assertNotIn(store.PRINTER_NAMESPACE, self.db.ns)
        self.call("filament", {"spoolman": True})
        self.assertEqual(self.call("state")["slots"][0]["save_key"], "id:3")
        self.assertTrue(self.call("state")["follows_spool"])
        sm.spool_id = 8
        run(changed({"spool_id": 8}))
        self.assertEqual(self.call("state")["slots"][0]["save_key"], "id:4")
        # no spool, or one Spoolman can't tell: no filament, the printer's own values
        for sid in (None, 99):
            sm.spool_id = sid
            self.kl.gcode.clear()
            run(changed({"spool_id": sid}))
            self.assertEqual(self.call("state")["slots"][0]["material"], "")
            self.assertEqual(self.kl.gcode, ["_KILN_EDGE_APPLY CHANNEL=1"])
        # changed while Klipper was off
        sm.spool_id = 7
        self.ready()
        self.assertEqual(self.call("state")["slots"][0]["material"], "PLA")
        # picked by hand: no longer followed
        self.call("filament", PETG)
        sm.spool_id = 8
        run(changed({"spool_id": 8}))
        self.assertEqual(self.call("state")["slots"][0]["name"], "Clear")


class HappyHareOnKlipper(unittest.TestCase):
    """The same trap with Happy Hare: printer.ifs, not there, as None."""
    def test_engine(self):
        st = sv.present(asked({"mmu": {"gate": 1, "filament": "Loaded"}}, sv.STATUS_OBJECTS))
        self.assertEqual((sv.engine(st), sv.loaded_slot(st)), ("mmu", 2))


if __name__ == "__main__":
    unittest.main()
