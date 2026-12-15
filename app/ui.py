# =============================================================================
# app/ui.py  --  shared drawing layer
#
# Every M5GFX call on this device goes through here. Firmware builds differ in
# what they bind (UIFlow2 v2.5.5 on Tab5 has no drawFastHLine, for one), so a
# missing primitive degrades one element instead of killing the render loop.
#
# Call ui.boot() once, then ui.* from anywhere.
# =============================================================================

import M5
import time

try:
    from M5 import Widgets
except ImportError:
    Widgets = None

W = 1280
H = 720
C = {}

FONT_H = {9: 11, 12: 14, 18: 22, 24: 29, 40: 48, 56: 67, 72: 86}
_font_size = 18
_FONTS = None
_font_cache = {}

THEME_DARK = {
    "bg": 0x0D1321, "panel": 0x151D2F, "panel2": 0x111827, "line": 0x24304A,
    "text": 0xE8EEF8, "muted": 0x93A2BD, "faint": 0x5F6F8E,
    "growth": 0x31C39B, "deesc": 0xE3A93D, "virtual": 0x9C82EC, "reset": 0x6B7FA3,
    "buy": 0x31C39B, "sell": 0xE25555, "alert": 0xE25555, "ok": 0x31C39B,
    "spine": 0xE88A2D,
}

THEME_LIGHT = {
    "bg": 0xF2F4F8, "panel": 0xFFFFFF, "panel2": 0xE9EDF4, "line": 0xC9D3E2,
    "text": 0x17233A, "muted": 0x44567A, "faint": 0x7A8AA6,
    "growth": 0x0E8F6F, "deesc": 0xA96F0A, "virtual": 0x6A4FD8, "reset": 0x5A6E93,
    "buy": 0x0E8F6F, "sell": 0xC43B3B, "alert": 0xC43B3B, "ok": 0x0E8F6F,
    "spine": 0xE88A2D,
}


def boot(theme="dark"):
    global W, H, C
    C.clear()
    C.update(THEME_LIGHT if theme == "light" else THEME_DARK)
    try:
        W = M5.Lcd.width()
        H = M5.Lcd.height()
    except Exception:
        W, H = 1280, 720
    return W, H


def probe():
    wanted = ("fillRect", "drawRect", "fillRoundRect", "drawRoundRect",
              "fillCircle", "drawLine", "drawFastHLine", "drawString",
              "setTextColor", "setFont", "textWidth", "fillScreen",
              "startWrite", "endWrite", "setBrightness")
    miss = [n for n in wanted if not hasattr(M5.Lcd, n)]
    print("[lcd] %dx%d" % (W, H))
    print("[lcd] MISSING:", ",".join(miss) if miss else "(none)")
    # the speaker is probed here too, so a device that cannot make a sound
    # says so in the boot log instead of just never alarming
    speaker_init()
    return miss


# --- fonts -------------------------------------------------------------------
def _font_set():
    for obj in (M5.Lcd, Widgets):
        if obj is None:
            continue
        f = getattr(obj, "FONTS", None)
        if f is not None:
            return f
    return None


def resolve_font(size):
    global _FONTS
    if size in _font_cache:
        return _font_cache[size]
    if _FONTS is None:
        _FONTS = _font_set()
    f = None
    if _FONTS is not None:
        for cand in (size, 24, 18, 12, 40, 9, 56, 72):
            name = "DejaVu%d" % cand
            if hasattr(_FONTS, name):
                f = getattr(_FONTS, name)
                break
        if f is None:
            for name in dir(_FONTS):
                if name.startswith("DejaVu"):
                    f = getattr(_FONTS, name)
                    break
    _font_cache[size] = f
    return f


def font(size):
    global _font_size
    _font_size = size
    f = resolve_font(size)
    if f is None:
        return
    try:
        M5.Lcd.setFont(f)
    except Exception:
        pass


def fh():
    return FONT_H.get(_font_size, 22)


def tw(s):
    try:
        return M5.Lcd.textWidth(str(s))
    except Exception:
        return int(len(str(s)) * _font_size * 0.55)


# --- primitives --------------------------------------------------------------
def rect(x, y, w, h, col):
    if w <= 0 or h <= 0:
        return
    try:
        M5.Lcd.fillRect(int(x), int(y), int(w), int(h), col)
    except Exception:
        pass


def hline(x, y, w, col):
    rect(x, y, w, 1, col)


def vline(x, y, h, col):
    rect(x, y, 1, h, col)


def fill_screen(col):
    try:
        M5.Lcd.fillScreen(col)
    except Exception:
        try:
            if Widgets:
                Widgets.fillScreen(col)
            else:
                rect(0, 0, W, H, col)
        except Exception:
            rect(0, 0, W, H, col)


def rrect_fill(x, y, w, h, r, col):
    try:
        M5.Lcd.fillRoundRect(int(x), int(y), int(w), int(h), int(r), col)
    except Exception:
        rect(x, y, w, h, col)


def rrect_line(x, y, w, h, r, col):
    try:
        M5.Lcd.drawRoundRect(int(x), int(y), int(w), int(h), int(r), col)
    except Exception:
        try:
            M5.Lcd.drawRect(int(x), int(y), int(w), int(h), col)
        except Exception:
            pass


def dot(cx, cy, r, col):
    try:
        M5.Lcd.fillCircle(int(cx), int(cy), int(r), col)
    except Exception:
        rect(cx - r, cy - r, 2 * r, 2 * r, col)


def text(s, x, y, fg, bg):
    try:
        M5.Lcd.setTextColor(fg, bg)
    except Exception:
        try:
            M5.Lcd.setTextColor(fg)
        except Exception:
            pass
    try:
        M5.Lcd.drawString(str(s), int(x), int(y))
    except Exception:
        pass


def text_right(s, x_right, y, fg, bg):
    text(s, int(x_right) - tw(s), y, fg, bg)


def text_center(s, cx, y, fg, bg):
    text(s, int(cx) - tw(s) // 2, y, fg, bg)


def clip(s, max_px):
    s = str(s)
    if tw(s) <= max_px:
        return s
    while len(s) > 1 and tw(s + "..") > max_px:
        s = s[:-1]
    return s + ".."


def start():
    try:
        M5.Lcd.startWrite()
    except Exception:
        pass


def end():
    try:
        M5.Lcd.endWrite()
    except Exception:
        pass


# --- backlight ---------------------------------------------------------------
#
# Three levels: the resting one, a dimmed one for quiet hours, and full while
# someone is actually looking. A touch, or an alarm, lifts it to full for a
# while and then it settles back.
_rest = 130
_dim = 60
_boost = 255
_boost_until = 0
_applied = None


_setter = None


def _find_setter():
    """Which call actually moves the backlight.

    The working code for these devices uses Widgets.setBrightness, not
    M5.Lcd.setBrightness. Calling only the Lcd one inside a try/except means a
    board that does not bind it silently ignores every brightness change --
    which looks exactly like a screen stuck too dim."""
    cands = []
    if Widgets is not None:
        cands.append(("Widgets.setBrightness", getattr(Widgets, "setBrightness", None)))
    cands.append(("Lcd.setBrightness", getattr(M5.Lcd, "setBrightness", None)))
    for name in ("Display", "Lcd"):
        obj = getattr(M5, name, None)
        if obj is not None:
            cands.append(("M5.%s.setBrightness" % name,
                          getattr(obj, "setBrightness", None)))
    for label, fn in cands:
        if fn is None:
            continue
        try:
            fn(128)
            print("[lcd] brightness via", label)
            return fn
        except Exception:
            continue
    print("[lcd] NO brightness control found")
    return False


def brightness(v):
    """Set the panel. Prefer level()/wake() so the boost is tracked."""
    global _applied, _setter
    v = max(0, min(255, int(v)))
    if v == _applied:
        return
    if _setter is None:
        _setter = _find_setter()
    if not _setter:
        return
    _applied = v
    try:
        _setter(v)
    except Exception:
        pass


def set_levels(rest=None, dim=None, boost=None):
    global _rest, _dim, _boost
    if rest is not None:
        _rest = max(1, min(255, int(rest)))
    if dim is not None:
        _dim = max(1, min(255, int(dim)))
    if boost is not None:
        _boost = max(1, min(255, int(boost)))


def levels():
    return _rest, _dim, _boost


def wake(seconds=20):
    """Full brightness for a while -- a touch, or an alarm."""
    global _boost_until
    _boost_until = time.ticks_add(time.ticks_ms(), int(seconds) * 1000)
    brightness(_boost)


def level(dimmed=False):
    """Settle to the resting or dimmed level, unless a boost is running."""
    if _boost_until and time.ticks_diff(_boost_until, time.ticks_ms()) > 0:
        return
    brightness(_dim if dimmed else _rest)


def tick_brightness(dimmed=False):
    """Call once a loop: drops back when the boost expires."""
    global _boost_until
    if _boost_until and time.ticks_diff(_boost_until, time.ticks_ms()) <= 0:
        _boost_until = 0
        brightness(_dim if dimmed else _rest)


# --- sound -------------------------------------------------------------------
# A bare try/except round the speaker is the same mistake that hid the
# brightness setter for days: if M5.Speaker is not usable on this board the
# alarm goes silent and nothing anywhere says so. The Tab5 and the CoreS3
# reach their speakers differently, so the working path is probed once and
# reported.
_spk_state = None       # None = not probed, False = no speaker, else a note
_spk_note = ""
_spk_vol = None


def speaker_note():
    """What the speaker probe found, for the footer and the boot log."""
    if _spk_state is None:
        return ""
    return "" if _spk_state else ("no sound: " + _spk_note)


def speaker_init(verbose=True):
    """Find a usable speaker and remember how to drive it."""
    global _spk_state, _spk_note
    if _spk_state is not None:
        return _spk_state

    spk = getattr(M5, "Speaker", None)
    if spk is None:
        _spk_state, _spk_note = False, "M5.Speaker missing"
        if verbose:
            print("[spk] MISSING: M5.Speaker is not bound on this firmware")
        return False

    steps = []

    # Tab5 runs mic and speaker over one I2S bus through the ES8388. If the
    # mic is open, begin() on the speaker fails -- which is exactly the shape
    # of "the small device beeps and the big one does not".
    mic_end = getattr(getattr(M5, "Mic", None), "end", None)
    if mic_end:
        try:
            mic_end()
            steps.append("Mic.end")
        except Exception as e:
            steps.append("Mic.end failed (%s)" % e)

    begin = getattr(spk, "begin", None)
    if begin:
        try:
            begin()
            steps.append("begin")
        except Exception as e:
            steps.append("begin failed (%s)" % e)

    # the Tab5 routes the speaker through a power amplifier that has to be
    # switched on; the CoreS3 buzzer does not care either way
    pa = getattr(spk, "setPA", None)
    if pa:
        try:
            pa(True)
            steps.append("setPA")
        except Exception as e:
            steps.append("setPA failed (%s)" % e)

    for name, arg in (("setAllChannelVolume", 255), ("setVolume", 255)):
        fn = getattr(spk, name, None)
        if fn:
            try:
                fn(arg)
                steps.append(name)
            except Exception as e:
                steps.append("%s failed (%s)" % (name, e))

    tone = getattr(spk, "tone", None)
    if tone is None:
        _spk_state, _spk_note = False, "M5.Speaker has no tone()"
        if verbose:
            print("[spk] MISSING: tone(); have:",
                  ",".join(sorted(d for d in dir(spk)
                                  if not d.startswith("_"))))
        return False

    try:
        tone(2000, 40)
        steps.append("tone")
    except Exception as e:
        _spk_state, _spk_note = False, "tone() raised %s" % e
        if verbose:
            print("[spk] tone() raised:", e)
        return False

    _spk_state, _spk_note = True, " -> ".join(steps)
    if verbose:
        print("[spk] ready via", _spk_note)
    return True


def beep(freq=2000, ms=90, vol=60):
    """Play one tone and wait for it to finish.

    tone() returns immediately, so the old code fired three of them back to
    back and each one cut the last off after 80 ms. A piezo buzzer turns an
    80 ms pulse into a sharp click you hear across a room; the Tab5's
    speaker turns it into a tick you do not notice at all. That -- not a
    missing speaker -- is why the small device alarmed and the big one
    seemed silent.

    The wait is bounded and the tone is stopped explicitly, so a build whose
    tone() ignores its duration cannot leave the speaker running."""
    global _spk_vol
    # the master switch, read per beep so turning it off is immediate
    try:
        from app import settings
        if not settings.sound_on():
            return False
        vol = int(vol * settings.volume_scale())
        if vol <= 0:
            return False
    except Exception:
        pass            # unreadable settings must never silence the alarm
    if _spk_state is None:
        speaker_init()
    if not _spk_state:
        return False
    spk = M5.Speaker
    try:
        if vol != _spk_vol:
            _spk_vol = vol
            for name, arg in (("setAllChannelVolume", vol),
                              ("setVolume", vol)):
                fn = getattr(spk, name, None)
                if fn:
                    try:
                        fn(arg)
                    except Exception:
                        pass
        spk.tone(freq, ms)

        playing = getattr(spk, "isPlaying", None)
        t0 = time.ticks_ms()
        limit = ms + 60
        while time.ticks_diff(time.ticks_ms(), t0) < limit:
            if playing is not None:
                try:
                    if not playing():
                        break
                except Exception:
                    playing = None
            time.sleep_ms(5)

        stop = getattr(spk, "stop", None)
        if stop:
            try:
                stop()
            except Exception:
                pass
        return True
    except Exception as e:
        print("[spk] beep failed:", e)
        return False


def play(seq, vol=255):
    """A sequence of (freq, ms) with a real gap between them."""
    for i, (freq, ms) in enumerate(seq):
        if i:
            time.sleep_ms(70)
        if not beep(freq, ms, vol):
            return False
    return True


# --- touch -------------------------------------------------------------------
class Touch:
    """Edge-detected taps. Call poll() once per loop; tap() returns (x,y) once
    per press, then None until the finger lifts and presses again."""

    def __init__(self):
        self.down = False
        self._tap = None

    def poll(self):
        self._tap = None
        try:
            n = M5.Touch.getCount()
        except Exception:
            n = 0
        if n > 0 and not self.down:
            self.down = True
            try:
                self._tap = (M5.Touch.getX(), M5.Touch.getY())
            except Exception:
                self._tap = (0, 0)
        elif n == 0:
            self.down = False
        return self._tap

    def tap(self):
        return self._tap


def hit(tap, x, y, w, h):
    if not tap:
        return False
    return x <= tap[0] <= x + w and y <= tap[1] <= y + h


def splash(msg, col=None, sub=None):
    """Boot / error splash, sized to the screen.

    The headline was font 40 at a fixed x=24, so "US Ladder Room" ran off
    the right of a 320 px panel and read "US Ladder Roo"."""
    sm = W < 640
    pad = 10 if sm else 24
    avail = W - 2 * pad
    fill_screen(C.get("bg", 0x000000))
    rect(0, 0, W, 3 if sm else 6, C.get("spine", 0xE88A2D))

    # step down through the sizes until the headline actually fits
    chosen = 40
    for size in ((24, 18, 12, 9) if sm else (40, 24, 18)):
        font(size)
        chosen = size
        if tw(msg) <= avail:
            break
    font(chosen)
    head_h = fh()
    y = (H // 3) if sm else 70
    text(clip(msg, avail), pad, y, col or C.get("text", 0xFFFFFF),
         C.get("bg", 0))
    if sub:
        font(12 if sm else 24)
        text(clip(sub, avail), pad, y + head_h + (6 if sm else 36),
             C.get("muted", 0x888888), C.get("bg", 0))
