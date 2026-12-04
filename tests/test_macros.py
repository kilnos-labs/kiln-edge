#!/usr/bin/env python3
"""plugin.cfg's macros as Klipper renders them: the saved pressure advance
per slot, the printer's own value for a slot with nothing saved, and the
IFS_SWAP / IFS_LOAD wrappers running the original first."""
import unittest

import kedge

APPLY = "gcode_macro _KILN_EDGE_APPLY"


def printer(channel=2, pa=(-1, 0.045, -1, 0.0), default=0.04):
    p = {"ifs": {"channel": channel},
         "configfile": {"settings": {"extruder": {"pressure_advance": default}}},
         "gcode_macro _KILN_EDGE_APPLY": {"pa%d" % (i + 1): v for i, v in enumerate(pa)}}
    return p


class Apply(unittest.TestCase):
    def setUp(self):
        self.cp = kedge.plugin_cfg()

    def test_variables(self):
        self.assertEqual(kedge.macro_vars(self.cp, APPLY),
                         {"pa1": -1, "pa2": -1, "pa3": -1, "pa4": -1})

    def test_loaded_slot(self):
        self.assertEqual(kedge.render(self.cp, APPLY, printer(2)),
                         ["SET_PRESSURE_ADVANCE ADVANCE=0.045"])

    def test_channel_param(self):
        self.assertEqual(kedge.render(self.cp, APPLY, printer(2), {"CHANNEL": "4"}),
                         ["SET_PRESSURE_ADVANCE ADVANCE=0.0"])

    def test_nothing_saved_uses_printer_value(self):
        self.assertEqual(kedge.render(self.cp, APPLY, printer(1)),
                         ["SET_PRESSURE_ADVANCE ADVANCE=0.04"])

    def test_no_slot(self):
        self.assertEqual(kedge.render(self.cp, APPLY, printer(0)), [])
        self.assertEqual(kedge.render(self.cp, APPLY, printer(2), {"CHANNEL": "9"}), [])
        p = printer(2)
        del p["ifs"]
        self.assertEqual(kedge.render(self.cp, APPLY, p), [])


class Wrappers(unittest.TestCase):
    def setUp(self):
        self.cp = kedge.plugin_cfg()

    def test_swap(self):
        sec = "gcode_macro IFS_SWAP"
        self.assertEqual(self.cp.get(sec, "rename_existing"), "_KILN_EDGE_IFS_SWAP")
        self.assertEqual(kedge.render(self.cp, sec, {}, {"CHANNEL": "3"}, "CHANNEL=3 FORCE=1"),
                         ["_KILN_EDGE_IFS_SWAP CHANNEL=3 FORCE=1", "_KILN_EDGE_APPLY CHANNEL=3"])
        self.assertEqual(kedge.render(self.cp, sec, {}, {}, ""), ["_KILN_EDGE_IFS_SWAP"])

    def test_load(self):
        sec = "gcode_macro IFS_LOAD"
        self.assertEqual(self.cp.get(sec, "rename_existing"), "_KILN_EDGE_IFS_LOAD")
        self.assertEqual(kedge.render(self.cp, sec, {}, {"SLOT": "1"}, "SLOT=1"),
                         ["_KILN_EDGE_IFS_LOAD SLOT=1", "_KILN_EDGE_APPLY CHANNEL=1"])

    def test_kiln_wraps_python_commands(self):
        """Both are Kiln's Python commands (klipper/extras/ifs.py), which
        rename_existing can wrap; a config macro of that name could not
        be (KILN_TOOLS: checked against Kiln's source)."""
        import os
        tools = os.environ.get("KILN_TOOLS")
        if not tools:
            self.skipTest("KILN_TOOLS not set")
        with open(os.path.join(os.path.dirname(tools), "klipper", "extras", "ifs.py")) as f:
            src = f.read()
        for cmd, param in (("IFS_SWAP", "CHANNEL"), ("IFS_LOAD", "SLOT")):
            self.assertIn('"%s"' % cmd, src)
            self.assertIn("def cmd_%s(self, gcmd):" % cmd, src)
            self.assertIn("%s=" % param, src.split("cmd_%s_help" % cmd)[1][:200])
        self.assertIn("self.gcode.register_command(cmd, getattr(self, \"cmd_\" + cmd)", src)

class FirstLayerZ(unittest.TestCase):
    SEC = "gcode_macro _KILN_EDGE_Z"

    def setUp(self):
        self.cp = kedge.plugin_cfg()

    def test_record_keeps_the_live_offset(self):
        p = {"gcode_move": {"homing_origin": {"x": 0, "y": 0, "z": -0.0625}}}
        self.assertEqual(kedge.render(self.cp, self.SEC, p, {"RECORD": "1"}), [
            "SET_GCODE_VARIABLE MACRO=_KILN_EDGE_Z VARIABLE=base VALUE=-0.0625"])

    def test_delta_on_the_recorded_offset(self):
        # through Kiln's SET_GCODE_OFFSET (range check; in a print: not saved)
        self.assertEqual(kedge.render(self.cp, self.SEC, {}, {"DELTA": "0.125"},
                                      variables={"base": -0.05}),
                         ["SET_GCODE_OFFSET Z=0.0750 MOVE=0"])
        self.assertEqual(kedge.render(self.cp, self.SEC, {}, {"DELTA": "-0.075"},
                                      variables={"base": -0.05}),
                         ["SET_GCODE_OFFSET Z=-0.1250 MOVE=0"])

    def test_default_base(self):
        self.assertEqual(kedge.macro_vars(self.cp, self.SEC), {"base": 0.0})

    def test_no_save_in_the_macro(self):
        self.assertNotIn("SAVE_VARIABLE", self.cp.get(self.SEC, "gcode"))
        self.assertNotIn("_SET_GCODE_OFFSET", self.cp.get(self.SEC, "gcode"))


if __name__ == "__main__":
    unittest.main()
