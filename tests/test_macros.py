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
                         {"pa1": -1, "pa2": -1, "pa3": -1, "pa4": -1, "retract1": -1,
                          "retract2": -1, "retract3": -1, "retract4": -1, "retraction": 0})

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
        p = printer(2)
        del p["ifs"]
        self.assertEqual(kedge.render(self.cp, APPLY, p), [])

    def test_slot_5_and_up_uses_printer_value(self):
        """A splitter's slots: nothing is saved for them, the last slot's
        value must not stay."""
        for p, params in ((printer(5), {}), (printer(2), {"CHANNEL": "16"})):
            self.assertEqual(kedge.render(self.cp, APPLY, p, params),
                             ["SET_PRESSURE_ADVANCE ADVANCE=0.04"])


class Retraction(unittest.TestCase):
    """What the retraction macros send; what it does to the filament is in
    tests/test_retraction_klippy.py."""
    SEC = "gcode_macro _KILN_EDGE_RETRACT"

    def setUp(self):
        self.cp = kedge.plugin_cfg()

    def printer(self, live=0.7, on=1, last=-1, held=0, state="standby", hot=True):
        p = printer(1)
        p["configfile"]["settings"]["firmware_retraction"] = {"retract_length": 0.7}
        p["firmware_retraction"] = {"retract_length": live, "unretract_speed": 35,
                                    "unretract_extra_length": 0}
        p[APPLY].update(retract1=0.35, retract2=-1, retract3=0.7, retract4=0, retraction=on)
        p[self.SEC] = {"last": last, "held": held}
        p["print_stats"] = {"state": state}
        p["toolhead"] = {"extruder": "extruder"}
        p["extruder"] = {"can_extrude": hot}
        p["gcode_move"] = {"position": {"e": 12.5}, "extrude_factor": 1.0}
        return p

    def sent(self, ch=1, params=(), **kw):
        out = kedge.render(self.cp, self.SEC, self.printer(**kw), dict(params, CHANNEL=str(ch)))
        return [ln for ln in out if not ln.startswith("SET_GCODE_VARIABLE")], \
            {ln.split("VARIABLE=")[1].split()[0]: ln.split("VALUE=")[1] for ln in out
             if ln.startswith("SET_GCODE_VARIABLE")}

    def test_off_sends_nothing(self):
        # the default, and a printer without [firmware_retraction]
        self.assertEqual(kedge.render(self.cp, APPLY, self.printer(on=0)),
                         ["SET_PRESSURE_ADVANCE ADVANCE=0.04"])
        self.assertEqual(kedge.render(self.cp, APPLY, self.printer(on=0), {"PA": "0"}), [])
        p = self.printer()
        del p["firmware_retraction"]
        self.assertEqual(kedge.render(self.cp, APPLY, p), ["SET_PRESSURE_ADVANCE ADVANCE=0.04"])

    def test_on(self):
        self.assertEqual(kedge.render(self.cp, APPLY, self.printer(), {"RESET": "1"}),
                         ["SET_PRESSURE_ADVANCE ADVANCE=0.04",
                          "_KILN_EDGE_RETRACT CHANNEL=1 RESET=1"])

    def test_saved_or_configured(self):
        self.assertEqual(self.sent(1), (["SET_RETRACTION RETRACT_LENGTH=0.3500"],
                                        {"held": "0", "last": "0.3500"}))
        # nothing saved: the configured one, never the last spool's
        self.assertEqual(self.sent(2, live=0.35, last=0.35)[0], ["SET_RETRACTION RETRACT_LENGTH=0.7000"])
        self.assertEqual(self.sent(4)[0], ["SET_RETRACTION RETRACT_LENGTH=0.0000"])
        self.assertEqual(self.sent(5, live=0.35, last=0.35)[0], ["SET_RETRACTION RETRACT_LENGTH=0.7000"])
        self.assertEqual(self.sent(3)[0], [])       # the same: nothing
        self.assertEqual(self.sent(0)[0], [])       # no slot loaded

    def test_in_a_print(self):
        for state in ("printing", "paused"):
            self.assertEqual(self.sent(1, state=state)[0], [
                "G10", "_KILN_EDGE_RETRACT_SET NEW=0.3500 OLD=0.70000 E=12.50000"])
        # cold: at the print start nothing is retracted; in a pause it
        # waits for the resume, the variables too
        self.assertEqual(self.sent(1, state="printing", hot=False)[0],
                         ["SET_RETRACTION RETRACT_LENGTH=0.3500"])
        self.assertEqual(self.sent(1, state="paused", hot=False), ([], {}))

    def test_set_by_hand(self):
        lines, var = self.sent(1, live=0.9, last=0.7, state="printing")
        self.assertEqual(len(lines), 1)
        self.assertIn("RESPOND", lines[0])
        self.assertIn("0.90 mm", lines[0])
        self.assertEqual(var, {"held": "1"})
        self.assertEqual(self.sent(2, live=0.9, last=0.7, held=1, state="printing"), ([], {"held": "1"}))
        # the next print start, or a load with no print running
        self.assertEqual(self.sent(1, {"RESET": "1"}, live=0.9, last=0.7, held=1, state="printing",
                                   hot=False),
                         (["SET_RETRACTION RETRACT_LENGTH=0.3500"], {"held": "0", "last": "0.3500"}))
        self.assertEqual(self.sent(1, live=0.9, last=0.7, held=1)[1]["held"], "0")

    def test_switched_off_again(self):
        self.assertEqual(self.sent(0, on=0, live=0.35, last=0.35),
                         (["SET_RETRACTION RETRACT_LENGTH=0.7000"], {"held": "0", "last": "-1"}))
        # someone else's value since: left
        self.assertEqual(self.sent(0, on=0, live=0.9, last=0.35), ([], {"held": "0", "last": "-1"}))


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
        # more gates than the slots Kiln Edge tunes: the printer's own
        self.assertEqual(kedge.render(self.cp, APPLY, self.printer(5)),
                         ["SET_PRESSURE_ADVANCE ADVANCE=0.04"])

    def test_not_loaded(self):
        for gate, fil in ((1, "Unloaded"), (1, "Unknown"), (-1, "Loaded"),
                          (-2, "Loaded")):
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
