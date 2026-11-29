#!/usr/bin/env python3
"""
install.py  --  one-time cable install, and the recovery path.

Uses mpremote (already in your .venv). Run from the repo root:

    .venv\\Scripts\\python.exe install.py COM7            # full install
    .venv\\Scripts\\python.exe install.py COM7 --main     # main.py only
    .venv\\Scripts\\python.exe install.py COM7 --wipe     # clear OTA state too

Find the port with:  .venv\\Scripts\\python.exe -m serial.tools.list_ports

After the first run, you should never need this again -- updates arrive over
Wi-Fi. Keep it for the day a bad push stops the device booting.
"""

import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))

CORE = ["main.py", "ota.py", "wifi_setup.py"]
APP = ["app/__init__.py", "app/ui.py", "app/net.py",
       "app/home.py", "app/india.py", "app/us.py"]


def mp(port, *args):
    # "resume" attaches without resetting -- without it the UIFlow
    # launcher restarts, takes the REPL, and mpremote times out with
    # "could not enter raw repl"
    cmd = [sys.executable, "-m", "mpremote", "connect", port, "resume"] + list(args)
    print("  $", " ".join(cmd[3:]))
    return subprocess.run(cmd, cwd=ROOT).returncode


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    port = sys.argv[1]
    boot_only = "--main" in sys.argv
    wipe = "--wipe" in sys.argv

    if not os.path.exists(os.path.join(ROOT, "config.py")):
        print("config.py is missing.")
        print("Copy config.example.py to config.py and fill in your Wi-Fi,")
        print("repo URL and dashboard URLs first.")
        return 1

    print("installing to %s" % port)

    if boot_only:
        mp(port, "fs", "cp", "main.py", ":main.py")
        print("\nmain.py replaced. Power cycle the device.")
        return 0

    if wipe:
        print("clearing OTA state")
        for f in ("version.txt", "crash.txt"):
            mp(port, "fs", "rm", ":" + f)

    mp(port, "fs", "mkdir", ":app")

    for f in CORE + ["config.py"]:
        if mp(port, "fs", "cp", f, ":" + f) != 0:
            print("FAILED on %s" % f)
            return 1

    for f in APP:
        if mp(port, "fs", "cp", f, ":" + f) != 0:
            print("FAILED on %s" % f)
            return 1

    print("\ndone. Power cycle the device, or:")
    print("  %s -m mpremote connect %s reset" % (sys.executable, port))
    print("\nTo watch it boot:")
    print("  %s -m mpremote connect %s repl" % (sys.executable, port))
    return 0


if __name__ == "__main__":
    sys.exit(main())
