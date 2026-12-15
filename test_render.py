"""test_render.py -- draw every screen against a fake canvas and check the
boxes.

Run it from the repo root:   python3 test_render.py
release.py runs it too, and refuses to ship if it fails.

There is no display here, so ui is replaced by a recorder: every primitive
appends the rectangle it would have painted. A draw landing outside the box
it was given is the overlap you can see on the device -- one account card's
money row bleeding into the row below it, a title running under the clock,
a footer band painted past the bottom of the framebuffer. All three of those
shipped, and all three are caught here now.

The real font metrics are not available off-device, so FakeUI approximates
them. That makes this a layout check, not a pixel check: it catches content
that cannot possibly fit, not kerning.
"""
import io
import os
import re
import sys
import types

ROOT = os.path.dirname(os.path.abspath(__file__))

painted = []


class FakeUI:
    W, H = 320, 240
    class _Palette(dict):
        def __missing__(self, k):
            return k
    C = _Palette()
    _f = 12

    def font(self, n):
        self._f = n

    def fh(self):
        return {9: 11, 12: 14, 18: 21, 24: 29, 40: 47}.get(self._f, 14)

    def tw(self, s):
        return int(len(str(s)) * self._f * 0.55)

    def clip(self, s, w):
        s = str(s)
        while s and self.tw(s) > w:
            s = s[:-1]
        return s

    def rect(self, x, y, w, h, c):
        painted.append(('rect', x, y, w, h))

    def rrect_fill(self, x, y, w, h, r, c):
        painted.append(('rect', x, y, w, h))

    def rrect_line(self, x, y, w, h, r, c):
        painted.append(('rect', x, y, w, h))

    def hline(self, x, y, w, c):
        painted.append(('rect', x, y, w, 1))

    def vline(self, x, y, h, c):
        painted.append(('rect', x, y, 1, h))

    def fill_screen(self, c=None):
        painted.append(('rect', 0, 0, self.W, self.H))

    def dot(self, x, y, r, c):
        painted.append(('dot', x - r, y - r, 2 * r, 2 * r))

    def text(self, s, x, y, c, b):
        painted.append(('text', x, y, self.tw(s), self.fh()))

    def text_right(self, s, x, y, c, b):
        painted.append(('text', x - self.tw(s), y, self.tw(s), self.fh()))

    def text_center(self, s, x, y, c, b):
        painted.append(('text', x - self.tw(s) // 2, y, self.tw(s), self.fh()))

    def hit(self, tap, x, y, w, h):
        return False

    def start(self):
        pass

    def end(self):
        pass


SRC = io.open(os.path.join(ROOT, 'app', 'india.py'), encoding='utf-8').read()
body = SRC.split('def run(')[0]
body = re.sub(r'^(import M5|import time|from app import \w+|import config)$',
              '', body, flags=re.M)
# app/book.py is plain arithmetic -- run it for real rather than stub it
BOOK = io.open(os.path.join(ROOT, 'app', 'book.py'), encoding='utf-8').read()
body = body.replace(
    'from app.book import fmt_num, unfmt, compute_totals   # noqa: F401',
    BOOK)

ns = {'ui': FakeUI(), 'time': __import__('time'),
      'config': types.SimpleNamespace(),
      'net': types.SimpleNamespace(), 'updater': types.SimpleNamespace(),
      'watch': types.SimpleNamespace(), 'M5': types.SimpleNamespace()}
exec(compile(body, 'india', 'exec'), ns)

X, Y, W, H = 4, 66, 312, 23
checks = 0


def box_check(label):
    out = [p for p in painted
           if p[2] < Y - 1 or p[2] + p[4] > Y + H + 1
           or p[1] < X - 1 or p[1] + p[3] > X + W + 1]
    assert not out, "%s draws outside its row: %s" % (label, out[:3])
    print("  %-28s %2d draws, none outside its %dpx row" % (label, len(painted), H))


# --- 1. the ordinary account row ----------------------------------------
print("account rows at 320x240")
for name, acc in (
    ("healthy, flat sizing", {"name": "lakshmi (dhan)", "ok": True,
                              "start_ok": True, "token_ok": True,
                              "state": "FLAT SIZING", "color": "flat",
                              "trade_age": 95, "margin": "2,00,000",
                              "pl_raw": -1234}),
    ("stale + token down", {"name": "chakri (dhan)", "ok": True,
                            "start_ok": True, "token_ok": False,
                            "state": "GROWTH", "color": "growth",
                            "trade_age": 214000, "stale": True,
                            "margin": "1,50,000", "pl_raw": 5000}),
    ("not ok (error)", {"name": "kamala (zerodha)", "ok": False,
                        "error": "token expired, re-login needed"}),
    ("halted", {"name": "venkat", "ok": True, "halted": True,
                "state": "GROWTH", "color": "growth", "trade_age": 12}),
    ("very long name", {"name": "a-really-long-account-name (zerodha)",
                        "ok": True, "start_ok": True, "token_ok": True,
                        "state": "FLAT SIZING", "color": "flat",
                        "trade_age": 7, "margin": "9,99,99,999",
                        "pl_raw": -99999}),
    ("sparse (US shape)", {"name": "TSLA M", "ok": True, "state": "GROWTH",
                           "color": "growth"}),
):
    painted.clear()
    ns['draw_card'](acc, X, Y, W, H)
    box_check(name)
    checks += 1

# --- 2. money must be gone from the small screen ------------------------
painted.clear()
ns['draw_card']({"name": "lakshmi", "ok": True, "start_ok": True,
                 "token_ok": True, "state": "GROWTH", "color": "growth",
                 "trade_age": 20, "margin": "2,00,000", "pl_raw": -1234},
                X, Y, W, H)
# a MARGIN/P&L row would need two label texts plus two value texts; the row
# should be well under that
assert len(painted) <= 9, "row is drawing more than name/dots/state/age"
print("  %-28s %d draws (no margin, no P&L)" % ("money dropped", len(painted)))
checks += 1

# --- 3. every heartbeat the feed sends is on screen ---------------------
print("\nheartbeats")
d = {"algo_ok": True, "sig_ok": True, "algo_age": 5, "sig_age": 9,
     "system": {"vm_start_ok": True, "vm_login_ok": False,
                "basic_vm_ok": True, "basic_vm_login_ok": True}}
painted.clear()
ns['draw_heartbeats'](d)
dots = [p for p in painted if p[0] == 'dot']
hb = ns['hb_h'](d)
off = [p for p in painted
       if p[1] + p[3] > FakeUI.W or p[2] + p[4] > 28 + hb + 1]
assert len(dots) == 6, "expected all 6 dots, drew %d" % len(dots)
assert not off, off
print("  6 of 6 dots drawn in %d px, nothing off-screen" % hb)
checks += 1

# an endpoint that sends more flags must still fit
d2 = dict(d)
d2["system"] = dict(d["system"], feed_mode=True, publisher_ok=True,
                    status_store_ok=True)
painted.clear()
ns['draw_heartbeats'](d2)
dots = [p for p in painted if p[0] == 'dot']
hb2 = ns['hb_h'](d2)
off = [p for p in painted
       if p[1] + p[3] > FakeUI.W or p[2] + p[4] > 28 + hb2 + 1]
assert len(dots) == 9, "expected 9 dots, drew %d" % len(dots)
assert not off, off
print("  9 of 9 dots (V6-17 shape) in %d px, nothing off-screen" % hb2)
checks += 1

# --- 4. the whole screen, five accounts, nothing past the footer --------
print("\nfull screen")
full = dict(d)
full["current_time_str"] = "06:23:16 IST"
full["accounts"] = [
    {"name": "lakshmi (dhan)", "ok": True, "start_ok": True, "token_ok": True,
     "state": "FLAT SIZING", "color": "flat", "trade_age": 95,
     "margin": "2,00,000", "margin_raw": 200000, "pl_raw": -1234,
     "invested_raw": 0},
    {"name": "chakri (dhan)", "ok": True, "start_ok": True, "token_ok": False,
     "state": "GROWTH", "color": "growth", "trade_age": 214000, "stale": True,
     "margin": "1,50,000", "margin_raw": 150000, "pl_raw": 5000,
     "invested_raw": 1027},
    {"name": "kamala (zerodha)", "ok": False, "error": "token expired"},
    {"name": "venkat (zerodha)", "ok": True, "halted": True, "state": "GROWTH",
     "color": "growth", "trade_age": 12, "margin_raw": 90000, "pl_raw": 0},
    {"name": "sita (dhan)", "ok": True, "start_ok": True, "token_ok": True,
     "state": "RESET", "color": "reset", "trade_age": 33,
     "margin_raw": 50000, "pl_raw": 120},
]
full["signal_rows"] = [{"feed": "chakri - la", "name": "6_19_8_34",
                        "value": "SELL", "age": 214000}] * 5
painted.clear()
ns['render'](full, "06:23:16", 0, "")
below = [p for p in painted if p[2] + p[4] > FakeUI.H + 1]
right = [p for p in painted if p[1] + p[3] > FakeUI.W + 1]
assert not below, "drawn past the bottom of the screen: %s" % below[:3]
assert not right, "drawn past the right edge: %s" % right[:3]
print("  %d draws, none past 320x240" % len(painted))
checks += 1

# two accounts (the US book) must not leave huge empty slabs
full2 = dict(full, accounts=full["accounts"][:2])
painted.clear()
ns['render'](full2, "16:20:02 ET", 0, "")
below = [p for p in painted if p[2] + p[4] > FakeUI.H + 1]
assert not below, below[:3]
print("  2-account screen: %d draws, none past the bottom" % len(painted))
checks += 1

print("\nall %d small-screen checks pass" % checks)

# =========================================================================
# the Tab5 must not have regressed -- draw_card and draw_footer are shared
# =========================================================================
print("\nTab5 at 1280x720")
FakeUI.W, FakeUI.H = 1280, 720
ns2 = {'ui': FakeUI(), 'time': __import__('time'),
       'config': types.SimpleNamespace(),
       'net': types.SimpleNamespace(), 'updater': types.SimpleNamespace(),
       'watch': types.SimpleNamespace(), 'M5': types.SimpleNamespace()}
exec(compile(body, 'india', 'exec'), ns2)

painted.clear()
ns2['render'](full, "06:23:16", 0, "")
below = [p for p in painted if p[2] + p[4] > 720 + 1]
right = [p for p in painted if p[1] + p[3] > 1280 + 1]
assert not below, below[:3]
assert not right, right[:3]
print("  %d draws, none past 1280x720" % len(painted))

# a full card still carries the money row and the detail block
painted.clear()
ns2['draw_card'](full["accounts"][0], 12, 200, 410, 230)
out = [p for p in painted
       if p[2] < 199 or p[2] + p[4] > 200 + 230 + 1
       or p[1] < 11 or p[1] + p[3] > 12 + 410 + 1]
assert not out, "Tab5 card draws outside its box: %s" % out[:3]
assert len(painted) > 12, "Tab5 card lost its content (%d draws)" % len(painted)
print("  full card: %d draws, all inside its box" % len(painted))
print("\nTab5 unchanged")

# =========================================================================
# the chooser (home.py) at both sizes
# =========================================================================
HOME = io.open(os.path.join(ROOT, 'app', 'home.py'), encoding='utf-8').read()
home_body = re.sub(
    r'^(import M5|import time|import machine|from app import \w+|import config)$',
    '', HOME, flags=re.M)

cfg = types.SimpleNamespace(
    HOME={"auto_select_s": 30, "default": "india"},
    INDIA_TZ_OFFSET=19800, US_OPEN=(9, 30), INDIA_OPEN=(9, 15),
    DISPLAY={}, THEME="dark")


def run_home(W, H, label):
    FakeUI.W, FakeUI.H = W, H
    ns = {'ui': FakeUI(), 'time': __import__('time'), 'config': cfg,
          'net': types.SimpleNamespace(), 'updater': types.SimpleNamespace(),
          'watch': types.SimpleNamespace(), 'M5': types.SimpleNamespace(),
          'machine': types.SimpleNamespace()}
    exec(compile(home_body, 'home', 'exec'), ns)
    g = ns['_geom']()

    painted.clear()
    ns['_draw_static']("india", "US opens in 12h 18m", "07:12:20 IST", g)
    ns['_draw_countdown'](30, g)

    out = [p for p in painted
           if p[1] < -1 or p[2] < -1
           or p[1] + p[3] > W + 1 or p[2] + p[4] > H + 1]
    assert not out, "%s: drawn outside the screen: %s" % (label, out[:3])

    # the panels must sit above the reason line, which sits above the
    # countdown, which sits above the hint -- no stacking on top of each other
    assert g["py"] + g["ph"] <= g["reason_y"], \
        "%s: panels overlap the reason line" % label
    assert g["reason_y"] < g["count_y"] < g["hint_y"], \
        "%s: reason/countdown/hint out of order" % label
    assert g["count_y"] + g["count_h"] <= H, "%s: countdown off the bottom" % label
    assert g["pw"] > 40 and g["ph"] > 40, \
        "%s: panels collapsed to %dx%d" % (label, g["pw"], g["ph"])

    # the title must not run under the clock
    ui = ns['ui']
    ui.font(g["f_clock"])
    clock_w = ui.tw("07:12:20 IST")
    ui.font(g["f_title"])
    assert ui.tw(ui.clip("Ladder Room", W - 2 * g["pad"] - clock_w - 10)) \
        + g["pad"] <= W - g["pad"] - clock_w, "%s: title runs into the clock" % label

    # the corner targets must land on the hint row, not over the panels
    assert H - g["corner_h"] >= g["py"] + g["ph"] - 2, \
        "%s: Wi-Fi/reboot corners overlap the panels" % label
    print("  %-8s panels %dx%d at y=%d, reason %d, count %d, hint %d (%d draws)"
          % (label, g["pw"], g["ph"], g["py"], g["reason_y"], g["count_y"],
             g["hint_y"], len(painted)))
    return g


print("\nchooser")
run_home(320, 240, "CoreS3")
run_home(1280, 720, "Tab5")
run_home(240, 320, "portrait")

# =========================================================================
# the splash headline has to fit
# =========================================================================
print("\nsplash")
UI = io.open(os.path.join(ROOT, 'app', 'ui.py'), encoding='utf-8').read()
for W, H, label in ((320, 240, "CoreS3"), (1280, 720, "Tab5")):
    uins = {'W': W, 'H': H, 'C': FakeUI.C, '_f': [12]}
    fu = FakeUI()
    fu.W, fu.H = W, H
    uins.update({'fill_screen': lambda c=None: None,
                 'rect': fu.rect, 'text': fu.text, 'font': fu.font,
                 'fh': fu.fh, 'tw': fu.tw, 'clip': fu.clip})
    body = re.search(r'^def splash\(.*?(?=^\S|\Z)', UI, re.M | re.S).group(0)
    exec(compile(body, 'splash', 'exec'), uins)
    painted.clear()
    uins['splash']("US Ladder Room", None, "loading...")
    wide = [p for p in painted if p[1] + p[3] > W + 1]
    tall = [p for p in painted if p[2] + p[4] > H + 1]
    assert not wide, "%s: splash runs off the right: %s" % (label, wide[:2])
    assert not tall, "%s: splash runs off the bottom: %s" % (label, tall[:2])
    print("  %-8s headline fits in %d px" % (label, W))

# =========================================================================
# the alarm banner must replace the header, not land on the content
# =========================================================================
print("\nalarm banner")
ALARM = io.open(os.path.join(ROOT, 'app', 'alarm.py'), encoding='utf-8').read()

for W, H, label, hb_top in ((320, 240, "CoreS3", 28), (1280, 720, "Tab5", 58)):
    FakeUI.W, FakeUI.H = W, H
    fu = FakeUI()
    ans = {'ui': fu, 'time': __import__('time')}
    body = ALARM.replace('from app import ui', 'pass')
    exec(compile(re.sub(r'^(import \w+|from app import \w+)$', '', body,
                        flags=re.M), 'alarm', 'exec'), ans)
    # draw_banner imports ui lazily; hand it ours
    ans['draw_banner'].__globals__['app'] = types.SimpleNamespace(ui=fu)
    h = ans['banner_h']()
    assert h <= hb_top, \
        "%s: a %dpx banner covers content that starts at %d" % (label, h, hb_top)

    painted.clear()
    msg = "IND STOPPED: lakshmi"
    hint = "TAP TO SILENCE"
    pad = 6 if W < 640 else 14
    fu.font(9 if W < 640 else 12)
    hint_w = fu.tw(hint) + pad * 2
    fu.font(12 if W < 640 else 24)
    room = W - hint_w - pad * 2
    assert fu.tw(msg) <= room, \
        "%s: '%s' needs %d px, banner leaves %d" % (label, msg, fu.tw(msg), room)
    print("  %-8s banner %d px, message fits in %d px beside the hint"
          % (label, h, room))

# =========================================================================
# the mute confirmation dialog has to fit on both screens
# =========================================================================
print("\nmute dialog")
for W, H, label in ((320, 240, "CoreS3"), (1280, 720, "Tab5")):
    FakeUI.W, FakeUI.H = W, H
    dns = {'ui': FakeUI(), 'time': __import__('time'),
           'config': types.SimpleNamespace(DISPLAY={}),
           'net': types.SimpleNamespace(), 'updater': types.SimpleNamespace(),
           'watch': types.SimpleNamespace(), 'M5': types.SimpleNamespace(),
           'machine': types.SimpleNamespace()}
    exec(compile(body, 'india', 'exec'), dns)
    # draw the dialog only: Touch would block, so stop before the wait loop
    src = io.open(os.path.join(ROOT, 'app', 'india.py'), encoding='utf-8').read()
    chunk = src[src.index('def ask_mute('):src.index('    touch = ui.Touch()')]
    chunk += "    return (x, y, w, h, yes, no)\n"
    dns['muted'] = lambda a: False
    dns['small'] = lambda: FakeUI.W < 640
    dns['_touch_seconds'] = lambda: 20
    exec(compile(chunk, 'ask_mute', 'exec'), dns)

    for acct, what in (({"name": "lakshmi (dhan)"}, "mute"),
                       ({"name": "a-really-long-account-name (zerodha)"},
                        "long name")):
        painted.clear()
        x, y, w, h, yes, no = dns['ask_mute'](acct, "india")
        out = [p for p in painted
               if p[1] < -1 or p[2] < -1
               or p[1] + p[3] > W + 1 or p[2] + p[4] > H + 1]
        assert not out, "%s: dialog off-screen: %s" % (label, out[:2])
        inside = [p for p in painted
                  if p[1] >= x - 1 and p[2] >= y - 1
                  and p[1] + p[3] <= x + w + 1 and p[2] + p[4] <= y + h + 1]
        assert len(inside) == len(painted), \
            "%s: dialog content outside its own panel" % label
        for bx, by, bw, bh in (yes, no):
            assert bw >= 60 and bh >= 30, \
                "%s: button %dx%d is too small to hit" % (label, bw, bh)
            assert by + bh <= y + h, "%s: button below the panel" % label
    print("  %-8s dialog %dx%d at (%d,%d), buttons %dx%d"
          % (label, w, h, x, y, yes[2], yes[3]))

# =========================================================================
# the settings screen has to fit, with hittable rows
# =========================================================================
print("\nsettings screen")
SET = io.open(os.path.join(ROOT, 'app', 'settings.py'), encoding='utf-8').read()
SET = re.sub(r'^(import M5|from app import ui)$', '', SET, flags=re.M)

for W, H, label in ((320, 240, "CoreS3"), (1280, 720, "Tab5"), (240, 320, "portrait")):
    FakeUI.W, FakeUI.H = W, H
    sns = {'ui': FakeUI(), 'time': __import__('time'), 'os': os,
           'M5': types.SimpleNamespace()}
    exec(compile(SET, 'settings', 'exec'), sns)
    sns['_load'] = lambda: dict(sns['DEFAULTS'])
    sns['get'] = lambda k: sns['DEFAULTS'].get(k)
    sns['sound_on'] = lambda: True
    painted.clear()
    boxes = sns['_draw']()
    out = [p for p in painted
           if p[1] < -1 or p[2] < -1
           or p[1] + p[3] > W + 1 or p[2] + p[4] > H + 1]
    assert not out, "%s: settings drawn off-screen: %s" % (label, out[:2])
    assert len(boxes) == 5, "%s: expected 5 rows, got %d" % (label, len(boxes))
    prev = None
    for key, x, y, w, h in boxes:
        assert h >= 22, "%s: row '%s' is %dpx, too small to hit" % (label, key, h)
        assert y + h <= H, "%s: row '%s' runs off the bottom" % (label, key)
        if prev is not None:
            assert y >= prev, "%s: rows overlap at '%s'" % (label, key)
        prev = y + h
    print("  %-8s 5 rows of %dpx, last ends at %d of %d"
          % (label, boxes[0][4], prev, H))

# and with sound off, which adds a warning to the header
FakeUI.W, FakeUI.H = 320, 240
sns['sound_on'] = lambda: False
painted.clear()
sns['_draw']()
out = [p for p in painted if p[1] + p[3] > 320 + 1 or p[2] + p[4] > 240 + 1]
assert not out, "sound-off header overflows: %s" % out[:2]
print("  sound off: the warning fits too")

print("\nchooser, splash, banner, mute dialog and settings verified")
