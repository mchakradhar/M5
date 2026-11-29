#!/usr/bin/env python3
"""
release.py  --  regenerate manifest.json, then commit and push.

Run from the repo root on any machine with Python 3:

    python release.py              # bump version, write manifest, commit, push
    python release.py --no-push    # manifest + commit only
    python release.py --dry-run    # just show what would change

The Tab5 polls manifest.json; bumping "version" is what triggers an update.
Files listed in SKIP never ship -- config.py above all, so the device keeps
its own Wi-Fi credentials and endpoints forever.
"""

import hashlib
import json
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.abspath(__file__))
MANIFEST = os.path.join(ROOT, "manifest.json")
BUNDLE = os.path.join(ROOT, "bundle.json")

# Shipped to the device. main.py is deliberately absent: it is the recovery
# file and is only ever installed by cable.
INCLUDE_DIRS = ("app",)
INCLUDE_FILES = ("ota.py", "wifi_setup.py")

SKIP = {
    "config.py", "config.example.py", "manifest.json", "release.py",
    "README.md", ".gitignore", "main.py", "bundle.json",
}
SKIP_EXT = (".pyc", ".pyo", ".md", ".bat", ".sh")
SKIP_DIRS = {".git", ".venv", "__pycache__", ".stage", ".bak", "old"}


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


def collect():
    files = {}
    for name in INCLUDE_FILES:
        p = os.path.join(ROOT, name)
        if os.path.exists(p):
            files[name] = {"sha256": sha256(p), "size": os.path.getsize(p)}

    for d in INCLUDE_DIRS:
        base = os.path.join(ROOT, d)
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = [x for x in dirnames if x not in SKIP_DIRS]
            for fn in filenames:
                if fn in SKIP or fn.endswith(SKIP_EXT):
                    continue
                full = os.path.join(dirpath, fn)
                rel = os.path.relpath(full, ROOT).replace("\\", "/")
                files[rel] = {"sha256": sha256(full), "size": os.path.getsize(full)}
    return files


def compile_check(files):
    """Refuse to ship a file that won't even parse. Cheap insurance against
    pushing a syntax error to a device sitting on a desk somewhere."""
    import py_compile
    import tempfile
    bad = []
    with tempfile.TemporaryDirectory() as tmp:
        for i, rel in enumerate(sorted(files)):
            if not rel.endswith(".py"):
                continue
            try:
                py_compile.compile(os.path.join(ROOT, rel), doraise=True,
                                   cfile=os.path.join(tmp, "c%d.pyc" % i))
            except Exception as e:
                bad.append("%s: %s" % (rel, e))
    return bad


def run(cmd):
    print("  $", " ".join(cmd))
    return subprocess.run(cmd, cwd=ROOT).returncode


def main():
    dry = "--dry-run" in sys.argv
    push = "--no-push" not in sys.argv and not dry

    files = collect()
    print("files to ship: %d" % len(files))
    for rel in sorted(files):
        print("  %-28s %6d  %s" % (rel, files[rel]["size"], files[rel]["sha256"][:12]))

    bad = compile_check(files)
    if bad:
        print("\nREFUSING TO RELEASE -- these do not compile:")
        for b in bad:
            print("  " + b)
        return 1

    try:
        with open(MANIFEST) as f:
            old = json.load(f)
    except Exception:
        old = {"version": "0", "files": {}}

    same = {k: v["sha256"] for k, v in files.items()} == \
           {k: (v.get("sha256") if isinstance(v, dict) else v)
            for k, v in old.get("files", {}).items()}
    if same:
        print("\nnothing changed since version %s" % old.get("version"))
        return 0

    version = time.strftime("%Y.%m.%d.%H%M", time.localtime())
    manifest = {
        "version": version,
        "built": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime()),
        "files": files,
    }

    print("\nversion %s -> %s" % (old.get("version"), version))
    if dry:
        print("(dry run, nothing written)")
        return 0

    with open(MANIFEST, "w") as f:
        json.dump(manifest, f, indent=2, sort_keys=True)
        f.write("\n")
    print("wrote manifest.json")

    # bundle.json holds every shipped file's source in one object, so the
    # device needs a single HTTPS request per update instead of one per file.
    # The ESP32-C6 radio chokes on rapid consecutive TLS handshakes.
    bundle = {"version": version, "files": {}}
    for rel in sorted(files):
        with open(os.path.join(ROOT, rel), "r", encoding="utf-8") as f:
            bundle["files"][rel] = f.read()
    with open(BUNDLE, "w", encoding="utf-8") as f:
        json.dump(bundle, f, sort_keys=True)
        f.write("\n")
    print("wrote bundle.json (%d KB)" % (os.path.getsize(BUNDLE) // 1024))

    if run(["git", "add", "-A"]) == 0 and \
       run(["git", "commit", "-m", "release %s" % version]) == 0 and push:
        run(["git", "push"])
        print("\npushed. The Tab5 picks this up at its next check.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
