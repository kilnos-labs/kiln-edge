# kiln-edge: the line in HelixScreen's slot menu ("Retraction 0.35 mm,
# PA 0.042"). HelixScreen 1.2 reads small Lua plugins from
# helixscreen/plugins/<id>/ in the printer's config folder (its
# docs/devel/PLUGIN_DEVELOPMENT.md); the plugin copies its own there when
# its Moonraker part starts and takes it out when it is switched off, as it
# does with Mainsail's menu entry (navi.py). HelixScreen never switches a
# plugin on by itself: that is the owner's, in its Settings > Plugins.
#
# This file may be distributed under the terms of the GNU GPLv3 license.

import os

from .fileio import write_atomic

ID = "kiln-edge"
FILES = ("manifest.json", "main.lua", "i18n/ru.xml")   # root/screen_remove.py too


def path_for(config_dir):
    return os.path.join(config_dir, "helixscreen", "plugins", ID)


def _read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except (OSError, ValueError):
        return None


def add(plugin_dir, config_dir):
    """Our files in the config folder, brought up to date: 'added',
    'updated' or 'present'."""
    src, dst = os.path.join(plugin_dir, "helixscreen", ID), path_for(config_dir)
    new = not os.path.isdir(dst)
    changed = False
    for name in FILES:
        with open(os.path.join(src, name), encoding="utf-8") as f:
            text = f.read()
        if _read(os.path.join(dst, name)) != text:
            write_atomic(os.path.join(dst, name), text)
            changed = True
    return "added" if new else "updated" if changed else "present"


def remove(plugin_dir, config_dir):
    """Our files out, and the folders they leave empty; anything else in
    them stays."""
    dst = path_for(config_dir)
    if not os.path.isdir(dst):
        return "absent"
    for name in FILES:
        try:
            os.unlink(os.path.join(dst, name))
        except FileNotFoundError:
            pass
    plugins = os.path.dirname(dst)
    for d in (os.path.join(dst, "i18n"), dst, plugins, os.path.dirname(plugins)):
        try:
            os.rmdir(d)
        except OSError:
            break
    return "removed"
