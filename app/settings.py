# =============================================================================
# app/settings.py  --  the settings screen, and the values it stores
#
# Reached the same way as Wi-Fi setup: a corner of the home screen. Lives on
# the device in /flash/settings.json rather than in config.py, because
# config.py never ships over the air -- a setting you can only change with a
# USB cable is not a setting, it is a build option.
#
# The master sound switch is the point of it: silence the device completely
# without disarming the watchdog. Banners still appear and the event log
# still records everything; only the speaker is off.
# =============================================================================

import os
import time

import M5

from app import ui

PATH = None
_cache = None

DEFAULTS = {
    "sound": True,        # master: False silences every beep and alarm
    "volume": 100,        # percent, applied on top of each alarm's own level
    "brightness": None,   # None = follow config.py
}

VOLUMES = (25, 50, 75, 100)
BRIGHTS = (80, 140, 200, 255)


def _base():
    for b in ("/flash", ""):
        try:
            os.stat(b + "/main.py")
            return b
        except Exception:
            pass
    return ""


def _path():
    global PATH
    if PATH is None:
        PATH = _base() + "/settings.json"
    return PATH


def _load():
    global _cache
    if _cache is not None:
        return _cache
    _cache = dict(DEFAULTS)
    try:
        with open(_path()) as f:
            raw = f.read()
    except Exception:
        return _cache
    try:
        try:
            import ujson as _json
        except Exception:
            import json as _json
        d = _json.loads(raw)
        if isinstance(d, dict):
            for k in DEFAULTS:
                if k in d:
                    _cache[k] = d[k]
    except Exception:
        pass            # a truncated file reads as defaults, never raises
    return _cache


def get(key):
    return _load().get(key, DEFAULTS.get(key))


def set(key, value):
    d = _load()
    if d.get(key) == value:
        return False
    d[key] = value
    try:
        try:
            import ujson as _json
        except Exception:
            import json as _json
        tmp = _path() + ".tmp"
        with open(tmp, "w") as f:
            f.write(_json.dumps(d))
        try:
            os.remove(_path())
        except Exception:
            pass
        os.rename(tmp, _path())
    except Exception as e:
        print("[settings] save failed:", e)
        return False
    try:
        from app import alog
        alog.event("setting", key=key, value=value)
    except Exception:
        pass
    return True


def sound_on():
    """False silences every beep. Read on each beep so a change takes effect
    at once rather than on the next boot."""
    try:
        return bool(get("sound"))
    except Exception:
        return True          # unreadable settings must not silence the alarm


def volume_scale():
    try:
        v = int(get("volume"))
    except Exception:
        return 1.0
    return max(0, min(100, v)) / 100.0


# -----------------------------------------------------------------------------
# the screen
# -----------------------------------------------------------------------------
def _rows():
    """Each row: (key, label, value text, options or None)."""
    snd = bool(get("sound"))
    br = get("brightness")
    return [
        ("sound", "Sound", "ON" if snd else "OFF", None),
        ("volume", "Volume", "%d%%" % get("volume"), VOLUMES),
        ("brightness", "Brightness",
         "auto" if br is None else str(br), (None,) + BRIGHTS),
        ("wifi", "Wi-Fi", "set up...", None),
        ("done", "Done", "", None),
    ]


def _geom():
    sm = ui.W < 640
    g = {"sm": sm,
         "pad": 8 if sm else 28,
         "spine": 3 if sm else 6,
         "f_head": 18 if sm else 40,
         "f_row": 12 if sm else 24,
         "f_val": 12 if sm else 24,
         "row_h": 32 if sm else 70,
         "gap": 4 if sm else 12}
    ui.font(g["f_head"])
    g["top"] = g["spine"] + (4 if sm else 20)
    g["list_y"] = g["top"] + ui.fh() + (6 if sm else 24)
    n = len(_rows())
    avail = ui.H - g["list_y"] - (6 if sm else 20)
    g["row_h"] = min(g["row_h"], max(22, (avail - (n - 1) * g["gap"]) // n))
    return g


def _draw(g=None, flash=None):
    C = ui.C
    g = g or _geom()
    sm = g["sm"]
    ui.start()
    ui.fill_screen(C["bg"])
    ui.rect(0, 0, ui.W, g["spine"], C["spine"])

    ui.font(g["f_head"])
    ui.text("Settings", g["pad"], g["top"], C["text"], C["bg"])
    if not sound_on():
        ui.font(9 if sm else 18)
        ui.text_right("SOUND IS OFF", ui.W - g["pad"],
                      g["top"] + (4 if sm else 16), C["alert"], C["bg"])

    boxes = []
    y = g["list_y"]
    for key, label, val, _opts in _rows():
        h = g["row_h"]
        w = ui.W - 2 * g["pad"]
        x = g["pad"]
        hot = (key == flash)
        edge = C["accent"] if hot else C["line"]
        ui.rrect_fill(x, y, w, h, 6, C["panel"] if key != "done" else C["panel2"])
        ui.rrect_line(x, y, w, h, 6, edge)

        ui.font(g["f_row"])
        ty = y + (h - ui.fh()) // 2
        col = C["text"]
        if key == "sound" and not sound_on():
            col = C["alert"]
        ui.text(label, x + (10 if sm else 24), ty, col, C["panel"])
        if val:
            ui.font(g["f_val"])
            vcol = C["alert"] if (key == "sound" and val == "OFF") else C["muted"]
            if key == "sound" and val == "ON":
                vcol = C["ok"]
            ui.text_right(val, x + w - (10 if sm else 24),
                          y + (h - ui.fh()) // 2, vcol, C["panel"])
        boxes.append((key, x, y, w, h))
        y += h + g["gap"]
    ui.end()
    return boxes


def _next(seq, cur):
    seq = list(seq)
    try:
        i = seq.index(cur)
    except ValueError:
        i = -1
    return seq[(i + 1) % len(seq)]


def interactive():
    """Blocks until Done. Returns when the user leaves."""
    touch = ui.Touch()
    boxes = _draw()
    last = time.ticks_ms()

    while True:
        M5.update()
        tap = touch.poll()
        if tap:
            ui.wake(20)
            last = time.ticks_ms()
            for key, x, y, w, h in boxes:
                if not ui.hit(tap, x, y, w, h):
                    continue
                if key == "done":
                    return
                if key == "sound":
                    set("sound", not bool(get("sound")))
                    if sound_on():
                        ui.beep(2000, 160, 200)   # proof it works
                elif key == "volume":
                    set("volume", _next(VOLUMES, get("volume")))
                    if sound_on():
                        ui.beep(2000, 160, 255)
                elif key == "brightness":
                    nb = _next((None,) + BRIGHTS, get("brightness"))
                    set("brightness", nb)
                    apply_display()
                elif key == "wifi":
                    try:
                        import wifi_setup
                        wifi_setup.interactive()
                    except Exception as e:
                        ui.splash("wifi setup failed", ui.C["alert"],
                                  str(e)[:60])
                        time.sleep(2)
                boxes = _draw(flash=key)
                break

        # leave on its own if it is forgotten, so the dashboard comes back
        if time.ticks_diff(time.ticks_ms(), last) > 120000:
            return
        time.sleep_ms(50)


def apply_display(config=None):
    """Brightness from settings when set, otherwise config.py."""
    try:
        br = get("brightness")
        if br is None:
            return False
        ui.set_levels(rest=int(br), dim=None, boost=255)
        ui.level(False)
        return True
    except Exception:
        return False
