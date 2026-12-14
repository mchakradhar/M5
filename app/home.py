# =============================================================================
# app/home.py  --  first screen: pick a market, or let the clock pick
#
# Two big panels. A countdown runs down from config.HOME["auto_select_s"];
# when it hits zero the screen picks whichever market is currently open,
# falling back to HOME["default"] when neither is.
#
# Every screen returns "home" to come back here, so this is also the hub.
# =============================================================================

import M5
import time
import machine

from app import ui
from app import net
from app import updater
from app import watch

import config


def _auto_choice():
    m = net.which_market(config)
    if m:
        return m, "%s market is open" % ("India" if m == "india" else "US")

    # neither open -- say which is next, then fall back to the default
    try:
        it = net.local_tuple(config.INDIA_TZ_OFFSET)
        ut = net.local_tuple(net.ny_offset(config))
        di = net.minutes_until_open(it, config.INDIA_OPEN)
        du = net.minutes_until_open(ut, config.US_OPEN)
        nxt = "india" if di <= du else "us"
        mins = min(di, du)
        label = "%s opens in %dh %02dm" % (
            "India" if nxt == "india" else "US", mins // 60, mins % 60)
        return config.HOME.get("default", "india"), label
    except Exception:
        return config.HOME.get("default", "india"), "markets closed"


PAD, GAP = 28, 24
PY, PH = 130, 380


def _panel_w():
    return (ui.W - 2 * PAD - GAP) // 2


def _draw_static(choice, reason, clock_txt):
    """Everything that does not change while the countdown runs."""
    C = ui.C
    ui.start()
    ui.fill_screen(C["bg"])
    ui.rect(0, 0, ui.W, 6, C["spine"])

    ui.font(40)
    ui.text("Ladder Room", 28, 28, C["text"], C["bg"])
    ui.font(24)
    ui.text_right(clock_txt, ui.W - 28, 38, C["muted"], C["bg"])

    pw = _panel_w()
    panels = (
        ("india", "INDIA", "NIFTY 50  |  Ladder Room", PAD),
        ("us", "US", "QQQ  |  TSLA", PAD + pw + GAP),
    )

    for key, title, sub, x in panels:
        active = (key == choice)
        ui.rrect_fill(x, PY, pw, PH, 14, C["panel"])
        ui.rrect_line(x, PY, pw, PH, 14, C["growth"] if active else C["line"])
        if active:
            ui.rrect_line(x + 1, PY + 1, pw - 2, PH - 2, 14, C["growth"])

        ui.font(72)
        ui.text_center(title, x + pw // 2, PY + 90, C["text"], C["panel"])
        ui.font(24)
        ui.text_center(sub, x + pw // 2, PY + 200, C["muted"], C["panel"])

        if active:
            ui.font(18)
            ui.text_center("AUTO", x + pw // 2, PY + 260, C["growth"], C["panel"])

    ui.font(24)
    ui.text_center(reason, ui.W // 2, PY + PH + 30, C["muted"], C["bg"])
    ui.font(18)
    ui.text_center("tap a panel to choose   |   bottom-left for Wi-Fi   |   bottom-right to reboot",
                   ui.W // 2, ui.H - 26, C["faint"], C["bg"])
    ui.end()


def _draw_countdown(remaining):
    """Just the one line that ticks. Repainting the whole screen once a second
    to move this number is what made the display flicker."""
    C = ui.C
    y = PY + PH + 70
    ui.rect(0, y - 4, ui.W, 52, C["bg"])
    ui.font(40)
    ui.text_center("starting in %ds" % remaining, ui.W // 2, y, C["text"], C["bg"])


def choose():
    """Shows the chooser. Returns 'india' or 'us'."""
    touch = ui.Touch()
    choice, reason = _auto_choice()
    total = config.HOME.get("auto_select_s", 30)
    started = time.ticks_ms()

    pad, gap = 28, 24
    pw = (ui.W - 2 * pad - gap) // 2
    py, ph = 130, 380

    last_drawn = -1
    last_static = None
    while True:
        M5.update()
        elapsed = time.ticks_diff(time.ticks_ms(), started) // 1000
        remaining = max(0, total - elapsed)

        if remaining != last_drawn and remaining % 10 == 0:
            updater.maybe_check(config)

        # both endpoints keep being polled while the chooser is up
        watch.tick(config)
        watch.sound(config)
        ui.tick_brightness(False)

        if remaining != last_drawn:
            try:
                clock = net.hhmmss(net.local_tuple(config.INDIA_TZ_OFFSET)) + " IST"
            except Exception:
                clock = ""
            # the clock only moves the minute hand on screen, so the heavy
            # part is repainted once a minute rather than once a second
            static = (choice, reason, clock[:5], watch.banner_text())
            if static != last_static:
                _draw_static(choice, reason, clock)
                watch.banner()
                last_static = static
            _draw_countdown(remaining)
            last_drawn = remaining

        if remaining == 0:
            return choice

        tap = touch.poll()
        if tap:
            ui.wake((getattr(config, "DISPLAY", {}) or {}).get("touch_seconds", 20))
        if tap and watch.touched(tap):
            last_drawn = -1               # banner consumed it; redraw
            tap = None
        if tap:
            if ui.hit(tap, pad, py, pw, ph):
                return "india"
            if ui.hit(tap, pad + pw + gap, py, pw, ph):
                return "us"
            if ui.hit(tap, 0, ui.H - 70, 200, 70):
                try:
                    import wifi_setup
                    wifi_setup.interactive()
                except Exception as e:
                    ui.splash("wifi setup failed", ui.C["alert"], str(e)[:60])
                    time.sleep(2)
                last_drawn = -1
                started = time.ticks_ms()
            if ui.hit(tap, ui.W - 200, ui.H - 70, 200, 70):
                machine.reset()

        time.sleep_ms(50)


def _apply_display_settings():
    """One place that reads the DISPLAY block, with the old BRIGHTNESS key
    still honoured so an un-updated config.py keeps working."""
    d = getattr(config, "DISPLAY", {}) or {}
    rest = d.get("brightness", getattr(config, "BRIGHTNESS", 180))
    q = getattr(config, "QUIET_HOURS", {}) or {}
    ui.set_levels(rest=rest,
                  dim=d.get("dim_brightness", q.get("dim_brightness", 60)),
                  boost=d.get("touch_brightness", 255))
    ui.level(False)


def run(settle_ms=20000, on_settled=None):
    """Entry point called by boot.py."""
    ui.boot(getattr(config, "THEME", "dark"))
    ui.probe()
    _apply_display_settings()

    net.ntp_sync(getattr(config, "NTP_HOST", "pool.ntp.org"), force=True)
    watch.start(config)
    updater.arm()      # boot already checked; start the in-app clock now

    started = time.ticks_ms()
    settled = False

    while True:
        which = choose()

        if not settled and time.ticks_diff(time.ticks_ms(), started) > settle_ms:
            settled = True
            if on_settled:
                on_settled()

        try:
            if which == "us":
                from app import us as screen
            else:
                from app import india as screen
            result = screen.run()
        except Exception as e:
            print("[home] screen error:", e)
            ui.splash("screen error", ui.C["alert"], str(e)[:70])
            time.sleep(4)
            result = "home"

        # a screen returning anything other than "home" means it wants out
        if result not in ("home", None):
            return result

        if not settled:
            settled = True
            if on_settled:
                on_settled()
