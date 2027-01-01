#!/usr/bin/env python3
"""moonraker/components/kiln_edge.py with a stand-in Moonraker: the page
without login and the API with it; a test print written to gcodes/
kiln-edge/ and started only when asked and idle; a save stored per
filament with HelixScreen's and (when asked) Kiln Fire's records merged;
_KILN_EDGE_APPLY's variables sent when Klipper is ready and when a slot
changes, the loaded slot's pressure advance applied when it changes and
when a print starts, except during a test print; the same with Happy Hare
driving the IFS (printer.mmu); the Mainsail entry; KILN_EDGE's link.

usage: python3 tests/test_component.py
"""
import asyncio
import copy
import importlib.util
import json
import os
import shutil
import tempfile
import unittest

import kedge

spec = importlib.util.spec_from_file_location(
    "kiln_edge", os.path.join(kedge.PLUGIN, "moonraker", "components", "kiln_edge.py"))
K = importlib.util.module_from_spec(spec)
spec.loader.exec_module(K)

STATUS = {
    "ifs": {"channel": 2, "inserted": [1, 1, 0, 0], "colors": ["", "", "", ""], "busy": False},
    "ifs_materials": {"slots": {
        "1": {"type": "PLA", "temp": 210},
        "2": {"type": "PETG", "temp": 240, "vendor": "Acme", "name": "Clear",
              "filament_id": 12, "spool_id": 40}}},
    "ad5x_nozzle": {"size": 0.4},
    "print_stats": {"state": "standby", "filename": ""},
    "extruder": {"pressure_advance": 0.04},
    "ad5x_plugins": {"enabled": ["edge", "webslicer"], "api_version": "1.15"},
    "gcode_macro _KILN_EDGE_APPLY": {"pa1": -1, "pa2": -1, "pa3": -1, "pa4": -1,
                                     "retract1": -1, "retract2": -1, "retract3": -1,
                                     "retract4": -1, "retraction": 0},
    "gcode_macro _KILN_EDGE_RETRACT": {"last": -1, "held": 0},
    "firmware_retraction": {"retract_length": 0.7},
    "configfile": {"settings": {"extruder": {"pressure_advance": 0.04, "max_temp": 350},
                                "printer": {"max_velocity": 600},
                                "firmware_retraction": {"retract_length": 0.7}}},
}


class ServerError(Exception):
    def __init__(self, msg, code=400):
        super().__init__(msg)
        self.status_code = code


class Klippy:
    def __init__(self, status):
        self.status = status
        self.gcode = []
        self.subs = []

    async def query_objects(self, objects):
        return {k: copy.deepcopy(v) for k, v in self.status.items() if k in objects}

    async def subscribe_objects(self, objects, callback=None):
        self.subs.append(callback)
        return {k: copy.deepcopy(v) for k, v in self.status.items() if k in objects}

    async def run_gcode(self, script):
        self.gcode.append(script)


class KlippyZ(Klippy):
    """Kiln's SET_GCODE_OFFSET as far as the save goes: idle, a Z= inside
    min_z..max_z is saved without the drift; else nothing is saved."""

    def __init__(self, status, refuse=False):
        super().__init__(status)
        self.refuse = refuse

    async def run_gcode(self, script):
        await super().run_gcode(script)
        if script.startswith("SET_GCODE_OFFSET Z=") and not self.refuse:
            z = float(script.split("Z=")[1].split()[0])
            drift = self.status.get("gcode_macro _CHECK_Z_APPLY", {}).get("drift", 0)
            self.status.setdefault("save_variables", {"variables": {}})
            self.status["save_variables"]["variables"]["zoffset"] = {"z": round(z - drift, 4)}


class DB:
    def __init__(self):
        self.ns = {}

    async def get_item(self, ns, key=None, default=None):
        if key is None:
            return copy.deepcopy(self.ns[ns]) if ns in self.ns else default
        return copy.deepcopy(self.ns.get(ns, {}).get(key, default))

    async def insert_item(self, ns, key, value):
        self.ns.setdefault(ns, {})[key] = copy.deepcopy(value)

    async def delete_item(self, ns, key):
        del self.ns[ns][key]


class FM:
    def __init__(self, d):
        self.d = d

    def get_directory(self, root):
        return os.path.join(self.d, root)


class Machine:
    def get_system_info(self):
        return {"network": {"wlan0": {"ip_addresses": [
            {"family": "ipv4", "address": "192.0.2.10", "is_link_local": False}]}}}


class Server:
    def __init__(self, d, status):
        self.endpoints, self.remote, self.events = {}, {}, {}
        self.comps = {"file_manager": FM(d), "klippy_apis": Klippy(status),
                      "machine": Machine(), "database": DB()}

    def register_endpoint(self, path, methods, cb, wrap_result=True, content_type=None,
                          auth_required=True, **kw):
        self.endpoints[path] = dict(methods=methods, cb=cb, wrap=wrap_result,
                                    ctype=content_type, auth=auth_required)

    def register_remote_method(self, name, cb):
        self.remote[name] = cb

    def register_event_handler(self, name, cb):
        self.events[name] = cb

    def lookup_component(self, name, default=None):
        return self.comps.get(name, default)

    def error(self, msg, code=400):
        return ServerError(msg, code)


class Config:
    def __init__(self, server):
        self.server = server

    def get_server(self):
        return self.server

    def getboolean(self, name, default):
        return default


class Req:
    def __init__(self, args=None):
        self.args = args or {}

    def get_args(self):
        return self.args

    def get_int(self, k, default=None):
        return int(self.args.get(k, default))

    def get_str(self, k, default=KeyError):
        v = self.args.get(k, default)
        if v is KeyError:
            raise ServerError("no %s" % k)
        return v if v is None else str(v)


def run(coro):
    return asyncio.run(coro)


class Component(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        for d in ("config", "gcodes"):
            os.makedirs(os.path.join(self.tmp, d))
        self.status = copy.deepcopy(STATUS)
        self.server = Server(self.tmp, self.status)
        self.c = K.load_component(Config(self.server))
        self.kl = self.server.comps["klippy_apis"]
        self.db = self.server.comps["database"]

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def call(self, path, args=None):
        return run(self.server.endpoints["/server/kiln_edge/" + path]["cb"](Req(args)))

    def test_endpoints(self):
        eps = self.server.endpoints
        for name in ("ui", "app.js", "art.js", "style.css"):
            self.assertFalse(eps["/server/kiln_edge/" + name]["auth"])
            self.assertFalse(eps["/server/kiln_edge/" + name]["wrap"])
        for name in ("state", "plan", "test", "save", "zoffset", "retraction", "orca", "records",
                     "forget"):
            self.assertTrue(eps["/server/kiln_edge/" + name]["auth"], name)
        self.assertIn("<title>Kiln Edge</title>", self.call("ui"))
        self.assertIn("kiln_edge_link", self.server.remote)

    def test_state_and_plan(self):
        st = self.call("state")
        self.assertEqual(st["slots"][1]["save_key"], "id:12")
        self.assertTrue(st["webslicer"])
        self.assertEqual(self.call("plan", {"slot": 2, "mode": "express"})["tests"],
                         ["pressure_advance", "flow", "retraction"])
        with self.assertRaises(ServerError):
            self.call("plan", {"slot": 2, "mode": "slow"})

    def test_make_without_start(self):
        r = self.call("test", {"slot": 2, "test": "flow"})
        self.assertFalse(r["started"])
        path = os.path.join(self.tmp, "gcodes", r["filename"])
        with open(path) as f:
            self.assertIn("IFS_MAP_TOOL TOOL=0 SLOT=2", f.read())
        self.assertTrue(r["filename"].startswith("kiln-edge/"))
        self.assertEqual(self.kl.gcode, [])

    def test_start(self):
        r = self.call("test", {"slot": 2, "test": "flow", "start": True})
        self.assertTrue(r["started"])
        self.assertEqual(self.kl.gcode, ['SDCARD_PRINT_FILE FILENAME="%s"' % r["filename"]])

    def test_spool_run_out(self):
        # slot 2 empty at the IFS, its strand in the toolhead: a short test
        # is made for the slot's own tool, with a warning; a long one, or one
        # of an empty slot, never starts (goldfinv's log: it stopped at once)
        self.status["ifs"].update(connected=True, loaded_channels=[1], loaded_source="kiln")
        self.status["filament_switch_sensor toolhead"] = {"enabled": True, "filament_detected": True}
        self.status["configfile"]["settings"]["ifs"] = {"load_length": 1000.0}
        run(self.server.events["server:klippy_ready"]())
        self.kl.gcode.clear()
        r = self.call("test", {"slot": 2, "test": "pressure_advance", "start": True})
        self.assertEqual((r["started"], r["block"]), (True, ""))
        self.assertIn("run out", r["warning"])
        with open(os.path.join(self.tmp, "gcodes", r["filename"])) as f:
            self.assertIn("IFS_MAP_TOOL TOOL=1 SLOT=2", f.read())
        self.assertEqual(self.kl.gcode, ['SDCARD_PRINT_FILE FILENAME="%s"' % r["filename"]])
        self.kl.gcode.clear()
        for why, change in (("needs about", {}), ("empty at the IFS", {"channel": 1, "loaded_channels": [1]})):
            self.status["ifs"].update(change)
            # still made, for the drawing to pick from after a print
            r = self.call("test", {"slot": 2, "test": "flow"})
            self.assertIn(why, r["block"])
            self.assertTrue(r["layout"]["items"])
            with self.assertRaises(ServerError) as e:
                self.call("test", {"slot": 2, "test": "flow", "start": True})
            self.assertEqual(e.exception.status_code, 409)
            self.assertIn(why, str(e.exception))
        self.assertEqual(self.kl.gcode, [])

    def test_next_test_starts_after_a_finished_one(self):
        # nothing in the plugin holds the printer between two tests: a
        # finished, cancelled or stopped print is as good as none
        for state in ("complete", "cancelled", "error", "standby"):
            self.status["print_stats"] = {"state": state, "message": "",
                                          "filename": "kiln-edge/slot2-petg-pressure_advance.gcode"}
            self.assertFalse(self.call("state")["printing"])
            self.assertTrue(self.call("test", {"slot": 2, "test": "flow", "start": True})["started"])
        self.assertEqual(len(self.kl.gcode), 4)
        self.status["print_stats"]["state"] = "paused"
        self.assertEqual(self.call("state")["print"]["state"], "paused")
        with self.assertRaises(ServerError) as e:
            self.call("test", {"slot": 2, "test": "flow", "start": True})
        self.assertIn("paused", str(e.exception))

    def test_refused_while_busy(self):
        self.status["print_stats"]["state"] = "printing"
        with self.assertRaises(ServerError) as e:
            self.call("test", {"slot": 2, "test": "flow", "start": True})
        self.assertEqual(e.exception.status_code, 409)
        self.status["print_stats"]["state"] = "standby"
        self.status["ifs"]["busy"] = True
        with self.assertRaises(ServerError):
            self.call("test", {"slot": 2, "test": "flow", "start": True})
        self.assertEqual(self.kl.gcode, [])
        with self.assertRaises(ServerError):
            self.call("test", {"slot": 3, "test": "flow"})

    def test_save(self):
        self.db.ns["helix-screen"] = {"pressure_advance": {"filaments": {"7": {"k": 0.02}}},
                                      "other": 1}
        self.db.ns["webslicer"] = {"tune": {"quality": "fine"}}
        r = self.call("save", {"slot": 2, "values": {"pa": 0.045, "flow": 0.98, "retract": 0.8},
                               "tests": ["pressure_advance", "flow"], "webslicer": True})
        self.assertEqual(r["key"], "id:12")
        self.assertEqual(r["also"], ["HelixScreen", "Kiln Fire"])
        rec = self.db.ns["kiln_edge"]["id:12"]
        self.assertEqual(rec["nozzles"]["0.4"]["pa"], 0.045)
        helix = self.db.ns["helix-screen"]
        self.assertEqual(helix["other"], 1)
        self.assertEqual(set(helix["pressure_advance"]["filaments"]), {"7", "12"})
        tune = self.db.ns["webslicer"]["tune"]
        self.assertEqual(tune["quality"], "fine")
        self.assertEqual(tune["material"]["PETG"]["flow"], 98)
        self.assertEqual(tune["nozzle"]["0.4"]["machine"]["retract"], 0.8)
        # the slot's value goes to Klipper at once
        self.assertEqual(self.kl.gcode, [
            "SET_GCODE_VARIABLE MACRO=_KILN_EDGE_APPLY VARIABLE=pa2 VALUE=0.0450\n"
            "SET_GCODE_VARIABLE MACRO=_KILN_EDGE_APPLY VARIABLE=retract2 VALUE=0.8000\n"
            "_KILN_EDGE_APPLY CHANNEL=2"])

    def test_save_without_webslicer_or_pa(self):
        r = self.call("save", {"slot": 1, "values": {"flow": 0.97}, "tests": ["flow"]})
        self.assertEqual(r["also"], [])
        self.assertNotIn("webslicer", self.db.ns)
        self.assertNotIn("helix-screen", self.db.ns)
        with self.assertRaises(ServerError):
            self.call("save", {"slot": 1, "values": {"flow": 2}})

    def test_orca_and_forget(self):
        self.call("save", {"slot": 2, "values": {"temp": 245, "flow": 0.98}, "tests": []})
        p = self.call("orca", {"slot": 2})["profile"]
        self.assertEqual(p["nozzle_temperature"], ["245"])
        self.assertIn("id:12", self.call("records")["records"])
        # from the saved list: the same filament, whatever is loaded
        saved = self.call("orca", {"key": "id:12", "nozzle": "0.4"})["profile"]
        self.assertEqual((saved["name"], saved["nozzle_temperature"], saved["filament_flow_ratio"]),
                         (p["name"], ["245"], ["0.980"]))
        self.assertEqual(self.call("orca", {"key": "id:12"})["profile"], saved)
        for bad in ({"key": "id:99"}, {"key": "id:12", "nozzle": "0.8"}):
            with self.assertRaises(ServerError):
                self.call("orca", bad)
        self.call("forget", {"key": "id:12"})
        self.assertEqual(self.call("records")["records"], {})
        with self.assertRaises(ServerError):
            self.call("forget", {"key": "id:12"})

    def test_ready_and_updates(self):
        self.db.ns["kiln_edge"] = {"type:PLA": {"nozzles": {"0.4": {"pa": 0.03}}}}
        run(self.server.events["server:klippy_ready"]())
        self.assertEqual(self.kl.gcode, [
            "SET_GCODE_VARIABLE MACRO=_KILN_EDGE_APPLY VARIABLE=pa1 VALUE=0.0300\n"
            "_KILN_EDGE_APPLY CHANNEL=2"])
        self.status["gcode_macro _KILN_EDGE_APPLY"]["pa1"] = 0.03
        cb = self.kl.subs[0]
        self.kl.gcode.clear()
        run(cb({"extruder": {"temperature": 200}}, 1.0))
        self.assertEqual(self.kl.gcode, [])
        # a slot change that didn't come through G-code
        self.status["ifs"]["channel"] = 1
        run(cb({"ifs": {"channel": 1}}, 2.0))
        self.assertEqual(self.kl.gcode, ["_KILN_EDGE_APPLY CHANNEL=1"])
        # a splitter's slot 5: the macro sets the printer's own value
        self.kl.gcode.clear()
        self.status["ifs"]["channel"] = 5
        run(cb({"ifs": {"channel": 5}}, 2.5))
        self.assertEqual(self.kl.gcode, ["_KILN_EDGE_APPLY CHANNEL=5"])
        # the filament in slot 1 changes: variables only
        self.kl.gcode.clear()
        self.status["ifs_materials"]["slots"]["1"]["type"] = "TPU"
        run(cb({"ifs_materials": {"slots": {}}}, 3.0))
        self.assertEqual(self.kl.gcode, [
            "SET_GCODE_VARIABLE MACRO=_KILN_EDGE_APPLY VARIABLE=pa1 VALUE=-1"])

    def test_no_apply_during_test_print(self):
        self.db.ns["kiln_edge"] = {"type:PLA": {"nozzles": {"0.4": {"pa": 0.03}}}}
        self.status["print_stats"] = {"state": "printing",
                                      "filename": "kiln-edge/slot1-pla-pressure_advance.gcode"}
        self.status["gcode_macro _KILN_EDGE_APPLY"]["pa1"] = 0.03
        self.status["ifs"]["channel"] = 1
        run(self.c.sync(apply_now=True))
        self.assertEqual(self.kl.gcode, [])
        self.status["print_stats"]["filename"] = "benchy.gcode"
        run(self.c.sync(apply_now=True))
        self.assertEqual(self.kl.gcode, ["_KILN_EDGE_APPLY CHANNEL=1"])

    def test_print_start_applies(self):
        # the first slot may have been loaded already: no slot change, but
        # the print start sets its value (the last print may have left another)
        run(self.server.events["server:klippy_ready"]())
        cb = self.kl.subs[0]
        self.kl.gcode.clear()
        self.status["print_stats"]["state"] = "printing"
        self.status["print_stats"]["filename"] = "benchy.gcode"
        run(cb({"print_stats": {"state": "printing"}}, 1.0))
        self.assertEqual(self.kl.gcode, ["_KILN_EDGE_APPLY CHANNEL=2 RESET=1"])
        # paused and resumed: not a new start
        self.kl.gcode.clear()
        for state in ("paused", "printing"):
            self.status["print_stats"]["state"] = state
            run(cb({"print_stats": {"state": state}}, 2.0))
        self.assertEqual(self.kl.gcode, [])
        # the same slot reported again: nothing
        run(cb({"ifs": {"channel": 2}}, 3.0))
        self.assertEqual(self.kl.gcode, [])

    def test_test_print_start_left_alone(self):
        run(self.server.events["server:klippy_ready"]())
        cb = self.kl.subs[0]
        self.kl.gcode.clear()
        self.status["print_stats"] = {"state": "printing",
                                      "filename": "kiln-edge/slot2-petg-flow.gcode"}
        run(cb({"print_stats": {"state": "printing"}}, 1.0))
        self.assertEqual(self.kl.gcode, [])

    def test_test_print_over(self):
        # finished or cancelled: the lengths and values it tried out go
        run(self.server.events["server:klippy_ready"]())
        cb = self.kl.subs[0]
        for end in ("complete", "cancelled"):
            name = "kiln-edge/slot2-petg-retraction.gcode"
            self.status["print_stats"] = {"state": "printing", "filename": name}
            run(cb({"print_stats": {"state": "printing", "filename": name}}, 1.0))
            self.kl.gcode.clear()
            self.status["print_stats"]["state"] = end
            run(cb({"print_stats": {"state": end}}, 2.0))
            self.assertEqual(self.kl.gcode, ["_KILN_EDGE_APPLY CHANNEL=2 RESET=1"])

    def test_retraction_switch(self):
        macro = self.status["gcode_macro _KILN_EDGE_APPLY"]
        run(self.server.events["server:klippy_ready"]())
        st = self.call("state")["retraction"]
        # off until switched on, also with a retraction saved for the slicer
        self.assertEqual((st["available"], st["on"], st["configured"]), (True, False, 0.7))
        self.call("save", {"slot": 2, "values": {"retract": 0.35}, "tests": []})
        self.assertFalse(any("retraction VALUE=1" in s for s in self.kl.gcode))
        macro["retract2"] = 0.35
        self.assertNotIn("SET_RETRACTION", self.tower())
        self.kl.gcode.clear()
        self.assertTrue(self.call("retraction", {"on": True})["on"])
        self.assertEqual(self.kl.gcode, [
            "SET_GCODE_VARIABLE MACRO=_KILN_EDGE_APPLY VARIABLE=retraction VALUE=1",
            "_KILN_EDGE_APPLY PA=0"])
        macro["retraction"] = 1
        self.assertTrue(self.call("state")["retraction"]["on"])
        self.assertIn("SET_RETRACTION", self.tower())
        # a resume: the retraction only, the pressure advance stays
        cb = self.kl.subs[0]
        self.kl.gcode.clear()
        for state in ("printing", "paused", "printing"):
            self.status["print_stats"] = {"state": state, "filename": "a.gcode"}
            run(cb({"print_stats": {"state": state, "filename": "a.gcode"}}, 1.0))
        self.assertEqual(self.kl.gcode, ["_KILN_EDGE_APPLY CHANNEL=2 RESET=1", "_KILN_EDGE_APPLY PA=0"])
        # off, with no slot loaded: the macro puts the printer's own back
        self.status["ifs"]["channel"] = 0
        self.kl.gcode.clear()
        self.assertFalse(self.call("retraction", {"on": False})["on"])
        self.assertEqual(self.kl.gcode[-1], "_KILN_EDGE_APPLY PA=0")

    def tower(self):
        r = self.call("test", {"slot": 2, "test": "retraction"})
        with open(os.path.join(self.tmp, "gcodes", r["filename"])) as f:
            return f.read()

    def test_retraction_switch_refused(self):
        with self.assertRaises(ServerError):
            self.call("retraction", {"on": "yes"})
        del self.status["gcode_macro _KILN_EDGE_APPLY"]["retraction"]
        with self.assertRaises(ServerError) as e:     # Klipper not restarted yet
            self.call("retraction", {"on": True})
        self.assertEqual(e.exception.status_code, 409)
        del self.status["firmware_retraction"]
        with self.assertRaises(ServerError):
            self.call("retraction", {"on": True})
        self.assertEqual(self.kl.gcode, [])
        self.assertNotIn("kiln_edge_printer", self.db.ns)

    def happy_hare(self):
        """Happy Hare drives the IFS: no printer.ifs / ifs_materials."""
        del self.status["ifs"]
        del self.status["ifs_materials"]
        self.status["mmu"] = {
            "gate": 1, "filament": "Loaded", "action": "Idle", "num_gates": 4,
            "gate_status": [1, 1, 0, 0], "gate_material": ["PLA", "PETG", "", ""],
            "gate_color": ["", "", "", ""], "gate_temperature": [210, 240, 0, 0],
            "gate_vendor": ["", "Acme", "", ""], "gate_filament_name": ["", "Clear", "", ""],
            "gate_spool_id": [-1, 40, -1, -1]}

    def test_happy_hare_subscribed(self):
        self.happy_hare()
        run(self.server.events["server:klippy_ready"]())
        self.assertIn("mmu", self.c.last_status)
        self.assertNotIn("ifs", self.c.last_status)

    def test_happy_hare_ready_and_tool_changes(self):
        self.happy_hare()
        self.db.ns["kiln_edge"] = {"type:PLA": {"nozzles": {"0.4": {"pa": 0.03}}},
                                   "name:acme|clear|petg": {"nozzles": {"0.4": {"pa": 0.05}}}}
        run(self.server.events["server:klippy_ready"]())
        # no CHANNEL=: the macro reads printer.mmu when it runs
        self.assertEqual(self.kl.gcode, [
            "SET_GCODE_VARIABLE MACRO=_KILN_EDGE_APPLY VARIABLE=pa1 VALUE=0.0300\n"
            "SET_GCODE_VARIABLE MACRO=_KILN_EDGE_APPLY VARIABLE=pa2 VALUE=0.0500\n"
            "_KILN_EDGE_APPLY"])
        self.status["gcode_macro _KILN_EDGE_APPLY"].update(pa1=0.03, pa2=0.05)
        cb = self.kl.subs[0]
        # a tool change: unloaded, then gate 0 loaded
        self.kl.gcode.clear()
        self.status["mmu"].update(filament="Unloaded", action="Unloading")
        run(cb({"mmu": {"filament": "Unloaded", "action": "Unloading"}}, 1.0))
        self.assertEqual(self.kl.gcode, [])     # nothing loaded: nothing to set
        self.status["mmu"].update(gate=0, filament="Loaded", action="Idle")
        run(cb({"mmu": {"gate": 0, "filament": "Loaded", "action": "Idle"}}, 2.0))
        self.assertEqual(self.kl.gcode, ["_KILN_EDGE_APPLY"])
        # the gate map changes (a new spool in gate 0): variables only
        self.kl.gcode.clear()
        self.status["mmu"]["gate_material"] = ["TPU", "PETG", "", ""]
        run(cb({"mmu": {"gate_material": ["TPU", "PETG", "", ""]}}, 3.0))
        self.assertEqual(self.kl.gcode, [
            "SET_GCODE_VARIABLE MACRO=_KILN_EDGE_APPLY VARIABLE=pa1 VALUE=-1"])

    def test_happy_hare_test_print(self):
        self.happy_hare()
        r = self.call("test", {"slot": 1, "test": "flow", "start": True})
        self.assertEqual(self.kl.gcode, ["M104 S210\nMMU_CHANGE_TOOL GATE=0",
                                         'SDCARD_PRINT_FILE FILENAME="%s"' % r["filename"]])
        with open(os.path.join(self.tmp, "gcodes", r["filename"])) as f:
            self.assertNotIn("IFS_MAP_TOOL", f.read())
        self.status["mmu"]["action"] = "Loading"
        with self.assertRaises(ServerError) as e:
            self.call("test", {"slot": 1, "test": "flow", "start": True})
        self.assertEqual(e.exception.status_code, 409)

    def z_status(self, z=-0.05, drift=0.0, refuse=False):
        self.status["save_variables"] = {"variables": {"zoffset": {"z": z}}}
        self.status["gcode_macro _AD5X_UNIT"] = {"z_offset": 0.1}
        self.status["gcode_macro SET_GCODE_OFFSET"] = {"min_z": -1.0, "max_z": 1.0}
        self.status["gcode_macro _CHECK_Z_APPLY"] = {"drift": drift}
        self.kl = KlippyZ(self.status, refuse)
        self.server.comps["klippy_apis"] = self.kl

    def test_zoffset_saved(self):
        self.z_status(-0.05)
        r = self.call("zoffset", {"delta": 0.025, "tile": 5, "layer_height": 0.2})
        self.assertEqual(r, {"z": -0.025, "before": -0.05, "delta": 0.025})
        self.assertEqual(self.kl.gcode, ["SET_GCODE_OFFSET Z=-0.0250"])
        self.assertEqual(self.status["save_variables"]["variables"]["zoffset"], {"z": -0.025})
        rec = self.db.ns["kiln_edge_printer"]["first_layer"]
        self.assertEqual(rec["last"]["tile"], 5)
        self.assertEqual(rec["last"]["nozzle"], 0.4)
        self.assertEqual(rec["last"]["before_source"], "saved")
        # the page sees it; filament records don't
        st = self.call("state")
        self.assertEqual(st["zoffset"]["saved"], -0.025)
        self.assertEqual(st["zoffset"]["last"]["delta"], 0.025)
        self.assertEqual(self.call("records")["records"], {})
        # a second pick goes on from the new saved value; history newest first
        self.call("zoffset", {"delta": -0.05})
        rec = self.db.ns["kiln_edge_printer"]["first_layer"]
        self.assertEqual(rec["last"]["z"], -0.075)
        self.assertEqual([h["z"] for h in rec["history"]], [-0.075, -0.025])

    def test_zoffset_with_drift(self):
        # Kiln saves Z= without the drift: it is sent on top
        self.z_status(0.0, drift=0.02)
        self.call("zoffset", {"delta": -0.05})
        self.assertEqual(self.kl.gcode, ["SET_GCODE_OFFSET Z=-0.0300"])
        self.assertEqual(self.status["save_variables"]["variables"]["zoffset"], {"z": -0.05})

    def test_zoffset_from_unit_cfg(self):
        self.z_status()
        self.status["save_variables"] = {"variables": {}}
        r = self.call("zoffset", {"delta": -0.1})
        self.assertEqual(r["z"], 0.0)
        self.assertEqual(self.db.ns["kiln_edge_printer"]["first_layer"]["last"]["before_source"],
                         "unit.cfg")

    def test_zoffset_refused(self):
        self.z_status(0.95)
        for args, code in (({"delta": 0.1}, 400),        # 1.05 mm: outside +-1
                           ({"delta": "x"}, 400), ({}, 400),
                           ({"delta": 0.5}, 400)):     # not a pick from the test
            with self.assertRaises(ServerError) as e:
                self.call("zoffset", args)
            self.assertEqual(e.exception.status_code, code, args)
        for state in ("printing", "paused"):
            self.status["print_stats"]["state"] = state
            with self.assertRaises(ServerError) as e:
                self.call("zoffset", {"delta": 0.025})
            self.assertEqual(e.exception.status_code, 409)
        self.status["print_stats"]["state"] = "complete"
        self.status["ifs"]["busy"] = True
        with self.assertRaises(ServerError) as e:
            self.call("zoffset", {"delta": 0.025})
        self.assertEqual(e.exception.status_code, 409)
        self.assertEqual(self.kl.gcode, [])
        self.assertNotIn("kiln_edge_printer", self.db.ns)

    def test_zoffset_not_saved_by_klipper(self):
        self.z_status(-0.05, refuse=True)
        with self.assertRaises(ServerError) as e:
            self.call("zoffset", {"delta": 0.025})
        self.assertEqual(e.exception.status_code, 500)
        self.assertNotIn("kiln_edge_printer", self.db.ns)

    def test_first_layer_not_in_filament_record(self):
        self.call("save", {"slot": 1, "values": {"flow": 0.97},
                           "tests": ["first_layer", "flow"]})
        self.assertEqual(self.db.ns["kiln_edge"]["type:PLA"]["nozzles"]["0.4"]["tests"], ["flow"])

    def test_klipper_without_plugin_cfg(self):
        del self.status["gcode_macro _KILN_EDGE_APPLY"]
        run(self.c.sync(apply_now=True))
        self.assertEqual(self.kl.gcode, [])

    def test_menu_and_link(self):
        run(self.c.component_init())
        with open(os.path.join(self.tmp, "config", ".theme", "navi.json")) as f:
            self.assertEqual(json.load(f)[0]["href"], "/server/kiln_edge/ui")
        run(self.server.remote["kiln_edge_link"]())
        self.assertIn("http://192.0.2.10/server/kiln_edge/ui", self.kl.gcode[-1])


if __name__ == "__main__":
    unittest.main()
