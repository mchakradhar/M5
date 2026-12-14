# =============================================================================
# app/alog.py  --  an on-device event log
#
# Written because an alarm went off at 07:39 on a device nobody was watching
# and there was no way to find out what had fired. Every alarm, every clear,
# every link failure, every boot and every update lands here with enough of
# the surrounding state to answer "why" afterwards rather than guess.
#
# One JSON object per line, appended. Deliberately verbose: flash is cheap
# here (3+ MB free) and a line that turns out to be unnecessary costs
# nothing, while a missing field costs another day of waiting for the fault
# to happen again.
#
# Read it back with:   mpremote connect COMn resume run logdump.py
# =============================================================================

import os
import time

LOG = None
PREV = None
MAX_BYTES = 96 * 1024          # per file; two files kept
_dev = "?"
_fails = 0


def _base():
    """Root is not a writable filesystem on these boards -- everything lives
    under /flash. Getting this wrong silently broke version tracking, the
    crash counter and the saved Wi-Fi list once already."""
    for b in ("/flash", ""):
        try:
            os.stat(b + "/main.py")
            return b
        except Exception:
            pass
    return ""


def init(device="?"):
    global LOG, PREV, _dev
    _dev = device
    b = _base()
    LOG = b + "/events.log"
    PREV = b + "/events.1.log"
    return LOG


def _stamp():
    try:
        t = time.localtime()
        return "%04d-%02d-%02d %02d:%02d:%02d" % t[:6]
    except Exception:
        return "?"


def _fmt(v, depth=0):
    """Small JSON writer. ujson is present, but this keeps key order stable
    so the log diffs cleanly, and never raises on an odd value."""
    if v is None:
        return "null"
    if v is True:
        return "true"
    if v is False:
        return "false"
    if isinstance(v, (int, float)):
        try:
            if v != v or v in (float("inf"), float("-inf")):
                return "null"
        except Exception:
            pass
        return repr(v)
    if isinstance(v, (list, tuple)):
        if depth > 3:
            return '"..."'
        return "[" + ",".join(_fmt(x, depth + 1) for x in v) + "]"
    if isinstance(v, dict):
        if depth > 3:
            return '"..."'
        return "{" + ",".join('"%s":%s' % (_esc(str(k)), _fmt(v[k], depth + 1))
                              for k in sorted(v)) + "}"
    return '"%s"' % _esc(str(v))


def _esc(s):
    out = []
    for ch in s:
        if ch == '"':
            out.append('\\"')
        elif ch == "\\":
            out.append("\\\\")
        elif ch in "\n\r\t":
            out.append(" ")
        elif ord(ch) < 32 or ord(ch) > 126:
            out.append("?")          # the log is read over a serial console
        else:
            out.append(ch)
    return "".join(out)


def _rotate():
    try:
        if os.stat(LOG)[6] < MAX_BYTES:
            return
    except Exception:
        return
    try:
        os.remove(PREV)
    except Exception:
        pass
    try:
        os.rename(LOG, PREV)
    except Exception:
        # out of room for two files: start over rather than stop logging
        try:
            os.remove(LOG)
        except Exception:
            pass


def event(kind, **fields):
    """Append one event. Never raises: a log that can break the alarm is
    worse than no log."""
    global _fails
    if LOG is None:
        init(_dev)
    try:
        _rotate()
        fields["t"] = _stamp()
        fields["ms"] = time.ticks_ms()
        fields["dev"] = _dev
        fields["ev"] = kind
        with open(LOG, "a") as f:
            f.write(_fmt(fields))
            f.write("\n")
        _fails = 0
        return True
    except Exception as e:
        _fails += 1
        if _fails <= 3:
            print("[alog] write failed:", e)
        return False


def tail(n=40, path=None):
    """Last n lines, oldest first. Reads in blocks so a 96 KB file does not
    have to fit in memory twice."""
    p = path or LOG or init(_dev)
    try:
        size = os.stat(p)[6]
    except Exception:
        return []
    want = min(size, 400 * n + 2048)
    try:
        with open(p) as f:
            if size > want:
                f.seek(size - want)
                f.readline()           # drop the partial first line
            lines = f.readlines()
    except Exception:
        return []
    return [ln.rstrip("\n") for ln in lines][-n:]


def size():
    out = []
    for p in (LOG, PREV):
        if not p:
            continue
        try:
            out.append((p, os.stat(p)[6]))
        except Exception:
            out.append((p, 0))
    return out


def clear():
    for p in (LOG, PREV):
        try:
            os.remove(p)
        except Exception:
            pass


def boot(config, ui=None, net=None):
    """One line per start, with everything that identifies this run.

    Lives here rather than in a screen module: the CoreS3 bundle ships
    status.py and not home.py, so a screen reaching into another screen for
    this would have imported a file that is not on the device."""
    init(getattr(config, "DEVICE", "?"))
    info = {}
    try:
        if ui is not None:
            info["screen"] = "%dx%d" % (ui.W, ui.H)
            try:
                info["speaker"] = ui.speaker_note() or "ok"
            except Exception:
                pass
        if net is not None:
            try:
                info["rssi"] = net.rssi()
            except Exception:
                pass
        try:
            import ota
            info["version"] = ota.local_version()
            info["ota_error"] = ota.LAST_ERROR or ""
            info["bad_version"] = ota.bad_version() or ""
        except Exception:
            pass
        try:
            import machine
            info["reset_cause"] = machine.reset_cause()
        except Exception:
            pass
        try:
            import network
            w = network.WLAN(network.STA_IF)
            info["ssid"] = w.config("essid")
            info["ip"] = w.ifconfig()[0]
        except Exception:
            pass
        try:
            import gc
            gc.collect()
            info["mem_free"] = gc.mem_free()
        except Exception:
            pass
        try:
            b = _base()
            st = os.statvfs(b or "/")
            info["flash_free"] = st[0] * st[3]
        except Exception:
            pass
    except Exception as e:
        info["boot_info_error"] = str(e)
    event("boot", **info)
    for path, n in size():
        print("[alog] %s %d bytes" % (path, n))
