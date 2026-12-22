#!/usr/bin/env python3
"""HelixScreen's slot menu line: the files the plugin puts into the config
folder and takes out again (component and root script), the manifest's own
rules, and, with LUA=<a Lua 5.4 interpreter>, what the line says.

usage: LUA=lua5.4 python3 tests/test_screen.py
"""
import importlib.util
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET

import kedge

from kiln_edge_lib import VERSION, screen  # noqa: E402

SRC = os.path.join(kedge.PLUGIN, "helixscreen", screen.ID)


def root_script():
    spec = importlib.util.spec_from_file_location(
        "screen_remove", os.path.join(kedge.PLUGIN, "root", "screen_remove.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Files(unittest.TestCase):
    def test_manifest(self):
        with open(os.path.join(SRC, "manifest.json")) as f:
            m = json.load(f)
        self.assertEqual((m["id"], m["version"]), (screen.ID, VERSION))
        self.assertEqual(m["permissions"], [])     # it reads, nothing else
        item = m["menu_items"][0]
        with open(os.path.join(SRC, "main.lua")) as f:
            lua = f.read()
        for h in (item["handler"], item["check"]):
            self.assertIn('helix.ui.on("%s"' % h, lua)

    def test_every_file_is_listed(self):
        found = sorted(os.path.relpath(os.path.join(d, f), SRC)
                       for d, _, fs in os.walk(SRC) for f in fs)
        self.assertEqual(found, sorted(screen.FILES))
        self.assertEqual(root_script().FILES, screen.FILES)

    def test_russian(self):
        with open(os.path.join(SRC, "main.lua")) as f:
            texts = set(re.findall(r'\bt\("([^"]+)"\)', f.read()))
        tags = {t.get("tag") for t in ET.parse(os.path.join(SRC, "i18n", "ru.xml")).getroot()}
        # these three are in HelixScreen's own catalog (a pack can't repeat them)
        self.assertEqual(texts - tags, {"Retraction", "PA", "mm"})


class Install(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.dst = screen.path_for(self.tmp)

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def test_add_update_remove(self):
        self.assertEqual(screen.add(kedge.PLUGIN, self.tmp), "added")
        self.assertEqual(screen.add(kedge.PLUGIN, self.tmp), "present")
        with open(os.path.join(self.dst, "main.lua"), "w") as f:
            f.write("-- older\n")
        self.assertEqual(screen.add(kedge.PLUGIN, self.tmp), "updated")
        for name in screen.FILES:
            with open(os.path.join(SRC, name)) as a, open(os.path.join(self.dst, name)) as b:
                self.assertEqual(a.read(), b.read())
        self.assertEqual(screen.remove(kedge.PLUGIN, self.tmp), "removed")
        self.assertEqual(os.listdir(self.tmp), [])
        self.assertEqual(screen.remove(kedge.PLUGIN, self.tmp), "absent")

    def test_others_stay(self):
        other = os.path.join(self.tmp, "helixscreen", "plugins", "mine", "main.lua")
        os.makedirs(os.path.dirname(other))
        open(other, "w").close()
        for remove in (lambda: screen.remove(kedge.PLUGIN, self.tmp), self.by_root):
            screen.add(kedge.PLUGIN, self.tmp)
            self.assertEqual(remove(), "removed")
            self.assertFalse(os.path.exists(self.dst))
            self.assertTrue(os.path.exists(other))

    def by_root(self):
        mod = root_script()
        mod.CONFIG = self.tmp
        return mod.main()

    def test_root_script(self):
        self.assertEqual(self.by_root(), "not there")
        screen.add(kedge.PLUGIN, self.tmp)
        self.assertEqual(self.by_root(), "removed")
        self.assertEqual(os.listdir(self.tmp), [])

    def test_root_script_follows_no_link(self):
        away = os.path.join(self.tmp, "away")
        os.makedirs(os.path.join(away, "i18n"))
        for name in screen.FILES:
            open(os.path.join(away, name), "w").close()
        os.makedirs(os.path.dirname(self.dst))
        os.symlink(away, self.dst)
        self.assertEqual(self.by_root(), "not there")
        for name in screen.FILES:
            self.assertTrue(os.path.exists(os.path.join(away, name)))


@unittest.skipUnless(os.environ.get("LUA"), "LUA not set")
class Line(unittest.TestCase):
    def ask(self, *steps):
        r = subprocess.run([os.environ["LUA"], os.path.join(kedge.HERE, "lua", "check.lua"),
                            os.path.join(SRC, "main.lua")], input="\n".join(steps) + "\n",
                           capture_output=True, text=True, timeout=20)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.splitlines()

    ALL = ("snap pa1=0.042 pa2=-1 pa3=0.0405 pa4=-1 "
           "retract1=0.35 retract2=0.8 retract3=-1 retract4=-1 retraction=1")

    def test_values(self):
        self.assertEqual(self.ask(self.ALL, "slot 0 0", "slot 0 1", "slot 0 2", "slot 0 3"), [
            "Retraction 0.35 mm, PA 0.042", "Retraction 0.8 mm", "PA 0.0405",
            "Not tuned: the printer's own values"])

    def test_zero(self):
        self.assertEqual(self.ask(self.ALL, "change pa1=0 retract1=0", "slot 0 0"),
                         ["Retraction 0 mm, PA 0"])

    def test_switched_off(self):
        # the printer doesn't set the retraction: not shown as if it did
        self.assertEqual(self.ask(self.ALL, "change retraction=0", "slot 0 0", "slot 0 1"),
                         ["PA 0.042", "Not tuned: the printer's own values"])

    def test_hidden(self):
        self.assertEqual(self.ask("slot 0 0", self.ALL, "slot 1 0", "slot 0 4", "nosnap", "slot 0 0"),
                         ["false"] * 4)


if __name__ == "__main__":
    unittest.main()
