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
        ui.font(40)
        ui.text("Choose a network", 24, 24, C["text"], C["bg"])

        ui.font(18)
        ui.rrect_line(ui.W - 300, 30, 120, 44, 6, C["line"])
        ui.text_center("RESCAN", ui.W - 240, 42, C["muted"], C["bg"])
        ui.rrect_line(ui.W - 160, 30, 120, 44, 6, C["line"])
        ui.text_center("CANCEL", ui.W - 100, 42, C["muted"], C["bg"])

        top = 96
        rh = 50
        if not nets:
            ui.font(24)
            ui.text("no networks found", 24, top + 10, C["faint"], C["bg"])

        for i, (ssid, rssi) in enumerate(nets):
            y = top + i * rh
            if y + rh > ui.H - 10:
                break
            ui.rrect_fill(20, y, ui.W - 40, rh - 6, 6, C["panel"])
            ui.font(24)
            ui.text(ui.clip(ssid, ui.W - 260), 38, y + 8, C["text"], C["panel"])
            ui.font(18)
            bars = 4 if rssi > -55 else 3 if rssi > -65 else 2 if rssi > -75 else 1
            ui.text_right("%s  %ddBm" % ("|" * bars, rssi), ui.W - 40, y + 12,
                          C["muted"], C["panel"])

        # wait for a tap
        while True:
            M5.update()
            tap = touch.poll()
            if tap:
                if ui.hit(tap, ui.W - 300, 30, 120, 44):
                    nets = _scan(wlan)
                    break
                if ui.hit(tap, ui.W - 160, 30, 120, 44):
                    return None
                for i, (ssid, _r) in enumerate(nets):
                    y = top + i * rh
                    if ui.hit(tap, 20, y, ui.W - 40, rh - 6):
                        return ssid
            time.sleep_ms(40)


# -----------------------------------------------------------------------------
def _keyboard(touch, ssid):
    """On-screen keyboard. Returns the typed password, or None if cancelled."""
    C = ui.C
    buf = ""
    shift = False
    syms = False

    kw, kh, gap = 112, 76, 8
    ktop = 300

    def layout():
        src = SYMS if syms else ROWS
        keys = []
        for r, row in enumerate(src):
            total = len(row) * kw + (len(row) - 1) * gap
            x0 = (ui.W - total) // 2
            for c, ch in enumerate(row):
                label = ch.upper() if (shift and not syms) else ch
                keys.append((label, x0 + c * (kw + gap), ktop + r * (kh + gap), kw, kh))
        return keys

    while True:
        ui.fill_screen(C["bg"])
        ui.rect(0, 0, ui.W, 6, C["spine"])
        ui.font(24)
        ui.text("Password for", 24, 30, C["muted"], C["bg"])
        ui.font(40)
        ui.text(ui.clip(ssid, ui.W - 60), 24, 66, C["text"], C["bg"])

        # entry box
        ui.rrect_fill(24, 140, ui.W - 48, 64, 8, C["panel"])
        ui.rrect_line(24, 140, ui.W - 48, 64, 8, C["line"])
        ui.font(40)
        shown = ("*" * len(buf)) if len(buf) > 0 else ""
        ui.text(ui.clip(shown, ui.W - 90), 40, 150, C["text"], C["panel"])

        keys = layout()
        ui.font(24)
        for label, x, y, w, h in keys:
            ui.rrect_fill(x, y, w, h, 6, C["panel"])
            ui.text_center(label, x + w // 2, y + (h - ui.fh()) // 2, C["text"], C["panel"])

        # function row
        fy = ktop + 4 * (kh + gap)
        fw = 200
        fns = [("SHIFT", 40), ("123" if not syms else "abc", 260),
               ("DEL", 480), ("SPACE", 700), ("CANCEL", 920)]
        for label, x in fns:
            ui.rrect_fill(x, fy, fw - 20, kh, 6, C["panel2"])
            ui.text_center(label, x + (fw - 20) // 2, fy + (kh - ui.fh()) // 2,
                           C["muted"], C["panel2"])
        ui.rrect_fill(ui.W - 250, 140, 210, 64, 8, C["growth"])
        ui.font(24)
        ui.text_center("CONNECT", ui.W - 145, 158, C["bg"], C["growth"])

        dirty = False
        while not dirty:
            M5.update()
            tap = touch.poll()
            if not tap:
                time.sleep_ms(40)
                continue

            if ui.hit(tap, ui.W - 250, 140, 210, 64):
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
                if ui.hit(tap, x, fy, fw - 20, kh):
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
