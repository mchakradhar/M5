#!/usr/bin/env python3
"""
install.py  --  one-time cable install, and the recovery path.

Uses mpremote (already in your .venv). Run from the repo root:

    .venv\\Scripts\\python.exe install.py COM7            # full install
    .venv\\Scripts\\python.exe install.py COM7 --main     # main.py only
    .venv\\Scripts\\python.exe install.py COM7 --wipe     # clear OTA state too
    .venv\\Scripts\\python.exe install.py COM7 --clean    # also delete /.stage and /.bak

Find the port with:  .venv\\Scripts\\python.exe -m serial.tools.list_ports

After the first run, you should never need this again -- updates arrive over
Wi-Fi. Keep it for the day a bad push stops the device booting.
"""

import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))

CLEANUP = (
    "import os\n"
    "def rt(p):\n"
    "    try: st=os.stat(p)\n"
    "    except OSError: return\n"
    "    if st[0] & 0x4000:\n"
    "        for n in os.listdir(p): rt(p+'/'+n)\n"
    "        os.rmdir(p)\n"
    "    else: os.remove(p)\n"
    "rt('/.stage'); rt('/.bak')\n"
    "s=os.statvfs('/'); print('free bytes:', s[0]*s[4], 'of', s[0]*s[2])\n"
)

CORE = ["main.py", "ota.py", "wifi_setup.py"]


def app_files():
    """Every app/*.py on disk, discovered rather than hardcoded.

    A fixed list here silently drifts from the manifest: adding app/updater.py
    and forgetting this line shipped a device that imported a module the cable
    install had never copied, and it boot-looped."""
    d = os.path.join(ROOT, "app")
    if not os.path.isdir(d):
        return []
    return sorted("app/" + f for f in os.listdir(d) if f.endswith(".py"))


def check_against_manifest(files):
    """Warn if the cable install and the OTA manifest disagree."""
    try:
        import json
        with open(os.path.join(ROOT, "manifest.json")) as f:
            want = set(json.load(f).get("files", {}))
    except Exception:
        return
    have = set(files)
    missing = sorted(w for w in want if w not in have and w != "main.py")
    if missing:
        print("WARNING: in manifest but not being installed: %s" % ", ".join(missing))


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
    clean = "--clean" in sys.argv or wipe

    if not os.path.exists(os.path.join(ROOT, "config.py")):
        print("config.py is missing.")
        print("Copy config.example.py to config.py and fill in your Wi-Fi,")
        print("repo URL and dashboard URLs first.")
        return 1

    print("installing to %s" % port)

    if clean:
        # failed installs from the staging-based updater leave /.stage and
        # /.bak behind, and this filesystem is small enough that they matter
        print("clearing /.stage and /.bak")
        mp(port, "exec", CLEANUP)

    if boot_only:
        mp(port, "fs", "cp", "main.py", ":main.py")
        print("\nmain.py replaced. Power cycle the device.")
        return 0

    if wipe:
        print("clearing OTA state")
        for f in ("version.txt", "crash.txt"):
            mp(port, "fs", "rm", ":" + f)

    APP = app_files()
    check_against_manifest(CORE + APP)
    print("installing %d files" % (len(CORE) + len(APP) + 1))

    mp(port, "fs", "mkdir", ":app")

    for f in CORE + ["config.py"]:
        if mp(port, "fs", "cp", f, ":" + f) != 0:
            print("FAILED on %s" % f)
            return 1

    for f in APP:
        if mp(port, "fs", "cp", f, ":" + f) != 0:
            print("FAILED on %s" % f)
            return 1

    # reset the recorded version so the next boot re-syncs the exact manifest
    # set over the air -- belt and braces against a partial cable install
    with open(os.path.join(ROOT, "_zero.txt"), "w") as f:
        f.write("0")
    mp(port, "fs", "cp", "_zero.txt", ":version.txt")
    os.remove(os.path.join(ROOT, "_zero.txt"))
    mp(port, "fs", "rm", ":crash.txt")

    print("\ndone. Power cycle the device, or:")
    print("  %s -m mpremote connect %s reset" % (sys.executable, port))
    print("\nTo watch it boot:")
    print("  %s -m mpremote connect %s repl" % (sys.executable, port))
    return 0


if __name__ == "__main__":
    sys.exit(main())
