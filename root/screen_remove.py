#!/usr/bin/python3
"""Take Kiln Edge's files out of HelixScreen's plugin folder
(helixscreen/plugins/kiln-edge in the config folder). Run by uninstall.sh
as root, for navi_remove.py's reason. The config folder is the klipper
user's: every folder on the way is opened without following a link, and
only the files the plugin put there are deleted."""
import os
import sys

CONFIG = "/data/ad5x/printer_data/config"
WAY = ("helixscreen", "plugins", "kiln-edge")
FILES = ("manifest.json", "main.lua", "i18n/ru.xml")   # kiln_edge_lib/screen.py's
DIR = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW


def main():
    fds = [os.open(CONFIG, os.O_RDONLY | os.O_DIRECTORY)]
    try:
        try:
            for name in WAY:
                fds.append(os.open(name, DIR, dir_fd=fds[-1]))
        except OSError:
            return "not there"
        for path in FILES:
            sub, _, name = path.rpartition("/")
            try:
                fd = os.open(sub, DIR, dir_fd=fds[-1]) if sub else os.dup(fds[-1])
            except OSError:
                continue
            try:
                os.unlink(name, dir_fd=fd)
            except OSError:
                pass
            os.close(fd)
            if sub:
                try:
                    os.rmdir(sub, dir_fd=fds[-1])
                except OSError:
                    pass
        for i in range(len(WAY), 0, -1):
            try:
                os.rmdir(WAY[i - 1], dir_fd=fds[i - 1])
            except OSError:
                break   # not empty: someone else's files
        return "removed"
    finally:
        for fd in fds:
            os.close(fd)


if __name__ == "__main__":
    print("edge: HelixScreen slot menu line " + main())
    sys.exit(0)
