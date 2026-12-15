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
def small():
    """True on anything far narrower than the Tab5. The dashboard is built
    for 1280x720; on a 320x240 panel every fixed size has to come down or the
    rows overlap into unreadable mush."""
    return ui.W < 640


def fs(big, sml):
    """Pick a font size for the screen in front."""
    return sml if small() else big


HB_Y, HB_H = 58, 44
SIG_HEAD = 28
SIG_ROW = 36


def sig_y(d=None):
    if small():
        return 28 + hb_h(d) + 2
    return HB_Y + HB_H + 8


def sig_head():
    return 16 if small() else SIG_HEAD


def sig_row():
    return 20 if small() else SIG_ROW


from app.book import fmt_num, unfmt, compute_totals   # noqa: F401


def age_str(v):
    return "--" if v is None else "%ss" % v


def state_colour(name):
    C = ui.C
    return {"growth": C["growth"], "deesc": C["deesc"],
            "virtual": C["virtual"], "reset": C["reset"]}.get(name, C["reset"])


# -----------------------------------------------------------------------------
def draw_header(d):
    C = ui.C
    sm = small()
    pad = 6 if sm else 12
    y = 4 if sm else 6
    h = 24 if sm else 52
    ui.rect(0, 0, ui.W, 4 if sm else 6, C["spine"])
    ui.rect(0, y, ui.W, h, C["bg"])

    clock = str((d or {}).get("current_time_str", "--"))

    if sm:
        # no room for a LIVE badge, a title and a full timestamp: the time of
        # day is the only part of the clock worth the pixels
        ui.font(12)
        ui.text(ui.clip(TITLE, ui.W - 90), pad, y + 4, C["text"], C["bg"])
        ui.text_right("%s %s" % (clock[11:19] or "--", TZ), ui.W - pad, y + 4,
                      C["muted"], C["bg"])
        return

    ui.font(18)
    bw = ui.tw("LIVE") + 34
    ui.rrect_line(pad, y + 12, bw, 28, 4, C["alert"])
    ui.dot(pad + 14, y + 26, 4, C["alert"])
    ui.text("LIVE", pad + 26, y + 16, C["alert"], C["bg"])

    ui.font(24)
    ui.text(TITLE, pad + bw + 16, y + 12, C["text"], C["bg"])
    ui.text_right("%s %s" % (clock, TZ), ui.W - pad, y + 12, C["muted"], C["bg"])


def hb_rows(n):
    """How many rows the heartbeat dots need at this width."""
    if not small():
        return 1
    return 1 if n <= 3 else (n + 2) // 3


def hb_h(d):
    if not small():
        return HB_H
    n = len(hb_items(d))
    return max(1, hb_rows(n)) * 15 + 2


def hb_items(d):
    if not d:
        return []
    s = d.get("system", {}) or {}
    known = {
        "vm_start_ok": "VM Z start", "vm_login_ok": "VM Z login",
        "basic_vm_ok": "VM D start", "basic_vm_login_ok": "VM D login",
    }
    items = [
        ("algos", d.get("algo_ok"), age_str(d.get("algo_age"))),
        ("signals", d.get("sig_ok"), age_str(d.get("sig_age"))),
    ]
    order = ["vm_start_ok", "vm_login_ok", "basic_vm_ok", "basic_vm_login_ok"]
    keys = [k for k in order if k in s] + [k for k in sorted(s) if k not in order]
    for k in keys:
        label = known.get(k)
        if label is None:
            label = k[:-3] if k.endswith("_ok") else k
            label = label.replace("_", " ")
        items.append((label, s.get(k), ""))
    return items


def draw_heartbeats(d):
    """Every server and login dot has to be visible -- that is the whole
    point of them. On a narrow screen they wrap onto more rows rather than
    the overflow simply not being drawn, which hid half of them."""
    C = ui.C
    sm = small()
    pad = 6 if sm else 12
    y = 28 if sm else HB_Y
    h = hb_h(d)
    ui.rect(0, y, ui.W, h, C["bg"])
    items = hb_items(d)
    if not items:
        return

    if not sm:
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
        return

    # short labels so three fit across 320 px
    shortcut = {"signal cloud": "signals", "VM Z start": "Z-st",
                "VM Z login": "Z-log", "VM D start": "D-st",
                "VM D login": "D-log", "publisher ok": "pub",
                "feed sip": "sip", "signals": "sig"}
    ui.font(9)
    per = 3
    cw = (ui.W - 2 * pad) // per
    for i, (label, ok, _extra) in enumerate(items):
        col, row = i % per, i // per
        cx = pad + col * cw
        cy = y + row * 15
        ui.dot(cx + 4, cy + 7, 3, C["ok"] if ok else C["alert"])
        ui.text(ui.clip(shortcut.get(label, label), cw - 14), cx + 10, cy + 1,
                C["muted"], C["bg"])


def show_signals():
    """The signal table is dropped on a small screen. Five rows take 124 of
    240 pixels and leave the account cards eleven, and a card that says an
    account has stopped is worth more than a row that says BUY."""
    return not small()


def sig_block_h(d):
    if not show_signals():
        return 0
    rows = len((d or {}).get("signal_rows", []) or [])
    return sig_head() + max(rows, 1) * sig_row() + 8


def draw_signals(d, y):
    if not show_signals():
        return 0
    C = ui.C
    pad = 6 if small() else 12
    w = ui.W - 2 * pad
    h = sig_block_h(d)
    rows = (d or {}).get("signal_rows", []) or []

    ui.rect(pad, y, w, h, C["panel"])
    ui.rrect_line(pad, y, w, h, 6, C["line"])

    # columns as (x, width) so every cell is clipped to its own box
    if small():
        c_feed = (pad + 4, int(w * 0.34))
        c_name = (pad + int(w * 0.36), int(w * 0.28))
        c_val = (pad + int(w * 0.66), int(w * 0.20))
        c_age_r = pad + w - 4
    else:
        c_feed = (pad + 14, 150)
        c_name = (pad + 176, int(w * 0.50) - 190)
        c_val = (pad + int(w * 0.52), 140)
        c_age_r = pad + w - 16

    def cell(s_, box, ty, col, bg):
        ui.text(ui.clip(s_, box[1]), box[0], ty, col, bg)

    ui.rect(pad + 1, y + 1, w - 2, sig_head(), C["panel2"])
    ui.font(fs(12, 9))
    hy = y + 1 + (sig_head() - ui.fh()) // 2
    cell("FEED", c_feed, hy, C["faint"], C["panel2"])
    cell("STRATEGY", c_name, hy, C["faint"], C["panel2"])
    cell(SIGNAL_COL, c_val, hy, C["faint"], C["panel2"])
    ui.text_right("AGE", c_age_r, hy, C["faint"], C["panel2"])

    ry = y + 1 + sig_head()
    for i, row in enumerate(rows):
        if ry + sig_row() > y + h:
            break
        if i:
            ui.hline(pad + 1, ry, w - 2, C["line"])

        # one centre line per row, whatever font each cell uses
        mid = ry + sig_row() // 2

        ui.font(fs(18, 9))
        ty = mid - ui.fh() // 2
        cell(row.get("feed", ""), c_feed, ty, C["muted"], C["panel"])
        cell(row.get("name", ""), c_name, ty, C["text"], C["panel"])
        ui.text_right(age_str(row.get("age")), c_age_r, ty, C["faint"], C["panel"])

        val = str(row.get("value", "?"))
        vcol = (C["buy"] if val == "BUY" else C["sell"] if val == "SELL"
                else C["alert"] if val == "ERR" else C["muted"])
        vx = c_val[0]
        sym = row.get("symbol")
        if sym and not small():
            ui.font(18)
            ui.text(str(sym), vx, mid - ui.fh() // 2, C["muted"], C["panel"])
            vx += 86
        ui.font(fs(24, 12))
        ui.text(val, vx, mid - ui.fh() // 2, vcol, C["panel"])

        ry += sig_row()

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


def draw_card_row(a, x, y, w, h, ok, halted):
    """One account as a single compact row.

    A 320 px screen gives each of five accounts about 26 px. The full card
    needs ~120 for the money row, the chips and the gauge, and nothing in it
    checked against the card's own bottom edge -- so it drew straight through
    into the row below, which is the overlap you could see. Margin and P&L
    belong on the Tab5; here the question is only whether the account is
    alive, so the row carries the two status dots, the name, the state and
    the age, and nothing else."""
    C = ui.C
    ui.rect(x, y, w, h, C["panel"])
    if not ok or halted:
        ui.rect(x, y, 3, h, C["alert"])

    mid = y + h // 2
    ui.dot(x + 11, mid, 3, C["ok"] if a.get("start_ok", True) else C["alert"])
    ui.dot(x + 21, mid, 3, C["ok"] if a.get("token_ok", True) else C["alert"])

    rx = x + w - 6
    ui.font(9)
    fy = mid - ui.fh() // 2
    if "trade_age" in a:
        t = age_str(a.get("trade_age"))
        ui.text_right(t, rx, fy,
                      C["alert"] if a.get("stale") else C["muted"], C["panel"])
        rx -= ui.tw(t) + 6

    if halted:
        st, scol = "HALT", C["alert"]
    elif not ok:
        st, scol = "ERR", C["alert"]
    else:
        st = SHORT_STATE.get(a.get("state", ""), a.get("state", ""))[:6]
        scol = state_colour(a.get("color", "reset"))
    if st:
        ui.text_right(st, rx, fy, scol, C["panel"])
        rx -= ui.tw(st) + 6

    if muted(a):
        ui.text_right("MUTE", rx, fy, C["deesc"], C["panel"])
        rx -= ui.tw("MUTE") + 6

    ui.font(12)
    nx = x + 29
    ui.text(ui.clip(a.get("name", "?"), max(10, rx - nx)), nx,
            mid - ui.fh() // 2, C["text"], C["panel"])


SHORT_STATE = {
    "FLAT SIZING": "FLAT",
    "GROWTH": "GROW",
    "RESET": "RESET",
    "VIRTUAL": "VIRT",
    "HALTED": "HALT",
}


def draw_card(a, x, y, w, h):
    C = ui.C
    ok = a.get("ok", False)
    halted = bool(a.get("halted"))
    if not small():
        ui.rrect_fill(x, y, w, h, 8, C["panel"])
        edge = C["alert"] if (not ok or halted) else C["line"]
        ui.rrect_line(x, y, w, h, 8, edge)
        if halted:
            ui.rrect_line(x + 1, y + 1, w - 2, h - 2, 8, C["alert"])

    if small():
        return draw_card_row(a, x, y, w, h, ok, halted)

    hh = 30
    ui.rect(x + 1, y + 1, w - 2, hh, C["panel2"])
    ui.hline(x + 1, y + hh, w - 2, C["line"])

    ui.font(fs(24, 12))
    ty = y + (hh - ui.fh()) // 2
    name = ui.clip(a.get("name", "?"), w * 0.45)
    ui.text(name, x + 10, ty, C["text"], C["panel2"])
    nx = x + 10 + ui.tw(name) + 10

    if not small():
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

    my = y + hh + (2 if small() else 4)
    mh = 24 if small() else 40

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

    ui.font(fs(12, 9))
    ui.text("MARGIN", x + 10, my, C["faint"], C["panel"])
    ui.text("P&L", x + w // 2 + 6, my, C["faint"], C["panel"])
    ui.font(fs(24, 12))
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

    if muted(a):
        mw = ui.tw("MUTED") + 18
        ui.rrect_line(cx, cy, mw, 22, 4, C["deesc"])
        ui.text("MUTED", cx + 9, cy + 4, C["deesc"], C["panel"])
        cx += mw + 8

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


_card_rects = []          # [(x, y, w, h, account)] from the last render


def draw_cards(d, y, bottom):
    C = ui.C
    del _card_rects[:]
    pad, gap = 12, 10
    accounts = (d or {}).get("accounts", []) or []
    avail_h = bottom - y
    ui.rect(0, y, ui.W, avail_h, C["bg"])
    if not accounts:
        return

    cols = 3 if ui.W >= 1100 else 2 if ui.W >= 700 else 1
    cols = min(cols, len(accounts))
    if small():
        pad, gap = 4, 2
    rows = (len(accounts) + cols - 1) // cols
    cw = (ui.W - 2 * pad - (cols - 1) * gap) // cols
    ch = (avail_h - (rows - 1) * gap) // rows
    if small():
        # rows, not cards: two US accounts should not become two 55 px slabs
        ch = min(ch, 30)
    # on the big screen there is no cap: a short book gets taller cards, and
    # draw_card fills the extra room with a detail block

    for i, a in enumerate(accounts):
        cx = pad + (i % cols) * (cw + gap)
        cy = y + (i // cols) * (ch + gap)
        _card_rects.append((cx, cy, cw, ch, a))
        try:
            draw_card(a, cx, cy, cw, ch)
        except Exception as e:
            ui.rrect_line(cx, cy, cw, ch, 8, C["alert"])
            ui.font(18)
            ui.text("render error: %s" % str(e)[:30], cx + 8, cy + 8, C["alert"], C["panel"])


TOT_H = 54


def tot_h():
    if not small():
        return TOT_H
    # measured, not guessed: 3 px of padding, the label, a 1 px gap, the
    # value, 3 px of padding. A flat 30 left the value sitting on the box
    # border, which is the line that looked like an underline.
    ui.font(9)
    lh = ui.fh()
    ui.font(12)
    vh = ui.fh()
    return 3 + lh + 1 + vh + 3


def draw_totals(t, y):
    """Bottom strip: the whole book at a glance."""
    C = ui.C
    t = t or {}
    pad = 12
    w = ui.W - 2 * pad

    h = tot_h()
    if small():
        # no rounded box at this size -- the border ate the two pixels the
        # text needed. A rule above the strip separates it just as well.
        pad = 4
        w = ui.W - 2 * pad
        ui.rect(pad, y, w, h, C["panel2"])
        ui.hline(pad, y, w, C["line"])
    else:
        ui.rrect_fill(pad, y, w, h, 8, C["panel2"])
        ui.rrect_line(pad, y, w, h, 8, C["line"])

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
    if n is not None and not small():
        cells.append(("ACCOUNTS", str(n), C["muted"]))

    # accounts needing a reseed are the one thing worth shouting about -- but
    # as a cell of its own. Drawn as a right-aligned overlay it landed on top
    # of TRADING and ACCOUNTS.
    show = (getattr(config, "TOTALS", {}) or {}).get("show_reseed", None)
    if show is None:
        show = not small()
    reseed = t.get("reseed") or []
    if reseed and show:
        short = [str(r).split(" (")[0] for r in reseed]
        cells.append(("RESEED", ", ".join(short), C["alert"]))

    # a narrow screen cannot carry seven labelled numbers; keep the two that
    # answer "how is the book doing" and drop the rest
    if small():
        cells = [c for c in cells if c[0] in ("EQUITY", "OPEN P&L")] or cells[:2]

    sm = small()
    cw = (w - (12 if sm else 20)) // max(len(cells), 1)
    for i, (label, value, col) in enumerate(cells):
        cx = pad + (6 if sm else 10) + i * cw
        if i:
            ui.vline(cx - (4 if sm else 8), y + (3 if sm else 10),
                     h - (6 if sm else 20), C["line"])
        ui.font(fs(12, 9))
        ui.text(label, cx, y + (3 if sm else 8), C["faint"], C["panel2"])
        lh = ui.fh()
        room = cw - (8 if sm else 14)
        # step the value down a size rather than truncate it: RESEED carries
        # account names, which are useless cut to "chakri (dh"
        ui.font(fs(24, 12))
        if ui.tw(value) > room:
            ui.font(fs(18, 9))
        ui.text(ui.clip(value, room), cx,
                y + (3 + lh + 1 if sm else 22), col, C["panel2"])




_pub_alert = ""


def _touch_seconds():
    return (getattr(config, "DISPLAY", {}) or {}).get("touch_seconds", 20)


def draw_footer(stamp, fails, err):
    C = ui.C
    sm = small()
    pad = 6 if sm else 12
    y = ui.H - (15 if sm else 20)
    # clear to the real bottom edge -- a hardcoded 20 ran 7 px off a 240 px
    # screen, so the band was being painted past the end of the framebuffer
    ui.rect(0, y, ui.W, ui.H - y, C["bg"])
    ui.font(fs(12, 9))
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
        quiet = False
        try:
            from app import settings
            quiet = not settings.sound_on()
        except Exception:
            pass
        if sm:
            ui.text("%s  |  %s" % (stamp, ver), pad, y + 1,
                    C["faint"], C["bg"])
        else:
            ui.text("updated %s   |   build %s   |   tap header for home"
                    % (stamp, ver), pad, y + 3, C["faint"], C["bg"])
        if quiet:
            ui.text_right("SOUND OFF", ui.W - pad - (46 if sm else 120),
                          y + (1 if sm else 3), C["alert"], C["bg"])
        if ota_err:
            ui.text_right("OTA: " + ui.clip(ota_err, ui.W * 0.4),
                          ui.W - pad - (40 if sm else 120), y + (2 if sm else 3),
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
        sy = sig_y(d)
        # clear the gap under the heartbeats; without this the boot splash
        # title survives behind the signal panel
        hb_end = (28 + hb_h(d)) if small() else (HB_Y + HB_H)
        ui.rect(0, hb_end, ui.W, max(0, sy - hb_end), ui.C["bg"])
        sh = draw_signals(d, sy)

        footer_top = ui.H - (16 if small() else 22)
        pad_v = 4 if small() else 10
        totals = compute_totals(d)
        if totals:
            tot_y = footer_top - tot_h() - (2 if small() else 8)
            draw_cards(d, sy + sh + pad_v, tot_y - pad_v)
            draw_totals(totals, tot_y)
        else:
            draw_cards(d, sy + sh + pad_v, footer_top - pad_v)

        draw_footer(stamp, fails, err)
    finally:
        ui.end()


def apply_quiet_hours(d=None):
    """Dim outside market hours.

    Worked out from the device's own clock in India time -- NOT from the feed
    being displayed. Reading current_time_str meant the US screen compared an
    Eastern clock against India's bright window, so at 16:20 ET it decided it
    was out of hours and dropped the backlight to a quarter. That was the
    screen looking too dim."""
    global _dimmed
    q = getattr(config, "QUIET_HOURS", {}) or {}
    if not q.get("enabled"):
        ui.level(False)
        return
    try:
        now = net.hhmmss(net.local_tuple(
            getattr(config, "INDIA_TZ_OFFSET", 19800)))[:5]
    except Exception:
        return
    bright = q.get("bright_from", "08:45") <= now <= q.get("bright_to", "15:45")
    if bright != _dimmed:
        _dimmed = bright
    ui.level(not bright)


def dimmed_now():
    q = getattr(config, "QUIET_HOURS", {}) or {}
    if not q.get("enabled"):
        return False
    try:
        now = net.hhmmss(net.local_tuple(
            getattr(config, "INDIA_TZ_OFFSET", 19800)))[:5]
    except Exception:
        return False
    return not (q.get("bright_from", "08:45") <= now <= q.get("bright_to", "15:45"))


def signal_key(d):
    rows = (d or {}).get("signal_rows", []) or []
    return "|".join("%s%s" % (r.get("name"), r.get("value")) for r in rows)


# -----------------------------------------------------------------------------
_switch_since = None
_MUTED = set()


def muted(a):
    """Is this account muted?

    Shown on screen deliberately: an account quietly excluded from the
    watchdog is one you stop thinking about, and then stop noticing when it
    never comes back."""
    try:
        from app import alarm
        return alarm._norm(a.get("name", "")) in _MUTED
    except Exception:
        return False


def refresh_mutes(market):
    """Re-read the mute set. Called at entry and after a change."""
    global _MUTED
    try:
        from app import alarm
        _MUTED = alarm.effective_mutes(market, alarm.cfg_for(market, config))
    except Exception:
        _MUTED = set()
    return _MUTED


def ask_mute(a, market):
    """Confirm, then mute or unmute one account.

    A tap alone will not do it: a stray touch silently removing an account
    from the watchdog is a worse failure than one extra tap."""
    C = ui.C
    name = str(a.get("name", "?"))
    on = muted(a)
    sm = small()
    w = min(ui.W - 20, 420 if sm else 760)
    h = 150 if sm else 260
    x = (ui.W - w) // 2
    y = (ui.H - h) // 2

    ui.rrect_fill(x, y, w, h, 10, C["panel"])
    ui.rrect_line(x, y, w, h, 10, C["accent"])

    pad = 12 if sm else 28
    ui.font(12 if sm else 24)
    ui.text("ARM ALARMS FOR" if on else "MUTE FROM ALARMS",
            x + pad, y + pad, C["faint"], C["panel"])
    ui.font(18 if sm else 40)
    ui.text(ui.clip(name, w - 2 * pad), x + pad, y + pad + (16 if sm else 36),
            C["text"], C["panel"])
    ui.font(9 if sm else 18)
    ui.text(ui.clip("it stays on screen either way" if not on
                    else "it will raise alarms again", w - 2 * pad),
            x + pad, y + pad + (40 if sm else 92), C["muted"], C["panel"])

    bh = 36 if sm else 64
    bw = (w - 3 * pad) // 2
    by = y + h - bh - pad
    yes = (x + pad, by, bw, bh)
    no = (x + pad * 2 + bw, by, bw, bh)
    col = C["ok"] if on else C["deesc"]
    ui.rrect_line(yes[0], yes[1], bw, bh, 6, col)
    ui.rrect_line(no[0], no[1], bw, bh, 6, C["line"])
    ui.font(12 if sm else 24)
    ui.text_center("ARM" if on else "MUTE", yes[0] + bw // 2,
                   by + (bh - ui.fh()) // 2, col, C["panel"])
    ui.text_center("CANCEL", no[0] + bw // 2, by + (bh - ui.fh()) // 2,
                   C["muted"], C["panel"])

    touch = ui.Touch()
    t0 = time.ticks_ms()
    while time.ticks_diff(time.ticks_ms(), t0) < 20000:   # auto-cancel
        M5.update()
        tap = touch.poll()
        if tap:
            ui.wake(_touch_seconds())
            if ui.hit(tap, yes[0], yes[1], bw, bh):
                try:
                    from app import mute
                    mute.set_muted(market, name, not on)
                except Exception as e:
                    print("[mute] failed:", e)
                refresh_mutes(market)
                return True
            if (ui.hit(tap, no[0], no[1], bw, bh)
                    or not ui.hit(tap, x, y, w, h)):
                return True            # cancel, and a tap outside cancels too
        time.sleep_ms(50)
    return True


def _should_hand_over(market):
    """True when the OTHER market has opened and this one has not.

    The Tab5 sat on the India screen through the whole US session because
    nothing ever took it back to the chooser: a screen only returned on a
    header tap. The chooser picks by the clock, so handing control back is
    all that is needed -- and it waits for a settled minute so a flapping
    clock cannot bounce the screen back and forth."""
    global _switch_since
    if not (getattr(config, "HOME", {}) or {}).get("auto_switch", True):
        return False
    if home_manual_hold():
        _switch_since = None
        return False
    try:
        now = net.which_market(config)
    except Exception:
        return False
    if not now or now == market:
        _switch_since = None
        return False
    t = time.ticks_ms()
    if _switch_since is None:
        _switch_since = t
        return False
    if time.ticks_diff(t, _switch_since) < 60000:
        return False
    _switch_since = None
    try:
        from app import alog
        alog.event("market_switch", frm=market, to=now,
                   note="the other market opened")
    except Exception:
        pass
    return True


def home_manual_hold():
    """A market picked by hand sticks for a while, so the auto-switch does
    not immediately drag the screen back."""
    try:
        from app import home
        return home.manual_hold()
    except Exception:
        return False


def run(cfg=None, market="india"):
    """Renders one market. Fetching for BOTH markets happens in app.watch, so
    the watchdog keeps running whichever screen is in front."""
    global _last_sig_key, _MUTED
    cfg = cfg or config.INDIA
    refresh_mutes(market)
    if _MUTED:
        print("[alarm] muted on %s: %s" % (market, ", ".join(sorted(_MUTED))))
        try:
            from app import alog
            alog.event("muted", market=market, names=sorted(_MUTED),
                       note="excluded from the watchdog; still shown on screen")
        except Exception:
            pass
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
    last_full = time.ticks_ms()

    while True:
        M5.update()
        tap = touch.poll()
        if tap:
            ui.wake(_touch_seconds())         # any touch -> full brightness
            if watch.touched(tap):            # swallowed by the alarm banner
                forced = True
            elif ui.hit(tap, 0, 0, ui.W, 24 if small() else 58):
                return "home"             # header -> home
            elif ui.hit(tap, 0, ui.H - (18 if small() else 26),
                        ui.W, 18 if small() else 26):
                # the footer opens settings. The CoreS3 has no chooser, so
                # without this there is no way to reach them on that device.
                try:
                    from app import settings
                    settings.interactive()
                except Exception as e:
                    ui.splash("settings failed", ui.C["alert"], str(e)[:60])
                    time.sleep(2)
                refresh_mutes(market)
                forced = True
            else:
                hit = None
                for cx, cy, cw, ch, acc in _card_rects:
                    if ui.hit(tap, cx, cy, cw, ch):
                        hit = acc
                        break
                if hit is not None:
                    ask_mute(hit, market)
                else:
                    watch.tick(config, focus=market, force=market)
                forced = True

        # installs and resets if a new release is out; never returns then
        updater.maybe_check(config)

        if _should_hand_over(market):
            return "home"

        if watch.tick(config, focus=market):
            forced = True

        watch.sound(config)
        ui.tick_brightness(dimmed_now())

        d = watch.data(market)
        fails, err = watch.failure(market)
        sig = (str((d or {}).get("current_time_str", "")), fails,
               watch.banner_text())

        if time.ticks_diff(time.ticks_ms(), last_full) >= 300000:
            last_full = time.ticks_ms()      # slow full repaint, as insurance
            forced = True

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
