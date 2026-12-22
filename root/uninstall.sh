#!/bin/sh
# Kiln Edge switched off or removed: its entry in Mainsail's menu and its
# files in HelixScreen's plugin folder go (navi_remove.py and
# screen_remove.py are root's own copies, not PLUGIN_DIR). Kiln OS stops
# Moonraker without running the component's close() then, so the component
# can't take them out itself. This is the plugin's only root script.
/usr/bin/python3 ./navi_remove.py
/usr/bin/python3 ./screen_remove.py
exit 0
