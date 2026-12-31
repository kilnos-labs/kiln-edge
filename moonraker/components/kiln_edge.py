# kiln-edge: Moonraker component. Serves the tuning page and its API, keeps
# the results (database namespace kiln_edge), hands each slot's pressure
# advance and retraction to Klipper (_KILN_EDGE_APPLY's pa1-pa4 and
# retract1-retract4) and adds the Mainsail menu entry and HelixScreen's
# slot menu line (screen.py).
#
# Kiln OS plugin (plugin API 1.14): Moonraker loads this component from the
# plugin's moonraker/components while the plugin is enabled (the plugin's
# moonraker.conf has the [kiln_edge] section). The logic is in the plugin's
# python/kiln_edge_lib; this file is the glue.
#
# Page:  GET /server/kiln_edge/ui  (and /app.js, /style.css)
# API (JSON; the same auth as the rest of Moonraker's API):
#   GET  /server/kiln_edge/state          slots, saved values, families
#   GET  /server/kiln_edge/plan?slot=&mode=express|full   the tests to run
#   POST /server/kiln_edge/test           {slot, test, values?, centre?,
#                                          range?, start?}: makes the test
#                                          print, uploads it to gcodes/
#                                          kiln-edge/, starts it with
#                                          start: true (only when idle
#                                          and with filament; the answer's
#                                          block says why it can't start,
#                                          warning what to know first)
#   POST /server/kiln_edge/save           {slot, values, tests,
#                                          webslicer?: bool}: saves the
#                                          results for the slot's filament
#   GET  /server/kiln_edge/orca?slot=     the slot's OrcaSlicer filament
#                                          profile (JSON to import)
#   GET  /server/kiln_edge/orca?key=&nozzle=
#                                          the same for a saved record
#   POST /server/kiln_edge/zoffset        {delta, tile?, layer_height?}:
#                                          the first layer test's pick:
#                                          the saved Z offset plus delta
#                                          becomes the saved one (idle
#                                          only, inside SET_GCODE_OFFSET's
#                                          range); kept in kiln_edge_printer
#   POST /server/kiln_edge/retraction     {on: bool}: the switch "Set the
#                                          retraction too" (G10/G11's
#                                          length per filament; default off)
#   POST /server/kiln_edge/filament       a printer without a changer: the
#                                          filament that is loaded
#                                          {material, vendor?, name?, temp?,
#                                          bed_temp?, ...}, or
#                                          {spoolman: true}: Spoolman's active
#                                          spool, also when it changes
#   GET  /server/kiln_edge/records        every saved record
#   POST /server/kiln_edge/forget         {key}: delete one record
# Remote method kiln_edge_link (the KILN_EDGE macro): the page's link.
# Events: when Klipper is ready and whenever a slot's filament or the
# loaded slot changes, the macro's values are brought up to date; every
# change of the loaded slot (any load, swap or auto-refill) and every print
# start gets the loaded slot's pressure advance and, switched on, its
# retraction (_KILN_EDGE_APPLY). The loaded slot
# is Kiln's IFS's (printer.ifs channel) or, with Happy Hare driving the
# IFS, its gate (printer.mmu). No IFS command is wrapped, so the plugin
# works whichever plugin drives the IFS. On a printer with one hotend and no
# changer it is the filament picked on the page (or Spoolman's active spool):
# its values are set when it is picked and when a print starts.
#
# This file may be distributed under the terms of the GNU GPLv3 license.

from __future__ import annotations
import asyncio
import json
import logging
import os
import sys
from typing import TYPE_CHECKING, Any, Dict

if TYPE_CHECKING:
    from ..confighelper import ConfigHelper
    from ..common import WebRequest

PLUGIN_DIR = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
PLUGIN_NAME = "edge"
_py = os.path.join(PLUGIN_DIR, "python")
if _py not in sys.path:
    sys.path.append(_py)

from kiln_edge_lib import VERSION, navi, screen, service, store  # noqa: E402
from kiln_edge_lib.fileio import write_atomic  # noqa: E402

WEB = {"ui": ("index.html", "text/html; charset=utf-8"),
       "app.js": ("app.js", "application/javascript; charset=utf-8"),
       "art.js": ("art.js", "application/javascript; charset=utf-8"),
       "style.css": ("style.css", "text/css; charset=utf-8")}
CFG_KEYS = ("extruder", "printer", "heater_bed", "firmware_retraction", "ifs",
            "bed_mesh", "stepper_x", "extruder1", "kiln_tools", "toolchanger",
            "gcode_macro print_start")
HELIX_NS, HELIX_KEY = "helix-screen", "pressure_advance"
WEBSLICER_NS, WEBSLICER_KEY = "webslicer", "tune"
IDLE = ("standby", "complete", "cancelled", "error")


class KilnEdge:
    def __init__(self, config: ConfigHelper) -> None:
        self.server = config.get_server()
        self.menu = config.getboolean("mainsail_menu", True)
        self.screen = config.getboolean("screen_menu", True)
        fm = self.server.lookup_component("file_manager")
        self.config_dir = fm.get_directory("config")
        self.gcodes_dir = fm.get_directory("gcodes")
        self.cfg: Dict[str, Any] = {}
        self.last_status: Dict[str, Any] = {}
        self.spool: Dict[str, Any] = {}   # Spoolman's active one, as last read
        self.lock = asyncio.Lock()
        for name in WEB:
            self.server.register_endpoint(
                "/server/kiln_edge/" + name, ["GET"], self._web_handler(name),
                wrap_result=False, content_type=WEB[name][1], auth_required=False)
        for name, methods, cb in (("state", ["GET"], self._state),
                                  ("plan", ["GET"], self._plan),
                                  ("test", ["POST"], self._test),
                                  ("save", ["POST"], self._save),
                                  ("zoffset", ["POST"], self._zoffset),
                                  ("retraction", ["POST"], self._retraction),
                                  ("filament", ["POST"], self._filament),
                                  ("orca", ["GET"], self._orca),
                                  ("records", ["GET"], self._records),
                                  ("forget", ["POST"], self._forget)):
            self.server.register_endpoint("/server/kiln_edge/" + name, methods, cb)
        self.server.register_remote_method("kiln_edge_link", self._remote_link)
        self.server.register_event_handler("server:klippy_ready", self._on_ready)
        self.server.register_event_handler("spoolman:active_spool_set", self._on_spool)

    async def component_init(self) -> None:
        if self.menu:
            try:
                logging.info("kiln_edge: Mainsail menu %s", navi.add(self.config_dir))
            except OSError as e:
                logging.info("kiln_edge: Mainsail menu: %s", e)
        try:
            done = screen.add(PLUGIN_DIR, self.config_dir) if self.screen \
                else screen.remove(PLUGIN_DIR, self.config_dir)
            logging.info("kiln_edge: HelixScreen slot menu line %s", done)
        except OSError as e:
            logging.info("kiln_edge: HelixScreen slot menu line: %s", e)

    async def close(self) -> None:
        try:
            if navi.plugin_enabled(self.config_dir, PLUGIN_NAME) is False:
                logging.info("kiln_edge: plugin off, Mainsail menu %s",
                             navi.remove(self.config_dir))
                logging.info("kiln_edge: plugin off, HelixScreen slot menu line %s",
                             screen.remove(PLUGIN_DIR, self.config_dir))
        except OSError:
            logging.exception("kiln_edge: menu entries")

    # --- helpers -------------------------------------------------------
    def _web_handler(self, name: str):
        fname = WEB[name][0]

        async def handler(web_request: WebRequest) -> str:
            with open(os.path.join(PLUGIN_DIR, "web", fname), encoding="utf-8") as f:
                return f.read()
        return handler

    def _db(self):
        return self.server.lookup_component("database")

    async def _records(self, web_request: Any = None) -> Dict[str, Any]:
        recs = await self._db().get_item(store.NAMESPACE, None, {})
        recs = recs if isinstance(recs, dict) else {}
        if web_request is None:
            return recs
        return {"records": recs}

    async def _status(self) -> Dict[str, Any]:
        kapis = self.server.lookup_component("klippy_apis")
        try:
            st = service.present(await kapis.query_objects(dict(service.STATUS_OBJECTS)))
        except Exception:
            return {}
        if service.engine(st):
            return st
        return service.add_single(st, self.cfg, await self._picked())

    async def _picked(self) -> Dict[str, Any]:
        rec = await self._db().get_item(store.PRINTER_NAMESPACE, store.FILAMENT_KEY, None)
        return rec if isinstance(rec, dict) else {}

    def _spool_id(self):
        """Spoolman's active spool, None without one (or without Spoolman)."""
        return getattr(self.server.lookup_component("spoolman", None), "spool_id", None)

    async def _active_spool(self, fresh: bool = False) -> Dict[str, Any]:
        """The active spool as a filament; {} without one, when Spoolman
        doesn't answer or doesn't name its material. Asked once per spool."""
        sid = self._spool_id()
        if sid is None:
            return {}
        if fresh or self.spool.get("id") != sid:
            sm = self.server.lookup_component("spoolman")
            self.spool = {"id": sid, "filament": {}}
            try:
                r = await sm.http_client.get("%s/v1/spool/%d" % (sm.spoolman_url, sid),
                                             connect_timeout=1., request_timeout=2.)
                r.raise_for_status()
                self.spool["filament"] = service.spool_filament(r.json())
            except Exception as e:
                logging.info("kiln_edge: Spoolman's spool %s: %s", sid, e)
        return self.spool["filament"]

    async def _gcode(self, script: str) -> None:
        kapis = self.server.lookup_component("klippy_apis")
        await kapis.run_gcode(script)

    async def _on_ready(self) -> None:
        kapis = self.server.lookup_component("klippy_apis")
        try:
            res = await kapis.query_objects({"configfile": ["settings"]})
            sett = (res.get("configfile") or {}).get("settings") or {}
            self.cfg = {k: sett[k] for k in CFG_KEYS if k in sett}
        except Exception:
            logging.exception("kiln_edge: configfile")
        try:
            # Kiln's IFS or Happy Hare's (owns_ifs): Klipper leaves out the
            # one that isn't there
            st = await kapis.subscribe_objects(
                {"ifs": ["channel"], "ifs_materials": None, "ad5x_nozzle": ["size"],
                 "kiln_nozzle": ["size"],
                 "mmu": service.MMU_FIELDS, "print_stats": ["state", "filename"]},
                self._on_update)
        except Exception:
            logging.exception("kiln_edge: subscribe")
            st = {}
        self.last_status = service.present(st)
        picked = await self._picked()
        if picked.get("spoolman") and str(self._spool_id() or "") != picked.get("spool_id"):
            # changed while Klipper or this plugin was off
            await self._follow_spool(await self._active_spool(fresh=True))
        await self.sync(apply_now=True)

    async def _on_spool(self, event: Any = None) -> None:
        """Spoolman's active spool changed."""
        if (await self._picked()).get("spoolman"):
            await self._follow_spool(await self._active_spool(fresh=True))
            await self._apply_picked()

    async def _follow_spool(self, fil: Dict[str, Any]) -> None:
        """The active spool is the loaded filament; none, or one that can't
        be read: no filament (never the values of the last one)."""
        await self._db().insert_item(store.PRINTER_NAMESPACE, store.FILAMENT_KEY, dict(
            fil or {"spool_id": str(self._spool_id() or "")}, spoolman=True))

    async def _apply_picked(self) -> None:
        """Set the picked filament's values now; the printer's own when none
        is picked any more."""
        await self.sync(apply_now=True)
        st = await self._status()
        if service.engine(st) == "one" and not service.loaded_slot(st) \
                and not service.is_test_print(st):
            await self._gcode("_KILN_EDGE_APPLY CHANNEL=1")

    async def _apply_retraction(self) -> None:
        """Only the retraction. The macro finds the loaded slot itself; the
        picked filament of a printer without a changer it can't know."""
        one = service.engine(await self._status()) == "one"
        await self._gcode("_KILN_EDGE_APPLY %sPA=0" % ("CHANNEL=1 " if one else ""))

    async def _on_update(self, status: Dict[str, Any], eventtime: float) -> None:
        before = service.loaded_slot(self.last_status)
        was = (self.last_status.get("print_stats") or {}).get("state")
        was_test = service.is_test_print(self.last_status)
        for k, v in status.items():
            cur = dict(self.last_status.get(k) or {})
            cur.update(v)
            self.last_status[k] = cur
        # The loaded slot changed (a swap, load or unload from G-code, the
        # screen, an auto-refill; Kiln's IFS or Happy Hare), or a print
        # started (its first slot may have been loaded already, and the
        # last print may have left another value)
        apply_now = service.loaded_slot(self.last_status) != before
        now = (self.last_status.get("print_stats") or {}).get("state")
        start = now == "printing" and was not in ("printing", "paused")
        # A test print over, also cancelled: what it tried out goes
        test_over = was_test and not service.is_printing(self.last_status)
        if start or test_over:
            apply_now = True
        elif now == "printing" and was == "paused" and not apply_now:
            await self._resumed()
        if apply_now or "ifs_materials" in status or "ad5x_nozzle" in status \
                or "kiln_nozzle" in status or "mmu" in status:
            await self.sync(apply_now=apply_now, reset=start or test_over)

    async def _resumed(self) -> None:
        """The print goes on: the retraction of a slot loaded in the pause
        while the nozzle was cold (_KILN_EDGE_RETRACT leaves it then). Not
        the pressure advance (PA=0): that one was set in the pause."""
        async with self.lock:
            try:
                if await self._retraction_on() and not service.is_test_print(self.last_status):
                    await self._apply_retraction()
            except Exception:
                logging.exception("kiln_edge: retraction at the resume")

    async def _retraction_on(self) -> bool:
        rec = await self._db().get_item(store.PRINTER_NAMESPACE, store.RETRACTION_KEY, None)
        return bool(rec.get("on")) if isinstance(rec, dict) else False

    async def sync(self, apply_now: bool = False, reset: bool = False) -> None:
        """The macro's values from the saved records; with apply_now, the
        loaded slot's pressure advance and retraction are set too. Sent
        while a swap runs, it waits for the swap's end (Klipper's G-code
        queue), then runs between two lines of the print. reset: a print
        starts or a test print is over, a retraction set by hand is no
        longer kept."""
        async with self.lock:
            try:
                st = await self._status()
                recs = await self._records()
                slots = service.slots(st)
                noz = service.nozzle(st, self.cfg)
                pa = store.slot_values(recs, slots, noz, "pa")
                retract = store.slot_values(recs, slots, noz, "retract")
                macro = st.get("gcode_macro _KILN_EDGE_APPLY")
                if macro is None:
                    return   # Klipper hasn't loaded plugin.cfg (restart pending)
                lines = service.apply_lines(pa, macro, retract, await self._retraction_on())
                ch = service.loaded_slot(st)
                end = " RESET=1" if reset else ""
                if apply_now and service.is_test_print(st):
                    # a test print sets pressure advance itself, line by
                    # line: a value sent from here could land between them
                    apply_now = False
                if apply_now and 1 <= ch <= 4:
                    if service.engine(st) == "mmu":
                        # Happy Hare shows the next gate during a tool
                        # change: the macro reads printer.mmu when it runs
                        # (after the change), not the gate seen now
                        lines.append("_KILN_EDGE_APPLY" + end)
                    else:
                        lines.append("_KILN_EDGE_APPLY CHANNEL=%d%s" % (ch, end))
                if lines:
                    await self._gcode("\n".join(lines))
            except Exception:
                logging.exception("kiln_edge: sync")

    # --- API -----------------------------------------------------------
    async def _state(self, web_request: WebRequest) -> Dict[str, Any]:
        st = await self._status()
        return service.state(st, self.cfg, await self._records(),
                             await self._z_record(), await self._retraction_on(),
                             await self._active_spool() if service.engine(st) == "one" else None)

    async def _plan(self, web_request: WebRequest) -> Dict[str, Any]:
        st = await self._status()
        slot = service.slots(st).get(web_request.get_int("slot", 0)) or {}
        material = slot.get("material") or web_request.get_str("material", "")
        try:
            tests = service.plan(material, web_request.get_str("mode", "express"), st)
        except service.ServiceError as e:
            raise self.server.error(str(e), 400)
        return {"tests": tests, "material": material}

    async def _test(self, web_request: WebRequest) -> Dict[str, Any]:
        body = web_request.get_args()
        st = await self._status()
        if service.is_printing(st):
            raise self.server.error(
                "A print is paused: resume or cancel it first"
                if st["print_stats"]["state"] == "paused" else
                "A print is running: finish or cancel it first", 409)
        try:
            fname, text, layout = service.make_test(
                st, self.cfg, body, await self._retraction_on())
        except (service.ServiceError, store.StoreError) as e:
            raise self.server.error(str(e), 400)
        slot = int(body.get("slot"))
        block, warning = service.filament_check(st, self.cfg, slot, layout["filament_mm"])
        start = bool(body.get("start"))
        if start and block:
            raise self.server.error(block, 409)
        path = os.path.join(self.gcodes_dir, fname)
        await asyncio.get_running_loop().run_in_executor(None, write_atomic, path, text)
        if start:
            ps = (st.get("print_stats") or {}).get("state")
            if ps not in IDLE:
                raise self.server.error("The printer is busy (%s)" % ps, 409)
            if service.ifs_busy(st):
                raise self.server.error("The IFS is busy: wait for it to finish", 409)
            sl = service.slots(st).get(slot) or {}
            load = service.load_first(st, slot, sl.get("temp") or 220)
            if load:
                await self._gcode(load)
            await self._gcode('SDCARD_PRINT_FILE FILENAME="%s"' % fname)
        return {"filename": fname, "layout": layout, "started": start,
                "block": block, "warning": warning, "lines": text.count("\n")}

    async def _save(self, web_request: WebRequest) -> Dict[str, Any]:
        body = web_request.get_args()
        st = await self._status()
        slot = service.slots(st).get(int(body.get("slot") or 0))
        if not slot or not slot.get("material"):
            raise self.server.error("pick a slot that names its material", 400)
        values = body.get("values") or {}
        tests = [t for t in (body.get("tests") or []) if isinstance(t, str)]
        noz = service.nozzle(st, self.cfg)
        db = self._db()
        try:
            key = store.save_key(slot)
            rec = await db.get_item(store.NAMESPACE, key, None)
            rec = store.merge(rec, slot, noz, values, tests)
        except store.StoreError as e:
            raise self.server.error(str(e), 400)
        await db.insert_item(store.NAMESPACE, key, rec)
        saved = rec["nozzles"][store.nozzle_key(noz)]
        also = []
        if saved.get("pa") is not None:
            helix = await db.get_item(HELIX_NS, HELIX_KEY, None)
            await db.insert_item(HELIX_NS, HELIX_KEY, store.helix_merge(
                helix if isinstance(helix, dict) else {}, slot, saved["pa"],
                saved.get("temp") or slot.get("temp")))
            also.append("HelixScreen")
        if body.get("webslicer"):
            tune = await db.get_item(WEBSLICER_NS, WEBSLICER_KEY, None)
            await db.insert_item(WEBSLICER_NS, WEBSLICER_KEY, store.webslicer_merge(
                tune if isinstance(tune, dict) else {}, slot["material"], noz, saved))
            also.append("Kiln Fire")
        await self.sync(apply_now=True)
        return {"key": key, "saved": saved, "also": also}

    async def _z_record(self) -> Dict[str, Any]:
        rec = await self._db().get_item(store.PRINTER_NAMESPACE, store.Z_KEY, None)
        return rec if isinstance(rec, dict) else {}

    async def _zoffset(self, web_request: WebRequest) -> Dict[str, Any]:
        body = web_request.get_args()
        async with self.lock:
            st = await self._status()
            try:
                script, new, rec = service.zoffset_save(
                    st, body, service.nozzle(st, self.cfg), await self._z_record())
            except service.ServiceError as e:
                raise self.server.error(str(e), e.code)
            await self._gcode(script)
            # read it back: Kiln's SET_GCODE_OFFSET saved it (or refused)
            after, src = service.saved_z(await self._status())
            if after is None or src != "saved" or abs(after - new) > 0.0005:
                raise self.server.error(
                    "The printer didn't save the Z offset (it reads %s): see the console"
                    % ("nothing" if after is None else "%.3f mm" % after), 500)
            await self._db().insert_item(store.PRINTER_NAMESPACE, store.Z_KEY, rec)
        return {"z": new, "before": rec["last"]["before"], "delta": rec["last"]["delta"]}

    async def _retraction(self, web_request: WebRequest) -> Dict[str, Any]:
        on = web_request.get_args().get("on")
        if not isinstance(on, bool):
            raise self.server.error("on must be true or false", 400)
        st = await self._status()
        if on and st.get("firmware_retraction") is None:
            raise self.server.error("Klipper has no [firmware_retraction] on this printer", 400)
        if on and "retraction" not in (st.get("gcode_macro _KILN_EDGE_APPLY") or {}):
            raise self.server.error("Restart Klipper first: it still runs the older Kiln Edge", 409)
        await self._db().insert_item(store.PRINTER_NAMESPACE, store.RETRACTION_KEY, {"on": on})
        await self.sync()
        if not service.is_test_print(st):
            # also with no slot loaded: switched off, the macro puts the
            # printer's own length back
            await self._apply_retraction()
        return service.retraction_state(await self._status(), self.cfg, on)

    async def _filament(self, web_request: WebRequest) -> Dict[str, Any]:
        body = web_request.get_args()
        st = await self._status()
        if service.engine(st) != "one":
            raise self.server.error(
                st.get("refused") or "This printer's filament comes from its slots", 400)
        if body.get("spoolman"):
            fil = await self._active_spool(fresh=True)
            if not fil:
                raise self.server.error(
                    "Spoolman has no active spool that names its material", 409)
            await self._follow_spool(fil)
        else:
            try:
                rec = service.clean_filament(body)
            except service.ServiceError as e:
                raise self.server.error(str(e), 400)
            await self._db().insert_item(store.PRINTER_NAMESPACE, store.FILAMENT_KEY, rec)
        await self._apply_picked()
        return {"filament": await self._picked()}

    async def _orca(self, web_request: WebRequest) -> Dict[str, Any]:
        key = web_request.get_str("key", None)
        if key is not None:
            try:
                return {"profile": store.record_profile(await self._records(), key,
                                                        web_request.get_str("nozzle", None))}
            except ValueError as e:
                raise self.server.error(str(e), 404)
        st = await self._status()
        slot = service.slots(st).get(web_request.get_int("slot", 0))
        if not slot or not slot.get("material"):
            raise self.server.error("pick a slot that names its material", 400)
        _, vals = store.lookup(await self._records(), slot, service.nozzle(st, self.cfg))
        return {"profile": store.orca_profile(slot, vals, slot.get("bed_temp"))}

    async def _forget(self, web_request: WebRequest) -> Dict[str, Any]:
        key = web_request.get_str("key")
        recs = await self._records()
        if key not in recs:
            raise self.server.error("nothing saved under %s" % key, 404)
        await self._db().delete_item(store.NAMESPACE, key)
        await self.sync(apply_now=True)
        return {"forgotten": key}

    async def _remote_link(self) -> None:
        addrs = []
        try:
            machine = self.server.lookup_component("machine")
            net = machine.get_system_info().get("network", {})
            for iface, d in net.items():
                for a in d.get("ip_addresses", []):
                    if a.get("family") == "ipv4" and not a.get(
                            "is_link_local") and \
                            not a.get("address", "").startswith("127."):
                        addrs.append(a["address"])
        except Exception:
            pass
        links = ["http://%s%s" % (a, navi.HREF) for a in addrs] or [navi.HREF]
        await self._gcode(
            'RESPOND MSG="Kiln Edge %s (filament tuning): open %s (Mainsail: '
            'Kiln Edge in the menu)"' % (VERSION, " or ".join(links)))

def load_component(config: ConfigHelper) -> KilnEdge:
    return KilnEdge(config)
