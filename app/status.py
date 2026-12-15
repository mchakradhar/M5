# =============================================================================
# app/status.py  --  the CoreS3 Lite status board (320 x 240)
#
# Not a dashboard. Its one job is to answer "is everything running" from
# across a room, and to make a noise when the answer changes.
#
# It also covers a blind spot the Tab5 has: on mains, a power cut kills the
# Tab5 silently and the watchdog goes with it. This device runs on its own
# battery, so losing mains is itself an alarm here.
#
# Screen budget at 320 x 240, DejaVu: about 13 characters at font 40, 22 at
# font 24, 32 at font 18. Everything below is sized to that.
# =============================================================================

import M5
import time

from app import ui
from app import net
from app import watch
from app import alarm
from app import updater
from app.book import compute_totals, unfmt

import config

# Laid out as a share of the screen so it survives a rotation: 320x240 and
# 240x320 both work out sensible. Sizes are deliberately generous -- this is
# a thing you glance at from across a room, not a page you read.
H_HEAD = 20
H_BIG = 76
H_ROW = 34
H_FOOT = 16

F_HEAD = 12
F_BIG = 40
F_SUB = 18
F_ROW = 24
F_FOOT = 12


def fit_geometry():
    """Give the headline whatever the two market rows and the chrome leave."""
    global H_BIG, H_ROW, F_BIG, F_ROW
    free = ui.H - H_HEAD - H_FOOT - 16
    H_ROW = max(26, min(40, free // 5))
    H_BIG = max(46, free - 2 * H_ROW)
    F_BIG = 40 if H_BIG >= 56 else 24
    F_ROW = 24 if H_ROW >= 30 else 18

_dev = None
_was_mains = None


# -----------------------------------------------------------------------------
# power
# -----------------------------------------------------------------------------
def battery():
    try:
        return int(M5.Power.getBatteryLevel())
    except Exception:
        return None


def on_mains():
    """True when running from USB. None when the board will not say.

    Order and the `== 1` test come from the working code for these devices:
    getChargeState returns a state code, not a boolean, so bool() on it would
    read some non-charging states as mains present."""
    try:
        return M5.Power.getChargeState() == 1
    except Exception:
        pass
    try:
        return bool(M5.Power.isCharging())
    except Exception:
        pass
    return None


# -----------------------------------------------------------------------------
# what the feeds add up to
# -----------------------------------------------------------------------------
def tally(d):
    """(running, total) scripts for one market. A whole-feed entry is not a
    script, so it is not counted as one."""
    accounts = (d or {}).get("accounts") or []
    run = tot = 0
    for a in accounts:
        if not isinstance(a, dict) or "start_ok" not in a:
            continue
        tot += 1
        if a.get("ok") and a.get("start_ok") and not a.get("stale"):
            run += 1
    return run, tot


def closed(d):
    h = (d or {}).get("holiday")
    return isinstance(h, dict) and bool(h.get("closed"))


def compact(v, market):
    """Rupees in lakh and crore, dollars in k and M. A 320px screen has no
    room for 'Rs 5,217,377'."""
    try:
        n = float(v)
    except Exception:
        return "-"
    sign = "-" if n < 0 else ""
    n = abs(n)
    if market == "india":
        if n >= 1e7:
            return "%sRs %.2fCr" % (sign, n / 1e7)
        if n >= 1e5:
            return "%sRs %.1fL" % (sign, n / 1e5)
        return "%sRs %d" % (sign, int(round(n)))
    if n >= 1e6:
        return "%s$%.2fM" % (sign, n / 1e6)
    if n >= 1e3:
        return "%s$%.1fk" % (sign, n / 1e3)
    return "%s$%d" % (sign, int(round(n)))


def signed(v, market):
    try:
        n = float(v)
    except Exception:
        return "-"
    s = compact(n, market)
    return ("+" + s) if n >= 0 else s


# -----------------------------------------------------------------------------
# drawing
# -----------------------------------------------------------------------------
def draw_head(y):
    C = ui.C
    ui.rect(0, 0, ui.W, 4, C["spine"])
    ui.rect(0, y, ui.W, H_HEAD, C["bg"])
    ui.font(F_HEAD)
    ty = y + 2
    try:
        clock = net.hhmmss(net.local_tuple(config.INDIA_TZ_OFFSET))[:5] + " IST"
    except Exception:
        clock = ""
    ui.text(clock, 6, ty, C["muted"], C["bg"])

    bits = []
    b = battery()
    if b is not None:
        bits.append("%d%%" % b)
    m = on_mains()
    if m is False:
        bits.append("BATT")
    try:
        import network
        r = network.WLAN(network.STA_IF).status("rssi")
        if r is not None:
            bits.append("%ddBm" % r)
    except Exception:
        pass
    if bits:
        col = C["alert"] if m is False else C["faint"]
        ui.text_right("  ".join(bits), ui.W - 6, ty, col, C["bg"])


def draw_big(y, line1, line2, col):
    C = ui.C
    ui.rect(0, y, ui.W, H_BIG, C["bg"])
    # drop a size at a time rather than clipping: the headline is the whole
    # point of this screen and a truncated one is useless
    size = F_BIG
    for cand in (F_BIG, 24, 18, 12):
        ui.font(cand)
        size = cand
        if ui.tw(line1) <= ui.W - 10:
            break
    top = y + (H_BIG - (size + (22 if line2 else 0))) // 2
    ui.text_center(line1, ui.W // 2, top, col, C["bg"])
    if line2:
        ui.font(F_SUB)
        if ui.tw(line2) > ui.W - 10:
            ui.font(12)
        ui.text_center(ui.clip(line2, ui.W - 8), ui.W // 2,
                       top + size + 6, C["muted"], C["bg"])


def draw_market(y, label, d, market, enabled):
    """One line: name, a dot per script, equity and open P&L."""
    C = ui.C
    ui.rect(0, y, ui.W, H_ROW, C["bg"])
    ui.font(F_ROW)
    ty = y + (H_ROW - ui.fh()) // 2

    ui.text(label, 6, ty, C["muted"], C["bg"])

    run, tot = tally(d)
    x = 8 + ui.tw("IND") + 10
    if tot:
        for a in (d.get("accounts") or []):
            if not isinstance(a, dict) or "start_ok" not in a:
                continue
            good = a.get("ok") and a.get("start_ok") and not a.get("stale")
            ui.dot(x, y + H_ROW // 2, 5, C["ok"] if good else C["alert"])
            x += 14
    else:
        ui.text("--", x, ty, C["faint"], C["bg"])

    if closed(d):
        ui.text_right("closed", ui.W - 6, ty, C["faint"], C["bg"])
        return
    if not d:
        ui.text_right("no data", ui.W - 6, ty, C["alert"], C["bg"])
        return

    t = compute_totals(d) or {}
    eq = t.get("equity")
    pl = t.get("pl")
    if eq is None:
        return

    ui.font(F_ROW)
    pl_txt = signed(pl, market) if pl is not None else ""
    if pl_txt:
        try:
            pcol = C["growth"] if float(pl) >= 0 else C["sell"]
        except Exception:
            pcol = C["muted"]
        ui.text_right(pl_txt, ui.W - 6, ty, pcol, C["bg"])
        right = ui.W - 6 - ui.tw(pl_txt) - 10
    else:
        right = ui.W - 6
    ui.text_right(compact(unfmt(eq), market), right, ty, C["text"], C["bg"])


def draw_foot(y, d_ind, d_us):
    C = ui.C
    ui.rect(0, y, ui.W, H_FOOT, C["bg"])
    ui.font(F_FOOT)
    bits = []
    for d in (d_ind, d_us):
        if d and d.get("sig_age") is not None and not closed(d):
            bits.append("sig %ss" % d["sig_age"])
    fm = (d_us or {}).get("feed_mode")
    if fm:
        bits.append(str(fm))
    try:
        import ota
        bits.append(ota.local_version()[-9:])
    except Exception:
        pass
    ui.text("  |  ".join(bits), 6, y, C["faint"], C["bg"])
    try:
        from app import settings
        if not settings.sound_on():
            ui.text_right("SOUND OFF", ui.W - 6, y, C["alert"], C["bg"])
    except Exception:
        pass


def headline(dogs_, d_ind, d_us):
    """The one line you read from across the room."""
    C = ui.C
    text, level = alarm.active_banner(dogs_)
    if text:
        parts = text.split("   |   ")
        first = parts[0]
        if ":" in first:
            code, names = first.split(":", 1)
            return code.strip(), names.strip(), (
                C["alert"] if level == "ALARM" else C["deesc"])
        return first, "   ".join(parts[1:]), (
            C["alert"] if level == "ALARM" else C["deesc"])

    ri, ti = tally(d_ind)
    ru, tu = tally(d_us)
    live = [(d_ind, ri, ti), (d_us, ru, tu)]
    open_markets = [x for x in live if x[0] and not closed(x[0]) and x[2]]

    if not open_markets:
        if not d_ind and not d_us:
            return "NO DATA", "waiting for the dashboards", C["deesc"]
        return "MARKETS CLOSED", "", C["muted"]

    missing = sum(t - r for _, r, t in open_markets)
    if missing:
        return "%d NOT RUNNING" % missing, "", C["alert"]
    return "ALL RUNNING", "", C["ok"]


def render(d_ind, d_us, dogs_):
    fit_geometry()
    ui.start()
    try:
        y = 4
        draw_head(y)
        y += H_HEAD + 2

        line1, line2, col = headline(dogs_, d_ind, d_us)
        draw_big(y, line1, line2, col)
        y += H_BIG

        ui.hline(6, y, ui.W - 12, ui.C["line"])
        y += 4
        draw_market(y, "IND", d_ind, "india", True)
        y += H_ROW
        draw_market(y, "US", d_us, "us", True)
        y += H_ROW + 2

        ui.hline(6, y, ui.W - 12, ui.C["line"])
        draw_foot(y + 4, d_ind, d_us)
    finally:
        ui.end()


# -----------------------------------------------------------------------------
def check_power(dev):
    """Mains loss is an alarm here: the Tab5 has just died silently, and this
    device has roughly eight hours on the 1500 mAh module to say so."""
    global _was_mains
    m = on_mains()
    if m is None:
        return
    if not m:
        b = battery()
        alarm.local(dev, "MAINS",
                    ["on battery%s" % ("  %d%%" % b if b is not None else "")])
        if b is not None and b <= 20:
            alarm.local(dev, "BATTERY", ["%d%% left" % b])
        else:
            alarm.local(dev, "BATTERY", None)
    else:
        alarm.local(dev, "MAINS", None)
        alarm.local(dev, "BATTERY", None)
    _was_mains = m


def run(settle_ms=20000, on_settled=None):
    """Entry point. Replaces app.home.run on this device."""
    global _dev
    ui.boot(getattr(config, "THEME", "dark"))
    ui.probe()
    try:
        from app import alog
        alog.boot(config, ui, net)
    except Exception as e:
        print("[alog] boot log failed:", e)
    fit_geometry()
    print("[status] %dx%d  rotation=%s  big=%d row=%d"
          % (ui.W, ui.H, getattr(config, "ROTATION", "?"), H_BIG, H_ROW))
    _d = getattr(config, "DISPLAY", {}) or {}
    ui.set_levels(rest=_d.get("brightness", getattr(config, "BRIGHTNESS", 180)),
                  dim=_d.get("dim_brightness", 60),
                  boost=_d.get("touch_brightness", 255))
    ui.level(False)

    net.ntp_sync(getattr(config, "NTP_HOST", "pool.ntp.org"), force=True)
    watch.start(config)
    updater.arm()

    _dev = alarm.device_dog()
    touch = ui.Touch()

    ui.splash("Ladder Room", ui.C["muted"], "status board")
    watch.tick(config, focus="india", force="india")

    started = time.ticks_ms()
    settled = False
    last_sig = None
    forced = True
    last_power = time.ticks_ms()
    # the old code repainted everything every five minutes; cheap insurance
    # against a frame that got corrupted, and far too slow to be seen
    last_full = time.ticks_ms()

    while True:
        M5.update()

        tap = touch.poll()
        if tap:
            ui.wake((getattr(config, "DISPLAY", {}) or {}).get("touch_seconds", 20))
            if watch.touched(tap) or alarm.handle_touch([_dev], tap,
                                                        time.ticks_ms()):
                forced = True
            else:
                watch.tick(config, focus="india", force="india")
                forced = True

        updater.maybe_check(config)

        if watch.tick(config, focus="india"):
            forced = True

        if time.ticks_diff(time.ticks_ms(), last_power) >= 5000:
            last_power = time.ticks_ms()
            check_power(_dev)

        dogs_ = watch.dogs() + [_dev]
        alarm.tick_sound(dogs_, time.ticks_ms(), config)
        ui.tick_brightness(False)

        if not settled and time.ticks_diff(time.ticks_ms(), started) > settle_ms:
            settled = True
            if on_settled:
                on_settled()

        d_ind = watch.data("india")
        d_us = watch.data("us")
        sig = (str((d_ind or {}).get("current_time_str", "")),
               str((d_us or {}).get("current_time_str", "")),
               alarm.active_banner(dogs_)[0],
               battery(), on_mains())

        if time.ticks_diff(time.ticks_ms(), last_full) >= 300000:
            last_full = time.ticks_ms()
            forced = True

        if forced or sig != last_sig:
            render(d_ind, d_us, dogs_)
            last_sig = sig
            forced = False

        time.sleep_ms(50)
