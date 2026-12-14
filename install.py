#!/usr/bin/env python3
"""
install.py  --  one-time cable install, and the recovery path.

Uses mpremote (already in your .venv). Run from the repo root:

    .venv\\Scripts\\python.exe install.py COM7            # Tab5 (default)
    .venv\\Scripts\\python.exe install.py COM9 --cores3   # CoreS3 Lite

    # just config.py + id.py, a couple of seconds -- for trying a rotation
    # or a brightness without reinstalling everything
    .venv\\Scripts\\python.exe install.py COM9 --cores3 --config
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

# Which device this install is for. The file list comes from that device's
# manifest, so a cable install and an over-the-air update always agree.
# `config` is the name on THIS machine, so a Tab5 and a CoreS3 can share one
# folder. On the device it is always installed as config.py -- each device
# only ever holds its own, and every module imports plain `config`.
# One config.py serves both machines: it carries the shared Wi-Fi and URLs
# once and a per-device block, and works out which it is from id.py. The
# installer writes id.py, so there is nothing to edit by hand.
DEVICES = {
    "tab5":   {"manifest": "manifest.json",
               "main": "main.py",        "id": "TAB5"},
    "cores3": {"manifest": "manifest_cores3.json",
               "main": "main_cores3.py", "id": "CORES3"},
}


def device_files(device):
    """Exactly what that device's manifest lists -- no more, no less.

    Taken from the manifest rather than from a hand-kept list or a glob of
    app/: a fixed list drifted once already (app/updater.py was added to the
    release and not here, and the device boot-looped on the missing import),
    and a glob would push the Tab5's screens onto the CoreS3."""
    import json
    p = os.path.join(ROOT, DEVICES[device]["manifest"])
    with open(p) as f:
        files = sorted(json.load(f)["files"])
    return [f for f in files if f not in CORE]


def _write_id(port, spec):
    """id.py is what config.py reads to know which machine it is on. Written
    here rather than kept in the repo: it is the one genuinely per-device
    file, and hand-editing it is the step worth removing."""
    idp = os.path.join(ROOT, "_id_tmp.py")
    with open(idp, "w") as f:
        f.write("# written by install.py -- not shipped over the air\n")
        f.write("DEVICE = %r\n" % spec["id"])
    rc = mp(port, "fs", "cp", "_id_tmp.py", ":id.py")
    os.remove(idp)
    if rc != 0:
        print("FAILED on id.py")
    return rc


def pick_device(argv):
    for d in DEVICES:
        if ("--" + d) in argv:
            return d
    return "tab5"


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
    device = pick_device(sys.argv)
    spec = DEVICES[device]
    print("device: %s   main <- %s   id.py DEVICE=%s"
          % (device, spec["main"], spec["id"]))
    if device == "tab5" and "--cores3" not in sys.argv:
        print("   (no --cores3 given, so installing the Tab5 build:")
        print("    its 1280x720 screens, not the CoreS3 status board)")
    boot_only = "--main" in sys.argv
    config_only = "--config" in sys.argv
    wipe = "--wipe" in sys.argv
    clean = "--clean" in sys.argv or wipe

    if not os.path.exists(os.path.join(ROOT, "config.py")):
        print("config.py is missing.")
        print("Copy config.example.py to config.py and fill in your Wi-Fi,")
        print("repo URL and dashboard URLs first. The same file serves both")
        print("devices.")
        return 1

    print("installing to %s" % port)

    if clean:
        # failed installs from the staging-based updater leave /.stage and
        # /.bak behind, and this filesystem is small enough that they matter
        print("clearing /.stage and /.bak")
        mp(port, "exec", CLEANUP)

    if config_only:
        # config.py and id.py are the only files you iterate on, and both are
        # cable-only, so this is the loop worth making short
        if mp(port, "fs", "cp", "config.py", ":config.py") != 0:
            print("FAILED on config.py")
            return 1
        if _write_id(port, spec) != 0:
            return 1
        print("\nconfig.py and id.py replaced. Power cycle the device.")
        return 0

    if boot_only:
        mp(port, "fs", "cp", spec["main"], ":main.py")
        print("\nmain.py replaced from %s. Power cycle the device."
              % spec["main"])
        return 0

    if wipe:
        print("clearing OTA state")
        for f in ("version.txt", "crash.txt"):
            mp(port, "fs", "rm", ":" + f)

    APP = device_files(device)
    print("installing %d files" % (len(CORE) + len(APP) + 1))

    mp(port, "fs", "mkdir", ":app")

    if mp(port, "fs", "cp", spec["main"], ":main.py") != 0:
        print("FAILED on %s" % spec["main"])
        return 1

    for f in ["ota.py", "wifi_setup.py", "config.py"]:
        if mp(port, "fs", "cp", f, ":" + f) != 0:
            print("FAILED on %s" % f)
            return 1

    if _write_id(port, spec) != 0:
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
