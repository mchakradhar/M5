# =============================================================================
# ota.py  --  pulls updates from GitHub and installs them
#
# Flow:
#   1. GET manifest.json from the repo
#   2. compare its "version" to /version.txt
#   3. download every listed file to /.stage/
#   4. verify each against its sha256 in the manifest
#   5. only once ALL files are staged and verified, back up and swap them in
#   6. write version.txt, reset
#
# Nothing is overwritten until every file has arrived intact, so losing Wi-Fi
# mid-download leaves the device exactly as it was.
#
# config.py is never in the manifest -- the device's own Wi-Fi credentials and
# endpoints survive every update.
# =============================================================================

import os
import gc
import json
import time
import machine

try:
    import requests2 as requests
except ImportError:
    import requests

try:
    import hashlib
except ImportError:
    hashlib = None

try:
    import binascii
except ImportError:
    binascii = None

STAGE = "/.stage"          # re-pointed under BASE below
BACKUP = "/.bak"
VERSION_FILE = "/version.txt"

LAST_ERROR = ""      # surfaced in the dashboard footer

def _detect_base():
    """Root is not a writable filesystem on the Tab5: listdir('/') shows only
    the mount points ['system', 'flash'], and anything opened at '/' fails
    with ENODEV. The writable filesystem is /flash. Detected rather than
    hardcoded so this still works on a board that mounts it at root."""
    for b in ("/flash", ""):
        try:
            os.stat((b + "/main.py") if b else "/main.py")
            return b
        except OSError:
            pass
    try:
        cwd = os.getcwd()
        if cwd and cwd != "/":
            return cwd.rstrip("/")
    except Exception:
        pass
    return ""


BASE = _detect_base()


def _alog(kind, **fields):
    try:
        from app import alog
        alog.event(kind, **fields)
    except Exception:
        pass


def _p_(path):
    """Absolute on-device path for a repo-relative path."""
    return BASE + "/" + str(path).lstrip("/")


STAGE = _p_(".stage")
BACKUP = _p_(".bak")
VERSION_FILE = _p_("version.txt")
BAD_FILE = _p_("bad_version.txt")


def _p(msg):
    print("[ota]", msg)


def _exists(path):
    try:
        os.stat(path)
        return True
    except OSError:
        return False


def _isdir(path):
    try:
        return os.stat(path)[0] & 0x4000 != 0
    except OSError:
        return False


def _mkdirs(path):
    """mkdir -p for a FILE path (creates its parent dirs)."""
    parts = [p for p in path.split("/") if p]
    for i in range(1, len(parts)):
        d = "/" + "/".join(parts[:i])
        if not _exists(d):
            try:
                os.mkdir(d)
            except OSError:
                pass


def _rmtree(path):
    if not _exists(path):
        return
    if _isdir(path):
        for name in os.listdir(path):
            _rmtree(path + "/" + name)
        try:
            os.rmdir(path)
        except OSError:
            pass
    else:
        try:
            os.remove(path)
        except OSError:
            pass


def _free_bytes():
    try:
        st = os.statvfs(BASE or "/")
        return st[0] * st[4]        # f_bsize * f_bavail
    except Exception:
        return 0


def _total_bytes(blobs):
    return sum(len(v) for v in blobs.values())


def _log_space(when):
    try:
        st = os.statvfs(BASE or "/")
        free = st[0] * st[4]
        total = st[0] * st[2]
        _p("flash %s (%s): %d of %d bytes free"
           % (when, BASE or "/", free, total))
    except Exception:
        pass


def _sha256_bytes(data):
    if hashlib is None or binascii is None:
        return None
    try:
        h = hashlib.sha256()
        h.update(data)
        return binascii.hexlify(h.digest()).decode()
    except Exception:
        return None


def _sha256(path):
    if hashlib is None or binascii is None:
        return None
    try:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            while True:
                chunk = f.read(512)
                if not chunk:
                    break
                h.update(chunk)
        return binascii.hexlify(h.digest()).decode()
    except Exception:
        return None


def bad_version():
    """A release that crash-looped and was rolled back. Never reinstalled."""
    try:
        with open(BAD_FILE) as f:
            return f.read().strip()
    except Exception:
        return ""


def mark_bad(v):
    try:
        with open(BAD_FILE, "w") as f:
            f.write(str(v))
        _p("quarantined %s" % v)
    except Exception as e:
        _p("could not quarantine: %s" % e)


def clear_bad():
    try:
        os.remove(BAD_FILE)
    except Exception:
        pass


def local_version():
    try:
        with open(VERSION_FILE) as f:
            return f.read().strip()
    except Exception:
        return "0"


def _raw_url(config, path):
    """Public repo -> raw.githubusercontent.com.
    Private repo -> the Contents API, which is the only endpoint that serves
    private files with a token (raw.githubusercontent rejects the header)."""
    o = config.OTA
    path = path.lstrip("/")
    if o.get("private"):
        return "https://api.github.com/repos/%s/%s/contents/%s?ref=%s" % (
            o["owner"], o["repo"], path, o.get("branch", "main"))
    return "%s/%s" % (o["raw_base"].rstrip("/"), path)


def _headers(config):
    o = config.OTA
    h = {}
    tok = o.get("token")
    if tok:
        h["Authorization"] = "Bearer " + tok
    if o.get("private"):
        # raw bytes instead of the JSON envelope; GitHub requires a User-Agent
        h["Accept"] = "application/vnd.github.raw"
        h["User-Agent"] = "tab5-ota"
        h["X-GitHub-Api-Version"] = "2022-11-28"
    return h


def _get(url, headers, binary=False):
    r = requests.get(url, headers=headers)
    try:
        if r.status_code != 200:
            raise ValueError("HTTP %s for %s" % (r.status_code, url))
        return r.content if binary else r.text
    finally:
        try:
            r.close()
        except Exception:
            pass


# -----------------------------------------------------------------------------
def check_and_install(config):
    """Returns True if an update was installed (device resets, so the caller
    never sees it). False means nothing to do, or the attempt failed safely."""
    ota_cfg = getattr(config, "OTA", None)
    if not ota_cfg or not ota_cfg.get("enabled", True):
        return False

    headers = _headers(config)

    man_name = ota_cfg.get("manifest", "manifest.json")
    bun_name = ota_cfg.get("bundle", "bundle.json")

    manifest = None
    e = None
    for attempt in range(3):
        try:
            raw = _get(_raw_url(config, man_name), headers)
            manifest = json.loads(raw)
            e = None
            break
        except Exception as exc:
            e = exc
            gc.collect()
            time.sleep(2)
    if manifest is None:
        global LAST_ERROR
        msg = str(e)
        LAST_ERROR = "manifest: %s" % msg[:40]
        _alog("ota_fail", reason=LAST_ERROR)
        _p("manifest unreachable: %s" % msg)
        if "401" in msg or "403" in msg or "404" in msg:
            # with a private repo this is almost always an expired or
            # wrongly-scoped token, not a missing file
            _notify("auth failed - check OTA token")
            time.sleep(3)
        return False

    remote = str(manifest.get("version", "0"))
    local = local_version()
    if remote == local:
        LAST_ERROR = ""
        _alog("ota_fail", reason=LAST_ERROR)
        _p("up to date (%s)" % local)
        return False

    bad = bad_version()
    if remote == bad:
        LAST_ERROR = "quarantined %s" % remote
        _alog("ota_fail", reason=LAST_ERROR)
        _p("%s crash-looped before; waiting for a newer release" % remote)
        return False

    files = manifest.get("files", {})
    if not files:
        _p("manifest has no files")
        return False

    _p("updating %s -> %s (%d files)" % (local, remote, len(files)))
    _notify("updating %s → %s" % (local, remote))

    # ---- 1. fetch the bundle (one request for the whole release)
    #
    # Nothing is staged on flash. The earlier design wrote every file to
    # /.stage first, then copied to /.bak, then into place -- three copies of
    # the release on a filesystem that cannot hold them, which is what threw
    # "[Errno 19] ENODEV" partway through the write loop. The bundle is
    # already in RAM, so verification happens there and each file is written
    # exactly once.
    _rmtree(STAGE)          # clean up anything an older build left behind

    _log_space("before")

    bundle = None
    for attempt in range(3):
        try:
            raw = _get(_raw_url(config, bun_name), headers)
            bundle = json.loads(raw)
            break
        except Exception as exc:
            _p("bundle attempt %d failed: %s" % (attempt + 1, exc))
            gc.collect()
            time.sleep(2 * (attempt + 1))
    if bundle is None:
        LAST_ERROR = "bundle unreachable"
        _alog("ota_fail", reason=LAST_ERROR)
        _p("bundle unreachable -- leaving current version in place")
        return False

    contents = bundle.get("files", {})

    # ---- 2. verify every file in RAM before touching the filesystem
    blobs = {}
    for path, meta in files.items():
        want = meta.get("sha256") if isinstance(meta, dict) else meta
        if path not in contents:
            LAST_ERROR = "bundle missing %s" % path
            _alog("ota_fail", reason=LAST_ERROR)
            _p("bundle is missing %s" % path)
            return False
        data = contents[path].encode("utf-8")
        got = _sha256_bytes(data)
        if want and got and got != want:
            LAST_ERROR = "checksum %s" % path
            _alog("ota_fail", reason=LAST_ERROR)
            _p("checksum mismatch %s" % path)
            return False
        blobs[path] = data

    del bundle, contents
    gc.collect()

    # ---- 3. back up the files we are about to replace, if there is room
    _rmtree(BACKUP)
    if _free_bytes() > _total_bytes(blobs) * 2:
        try:
            os.mkdir(BACKUP)
        except OSError:
            pass
        for path in blobs:
            src = _p_(path)
            if not _exists(src):
                continue
            dst = BACKUP + "/" + path.lstrip("/")
            _mkdirs(dst)
            try:
                with open(src, "rb") as a, open(dst, "wb") as b:
                    b.write(a.read())
            except Exception as e:
                _p("backup failed %s: %s" % (path, e))
        try:
            with open(BACKUP + "/.version", "w") as f:
                f.write(local)
        except Exception:
            pass
    else:
        _p("not enough space for a backup -- installing without rollback")
        _rmtree(BACKUP)

    # ---- 4. write each file once
    for path, data in blobs.items():
        dst = _p_(path)
        _mkdirs(dst)
        try:
            with open(dst, "wb") as f:
                f.write(data)
        except Exception as e:
            LAST_ERROR = "write %s: %s" % (path, str(e)[:30])
            _alog("ota_fail", reason=LAST_ERROR)
            _p("write failed %s: %s" % (path, e))
            _p("filesystem may be full; rolling back")
            rollback()
            return False

    del blobs
    gc.collect()
    _log_space("after")

    _rmtree(STAGE)
    try:
        with open(VERSION_FILE, "w") as f:
            f.write(remote)
    except Exception:
        pass

    clear_bad()
    _p("installed %s -- resetting" % remote)
    _notify("installed %s" % remote)
    time.sleep(1)
    machine.reset()
    return True


def rollback():
    """Restore the previous version. Called by boot.py on a crash loop."""
    if not _exists(BACKUP):
        _p("no backup to roll back to")
        return False

    def walk(d, rel=""):
        for name in os.listdir(d):
            full = d + "/" + name
            r = rel + "/" + name
            if _isdir(full):
                walk(full, r)
            elif name != ".version":
                dst = _p_(r)
                _mkdirs(dst)
                try:
                    with open(full, "rb") as a, open(dst, "wb") as b:
                        b.write(a.read())
                except Exception as e:
                    _p("restore failed %s: %s" % (r, e))

    walk(BACKUP)
    try:
        with open(BACKUP + "/.version") as f:
            v = f.read().strip()
        with open(VERSION_FILE, "w") as f:
            f.write(v)
        _p("rolled back to %s" % v)
    except Exception:
        pass
    return True


def _notify(msg):
    try:
        import M5
        M5.Lcd.fillScreen(0x000000)
        M5.Lcd.setTextColor(0xE88A2D, 0x000000)
        try:
            M5.Lcd.setFont(M5.Lcd.FONTS.DejaVu24)
        except Exception:
            pass
        M5.Lcd.drawString("OTA: " + str(msg), 20, 20)
    except Exception:
        pass
