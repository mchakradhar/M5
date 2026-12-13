# =============================================================================
# wifi_setup.py  --  on-screen network picker for when you're away from home
#
# boot.py calls interactive() only after every known network has failed.
# Networks joined here are appended to /networks.json and tried first on the
# next boot, so each new place is a one-time setup.
#
# Uses the touchscreen, not an AP portal: AP mode on the Tab5's ESP32-C6 is
# unverified under UIFlow2 2.5.5, and there's a 5" touchscreen right here.
# =============================================================================

import M5
import network
import time
import json

try:
    from app import ui
except Exception:
    import ui

import os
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


def _p_(path):
    """Absolute on-device path for a repo-relative path."""
    return BASE + "/" + str(path).lstrip("/")


SAVE = _p_("networks.json")

ROWS = [
    "1234567890",
    "qwertyuiop",
    "asdfghjkl",
    "zxcvbnm",
]
SYMS = [
    "1234567890",
    "!@#$%^&*()",
    "-_=+[]{};:",
    "'\",.<>/?\\|",
]


def _load():
    try:
        with open(SAVE) as f:
            return json.load(f)
    except Exception:
        return []


def _save(ssid, password):
    nets = [n for n in _load() if n.get("ssid") != ssid]
    nets.insert(0, {"ssid": ssid, "password": password})
    try:
        with open(SAVE, "w") as f:
            json.dump(nets[:10], f)
    except Exception as e:
        print("[wifi] save failed", e)


def _scan(wlan):
    try:
        wlan.active(True)
        found = wlan.scan()
    except Exception as e:
        print("[wifi] scan failed", e)
        return []
    out = []
    seen = set()
    for row in found:
        try:
            ssid = row[0].decode() if isinstance(row[0], bytes) else str(row[0])
            rssi = row[3]
        except Exception:
            continue
        if not ssid or ssid in seen:
            continue
        seen.add(ssid)
        out.append((ssid, rssi))
    out.sort(key=lambda r: -r[1])
    return out[:12]


# -----------------------------------------------------------------------------
def _pick_network(touch, wlan):
    """Returns an SSID, or None if cancelled."""
    nets = _scan(wlan)
    C = ui.C
    while True:
        ui.fill_screen(C["bg"])
        ui.rect(0, 0, ui.W, 6, C["spine"])
        ui.font(24 if ui.W < 640 else 40)
        ui.text("Choose a network", 8 if ui.W < 640 else 24,
                6 if ui.W < 640 else 24, C["text"], C["bg"])

        small = ui.W < 640
        bw, bh = (74, 26) if small else (120, 44)
        by = 6 if small else 30
        bx2 = ui.W - bw - 6
        bx1 = bx2 - bw - 6
        ui.font(12 if small else 18)
        ui.rrect_line(bx1, by, bw, bh, 6, C["line"])
        ui.text_center("RESCAN", bx1 + bw // 2, by + (bh - ui.fh()) // 2,
                       C["muted"], C["bg"])
        ui.rrect_line(bx2, by, bw, bh, 6, C["line"])
        ui.text_center("CANCEL", bx2 + bw // 2, by + (bh - ui.fh()) // 2,
                       C["muted"], C["bg"])

        small = ui.W < 640
        top = 58 if small else 96
        rh = 30 if small else 50
        if not nets:
            ui.font(18 if small else 24)
            ui.text("no networks found", 24, top + 10, C["faint"], C["bg"])

        for i, (ssid, rssi) in enumerate(nets):
            y = top + i * rh
            if y + rh > ui.H - 10:
                break
            ui.rrect_fill(8 if small else 20, y, ui.W - (16 if small else 40),
                          rh - 4, 6, C["panel"])
            ui.font(18 if small else 24)
            ui.text(ui.clip(ssid, ui.W - (110 if small else 260)),
                    16 if small else 38, y + (4 if small else 8),
                    C["text"], C["panel"])
            ui.font(12 if small else 18)
            bars = 4 if rssi > -55 else 3 if rssi > -65 else 2 if rssi > -75 else 1
            ui.text_right("%s %d" % ("|" * bars, rssi),
                          ui.W - (16 if small else 40),
                          y + (6 if small else 12), C["muted"], C["panel"])

        # wait for a tap
        while True:
            M5.update()
            tap = touch.poll()
            if tap:
                if ui.hit(tap, bx1, by, bw, bh):
                    nets = _scan(wlan)
                    break
                if ui.hit(tap, bx2, by, bw, bh):
                    return None
                for i, (ssid, _r) in enumerate(nets):
                    y = top + i * rh
                    if ui.hit(tap, 0, y, ui.W, rh - 4):
                        return ssid
            time.sleep_ms(40)


# -----------------------------------------------------------------------------
def _keyboard(touch, ssid):
    """On-screen keyboard. Returns the typed password, or None if cancelled."""
    C = ui.C
    buf = ""
    shift = False
    syms = False

    # every size comes from the screen: ten keys across 1280 px and across
    # 320 px are different objects
    small = ui.W < 640
    gap = 3 if small else 8
    side = 6 if small else 0
    kw = (ui.W - 2 * side - 9 * gap) // 10
    kh = 30 if small else 76
    ktop = 56 if small else 300
    kfont = 18 if small else 24
    ebox_y = 22 if small else 140
    ebox_h = 26 if small else 64

    def layout():
        src = SYMS if syms else ROWS
        keys = []
        for r, row in enumerate(src):
            total = len(row) * kw + (len(row) - 1) * gap
            x0 = max(side, (ui.W - total) // 2)
            for c, ch in enumerate(row):
                label = ch.upper() if (shift and not syms) else ch
                keys.append((label, x0 + c * (kw + gap), ktop + r * (kh + gap), kw, kh))
        return keys

    while True:
        ui.fill_screen(C["bg"])
        ui.rect(0, 0, ui.W, 4 if small else 6, C["spine"])
        if small:
            ui.font(12)
            ui.text(ui.clip("Password for " + ssid, ui.W - 90), 6, 7,
                    C["muted"], C["bg"])
        else:
            ui.font(24)
            ui.text("Password for", 24, 30, C["muted"], C["bg"])
            ui.font(40)
            ui.text(ui.clip(ssid, ui.W - 60), 24, 66, C["text"], C["bg"])

        ex = side if small else 24
        ew = ui.W - 2 * ex - (86 if small else 226)
        ui.rrect_fill(ex, ebox_y, ew, ebox_h, 6, C["panel"])
        ui.rrect_line(ex, ebox_y, ew, ebox_h, 6, C["line"])
        ui.font(18 if small else 40)
        shown = ("*" * len(buf)) if len(buf) > 0 else ""
        ui.text(ui.clip(shown, ew - 12), ex + 8,
                ebox_y + (ebox_h - ui.fh()) // 2, C["text"], C["panel"])

        keys = layout()
        ui.font(kfont)
        for label, x, y, w, h in keys:
            ui.rrect_fill(x, y, w, h, 6, C["panel"])
            ui.text_center(label, x + w // 2, y + (h - ui.fh()) // 2, C["text"], C["panel"])

        # function row, spread evenly whatever the width
        fy = ktop + 4 * (kh + gap)
        labels = ["SHIFT", "123" if not syms else "abc", "DEL", "SPACE", "CANCEL"]
        fw = (ui.W - 2 * side - 4 * gap) // 5
        fns = [(lab, side + i * (fw + gap)) for i, lab in enumerate(labels)]
        ui.font(12 if small else 24)
        for label, x in fns:
            ui.rrect_fill(x, fy, fw, kh, 6, C["panel2"])
            ui.text_center(label, x + fw // 2, fy + (kh - ui.fh()) // 2,
                           C["muted"], C["panel2"])

        cw = 80 if small else 210
        cx = ui.W - cw - (side if small else 40)
        ui.rrect_fill(cx, ebox_y, cw, ebox_h, 6, C["growth"])
        ui.font(12 if small else 24)
        ui.text_center("CONNECT", cx + cw // 2,
                       ebox_y + (ebox_h - ui.fh()) // 2, C["bg"], C["growth"])

        dirty = False
        while not dirty:
            M5.update()
            tap = touch.poll()
            if not tap:
                time.sleep_ms(40)
                continue

            if ui.hit(tap, cx, ebox_y, cw, ebox_h):
                return buf

            hit_key = False
            for label, x, y, w, h in keys:
                if ui.hit(tap, x, y, w, h):
                    buf += label
                    if shift:
                        shift = False
                    hit_key = True
                    break
            if hit_key:
                dirty = True
                continue

            for label, x in fns:
                if ui.hit(tap, x, fy, fw, kh):
                    if label == "SHIFT":
                        shift = not shift
                    elif label in ("123", "abc"):
                        syms = not syms
                    elif label == "DEL":
                        buf = buf[:-1]
                    elif label == "SPACE":
                        buf += " "
                    elif label == "CANCEL":
                        return None
                    dirty = True
                    break


# -----------------------------------------------------------------------------
def interactive(timeout_s=25):
    """Full flow: pick -> type -> connect -> save. Returns a connected wlan
    or None. Loops until it succeeds or the user cancels."""
    try:
        ui.boot()
    except Exception:
        pass

    wlan = network.WLAN(network.STA_IF)
    wlan.active(True)
    touch = ui.Touch()
    C = ui.C

    while True:
        ssid = _pick_network(touch, wlan)
        if ssid is None:
            return None

        pw = _keyboard(touch, ssid)
        if pw is None:
            continue

        ui.splash("connecting...", C["muted"], ssid)
        try:
            wlan.connect(ssid, pw)
        except Exception as e:
            ui.splash("connect failed", C["alert"], str(e)[:60])
            time.sleep(2)
            continue

        deadline = time.ticks_add(time.ticks_ms(), timeout_s * 1000)
        while not wlan.isconnected():
            if time.ticks_diff(deadline, time.ticks_ms()) <= 0:
                break
            M5.update()
            time.sleep_ms(200)

        if wlan.isconnected():
            _save(ssid, pw)
            ui.splash("connected", C["ok"], wlan.ifconfig()[0])
            time.sleep(1)
            return wlan

        ui.splash("wrong password?", C["alert"], "tap to try again")
        time.sleep(2)
