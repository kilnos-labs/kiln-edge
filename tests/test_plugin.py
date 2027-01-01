#!/usr/bin/env python3
"""The plugin as Kiln OS loads it: plugin.json, plugin.cfg, moonraker.conf,
the page's files, the root script; with Kiln OS's tools (KILN_TOOLS=
<kiln-os>/tools; tools/check_plugin.py sets it) the plugin manager enabling
and loading it on a stand-in printer as a Kiln catalog plugin, with the
default plugins (zmod-compat, nopoop), without a warning.

usage: KILN_TOOLS=~/kiln-os/tools python3 tests/test_plugin.py
"""
import importlib.util
import json
import os
import re
import shutil
import sys
import tempfile
import unittest

import kedge

from kiln_edge_lib import VERSION  # noqa: E402

NAME = "edge"


def meta():
    with open(os.path.join(kedge.PLUGIN, "plugin.json")) as f:
        return json.load(f)


def walk_text():
    for root, dirs, files in os.walk(kedge.PLUGIN):
        dirs[:] = [d for d in dirs if d not in (".git", "__pycache__", ".dev")]
        for fn in files:
            p = os.path.join(root, fn)
            try:
                with open(p, encoding="utf-8") as f:
                    yield p, f.read()
            except (UnicodeDecodeError, OSError):
                pass


class Files(unittest.TestCase):
    def test_plugin_json(self):
        m = meta()
        self.assertEqual(m["name"], NAME)
        self.assertEqual(m["version"], VERSION)
        self.assertEqual(m["requires_os"], "1.14")
        self.assertEqual(set(m), {"name", "description", "version", "author", "url",
                                  "requires_os", "requires", "conflicts", "devices"})
        # README's table: not the ones with several tools
        self.assertEqual(m["devices"], ["flashforge,ad5x", "elegoo,neptune4max",
                                        "flashforge,ad5m", "flsun,t1", "flsun,speeder-pad"])

    def test_changelog_has_version(self):
        with open(os.path.join(kedge.PLUGIN, "CHANGELOG.md")) as f:
            self.assertIn("## %s" % VERSION, f.read())

    def test_plugin_cfg(self):
        cp = kedge.plugin_cfg()
        self.assertEqual(sorted(cp.sections()), sorted([
            "gcode_macro KILN_EDGE", "gcode_macro _KILN_EDGE_APPLY",
            "gcode_macro _KILN_EDGE_RETRACT", "gcode_macro _KILN_EDGE_RETRACT_SET",
            "gcode_macro _KILN_EDGE_Z"]))
        for s in cp.sections():
            self.assertTrue(cp.has_option(s, "description"), s)

    def test_no_extras(self):
        """Macros, a Moonraker component and python/ only: no Klipper
        module, so it runs on klippy and kiln-host alike."""
        self.assertFalse(os.path.exists(os.path.join(kedge.PLUGIN, "extras")))

    def test_moonraker_conf(self):
        with open(os.path.join(kedge.PLUGIN, "moonraker.conf")) as f:
            text = f.read()
        self.assertIn("[kiln_edge]", text)
        self.assertIn("[update_manager %s]" % NAME, text)
        self.assertIn("path: /data/ad5x/plugins/%s\n" % NAME, text)
        self.assertIn("origin: https://github.com/djvalic/kiln-edge.git", text)

    def test_component_serves_page_files(self):
        with open(os.path.join(kedge.PLUGIN, "moonraker", "components", "kiln_edge.py")) as f:
            src = f.read()
        served = set(re.findall(r'"([\w.]+)": \("([\w.]+)"', src))
        self.assertEqual({b for a, b in served}, set(os.listdir(os.path.join(kedge.PLUGIN, "web"))))
        with open(os.path.join(kedge.PLUGIN, "web", "index.html")) as f:
            html = f.read()
        for a, b in served:
            if a != "ui":
                self.assertIn("/server/kiln_edge/" + a, html)

    def test_no_home_addresses(self):
        bad = [p for p, t in walk_text() if ("192." + "168.") in t or ("10." + "0.0.") in t]
        self.assertEqual(bad, [])

    def test_page_offline(self):
        for fn in os.listdir(os.path.join(kedge.PLUGIN, "web")):
            with open(os.path.join(kedge.PLUGIN, "web", fn)) as f:
                for ln in f:
                    s = ln.strip()
                    if s.startswith(("//", "/*", "*")):
                        continue
                    self.assertNotIn("http://", s, fn)
                    self.assertNotIn("https://", s, fn)


class RootScript(unittest.TestCase):
    """root/navi_remove.py: only our entry goes, the file keeps the rest."""
    def run_on(self, entries):
        tmp = tempfile.mkdtemp()
        try:
            path = os.path.join(tmp, ".theme", "navi.json")
            os.makedirs(os.path.dirname(path))
            if entries is not None:
                with open(path, "w") as f:
                    f.write(entries if isinstance(entries, str) else json.dumps(entries))
            spec = importlib.util.spec_from_file_location(
                "navi_remove", os.path.join(kedge.PLUGIN, "root", "navi_remove.py"))
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            mod.PATH = path
            res = mod.main()
            left = None
            if os.path.exists(path):
                with open(path) as f:
                    left = f.read()
            return res, left
        finally:
            shutil.rmtree(tmp)

    def test_only_ours(self):
        other = {"title": "Mine", "href": "/x"}
        res, left = self.run_on([other, {"title": "Kiln Edge", "href": "/server/kiln_edge/ui"}])
        self.assertEqual(res, "removed")
        self.assertEqual(json.loads(left), [other])

    def test_only_entry_removes_file(self):
        res, left = self.run_on([{"title": "Kiln Edge", "href": "/server/kiln_edge/ui/"}])
        self.assertTrue(res.startswith("removed"))
        self.assertIsNone(left)

    def test_broken_file_left_alone(self):
        res, left = self.run_on("{not json")
        self.assertTrue(res.startswith("left alone"))
        self.assertEqual(left, "{not json")

    def test_same_href_as_component(self):
        from kiln_edge_lib import navi
        spec = importlib.util.spec_from_file_location(
            "navi_remove", os.path.join(kedge.PLUGIN, "root", "navi_remove.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        self.assertEqual(mod.HREF, navi.HREF)


class Navi(unittest.TestCase):
    def test_add_remove(self):
        from kiln_edge_lib import navi
        tmp = tempfile.mkdtemp()
        try:
            other = {"title": "Mine", "href": "/x"}
            os.makedirs(os.path.join(tmp, ".theme"))
            with open(os.path.join(tmp, ".theme", "navi.json"), "w") as f:
                json.dump([other], f)
            navi.add(tmp)
            navi.add(tmp)
            with open(os.path.join(tmp, ".theme", "navi.json")) as f:
                data = json.load(f)
            self.assertEqual(len(data), 2)
            self.assertEqual(data[1]["href"], "/server/kiln_edge/ui")
            self.assertEqual(data[1]["title"], "Kiln Edge")
            navi.remove(tmp)
            with open(os.path.join(tmp, ".theme", "navi.json")) as f:
                self.assertEqual(json.load(f), [other])
        finally:
            shutil.rmtree(tmp)


@unittest.skipUnless(os.environ.get("KILN_TOOLS"), "KILN_TOOLS not set")
class KilnPluginManager(unittest.TestCase):
    def test_enable(self):
        tools = os.environ["KILN_TOOLS"]
        sys.path.insert(0, tools)
        import plugin_harness as kiln
        tmp = tempfile.mkdtemp()
        try:
            cp = kedge.plugin_cfg()
            sections = {s: dict(cp.items(s)) for s in cp.sections()}
            rig = kiln.Rig(tmp, sections=sections)
            shutil.copytree(kedge.PLUGIN, os.path.join(rig.user, NAME),
                            ignore=shutil.ignore_patterns("__pycache__", ".git", ".dev"))
            m = meta()
            with open(os.path.join(tmp, "catalog.json"), "w") as f:
                json.dump({"plugins": [{
                    "name": NAME, "title": "Kiln Edge", "description": m["description"],
                    "url": "https://github.com/djvalic/kiln-edge.git",
                    "requires_os": m["requires_os"], "components": ["kiln_edge"]}]}, f)
            shipped = os.path.join(os.path.dirname(os.path.abspath(tools)), "klipper", "plugins")
            for other in ("zmod-compat", "nopoop"):
                shutil.copytree(os.path.join(shipped, other), os.path.join(rig.shipped, other),
                                ignore=shutil.ignore_patterns("__pycache__"))
            rig.start()
            # one root script (root/uninstall.sh, the Mainsail entry): Kiln
            # asks for ROOT=1 first
            res = rig.gc("ENABLE_PLUGIN", NAME=NAME, RESTART="0")
            self.assertIn("runs code as root", res)
            self.assertNotIn(NAME, rig.enabled())
            res = rig.gc("ENABLE_PLUGIN", NAME=NAME, ROOT="1", RESTART="0")
            self.assertEqual(res, "ok")
            self.assertTrue(rig.root_answer("ok"))
            self.assertIn(NAME, rig.enabled())
            rig.start()
            self.assertIn(NAME, rig.mod.active)
            self.assertEqual(rig.mod.warnings, [])
            for other in ("zmod-compat", "nopoop"):
                self.assertEqual(rig.gc("ENABLE_PLUGIN", NAME=other, RESTART="0"), "ok")
            rig.start()
            self.assertEqual(rig.mod.warnings, [])
        finally:
            shutil.rmtree(tmp)

    @unittest.skipUnless(os.environ.get("HAPPY_HARE"), "HAPPY_HARE not set")
    def test_with_happy_hare(self):
        """Edge and the happy-hare plugin (HAPPY_HARE= a checkout of
        KilnOS-Plugins/kiln-happy-hare) are both enabled and both load,
        in either order, with the IFS on Klipper firmware: no conflicts
        declared on either side, no warning."""
        tools = os.environ["KILN_TOOLS"]
        sys.path.insert(0, tools)
        import plugin_harness as kiln
        for order in ((NAME, "happy-hare"), ("happy-hare", NAME)):
            tmp = tempfile.mkdtemp()
            try:
                rig = kiln.Rig(tmp)
                shutil.copytree(kedge.PLUGIN, os.path.join(rig.user, NAME),
                                ignore=shutil.ignore_patterns("__pycache__", ".git", ".dev"))
                # Happy Hare's plugin.json and config files: the plugin
                # manager's decision (owns_ifs, conflicts); its Klipper
                # modules need a real Klipper and are left out
                hh = os.path.join(rig.user, "happy-hare")
                os.makedirs(hh)
                for fn in ("plugin.json", "plugin.cfg", "mmu-flashforge-ifs.cfg"):
                    shutil.copy(os.path.join(os.environ["HAPPY_HARE"], fn), hh)
                with open(os.path.join(hh, "plugin.json")) as f:
                    self.assertTrue(json.load(f).get("owns_ifs"))
                m = meta()
                with open(os.path.join(tmp, "catalog.json"), "w") as f:
                    json.dump({"plugins": [{
                        "name": NAME, "title": "Kiln Edge", "description": m["description"],
                        "url": "https://github.com/djvalic/kiln-edge.git",
                        "requires_os": m["requires_os"], "components": ["kiln_edge"]}]}, f)
                open(rig.flag, "w").close()   # the IFS answered as Klipper
                # the first start with the IFS on Klipper links its pins and
                # asks for a RESTART (as on the printer); the next one runs
                try:
                    rig.start()
                except kiln.ConfigError as e:
                    self.assertIn("RESTART", str(e))
                rig.start()
                for name in order:
                    res = rig.gc("ENABLE_PLUGIN", NAME=name, ROOT="1", RESTART="0")
                    self.assertEqual(res, "ok", (order, name, res))
                    rig.root_answer("ok")
                rig.start()
                self.assertIn(NAME, rig.mod.active, order)
                self.assertIn("happy-hare", rig.mod.active, order)
                self.assertEqual(rig.mod.warnings, [], order)
            finally:
                shutil.rmtree(tmp)


if __name__ == "__main__":
    unittest.main()
