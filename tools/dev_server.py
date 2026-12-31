#!/usr/bin/env python3
"""The page on a laptop: serves web/ and the API (/server/kiln_edge/...)
with a stand-in printer (four slots, a 0.4 mm nozzle) and an in-memory
database, using the plugin's own library as the Moonraker component does.
Test prints are written to .dev/gcodes; nothing is printed.

usage: python3 tools/dev_server.py [PORT] [one|tools]   then open
       http://localhost:PORT/server/kiln_edge/ui
one: a printer with one filament and no changer; tools: one with several
tools (refused)
"""
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(PLUGIN, "python"))

from kiln_edge_lib import service, store  # noqa: E402

STATUS = {
    "ifs": {"channel": 2, "inserted": [1, 1, 1, 0], "colors": ["", "", "", ""], "busy": False,
            # slot 2's spool has run out, its strand is in the toolhead; slot 3 is empty
            "connected": True, "loaded_channels": [1], "loaded_source": "kiln"},
    "filament_switch_sensor toolhead": {"enabled": True, "filament_detected": True},
    "ifs_materials": {"slots": {
        "1": {"type": "PLA", "color": "#E8E8E8", "temp": 210, "bed_temp": 60},
        "2": {"type": "PETG", "color": "#2F80ED", "temp": 240, "vendor": "Acme",
              "name": "Clear Blue", "filament_id": 12, "spool_id": 40},
        "3": {"type": "Silk PLA", "color": "#D4AF37", "temp": 215},
        "4": {"type": ""}}},
    "ad5x_nozzle": {"size": 0.4},
    "print_stats": {"state": "standby", "filename": ""},
    "extruder": {"pressure_advance": 0.04},
    "ad5x_plugins": {"enabled": ["edge", "webslicer"], "api_version": "1.15", "host": "klippy"},
    "save_variables": {"variables": {"zoffset": {"z": -0.05}}},
    "gcode_macro SET_GCODE_OFFSET": {"min_z": -1.0, "max_z": 1.0},
    "gcode_macro _CHECK_Z_APPLY": {"drift": 0.0},
    "firmware_retraction": {"retract_length": 0.7},
    "gcode_macro _KILN_EDGE_RETRACT": {"last": -1, "held": 0},
}
CFG = {"ifs": {"load_length": 1000},
       "extruder": {"pressure_advance": 0.04, "max_temp": 350}, "printer": {"max_velocity": 600},
       "firmware_retraction": {"retract_length": 0.7, "retract_speed": 35}}
ONE = sys.argv[2] if len(sys.argv) > 2 else ""
if ONE:
    for k in ("ifs", "ifs_materials", "filament_switch_sensor toolhead"):
        del STATUS[k]
    del CFG["ifs"]
    CFG["gcode_macro print_start"] = {"gcode": "{params.BED} {params.EXTRUDER}"}
    if ONE == "tools":
        CFG["extruder1"] = {}
SPOOL = {"id": 7, "filament": {"id": 3, "name": "Deep Red", "vendor": {"name": "Acme"},
                               "material": "PLA", "color_hex": "aa0000"}}
DB = {store.NAMESPACE: {}, store.PRINTER_NAMESPACE: {}}
WEB = {"ui": ("index.html", "text/html"), "app.js": ("app.js", "application/javascript"),
       "art.js": ("art.js", "application/javascript"), "style.css": ("style.css", "text/css")}


def retraction_on():
    return bool((DB[store.PRINTER_NAMESPACE].get(store.RETRACTION_KEY) or {}).get("on"))


def status():
    return service.add_single(STATUS, CFG, DB[store.PRINTER_NAMESPACE].get(store.FILAMENT_KEY))


OUT = os.path.join(PLUGIN, ".dev", "gcodes")


class Handler(BaseHTTPRequestHandler):
    def send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def ok(self, result):
        self.send(200, json.dumps({"result": result}))

    def fail(self, e, code=400):
        self.send(code, json.dumps({"error": {"message": str(e), "code": code}}))

    def log_message(self, *a):
        pass

    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        name = u.path.rsplit("/", 1)[-1]
        if u.path.startswith("/server/kiln_edge/") and name in WEB:
            fn, ct = WEB[name]
            with open(os.path.join(PLUGIN, "web", fn), "rb") as f:
                return self.send(200, f.read(), ct)
        recs = DB[store.NAMESPACE]
        try:
            if name == "state":
                return self.ok(service.state(status(), CFG, recs,
                                             DB[store.PRINTER_NAMESPACE].get(store.Z_KEY),
                                             retraction_on(),
                                             service.spool_filament(SPOOL) if ONE else None))
            if name == "plan":
                sl = service.slots(status())[int(q["slot"])]
                return self.ok({"tests": service.plan(sl["material"], q["mode"], status())})
            if name == "records":
                return self.ok({"records": recs})
            if name == "orca" and "key" in q:
                return self.ok({"profile": store.record_profile(recs, q["key"], q.get("nozzle"))})
            if name == "orca":
                sl = service.slots(status())[int(q["slot"])]
                _, v = store.lookup(recs, sl, 0.4)
                return self.ok({"profile": store.orca_profile(sl, v, sl["bed_temp"])})
        except (ValueError, KeyError) as e:
            return self.fail(e)
        self.fail("not found", 404)

    def do_POST(self):
        name = urlparse(self.path).path.rsplit("/", 1)[-1]
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        recs = DB[store.NAMESPACE]
        try:
            if name == "test":
                fn, text, layout = service.make_test(status(), CFG, body, retraction_on())
                block, warning = service.filament_check(status(), CFG, int(body["slot"]),
                                                        layout["filament_mm"])
                start = bool(body.get("start"))
                if start and block:
                    return self.fail(block, 409)
                if start:   # "prints" until print_state is posted
                    STATUS["print_stats"] = {"state": "printing", "filename": fn, "message": ""}
                path = os.path.join(OUT, fn)
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "w") as f:
                    f.write(text)
                return self.ok({"filename": fn, "layout": layout, "block": block,
                                "warning": warning, "started": start, "lines": text.count("\n")})
            if name == "print_state":   # only here: {state, message}
                STATUS["print_stats"].update(body)
                return self.ok({})
            if name == "save":
                sl = service.slots(status())[int(body["slot"])]
                key = store.save_key(sl)
                recs[key] = store.merge(recs.get(key), sl, 0.4, body.get("values") or {},
                                        body.get("tests") or [])
                return self.ok({"key": key, "saved": recs[key]["nozzles"]["0.4"],
                                "also": ["HelixScreen"] + (["Kiln Fire"] if body.get("webslicer") else [])})
            if name == "filament":
                DB[store.PRINTER_NAMESPACE][store.FILAMENT_KEY] = dict(
                    service.spool_filament(SPOOL), spoolman=True) if body.get("spoolman") \
                    else service.clean_filament(body)
                return self.ok({})
            if name == "retraction":
                DB[store.PRINTER_NAMESPACE][store.RETRACTION_KEY] = {"on": bool(body["on"])}
                v = store.slot_values(recs, service.slots(status()), 0.4, "retract")[2]
                STATUS["firmware_retraction"]["retract_length"] = \
                    v if body["on"] and v is not None else 0.7
                return self.ok(service.retraction_state(STATUS, CFG, body["on"]))
            if name == "zoffset":
                # Kiln's SET_GCODE_OFFSET, idle: Z= saved (drift is 0 here)
                _, new, rec = service.zoffset_save(STATUS, body, 0.4,
                                                   DB[store.PRINTER_NAMESPACE].get(store.Z_KEY))
                STATUS["save_variables"]["variables"]["zoffset"] = {"z": new}
                DB[store.PRINTER_NAMESPACE][store.Z_KEY] = rec
                return self.ok({"z": new, "before": rec["last"]["before"],
                                "delta": rec["last"]["delta"]})
            if name == "forget":
                recs.pop(body["key"])
                return self.ok({"forgotten": body["key"]})
        except (ValueError, KeyError) as e:
            return self.fail(e)
        self.fail("not found", 404)


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    print("http://localhost:%d/server/kiln_edge/ui" % port)
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
