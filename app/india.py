# =============================================================================
# app/india.py  --  the India Ladder Room screen
#
# Mirrors /combined/ in the browser: spine, LIVE badge, server clock, six
# heartbeat dots, the signal table, and a grid of account cards.
#
# Data comes from config.INDIA["url"] (the /livedata2/ route).
# Returns "home" when the user taps the header.
# =============================================================================

import M5
import time

from app import ui
from app import net

import config

_last_sig_key = ""
_dimmed = None

# overridden by app/us.py, which reuses this renderer
TITLE = "India Ladder Room"
CUR = "Rs "
TZ = "IST"
SIGNAL_COL = "NIFTY 50"


def age_str(v):
    return "--" if v is None else "%ss" % v


def state_colour(name):
    C = ui.C
    return {"growth": C["growth"], "deesc": C["deesc"],
            "virtual": C["virtual"], "reset": C["reset"]}.get(name, C["reset"])


# -----------------------------------------------------------------------------
def draw_header(d):
    C = ui.C
    pad, y, h = 12, 6, 52
    ui.rect(0, 0, ui.W, 6, C["spine"])
    ui.rect(0, y, ui.W, h, C["bg"])

    ui.font(18)
    bw = ui.tw("LIVE") + 34
    ui.rrect_line(pad, y + 12, bw, 28, 4, C["alert"])
    ui.dot(pad + 14, y + 26, 4, C["alert"])
    ui.text("LIVE", pad + 26, y + 16, C["alert"], C["bg"])

    ui.font(24)
    ui.text(TITLE, pad + bw + 16, y + 12, C["text"], C["bg"])

    clock = (d or {}).get("current_time_str", "--")
    ui.text_right("%s %s" % (clock, TZ), ui.W - pad, y + 12, C["muted"], C["bg"])


def draw_heartbeats(d):
    C = ui.C
    pad, y, h = 12, 58, 40
    ui.rect(0, y, ui.W, h, C["bg"])
    if not d:
        return
    s = d.get("system", {}) or {}
    items = (
        ("algos", d.get("algo_ok"), age_str(d.get("algo_age"))),
        ("signal cloud", d.get("sig_ok"), age_str(d.get("sig_age"))),
        ("VM Z start", s.get("vm_start_ok"), ""),
        ("VM Z login", s.get("vm_login_ok"), ""),
        ("VM D start", s.get("basic_vm_ok"), ""),
        ("VM D login", s.get("basic_vm_login_ok"), ""),
    )
    ui.font(18)
    x = pad
    ty = y + (h - ui.fh()) // 2
    for label, ok, extra in items:
        ui.dot(x + 6, y + h // 2, 5, C["ok"] if ok else C["alert"])
        x += 18
        ui.text(label, x, ty, C["muted"], C["bg"])
        x += ui.tw(label) + 6
        if extra:
            ui.text(extra, x, ty, C["text"], C["bg"])
            x += ui.tw(extra) + 6
        x += 20


def sig_block_h(d):
    rows = len((d or {}).get("signal_rows", []) or [])
    return 24 + max(rows, 1) * 30 + 8


def draw_signals(d, y):
    C = ui.C
    pad = 12
    w = ui.W - 2 * pad
    h = sig_block_h(d)
    rows = (d or {}).get("signal_rows", []) or []

    ui.rect(pad, y, w, h, C["panel"])
    ui.rrect_line(pad, y, w, h, 6, C["line"])

    c_feed = pad + 14
    c_name = pad + 110
    c_val = pad + int(w * 0.52)
    c_age = pad + w - 16

    ui.rect(pad + 1, y + 1, w - 2, 24, C["panel2"])
    ui.font(12)
    hy = y + (24 - ui.fh()) // 2
    ui.text("FEED", c_feed, hy, C["faint"], C["panel2"])
    ui.text("SIGNAL", c_name, hy, C["faint"], C["panel2"])
    ui.text(SIGNAL_COL, c_val, hy, C["faint"], C["panel2"])
    ui.text_right("AGE", c_age, hy, C["faint"], C["panel2"])

    ry = y + 28
    for row in rows:
        ui.font(18)
        ty = ry + (30 - ui.fh()) // 2
        ui.text(row.get("feed", ""), c_feed, ty, C["muted"], C["panel"])
        ui.text(ui.clip(row.get("name", ""), c_val - c_name - 12), c_name, ty,
                C["text"], C["panel"])

        val = str(row.get("value", "?"))
        vcol = (C["buy"] if val == "BUY" else C["sell"] if val == "SELL"
                else C["alert"] if val == "ERR" else C["muted"])
        ui.font(24)
        ui.text(val, c_val, ry + (30 - ui.fh()) // 2, vcol, C["panel"])

        ui.font(18)
        ui.text_right(age_str(row.get("age")), c_age, ty, C["faint"], C["panel"])

        ry += 30
        if ry < y + h - 2:
            ui.hline(pad + 1, ry - 1, w - 2, C["line"])

    if not rows:
        ui.font(18)
        ui.text("no signal rows", c_feed, ry + 4, C["faint"], C["panel"])
    return h


def draw_card(a, x, y, w, h):
    C = ui.C
    ok = a.get("ok", False)
    ui.rrect_fill(x, y, w, h, 8, C["panel"])
    ui.rrect_line(x, y, w, h, 8, C["line"] if ok else C["alert"])

    hh = 32
    ui.rect(x + 1, y + 1, w - 2, hh, C["panel2"])
    ui.hline(x + 1, y + hh, w - 2, C["line"])

    ui.font(24)
    ty = y + (hh - ui.fh()) // 2
    name = ui.clip(a.get("name", "?"), w * 0.45)
    ui.text(name, x + 10, ty, C["text"], C["panel2"])
    nx = x + 10 + ui.tw(name) + 10

    ui.font(12)
    bro = a.get("broker", "")
    ui.rrect_line(nx, y + 7, ui.tw(bro) + 14, 18, 3, C["line"])
    ui.text(bro, nx + 7, y + 9, C["faint"], C["panel2"])

    rx = x + w - 10
    ui.font(18)
    if "trade_age" in a:
        s = age_str(a.get("trade_age"))
        ui.text_right(s, rx, y + (hh - ui.fh()) // 2,
                      C["alert"] if a.get("stale") else C["muted"], C["panel2"])
        rx -= ui.tw(s) + 14
    if "start_ok" in a:
        ui.dot(rx - 5, y + hh // 2, 5, C["ok"] if a.get("start_ok") else C["alert"])
        rx -= 18
    if "token_ok" in a:
        ui.dot(rx - 5, y + hh // 2, 5, C["ok"] if a.get("token_ok") else C["alert"])

    if not ok:
        ui.font(18)
        ui.text(ui.clip(a.get("error", "error"), w - 20), x + 10, y + hh + 12,
                C["alert"], C["panel"])
        return

    my, mh = y + hh + 6, 42
    ui.font(12)
    ui.text("MARGIN", x + 10, my, C["faint"], C["panel"])
    ui.text("NEXT SIZE", x + w // 2 + 6, my, C["faint"], C["panel"])
    ui.font(24)
    ui.text(CUR + str(a.get("margin", "0")), x + 10, my + 15, C["text"], C["panel"])
    ui.text(CUR + str(a.get("allocation", "0")), x + w // 2 + 6, my + 15,
            C["text"], C["panel"])
    ui.hline(x + 1, my + mh + 2, w - 2, C["line"])

    cy = my + mh + 10
    ui.font(12)
    st = a.get("state", "RESET")
    scol = state_colour(a.get("color", "reset"))
    cw = ui.tw(st) + 18
    ui.rrect_line(x + 10, cy, cw, 22, 4, scol)
    ui.text(st, x + 19, cy + 4, scol, C["panel"])
    cx = x + 10 + cw + 8

    if a.get("tsl"):
        ui.rrect_fill(cx, cy, ui.tw("TSL") + 18, 22, 4, C["growth"])
        ui.text("TSL", cx + 9, cy + 4, C["bg"], C["growth"])

    ui.font(18)
    ui.text_right("MV %s" % a.get("mv", 0), x + w - 10, cy + 1, C["muted"], C["panel"])

    gy = cy + 28
    ui.rect(x + 10, gy, w - 20, 6, C["panel2"])
    pct = a.get("fill_pct", 0) or 0
    fw = int((w - 20) * min(100, max(0, pct)) / 100)
    ui.rect(x + 10, gy, fw, 6, scol)

    py = gy + 12
    ui.font(18)
    atm = a.get("atm", "")
    if atm:
        line = atm + ("  exp " + str(a["expiry"]) if a.get("expiry") else "")
        ui.text(ui.clip(line, w - 20), x + 10, py, C["muted"], C["panel"])
        py += ui.fh() + 4

    pos = a.get("position")
    if pos:
        pl = pos.get("pl", 0)
        try:
            plc = C["growth"] if float(pl) >= 0 else C["sell"]
        except Exception:
            plc = C["muted"]
        ui.text("inv %s%s" % (CUR, pos.get("invested", "0")), x + 10, py, C["muted"], C["panel"])
        ui.text_right("%s%%" % pos.get("pct", 0), x + w - 10, py, C["text"], C["panel"])
        py += ui.fh() + 2
        ui.font(24)
        ui.text("P&L %s" % pl, x + 10, py, plc, C["panel"])
        ui.font(18)
        ui.text_right("%s > %s" % (pos.get("buy", "-"), pos.get("ltp", "-")),
                      x + w - 10, py + 6, C["muted"], C["panel"])
    elif a.get("virtual"):
        ui.text("virtual position - no real orders", x + 10, py, C["virtual"], C["panel"])
    else:
        ui.text("flat", x + 10, py, C["faint"], C["panel"])


def draw_cards(d, y):
    C = ui.C
    pad, gap = 12, 10
    accounts = (d or {}).get("accounts", []) or []
    avail_h = ui.H - y - pad - 22
    ui.rect(0, y, ui.W, avail_h, C["bg"])
    if not accounts:
        return

    cols = 3 if ui.W >= 1100 else 2 if ui.W >= 700 else 1
    rows = (len(accounts) + cols - 1) // cols
    cw = (ui.W - 2 * pad - (cols - 1) * gap) // cols
    ch = (avail_h - (rows - 1) * gap) // rows

    for i, a in enumerate(accounts):
        cx = pad + (i % cols) * (cw + gap)
        cy = y + (i // cols) * (ch + gap)
        try:
            draw_card(a, cx, cy, cw, ch)
        except Exception as e:
            ui.rrect_line(cx, cy, cw, ch, 8, C["alert"])
            ui.font(18)
            ui.text("render error: %s" % str(e)[:30], cx + 8, cy + 8, C["alert"], C["panel"])


def draw_footer(stamp, fails, err):
    C = ui.C
    pad, y = 12, ui.H - 20
    ui.rect(0, y, ui.W, 20, C["bg"])
    ui.font(12)
    if fails:
        ui.text("FETCH FAIL x%d  %s" % (fails, err), pad, y + 3, C["alert"], C["bg"])
    else:
        ui.text("updated %s   |   tap header for home" % stamp, pad, y + 3,
                C["faint"], C["bg"])
    try:
        import network
        rssi = network.WLAN(network.STA_IF).status("rssi")
        ui.text_right("wifi %sdBm" % rssi, ui.W - pad, y + 3, C["faint"], C["bg"])
    except Exception:
        pass


def render(d, stamp, fails, err):
    ui.start()
    try:
        draw_header(d)
        draw_heartbeats(d)
        sy = 102
        sh = draw_signals(d, sy)
        draw_cards(d, sy + sh + 10)
        draw_footer(stamp, fails, err)
    finally:
        ui.end()


def apply_quiet_hours(d):
    global _dimmed
    q = getattr(config, "QUIET_HOURS", {})
    if not q.get("enabled") or not d:
        return
    ts = str(d.get("current_time_str", ""))
    if len(ts) < 16:
        return
    bright = q["bright_from"] <= ts[11:16] <= q["bright_to"]
    if bright != _dimmed:
        _dimmed = bright
        ui.brightness(config.BRIGHTNESS if bright else q.get("dim_brightness", 25))


def signal_key(d):
    rows = (d or {}).get("signal_rows", []) or []
    return "|".join("%s%s" % (r.get("name"), r.get("value")) for r in rows)


# -----------------------------------------------------------------------------
def run(cfg=None):
    global _last_sig_key
    cfg = cfg or config.INDIA
    touch = ui.Touch()
    ui.fill_screen(ui.C["bg"])
    ui.splash(TITLE, ui.C["muted"], "loading...")

    last_data = None
    fails = 0
    err = ""
    next_poll = time.ticks_ms()

    while True:
        M5.update()
        tap = touch.poll()
        if tap:
            if ui.hit(tap, 0, 0, ui.W, 58):      # header -> home
                return "home"
            next_poll = time.ticks_ms()           # anywhere else -> refresh now

        if time.ticks_diff(time.ticks_ms(), next_poll) >= 0:
            d, e = net.fetch_json(cfg["url"], cfg.get("headers"))
            if d:
                fails, err = 0, ""
                last_data = d
                apply_quiet_hours(d)
                k = signal_key(d)
                if config.ALERTS.get("beep_on_signal_change") and _last_sig_key and k != _last_sig_key:
                    ui.beep(2000, 90, config.ALERTS.get("beep_volume", 60))
                _last_sig_key = k
                render(d, str(d.get("current_time_str", ""))[11:19], 0, "")
                delay = cfg.get("refresh_s", 30)
            else:
                fails += 1
                err = e or "?"
                if last_data:
                    render(last_data, str(last_data.get("current_time_str", ""))[11:19],
                           fails, err)
                else:
                    ui.splash("fetch failed", ui.C["alert"], err)
                delay = 5
            next_poll = time.ticks_add(time.ticks_ms(), delay * 1000)

        time.sleep_ms(50)
