"""Shared helpers for the tests: the plugin's library on sys.path, and
Klipper's config reader and Jinja set-up (as klippy/configfile.py and
klippy/extras/gcode_macro.py make them)."""
import ast
import configparser
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(PLUGIN, "python"))


def read_cfg(text):
    """Klipper's reader: every line cut at its first '#', inline ';' / '#'
    comments after whitespace, duplicate sections merged."""
    lines = [ln[:ln.find("#")] if "#" in ln else ln for ln in text.split("\n")]
    cp = configparser.RawConfigParser(strict=False,
                                      inline_comment_prefixes=(";", "#"))
    cp.read_string("\n".join(lines))
    return cp


def plugin_cfg():
    with open(os.path.join(PLUGIN, "plugin.cfg")) as f:
        return read_cfg(f.read())


def jinja_env():
    import jinja2
    return jinja2.Environment("{%", "%}", "{", "}", extensions=["jinja2.ext.do"])


def macro_vars(cp, section):
    return {o[len("variable_"):]: ast.literal_eval(cp.get(section, o))
            for o in cp.options(section) if o.startswith("variable_")}


def render(cp, section, printer, params=None, rawparams="", variables=None):
    """A gcode_macro's lines as Klipper renders them, blank lines dropped.
    Its variable_ values are in the context, as Klipper puts them
    (variables= for the values a SET_GCODE_VARIABLE left)."""
    tpl = jinja_env().from_string(cp.get(section, "gcode"))
    ctx = macro_vars(cp, section)
    ctx.update(variables or {})
    out = tpl.render(printer=printer, params=params or {}, rawparams=rawparams,
                     action_call_remote_method=lambda *a, **k: "", **ctx)
    return [ln.strip() for ln in out.split("\n") if ln.strip()]
