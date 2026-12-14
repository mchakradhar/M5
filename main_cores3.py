# =============================================================================
# main_cores3.py  --  THE ONE FILE OTA NEVER TOUCHES  (CoreS3 Lite)
#
# Installed by cable as main.py on the CoreS3. Identical to the Tab5's
# main.py apart from the app module it launches: the status board instead of
# the market chooser.
#
# Keep it small and keep it boring. If everything else on the device is
# broken, this file is what lets us recover without a cable.
#
# Lives in UIFlow2's user-program slot (main.py), NOT boot.py -- the
# firmware's own boot chain stays untouched, so M5Burner and the Web IDE
# remain a working fallback no matter what we ship. Device recovery of last
# resort: HOLD the power button for BOOT mode, then reflash.
#
# Responsibilities, in order:
#   1. bring up the screen
#   2. check for safe mode (finger held on screen during boot)
#   3. join Wi-Fi using the known-network list in config.py
#   4. run the OTA check
#   5. launch the app, with crash counting and automatic rollback
#
# Deliberately does NOT import ui.py / wifi_setup.py / app.* at module level:
# a syntax error in any OTA'd file must not stop this file from running.
# =============================================================================

import M5
import time
import machine
import network
import os

SAFE_MODE = False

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


CRASH_FILE = _p_("crash.txt")
MAX_CRASHES = 3
SETTLE_SEC = 20          # app must survive this long to be judged healthy


def _p(msg):
    print("[boot]", msg)


def _screen(msg, col=0xFFFFFF):
    try:
        M5.Lcd.fillScreen(0x000000)
        M5.Lcd.setTextColor(col, 0x000000)
        try:
            M5.Lcd.setFont(M5.Lcd.FONTS.DejaVu24)
        except Exception:
            pass
        M5.Lcd.drawString(str(msg), 20, 20)
    except Exception:
        pass


def _exists(path):
    try:
        os.stat(path)
        return True
    except OSError:
        return False


# -----------------------------------------------------------------------------
# crash counter
# -----------------------------------------------------------------------------
def _crashes():
    try:
        with open(CRASH_FILE) as f:
            return int(f.read().strip() or "0")
    except Exception:
        return 0


def _set_crashes(n):
    try:
        with open(CRASH_FILE, "w") as f:
            f.write(str(n))
    except Exception:
        pass


# -----------------------------------------------------------------------------
# safe mode: hold a finger anywhere on the screen while powering on
# -----------------------------------------------------------------------------
def _check_safe_mode():
    global SAFE_MODE
    try:
        deadline = time.ticks_add(time.ticks_ms(), 1500)
        while time.ticks_diff(deadline, time.ticks_ms()) > 0:
            M5.update()
            if M5.Touch.getCount() > 0:
                SAFE_MODE = True
                return
            time.sleep_ms(50)
    except Exception:
        pass


# -----------------------------------------------------------------------------
# minimal Wi-Fi. Inlined on purpose -- must work even if wifi_setup.py is broken.
# -----------------------------------------------------------------------------
def _wifi(config, timeout_s=25):
    try:
        wlan = network.WLAN(network.STA_IF)
        wlan.active(True)
        try:
            wlan.config(reconnects=-1)   # keep retrying by itself
        except Exception:
            pass
        if wlan.isconnected():
            return wlan

        nets = list(getattr(config, "WIFI_LIST", []))

        # networks saved from the on-screen picker
        try:
            import json
            with open(_p_("networks.json")) as f:
                nets = json.load(f) + nets
        except Exception:
            pass

        for n in nets:
            ssid = n.get("ssid")
            if not ssid:
                continue
            _p("trying %s" % ssid)
            _screen("wifi: %s" % ssid, 0x93A2BD)
            try:
                wlan.connect(ssid, n.get("password", ""))
            except Exception:
                continue
            deadline = time.ticks_add(time.ticks_ms(), timeout_s * 1000)
            while not wlan.isconnected():
                if time.ticks_diff(deadline, time.ticks_ms()) <= 0:
                    break
                time.sleep_ms(200)
            if wlan.isconnected():
                _p("wifi ok %s" % wlan.ifconfig()[0])
                return wlan
        return None
    except Exception as e:
        _p("wifi error %s" % e)
        return None


# -----------------------------------------------------------------------------
# main
# -----------------------------------------------------------------------------
def main():
    M5.begin()
    try:
        import config
    except Exception as e:
        _screen("config.py missing or broken:\n%s" % e, 0xE25555)
        return

    try:
        M5.Lcd.setRotation(getattr(config, "ROTATION", 1))
        M5.Lcd.setBrightness(getattr(config, "BRIGHTNESS", 130))
    except Exception:
        pass

    _check_safe_mode()

    crashes = _crashes()
    if crashes >= MAX_CRASHES:
        _p("crash loop (%d) -- rolling back" % crashes)
        _screen("crash loop detected\nrolling back", 0xE3A93D)
        restored = False
        try:
            import ota
            bad = ota.local_version()
            restored = ota.rollback()
            if bad and restored:
                # otherwise the OTA check below reinstalls the same release
                # and the loop starts again
                ota.mark_bad(bad)
        except Exception as e:
            _p("rollback failed %s" % e)
        _set_crashes(0)
        # a successful rollback means there is a known-good build to run;
        # only halt in safe mode when there was nothing to restore
        SAFE = not restored
    else:
        SAFE = SAFE_MODE

    wlan = _wifi(config)

    # ---- no Wi-Fi: hand over to the on-screen picker
    if wlan is None:
        _screen("no known network", 0xE3A93D)
        try:
            import wifi_setup
            wlan = wifi_setup.interactive()
        except Exception as e:
            _p("wifi_setup failed %s" % e)
            _screen("wifi setup unavailable\n%s" % e, 0xE25555)
            time.sleep(3)

    # ---- OTA
    if wlan is not None:
        try:
            import ota
            if ota.check_and_install(config):
                return          # install reboots; nothing after this runs
        except Exception as e:
            _p("ota failed %s" % e)

    if SAFE:
        _screen("SAFE MODE\n\nApp not started.\nOTA + wifi only.\nPower cycle to run normally.", 0xE3A93D)
        while True:
            M5.update()
            time.sleep_ms(200)

    # ---- launch app, counting crashes
    _set_crashes(crashes + 1)
    started = time.ticks_ms()
    try:
        import app.status as status
        # clear the counter once the app has proven it can stay up
        status.run(settle_ms=SETTLE_SEC * 1000, on_settled=lambda: _set_crashes(0))
    except KeyboardInterrupt:
        # Ctrl-C at the REPL is not a crash. KeyboardInterrupt derives from
        # BaseException, so it slips past the handler below; without this the
        # counter stays incremented and three debugging sessions would trigger
        # a rollback of a perfectly good release.
        _set_crashes(0)
        _p("interrupted at the REPL -- crash counter cleared")
        raise
    except Exception as e:
        _p("app crashed: %s" % e)
        if time.ticks_diff(time.ticks_ms(), started) > SETTLE_SEC * 1000:
            _set_crashes(0)     # ran fine for a while, not a boot-loop crash
        _screen("app error:\n%s\n\nrebooting in 10s" % e, 0xE25555)
        time.sleep(10)
        machine.reset()


main()
