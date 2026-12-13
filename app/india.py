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
from app import updater
from app import watch

import config

_last_sig_key = ""
_dimmed = None

# overridden by app/us.py, which reuses this renderer
TITLE = "India Ladder Room"
CUR = "Rs "
TZ = "IST"
SIGNAL_COL = "NIFTY 50"

# Signal-table geometry. Rows must clear the tallest font used in them
# (DejaVu24 is 29px), or values ride up into the row above.
HB_Y, HB_H = 58, 44
SIG_Y = HB_Y + HB_H + 8
SIG_HEAD = 28
SIG_ROW = 36


def fmt_num(v, dp=0):
    """Comma-grouped, matching how the server formats the pre-made strings."""
    try:
        n = float(v)
    except Exception:
        return "-"
    neg = n < 0
    n = abs(n)
    if dp:
        whole, frac = divmod(round(n * (10 ** dp)), 10 ** dp)
        tail = ".%0*d" % (dp, frac)
    else:
        whole, tail = int(round(n)), ""
    out = ""
    w = str(whole)
    while len(w) > 3:
        out = "," + w[-3:] + out
        w = w[:-3]
    out = w + out + tail
    return ("-" + out) if neg else out


def unfmt(v):
    """'22,772' / '$1,027' -> 22772.0. The India feed sends *_raw numbers; the
    US feed sends only the display strings, so totals fall back to parsing."""
    if v is None:
        return 0.0
    if isinstance(v, (int, float)):
        return float(v)
    out = ""
    for ch in str(v):
        if ch.isdigit() or ch in ".-":
            out += ch
    try:
        return float(out) if out not in ("", "-", ".", "-.") else 0.0
    except Exception:
        return 0.0


def compute_totals(d):
    """/livedata2/ sends per-account *_raw numbers but no totals object, so the
    book-level figures are summed here. If a future server build does send
    `totals`, that wins."""
    if (d or {}).get("totals"):
        return d["totals"]

    accounts = [a for a in (d or {}).get("accounts", []) or [] if a.get("ok")]
    if not accounts:
        return None

    def ssum(key, src=None, fallback=None, fb_src=None):
        t = 0.0
        for a in accounts:
            o = a.get(src) if src else a
            if not isinstance(o, dict):
                continue
            if key in o and o[key] is not None:
                t += unfmt(o[key])
            elif fallback:
                f = a.get(fb_src) if fb_src else a
                if isinstance(f, dict):
                    t += unfmt(f.get(fallback))
        return t

    margin = ssum("margin_raw", fallback="margin")
    invested = ssum("invested_raw", fallback="invested", fb_src="position")
    pl = ssum("pl_raw", fallback="pl", fb_src="position")

    t = {
        "margin": fmt_num(margin),
        "invested": fmt_num(invested),
        "pl": pl,
        "pl_fmt": fmt_num(pl, 1),
        "equity": fmt_num(margin + invested + pl),
        "n_accounts": len(accounts),
    }

    banks = [a["bank"] for a in accounts if isinstance(a.get("bank"), dict)]
    if banks:
        t["has_bank"] = True
        t["to_be_banked"] = fmt_num(ssum("to_be_banked_raw", "bank"))
        t["trading_money"] = fmt_num(ssum("trading_money_raw", "bank"))
        t["reseed"] = [a["name"] for a in accounts
                       if isinstance(a.get("bank"), dict)
                       and a["bank"].get("reseed_needed")]
    return t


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
    pad, y, h = 12, HB_Y, HB_H
    ui.rect(0, y, ui.W, h, C["bg"])
    if not d:
        return
    s = d.get("system", {}) or {}
    # labels for the keys the India feed sends; anything else is derived, so a
    # different market's system dict renders correctly instead of showing
    # four dead India dots
    known = {
        "vm_start_ok": "VM Z start", "vm_login_ok": "VM Z login",
        "basic_vm_ok": "VM D start", "basic_vm_login_ok": "VM D login",
    }
    items = [
        ("algos", d.get("algo_ok"), age_str(d.get("algo_age"))),
        ("signal cloud", d.get("sig_ok"), age_str(d.get("sig_age"))),
    ]
    order = ["vm_start_ok", "vm_login_ok", "basic_vm_ok", "basic_vm_login_ok"]
    keys = [k for k in order if k in s] + [k for k in sorted(s) if k not in order]
    for k in keys:
        label = known.get(k)
        if label is None:
            label = k[:-3] if k.endswith("_ok") else k
            label = label.replace("_", " ")
        items.append((label, s.get(k), ""))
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
    return SIG_HEAD + max(rows, 1) * SIG_ROW + 8


def draw_signals(d, y):
    C = ui.C
    pad = 12
    w = ui.W - 2 * pad
    h = sig_block_h(d)
    rows = (d or {}).get("signal_rows", []) or []

    ui.rect(pad, y, w, h, C["panel"])
    ui.rrect_line(pad, y, w, h, 6, C["line"])

    # columns as (x, width) so every cell is clipped to its own box
    c_feed = (pad + 14, 150)
    c_name = (pad + 176, int(w * 0.50) - 190)
    c_val = (pad + int(w * 0.52), 140)
    c_age_r = pad + w - 16

    def cell(s_, box, ty, col, bg):
        ui.text(ui.clip(s_, box[1]), box[0], ty, col, bg)

    ui.rect(pad + 1, y + 1, w - 2, SIG_HEAD, C["panel2"])
    ui.font(12)
    hy = y + 1 + (SIG_HEAD - ui.fh()) // 2
    cell("FEED", c_feed, hy, C["faint"], C["panel2"])
    cell("STRATEGY", c_name, hy, C["faint"], C["panel2"])
    cell(SIGNAL_COL, c_val, hy, C["faint"], C["panel2"])
    ui.text_right("AGE", c_age_r, hy, C["faint"], C["panel2"])

    ry = y + 1 + SIG_HEAD
    for i, row in enumerate(rows):
        if ry + SIG_ROW > y + h:
            break
        if i:
            ui.hline(pad + 1, ry, w - 2, C["line"])

        # one centre line per row, whatever font each cell uses
        mid = ry + SIG_ROW // 2

        ui.font(18)
        ty = mid - ui.fh() // 2
        cell(row.get("feed", ""), c_feed, ty, C["muted"], C["panel"])
        cell(row.get("name", ""), c_name, ty, C["text"], C["panel"])
        ui.text_right(age_str(row.get("age")), c_age_r, ty, C["faint"], C["panel"])

        val = str(row.get("value", "?"))
        vcol = (C["buy"] if val == "BUY" else C["sell"] if val == "SELL"
                else C["alert"] if val == "ERR" else C["muted"])
        vx = c_val[0]
        sym = row.get("symbol")
        if sym:
            ui.font(18)
            ui.text(str(sym), vx, mid - ui.fh() // 2, C["muted"], C["panel"])
            vx += 86
        ui.font(24)
        ui.text(val, vx, mid - ui.fh() // 2, vcol, C["panel"])

        ry += SIG_ROW

    if not rows:
        ui.font(18)
        ui.text("no signal rows", c_feed[0], ry + 6, C["faint"], C["panel"])
    return h


def detail_pairs(a):
    """Everything useful the feed sends that the compact card has no room for.
    Only keys actually present are returned, so India and US cards each show
    what their own endpoint provides."""
    out = []
    fl = a.get("flags") if isinstance(a.get("flags"), dict) else {}
    bk = a.get("bank") if isinstance(a.get("bank"), dict) else {}

    if a.get("strategy"):
        out.append(("strategy", str(a["strategy"])))
    if fl.get("version"):
        out.append(("script", str(fl["version"])))

    # F accounts: how the day is going against its target
    if fl.get("day_target") is not None:
        out.append(("day", "%s / %s" % (fl.get("day_realised", "-"),
                                        fl.get("day_target"))))
    if fl.get("side"):
        out.append(("side", str(fl["side"])))

    # ladder accounts: where in the ladder we are
    if fl.get("rung") is not None:
        d = fl.get("depth")
        out.append(("rung", "%s%s" % (fl["rung"],
                                      "  x%s" % d if d is not None else "")))
    if a.get("allocation"):
        out.append(("next size", CUR + str(a["allocation"])))
    pos = a.get("position") if isinstance(a.get("position"), dict) else {}
    if pos.get("pct") is not None:
        out.append(("return", "%s%%" % pos["pct"]))
    if pos.get("buy") is not None and pos.get("ltp") is not None:
        out.append(("buy > ltp", "%s > %s" % (pos["buy"], pos["ltp"])))
    if fl.get("signal"):
        age = fl.get("signal_age_min")
        out.append(("signal", "%s%s" % (fl["signal"],
                                        "  %sm" % int(age) if age is not None else "")))
    if fl.get("position_age_min") is not None:
        out.append(("pos age", "%sm" % int(fl["position_age_min"])))
    if fl.get("base_allocation"):
        out.append(("base size", CUR + str(fl["base_allocation"])))
    if fl.get("phantom"):
        out.append(("phantom", str(fl["phantom"])))
    if fl.get("pending") or fl.get("signal_pending"):
        out.append(("pending", str(fl.get("pending") or fl.get("signal_pending"))))
    if fl.get("skip_left"):
        out.append(("skips left", str(fl["skip_left"])))
    if fl.get("hold_min") is not None:
        out.append(("min hold", "%sm" % int(fl["hold_min"])))

    if bk.get("week"):
        out.append(("week", str(bk["week"])))
    if bk.get("this_week"):
        out.append(("this week", CUR + str(bk["this_week"])))
    if bk.get("weekly_pct") is not None:
        out.append(("weekly %", "%s%%" % bk["weekly_pct"]))
    if bk.get("per_hit_pct") is not None:
        out.append(("bank / hit", "%s%%" % bk["per_hit_pct"]))
    if bk.get("to_be_banked"):
        out.append(("to bank", CUR + str(bk["to_be_banked"])))
    if bk.get("trading_money"):
        out.append(("trading", CUR + str(bk["trading_money"])))
    if bk.get("withdrawable"):
        out.append(("withdrawable", CUR + str(bk["withdrawable"])))
    if bk.get("cap"):
        out.append(("cap", CUR + str(bk["cap"])))
    if bk.get("assigned_total"):
        out.append(("assigned", CUR + str(bk["assigned_total"])))
    if bk.get("withdrawn_total"):
        out.append(("withdrawn", CUR + str(bk["withdrawn_total"])))
    if bk.get("pending_out"):
        out.append(("withdrawing", CUR + str(bk["pending_out"])))
    if bk.get("last_event"):
        out.append(("last event", str(bk["last_event"])))
    if bk.get("reseed_needed"):
        out.append(("RESEED", CUR + str(bk.get("reseed_amount", "-"))))
    return out


def draw_card_detail(a, x, y, w, bottom):
    """Two-column label/value list filling the bottom of a roomy card."""
    C = ui.C
    pairs = detail_pairs(a)
    if not pairs or bottom - y < 46:
        return

    ui.hline(x + 10, y, w - 20, C["line"])
    y += 8

    cols = 2 if w >= 420 else 1
    colw = (w - 20 - (cols - 1) * 14) // cols
    rowh = 26
    per_col = max(1, (bottom - y) // rowh)
    shown = pairs[:per_col * cols]

    for i, (label, value) in enumerate(shown):
        cx = x + 10 + (i % cols) * (colw + 14)
        cy = y + (i // cols) * rowh
        if cy + rowh > bottom:
            break
        ui.font(12)
        ui.text(label, cx, cy + 2, C["faint"], C["panel"])
        ui.font(18)
        col = C["alert"] if label == "RESEED" else C["text"]
        ui.text_right(ui.clip(value, colw - 100), cx + colw, cy, col, C["panel"])


def draw_card(a, x, y, w, h):
    C = ui.C
    ok = a.get("ok", False)
    halted = bool(a.get("halted"))
    ui.rrect_fill(x, y, w, h, 8, C["panel"])
    edge = C["alert"] if (not ok or halted) else C["line"]
    ui.rrect_line(x, y, w, h, 8, edge)
    if halted:
        ui.rrect_line(x + 1, y + 1, w - 2, h - 2, 8, C["alert"])

    hh = 30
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

    my, mh = y + hh + 4, 40

    # P&L replaces NEXT SIZE here: open P&L when there is a position, the
    # account-level pl_raw otherwise (which is 0 when flat)
    pos = a.get("position")
    pl_val = pos.get("pl") if isinstance(pos, dict) else a.get("pl_raw")
    try:
        plc = C["growth"] if float(pl_val or 0) >= 0 else C["sell"]
    except Exception:
        plc = C["text"]
    if pl_val is None and a.get("ok"):
        pl_val = 0          # flat account with no pl_raw (the US feed)
    pl_txt = CUR + fmt_num(pl_val) if pl_val is not None else "-"

    ui.font(12)
    ui.text("MARGIN", x + 10, my, C["faint"], C["panel"])
    ui.text("P&L", x + w // 2 + 6, my, C["faint"], C["panel"])
    ui.font(24)
    ui.text(CUR + str(a.get("margin", "0")), x + 10, my + 15, C["text"], C["panel"])
    ui.text(pl_txt, x + w // 2 + 6, my + 15, plc, C["panel"])
    ui.hline(x + 1, my + mh + 2, w - 2, C["line"])

    cy = my + mh + 10
    ui.font(12)
    if halted:
        st, scol = "HALTED", C["alert"]
    else:
        st = a.get("state", "RESET")
        scol = state_colour(a.get("color", "reset"))
    cw = ui.tw(st) + 18
    ui.rrect_line(x + 10, cy, cw, 22, 4, scol)
    ui.text(st, x + 19, cy + 4, scol, C["panel"])
    cx = x + 10 + cw + 8

    if a.get("tsl"):
        fl = a.get("flags") or {}
        lvl = fl.get("tsl_level")
        tsl_txt = "TSL %s" % fmt_num(lvl, 1) if lvl else "TSL"
        ui.rrect_fill(cx, cy, ui.tw(tsl_txt) + 18, 22, 4, C["growth"])
        ui.text(tsl_txt, cx + 9, cy + 4, C["bg"], C["growth"])

    sz = a.get("sizing")
    if sz and str(sz).upper() != str(st).upper():
        ui.font(12)
        sw = ui.tw(str(sz)) + 18
        if cx + sw < x + w - 110:
            ui.rrect_line(cx, cy, sw, 22, 4, C["muted"])
            ui.text(str(sz), cx + 9, cy + 4, C["muted"], C["panel"])

    ui.font(18)
    ui.text_right("MV %s" % a.get("mv", 0), x + w - 10, cy + 1, C["muted"], C["panel"])

    gy = cy + 28
    ui.rect(x + 10, gy, w - 20, 6, C["panel2"])
    pct = a.get("fill_pct", 0) or 0
    fw = int((w - 20) * min(100, max(0, pct)) / 100)
    ui.rect(x + 10, gy, fw, 6, scol)

    # ---- bounds-checked against the card edge: five accounts in two rows
    # leaves ~230px per card, and without this the content draws over the
    # row beneath.
    bot = y + h - 8
    py = gy + 12

    def room():
        return bot - py

    ui.font(18)
    if halted and room() >= 24:
        ui.text(ui.clip("HALTED - clear exit_failed to resume", w - 20),
                x + 10, py, C["alert"], C["panel"])
        py += 24

    atm = a.get("atm", "")
    if atm and room() >= 24:
        line = atm + ("  exp " + str(a["expiry"]) if a.get("expiry") else "")
        ui.text(ui.clip(line, w - 20), x + 10, py, C["muted"], C["panel"])
        py += 24
    elif not atm and room() >= 24:
        if a.get("virtual"):
            ui.text("virtual position - no real orders", x + 10, py,
                    C["virtual"], C["panel"])
        elif not a.get("position"):
            ui.text("flat", x + 10, py, C["faint"], C["panel"])
        py += 24

    draw_card_detail(a, x, py + 6, w, bot)


def draw_cards(d, y, bottom):
    C = ui.C
    pad, gap = 12, 10
    accounts = (d or {}).get("accounts", []) or []
    avail_h = bottom - y
    ui.rect(0, y, ui.W, avail_h, C["bg"])
    if not accounts:
        return

    cols = 3 if ui.W >= 1100 else 2 if ui.W >= 700 else 1
    cols = min(cols, len(accounts))
    rows = (len(accounts) + cols - 1) // cols
    cw = (ui.W - 2 * pad - (cols - 1) * gap) // cols
    ch = (avail_h - (rows - 1) * gap) // rows
    # no cap: a short book gets taller cards, and draw_card fills the extra
    # room with a detail block

    for i, a in enumerate(accounts):
        cx = pad + (i % cols) * (cw + gap)
        cy = y + (i // cols) * (ch + gap)
        try:
            draw_card(a, cx, cy, cw, ch)
        except Exception as e:
            ui.rrect_line(cx, cy, cw, ch, 8, C["alert"])
            ui.font(18)
            ui.text("render error: %s" % str(e)[:30], cx + 8, cy + 8, C["alert"], C["panel"])


TOT_H = 54


def draw_totals(t, y):
    """Bottom strip: the whole book at a glance."""
    C = ui.C
    t = t or {}
    pad = 12
    w = ui.W - 2 * pad

    ui.rrect_fill(pad, y, w, TOT_H, 8, C["panel2"])
    ui.rrect_line(pad, y, w, TOT_H, 8, C["line"])

    cells = [("MARGIN", CUR + str(t.get("margin", "-")), C["text"])]
    if t.get("invested") is not None:
        cells.append(("INVESTED", CUR + str(t.get("invested", "-")), C["text"]))

    pl = t.get("pl")
    try:
        plc = C["growth"] if float(pl) >= 0 else C["sell"]
    except Exception:
        plc = C["text"]
    cells.append(("OPEN P&L", CUR + str(t.get("pl_fmt", pl if pl is not None else "-")), plc))

    if t.get("equity") is not None:
        cells.append(("EQUITY", CUR + str(t["equity"]), C["text"]))
    if t.get("has_bank"):
        cells.append(("TO BANK", CUR + str(t.get("to_be_banked", "-")), C["deesc"]))
        cells.append(("TRADING", CUR + str(t.get("trading_money", "-")), C["muted"]))

    n = t.get("n_accounts")
    if n is not None:
        cells.append(("ACCOUNTS", str(n), C["muted"]))

    cw = (w - 20) // max(len(cells), 1)
    for i, (label, value, col) in enumerate(cells):
        cx = pad + 10 + i * cw
        if i:
            ui.vline(cx - 8, y + 10, TOT_H - 20, C["line"])
        ui.font(12)
        ui.text(label, cx, y + 8, C["faint"], C["panel2"])
        ui.font(24)
        ui.text(ui.clip(value, cw - 14), cx, y + 22, col, C["panel2"])

    # accounts needing a reseed are the one thing worth shouting about
    reseed = t.get("reseed") or []
    if reseed:
        ui.font(12)
        ui.text_right("RESEED: " + ", ".join(str(r) for r in reseed),
                      ui.W - pad - 10, y + TOT_H - 16, C["alert"], C["panel2"])


_pub_alert = ""


def draw_footer(stamp, fails, err):
    C = ui.C
    pad, y = 12, ui.H - 20
    ui.rect(0, y, ui.W, 20, C["bg"])
    ui.font(12)
    try:
        import ota
        ver = ota.local_version()
        ota_err = ota.LAST_ERROR
    except Exception:
        ver, ota_err = "?", ""
    if fails:
        ui.text("FETCH FAIL x%d  %s" % (fails, err), pad, y + 3, C["alert"], C["bg"])
    elif _pub_alert:
        ui.text("PUBLISHER: " + ui.clip(_pub_alert, 420), pad, y + 3,
                C["deesc"], C["bg"])
    else:
        ui.text("updated %s   |   build %s   |   tap header for home"
                % (stamp, ver), pad, y + 3, C["faint"], C["bg"])
        if ota_err:
            ui.text_right("OTA: " + ota_err, ui.W - pad - 120, y + 3,
                          C["alert"], C["bg"])
    try:
        import network
        rssi = network.WLAN(network.STA_IF).status("rssi")
        ui.text_right("wifi %sdBm" % rssi, ui.W - pad, y + 3, C["faint"], C["bg"])
    except Exception:
        pass


def render(d, stamp, fails, err):
    global _pub_alert
    pub = (d or {}).get("publisher")
    _pub_alert = str(pub.get("alert") or "") if isinstance(pub, dict) else ""
    ui.start()
    try:
        draw_header(d)
        draw_heartbeats(d)
        sy = SIG_Y
        # clear the gap under the heartbeats; without this the boot splash
        # title survives behind the signal panel
        ui.rect(0, HB_Y + HB_H, ui.W, sy - (HB_Y + HB_H), ui.C["bg"])
        sh = draw_signals(d, sy)

        footer_top = ui.H - 22
        totals = compute_totals(d)
        if totals:
            tot_y = footer_top - TOT_H - 8
            draw_cards(d, sy + sh + 10, tot_y - 10)
            draw_totals(totals, tot_y)
        else:
            draw_cards(d, sy + sh + 10, footer_top - 10)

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
def run(cfg=None, market="india"):
    """Renders one market. Fetching for BOTH markets happens in app.watch, so
    the watchdog keeps running whichever screen is in front."""
    global _last_sig_key
    cfg = cfg or config.INDIA
    touch = ui.Touch()
    ui.fill_screen(ui.C["bg"])
    ui.splash(TITLE, ui.C["muted"], "loading...")

    watch.start(config)
    watch.tick(config, focus=market, force=market)

    # Redraw only when something on screen has changed. render() repaints the
    # whole screen, so running it on a timer makes the display visibly flicker
    # -- which is exactly what a 1-second cadence here did.
    last_sig = None
    forced = True

    while True:
        M5.update()
        tap = touch.poll()
        if tap:
            if watch.touched(tap):            # swallowed by the alarm banner
                forced = True
            elif ui.hit(tap, 0, 0, ui.W, 58):  # header -> home
                return "home"
            else:
                watch.tick(config, focus=market, force=market)
                forced = True

        # installs and resets if a new release is out; never returns then
        updater.maybe_check(config)

        if watch.tick(config, focus=market):
            forced = True

        watch.sound(config)

        d = watch.data(market)
        fails, err = watch.failure(market)
        sig = (str((d or {}).get("current_time_str", "")), fails,
               watch.banner_text())

        if forced or sig != last_sig:
            if d:
                apply_quiet_hours(d)
                k = signal_key(d)
                if (config.ALERTS.get("beep_on_signal_change")
                        and _last_sig_key and k != _last_sig_key):
                    ui.beep(2000, 90, config.ALERTS.get("beep_volume", 60))
                _last_sig_key = k
                render(d, str(d.get("current_time_str", ""))[11:19], fails, err)
            elif fails:
                ui.splash("fetch failed", ui.C["alert"], err)
            watch.banner()
            last_sig = sig
            forced = False

        time.sleep_ms(50)
