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
#
# One repo, two devices. The alarm logic, the poller, the network and the
# updater are identical on both; only the screen differs. A fix to a shared
# file therefore reaches both devices from one commit, which is the whole
# reason they live together.
SHARED = ("ota.py", "wifi_setup.py",
          "app/__init__.py", "app/ui.py", "app/net.py", "app/book.py",
          "app/alarm.py", "app/watch.py", "app/updater.py", "app/alog.py", "app/mute.py", "app/settings.py")

DEVICES = {
    # the Tab5 keeps the original file names so it goes on updating untouched
    "tab5": {
        "manifest": "manifest.json",
        "bundle": "bundle.json",
        "files": SHARED + ("app/home.py", "app/india.py", "app/us.py"),
    },
    # CoreS3 Lite: status board only, so it carries none of the big screens
    "cores3": {
        "manifest": "manifest_cores3.json",
        "bundle": "bundle_cores3.json",
        "files": SHARED + ("app/status.py",),
    },
}

INCLUDE_DIRS = ("app",)
INCLUDE_FILES = ("ota.py", "wifi_setup.py")

SKIP = {
    "config.py", "config.example.py", "manifest.json", "release.py",
    "README.md", ".gitignore", "main.py", "bundle.json",
    "main_cores3.py", "id.py", "_id_tmp.py", "diag.py", "probe_shape.py",
    "manifest_cores3.json", "bundle_cores3.json",
}
SKIP_EXT = (".pyc", ".pyo", ".md", ".bat", ".sh")
SKIP_DIRS = {".git", ".venv", "__pycache__", ".stage", ".bak", "old"}


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


def collect(device=None):
    want = DEVICES[device]["files"] if device else None
    files = {}
    for name in INCLUDE_FILES:
        if want and name not in want:
            continue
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
                if want and rel not in want:
                    continue
                files[rel] = {"sha256": sha256(full), "size": os.path.getsize(full)}
    return files


def layout_check(files):
    """A screen whose rows do not fit is a bug you only see on the device.

    The 320x240 build once shipped with eleven pixels left for the account
    cards; the arithmetic was in a scratch script instead of here, so nothing
    stopped it. It then shipped again with only three of six heartbeat dots
    drawn, because the overflow was skipped rather than wrapped."""
    import re as _re
    import types as _types
    bad = []
    path = os.path.join(ROOT, "app", "india.py")
    if "app/india.py" not in files or not os.path.exists(path):
        return bad
    src = open(path, encoding="utf-8").read()

    def grab(name):
        m = _re.search(r"^def %s\(.*?(?=^\S|\Z)" % name, src, _re.M | _re.S)
        return m.group(0) if m else ""

    chunk = ("SIG_HEAD = 28\nSIG_ROW = 36\nTOT_H = 54\n"
             "HB_Y = 58\nHB_H = 44\n"
             "def age_str(x):\n    return '1m'\n" +
             "\n".join(grab(n) for n in ("small", "fs", "hb_items", "hb_rows",
                                          "hb_h", "sig_y", "sig_head",
                                          "sig_row", "tot_h", "show_signals")))
    # six dots is what the India feed actually sends: algos, signals and the
    # four VM start/login flags
    sample = {"algo_ok": True, "sig_ok": True,
              "system": {"vm_start_ok": True, "vm_login_ok": True,
                         "basic_vm_ok": True, "basic_vm_login_ok": True}}

    # the same fake metrics test_render.py uses, so the two guards cannot
    # disagree about how tall a font is
    try:
        sys.path.insert(0, ROOT)
        from test_render import FakeUI as _Fake
    except Exception:
        _Fake = None

    for W, H, name in ((1280, 720, "Tab5"), (320, 240, "CoreS3")):
        if _Fake is None:
            fake = _types.SimpleNamespace(W=W, H=H)
        else:
            fake = _Fake()
            fake.W, fake.H = W, H
        ns = {"ui": fake}
        try:
            exec(compile(chunk, "layout", "exec"), ns)
        except Exception as e:
            bad.append("layout check could not run: %s" % e)
            return bad
        sm = ns["small"]()

        # every heartbeat the feed sends has to be on screen somewhere
        items = ns["hb_items"](sample)
        per = 3 if sm else len(items)
        if ns["hb_rows"](len(items)) * per < len(items):
            bad.append("%s: %d heartbeats do not fit in %d rows"
                       % (name, len(items), ns["hb_rows"](len(items))))

        blk = 0
        if ns["show_signals"]():
            blk = ns["sig_head"]() + 5 * ns["sig_row"]() + 8
        pad_v = 4 if sm else 10
        footer_top = H - (14 if sm else 22)
        tot_y = footer_top - ns["tot_h"]() - (2 if sm else 8)
        top = ns["sig_y"](sample) + blk + pad_v
        bot = tot_y - pad_v
        for n in (2, 5):
            cols = 3 if W >= 1100 else 2 if W >= 700 else 1
            cols = min(cols, n)
            rows = (n + cols - 1) // cols
            gap = 2 if sm else 10
            ch = (bot - top - (rows - 1) * gap) // rows
            if sm:
                ch = min(ch, 30)
            floor = 22 if sm else 60
            if ch < floor:
                bad.append("%s (%dx%d): %d accounts leaves %d px per row "
                           "(need %d)" % (name, W, H, n, ch, floor))
    return bad


def import_check(files):
    """Every `from app.X import` / `import app.X` inside a shipped file must
    resolve to a file this device also carries. Shipping app/india.py without
    app/book.py would brick the device on the first boot after the update,
    and nothing else here would have noticed."""
    import re
    bad = []
    have = set(files)
    pat = re.compile(r"^\s*(?:from\s+app\.(\w+)\s+import|import\s+app\.(\w+))",
                     re.M)
    for rel in sorted(files):
        if not rel.endswith(".py"):
            continue
        with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
            src = f.read()
        for m in pat.finditer(src):
            mod = m.group(1) or m.group(2)
            need = "app/%s.py" % mod
            if need not in have:
                bad.append("%s imports %s, not in this device's file set"
                           % (rel, need))
    # `from app import X` form
    # [^\S\n] is "whitespace but not a newline": without it the group runs
    # on into the following lines and every later import looks like a name
    pat2 = re.compile(r"^[^\S\n]*from[^\S\n]+app[^\S\n]+import[^\S\n]+"
                      r"([A-Za-z_][\w]*(?:[^\S\n]*,[^\S\n]*[A-Za-z_][\w]*)*)", re.M)
    for rel in sorted(files):
        if not rel.endswith(".py"):
            continue
        with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
            src = f.read()
        for m in pat2.finditer(src):
            for name in m.group(1).split(","):
                name = name.strip()
                if not name or name == "config":
                    continue
                need = "app/%s.py" % name
                if need not in have:
                    bad.append("%s imports app.%s, not in this device's file set"
                               % (rel, name))
    return sorted(set(bad))


def toplevel_check(files):
    """Catch a module-level call to something defined further down.

    A sed that added a log hook put one at the top of ota.py, above the
    function it called. py_compile is happy with that -- it is only a
    NameError at import time, on the device, after the update has already
    replaced the working copy. That is a brick, and nothing here would have
    stopped it."""
    import ast
    bad = []
    for rel in files:
        path = os.path.join(ROOT, rel)
        if not path.endswith(".py") or not os.path.exists(path):
            continue
        try:
            tree = ast.parse(open(path, encoding="utf-8").read(), rel)
        except Exception:
            continue                     # compile_check reports syntax
        known = set(dir(__builtins__)) | {"__name__", "__file__"}
        def calls(node):
            """Calls this statement makes when the module is imported --
            so not the ones inside a def, which run later."""
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef,
                                 ast.Lambda)):
                return
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                yield node
            for child in ast.iter_child_nodes(node):
                for c in calls(child):
                    yield c

        for node in tree.body:
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef,
                                     ast.ClassDef)):
                for sub in calls(node):
                    n = sub.func.id
                    if n not in known and not n[0].isupper():
                        bad.append("%s line %d: calls %s() before it is "
                                   "defined" % (rel, sub.lineno, n))
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef,
                                 ast.ClassDef)):
                known.add(node.name)
            elif isinstance(node, (ast.Import, ast.ImportFrom)):
                for al in node.names:
                    known.add((al.asname or al.name).split(".")[0])
            elif isinstance(node, (ast.Assign, ast.AugAssign, ast.AnnAssign)):
                for t in ast.walk(node):
                    if isinstance(t, ast.Name) and isinstance(t.ctx, ast.Store):
                        known.add(t.id)
            elif isinstance(node, (ast.If, ast.Try, ast.For, ast.While)):
                for t in ast.walk(node):
                    if isinstance(t, ast.Name) and isinstance(t.ctx, ast.Store):
                        known.add(t.id)
                    elif isinstance(t, (ast.FunctionDef, ast.ClassDef)):
                        known.add(t.name)
    return bad


def render_check(files):
    """Run the off-device test suites: every screen drawn against a fake
    canvas, and the alarm's sound path.

    layout_check does the arithmetic; this one actually calls the drawing
    code and fails if any primitive lands outside the box it was given.
    Three separate overlaps shipped before this existed."""
    import subprocess
    if not any(f.startswith("app/") for f in files):
        return []
    bad = []
    for name in ("test_alarm.py", "test_watch.py", "test_render.py",
                 "test_sound.py"):
        path = os.path.join(ROOT, name)
        if not os.path.exists(path):
            continue
        r = subprocess.run([sys.executable, "-I", path], cwd=ROOT,
                           capture_output=True, text=True)
        if r.returncode == 0:
            continue
        tail = (r.stdout + r.stderr).strip().splitlines()
        bad.append("%s failed: %s" % (name, tail[-1] if tail else "no output"))
    return bad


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

    version = time.strftime("%Y.%m.%d.%H%M", time.localtime())
    built = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())
    changed = False
    plan = []

    for device in sorted(DEVICES):
        spec = DEVICES[device]
        files = collect(device)

        missing = [f for f in spec["files"] if f not in files]
        if missing:
            print("REFUSING: %s is missing %s" % (device, ", ".join(missing)))
            return 1

        bad = (compile_check(files) + import_check(files)
               + toplevel_check(files) + layout_check(files)
               + render_check(files))
        if bad:
            print("\nREFUSING TO RELEASE -- the release is not safe to ship:")
            for b in bad:
                print("  " + b)
            return 1

        try:
            with open(os.path.join(ROOT, spec["manifest"])) as f:
                old_m = json.load(f)
        except Exception:
            old_m = {"version": "0", "files": {}}

        same = {k: v["sha256"] for k, v in files.items()} == \
               {k: (v.get("sha256") if isinstance(v, dict) else v)
                for k, v in old_m.get("files", {}).items()}

        total = sum(v["size"] for v in files.values())
        print("%-8s %2d files  %5d bytes  %s" % (
            device, len(files), total, "unchanged" if same else "CHANGED"))
        for rel in sorted(files):
            print("    %-24s %6d" % (rel, files[rel]["size"]))

        if not same:
            changed = True
        plan.append((device, spec, files, old_m.get("version")))

    if not changed:
        print("\nnothing changed on either device")
        return 0

    if dry:
        print("\n(dry run, nothing written)")
        return 0

    for device, spec, files, prev in plan:
        manifest = {"version": version, "built": built, "device": device,
                    "files": files}
        with open(os.path.join(ROOT, spec["manifest"]), "w") as f:
            json.dump(manifest, f, indent=2, sort_keys=True)
            f.write("\n")

        bundle = {"version": version, "device": device, "files": {}}
        for rel in sorted(files):
            with open(os.path.join(ROOT, rel), "r", encoding="utf-8") as f:
                bundle["files"][rel] = f.read()
        with open(os.path.join(ROOT, spec["bundle"]), "w", encoding="utf-8") as f:
            json.dump(bundle, f, sort_keys=True)
            f.write("\n")
        print("wrote %s and %s  (%s -> %s)" % (
            spec["manifest"], spec["bundle"], prev, version))

    if run(["git", "add", "-A"]) == 0 and \
       run(["git", "commit", "-m", "release %s" % version]) == 0 and push:
        run(["git", "push"])
        print("\npushed. Both devices pick this up at their next check.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
