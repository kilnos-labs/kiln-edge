#!/usr/bin/env python3
"""plugin.cfg's macros as Klipper renders them: the saved pressure advance
per slot, the printer's own value for a slot with nothing saved, the
loaded slot from Kiln's IFS or Happy Hare's, and no IFS command wrapped."""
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


class NoWrappers(unittest.TestCase):
    """No IFS command is wrapped: with Happy Hare driving the IFS (its own
    [gcode_macro IFS_SWAP], Kiln's Python command not registered) a
    rename_existing of IFS_SWAP stopped Klipper at start (0.2.1)."""

    def setUp(self):
        self.cp = kedge.plugin_cfg()

    def test_no_ifs_sections(self):
        for s in self.cp.sections():
            self.assertFalse(s.upper().startswith("GCODE_MACRO IFS_"), s)
            self.assertFalse(s.upper() in ("GCODE_MACRO T0", "GCODE_MACRO T1",
                                           "GCODE_MACRO T2", "GCODE_MACRO T3"), s)

    def test_no_rename_existing(self):
        for s in self.cp.sections():
            self.assertFalse(self.cp.has_option(s, "rename_existing"), s)


class ApplyHappyHare(unittest.TestCase):
    """Happy Hare drives the IFS: no printer.ifs; the loaded slot is its
    gate + 1 while a strand is in the nozzle (printer.mmu filament)."""

    def setUp(self):
        self.cp = kedge.plugin_cfg()

    def printer(self, gate, filament="Loaded"):
        p = printer()
        del p["ifs"]
        p["mmu"] = {"gate": gate, "filament": filament}
        return p

    def test_loaded_gate(self):
        self.assertEqual(kedge.render(self.cp, APPLY, self.printer(1)),
                         ["SET_PRESSURE_ADVANCE ADVANCE=0.045"])
        self.assertEqual(kedge.render(self.cp, APPLY, self.printer(3)),
                         ["SET_PRESSURE_ADVANCE ADVANCE=0.0"])

    def test_not_loaded(self):
        for gate, fil in ((1, "Unloaded"), (1, "Unknown"), (-1, "Loaded"),
                          (-2, "Loaded"), (5, "Loaded")):
            self.assertEqual(kedge.render(self.cp, APPLY, self.printer(gate, fil)), [],
                             (gate, fil))

    def test_channel_param_wins(self):
        self.assertEqual(kedge.render(self.cp, APPLY, self.printer(1), {"CHANNEL": "1"}),
                         ["SET_PRESSURE_ADVANCE ADVANCE=0.04"])

    def test_kiln_ifs_first(self):
        # printer.ifs there (Kiln's IFS, the afc plugin): it is the one read
        p = printer(2)
        p["mmu"] = {"gate": 0, "filament": "Loaded"}
        self.assertEqual(kedge.render(self.cp, APPLY, p),
                         ["SET_PRESSURE_ADVANCE ADVANCE=0.045"])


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
