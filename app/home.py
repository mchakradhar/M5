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


_manual_until = None


def manual_hold():
    """True while a hand-picked market should stick.

    Without this the auto-switch would drag the screen straight back: you
    tap INDIA during the US session and one loop later the clock says US."""
    if _manual_until is None:
        return False
    return time.ticks_diff(_manual_until, time.ticks_ms()) > 0


def _hold_minutes():
    return (getattr(config, "HOME", {}) or {}).get("manual_hold_min", 60)


def _mark_manual():
    global _manual_until
    mins = _hold_minutes()
    _manual_until = time.ticks_add(time.ticks_ms(), int(mins) * 60000)
    try:
        from app import alog
        alog.event("manual_pick", hold_min=mins)
    except Exception:
        pass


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


def _geom():
    """One source of truth for the chooser's boxes.

    Every number here used to be a module constant sized for 1280x720 --
    panels at y=130, 380 tall -- and choose() carried its own copy of them
    for hit-testing. On a 320x240 screen the panels ran 270 px off the
    bottom, which is why the start page was unreadable, and two copies of
    the geometry is a bug waiting to happen whichever screen it is on."""
    W, H = ui.W, ui.H
    sm = W < 640
    g = {}
    g["sm"] = sm
    g["spine"] = 3 if sm else 6
    g["pad"] = 8 if sm else 28
    g["gap"] = 8 if sm else 24
    g["f_title"] = 18 if sm else 40
    g["f_clock"] = 12 if sm else 24
    g["f_big"] = 40 if sm else 72
    g["f_sub"] = 9 if sm else 24
    g["f_reason"] = 12 if sm else 24
    g["f_count"] = 24 if sm else 40
    g["f_hint"] = 9 if sm else 18

    g["title_y"] = g["spine"] + (4 if sm else 22)
    ui.font(g["f_title"])
    head_h = ui.fh()

    foot_h = 14 if sm else 30
    g["hint_y"] = H - foot_h + (1 if sm else 4)
    g["foot_top"] = H - foot_h

    ui.font(g["f_count"])
    count_h = ui.fh() + 4
    ui.font(g["f_reason"])
    reason_h = ui.fh() + 4

    g["py"] = g["title_y"] + head_h + (6 if sm else 32)
    bottom = g["foot_top"] - (4 if sm else 12)
    g["count_y"] = bottom - count_h
    g["reason_y"] = g["count_y"] - reason_h - (2 if sm else 8)
    g["ph"] = max(40, g["reason_y"] - g["py"] - (4 if sm else 16))
    g["pw"] = (W - 2 * g["pad"] - g["gap"]) // 2
    g["count_h"] = count_h

    # the two corner touch targets, sized to the screen rather than a
    # fixed 200x70 that covered most of a small display
    g["corner_w"] = min(W // 3, 200)
    g["corner_h"] = min(max(H // 6, 26), 70)
    # settings sits between the two corners, on the same row
    g["mid_w"] = min(W // 3, 240)
    g["mid_x"] = (W - g["mid_w"]) // 2
    return g


def _draw_static(choice, reason, clock_txt, g=None):
    """Everything that does not change while the countdown runs."""
    C = ui.C
    g = g or _geom()
    sm = g["sm"]
    ui.start()
    ui.fill_screen(C["bg"])
    ui.rect(0, 0, ui.W, g["spine"], C["spine"])

    ui.font(g["f_clock"])
    clock_w = ui.tw(clock_txt) + 10
    ui.font(g["f_title"])
    ui.text(ui.clip("Ladder Room", ui.W - 2 * g["pad"] - clock_w),
            g["pad"], g["title_y"], C["text"], C["bg"])
    ui.font(g["f_clock"])
    ui.text_right(clock_txt, ui.W - g["pad"],
                  g["title_y"] + (3 if sm else 10), C["muted"], C["bg"])

    pw, py, ph = g["pw"], g["py"], g["ph"]
    panels = (
        ("india", "INDIA", "NIFTY 50" if sm else "NIFTY 50  |  Ladder Room",
         g["pad"]),
        ("us", "US", "QQQ | TSLA" if sm else "QQQ  |  TSLA",
         g["pad"] + pw + g["gap"]),
    )

    for key, title, sub, x in panels:
        active = (key == choice)
        ui.rrect_fill(x, py, pw, ph, 8 if sm else 14, C["panel"])
        ui.rrect_line(x, py, pw, ph, 8 if sm else 14,
                      C["growth"] if active else C["line"])
        if active:
            ui.rrect_line(x + 1, py + 1, pw - 2, ph - 2, 8 if sm else 14,
                          C["growth"])

        # stack big / sub / AUTO inside the panel from real font heights
        ui.font(g["f_big"])
        big_h = ui.fh()
        ui.font(g["f_sub"])
        sub_h = ui.fh()
        ui.font(g["f_hint"])
        auto_h = ui.fh() if active else 0
        block = big_h + sub_h + auto_h + (6 if sm else 24) * (2 if active else 1)
        ty = py + max(4, (ph - block) // 2)

        ui.font(g["f_big"])
        ui.text_center(title, x + pw // 2, ty, C["text"], C["panel"])
        ty += big_h + (6 if sm else 24)
        ui.font(g["f_sub"])
        ui.text_center(ui.clip(sub, pw - 8), x + pw // 2, ty,
                       C["muted"], C["panel"])
        if active:
            ty += sub_h + (6 if sm else 24)
            ui.font(g["f_hint"])
            ui.text_center("AUTO", x + pw // 2, ty, C["growth"], C["panel"])

    ui.font(g["f_reason"])
    ui.text_center(ui.clip(reason, ui.W - 8), ui.W // 2, g["reason_y"],
                   C["muted"], C["bg"])

    # on a small screen the corners are labelled instead of explained: the
    # label is the target, which is clearer than a sentence that does not fit
    ui.font(g["f_hint"])
    quiet = False
    try:
        from app import settings
        quiet = not settings.sound_on()
    except Exception:
        pass
    mid = "SOUND OFF" if quiet else "Settings"
    mcol = C["alert"] if quiet else C["faint"]
    if sm:
        ui.text("Wi-Fi", g["pad"], g["hint_y"], C["faint"], C["bg"])
        ui.text_center(mid, ui.W // 2, g["hint_y"], mcol, C["bg"])
        ui.text_right("reboot", ui.W - g["pad"], g["hint_y"],
                      C["faint"], C["bg"])
    else:
        ui.text("bottom-left for Wi-Fi", g["pad"], g["hint_y"],
                C["faint"], C["bg"])
        ui.text_center(mid if quiet else "Settings", ui.W // 2, g["hint_y"],
                       mcol, C["bg"])
        ui.text_right("bottom-right to reboot", ui.W - g["pad"],
                      g["hint_y"], C["faint"], C["bg"])
    ui.end()


def _draw_countdown(remaining, g=None):
    """Just the one line that ticks. Repainting the whole screen once a second
    to move this number is what made the display flicker."""
    C = ui.C
    g = g or _geom()
    y = g["count_y"]
    ui.rect(0, y - 2, ui.W, g["count_h"] + 2, C["bg"])
    ui.font(g["f_count"])
    ui.text_center("starting in %ds" % remaining, ui.W // 2, y,
                   C["text"], C["bg"])


def choose():
    """Shows the chooser. Returns 'india' or 'us'."""
    touch = ui.Touch()
    choice, reason = _auto_choice()
    total = config.HOME.get("auto_select_s", 30)
    started = time.ticks_ms()

    g = _geom()
    pad, gap, pw, py, ph = g["pad"], g["gap"], g["pw"], g["py"], g["ph"]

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
                _draw_static(choice, reason, clock, g)
                watch.banner()
                last_static = static
            _draw_countdown(remaining, g)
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
                _mark_manual()
                return "india"
            if ui.hit(tap, pad + pw + gap, py, pw, ph):
                _mark_manual()
                return "us"
            if ui.hit(tap, 0, ui.H - g["corner_h"],
                       g["corner_w"], g["corner_h"]):
                try:
                    import wifi_setup
                    wifi_setup.interactive()
                except Exception as e:
                    ui.splash("wifi setup failed", ui.C["alert"], str(e)[:60])
                    time.sleep(2)
                last_drawn = -1
                started = time.ticks_ms()
            if ui.hit(tap, g["mid_x"], ui.H - g["corner_h"],
                      g["mid_w"], g["corner_h"]):
                try:
                    from app import settings
                    settings.interactive()
                except Exception as e:
                    ui.splash("settings failed", ui.C["alert"], str(e)[:60])
                    time.sleep(2)
                last_drawn = -1
                last_static = None
                started = time.ticks_ms()
                continue
            if ui.hit(tap, ui.W - g["corner_w"], ui.H - g["corner_h"],
                       g["corner_w"], g["corner_h"]):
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
    try:
        from app import alog
        alog.boot(config, ui, net)
    except Exception as e:
        print("[alog] boot log failed:", e)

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
