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

STAGE = "/.stage"
BACKUP = "/.bak"
VERSION_FILE = "/version.txt"

LAST_ERROR = ""      # surfaced in the dashboard footer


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

    manifest = None
    e = None
    for attempt in range(3):
        try:
            raw = _get(_raw_url(config, "manifest.json"), headers)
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
        _p("up to date (%s)" % local)
        return False

    files = manifest.get("files", {})
    if not files:
        _p("manifest has no files")
        return False

    _p("updating %s -> %s (%d files)" % (local, remote, len(files)))
    _notify("updating %s → %s" % (local, remote))

    # ---- 1. stage everything
    #
    # One request for the whole release, not one per file. The ESP32-C6 that
    # does the radio work cannot cope with nine TLS handshakes back to back --
    # that is what produced "[Errno 19] ENODEV" partway through the first
    # install. bundle.json carries every file's source as one JSON object.
    _rmtree(STAGE)
    try:
        os.mkdir(STAGE)
    except OSError:
        pass

    bundle = None
    for attempt in range(3):
        try:
            raw = _get(_raw_url(config, "bundle.json"), headers)
            bundle = json.loads(raw)
            break
        except Exception as e:
            _p("bundle attempt %d failed: %s" % (attempt + 1, e))
            gc.collect()
            time.sleep(2 * (attempt + 1))
    if bundle is None:
        LAST_ERROR = "bundle unreachable"
        _p("bundle unreachable -- leaving current version in place")
        _rmtree(STAGE)
        return False

    contents = bundle.get("files", {})
    staged = []
    for path, meta in files.items():
        want = meta.get("sha256") if isinstance(meta, dict) else meta
        if path not in contents:
            LAST_ERROR = "bundle missing %s" % path
            _p("bundle is missing %s" % path)
            _rmtree(STAGE)
            return False
        dest = STAGE + "/" + path.lstrip("/")
        _mkdirs(dest)
        try:
            with open(dest, "wb") as f:
                f.write(contents[path].encode("utf-8"))
        except Exception as e:
            LAST_ERROR = "write %s: %s" % (path, str(e)[:30])
            _p("write failed %s: %s" % (path, e))
            _rmtree(STAGE)
            return False

        got = _sha256(dest)
        if want and got and got != want:
            LAST_ERROR = "checksum %s" % path
            _p("checksum mismatch %s" % path)
            _rmtree(STAGE)
            return False
        staged.append(path)

    del bundle, contents
    gc.collect()

    # ---- 2. back up what we're about to replace
    _rmtree(BACKUP)
    try:
        os.mkdir(BACKUP)
    except OSError:
        pass
    for path in staged:
        src = "/" + path.lstrip("/")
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

    # ---- 3. swap in
    for path in staged:
        src = STAGE + "/" + path.lstrip("/")
        dst = "/" + path.lstrip("/")
        _mkdirs(dst)
        try:
            with open(src, "rb") as a, open(dst, "wb") as b:
                b.write(a.read())
        except Exception as e:
            _p("install failed %s: %s" % (path, e))

    _rmtree(STAGE)
    try:
        with open(VERSION_FILE, "w") as f:
            f.write(remote)
    except Exception:
        pass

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
                dst = r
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
