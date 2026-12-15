# =============================================================================
# app/alarm.py  --  watchdog for both books
#
# One engine, two rule sets. Specs:
#   claude/tab5-india-alarm-spec-14-dec-2026.md
#   claude/tab5-us-alarm-spec-14-dec-2026.md
#
# Purpose: sound when the trading scripts are not running, so a failed morning
# is noticed in minutes rather than the next day.
#
# The evaluation half of this file imports nothing from M5 and holds no state,
# so it can be unit-tested off the device. Sound and banner are at the bottom
# and import ui lazily.
# =============================================================================

import time

# -----------------------------------------------------------------------------
# defaults -- config.py overrides any key it names, and may omit the lot
# -----------------------------------------------------------------------------
DEFAULTS_IND = {
    "enabled": True,
    "start": "09:17:00",
    "end": "15:10:00",
    "signals_start": "09:17:00",
    "signals_end": "15:15:00",
    "halt_start": "09:15:00",
    "halt_end": "15:30:00",
    "login_warn_from": "09:13:00",
    "login_warn_to": "09:17:00",
    "nolink_from": "09:10",
    "nolink_to": "15:15",
    "stale_polls": 4,
    "feed_polls": 6,
    "sig_max_age": 300,
    "nolink_seconds": 180,
    "repeat_after_touch_min": 10,
    "volume": 100,
    "tone": "ind",
    "quiet": [],
    "tz_offset": 19800,
    # raise NOLINK while this market is closed? The link being
    # down at 03:00 is worth a log line, not a siren -- there is
    # nothing to do about it until the open, and an alarm that
    # cries wolf out of hours stops being believed.
    "nolink_when_closed": False,
    # accounts the watchdog ignores entirely, by name. They still
    # appear on screen with all their data -- this only stops them
    # raising alarms. For a script deliberately switched off.
    "mute_accounts": [],
}

DEFAULTS_US = {
    # "auto" = on as soon as the endpoint can tell us about holidays, i.e. the
    # moment dashboard V6-17 is deployed. config.py is not shipped over the
    # air, so anything needing a hand edit there would need a cable.
    "enabled": "auto",
    # 09:37, not 09:33: the F script writes its first status at about
    # 09:35:05, so a window from 09:33 reports NOT STARTED: lakshmi on every
    # market morning. Caught by the US thread against this file's evaluate().
    "start": "09:37:00",
    "end": "15:45:00",
    "signals_start": "09:40:00",
    "signals_end": "15:50:00",
    "halt_start": None,          # no halted field on the US feed
    "halt_end": None,
    "login_warn_from": None,     # Alpaca keys do not expire daily
    "login_warn_to": None,
    "nolink_from": "09:25",
    "nolink_to": "15:50",
    "stale_polls": 4,
    "feed_polls": 6,
    "sig_max_age": 420,          # 5-minute bars, not India's per-second writes
    "nolink_seconds": 180,
    "repeat_after_touch_min": 10,
    "volume": 100,
    "tone": "us",
    "quiet": [],
    "tz_offset": None,           # None = work it out from DST
    "holidays": [],              # only used when the feed sends no holiday
    "feed_bad": ("IEX_FALLBACK", "ERROR"),
    # raise NOLINK while this market is closed? The link being
    # down at 03:00 is worth a log line, not a siren -- there is
    # nothing to do about it until the open, and an alarm that
    # cries wolf out of hours stops being believed.
    "nolink_when_closed": False,
    # accounts the watchdog ignores entirely, by name. They still
    # appear on screen with all their data -- this only stops them
    # raising alarms. For a script deliberately switched off.
    "mute_accounts": [],
}

LEVELS = {
    "START": "ALARM", "STOPPED": "ALARM", "SIGNALS": "ALARM",
    "HALT": "ALARM", "FEED": "ALARM", "NOLINK": "ALARM",
    "LOGIN": "WARN", "KEYS": "WARN", "FEEDMODE": "WARN",
    "MAINS": "ALARM", "BATTERY": "WARN",
}

PREFIX = {"india": "IND", "us": "US", "device": ""}


def cfg_for(market, config):
    base = dict(DEFAULTS_IND if market == "india" else DEFAULTS_US)
    name = "ALARM_IND" if market == "india" else "ALARM_US"
    user = getattr(config, name, None)
    if isinstance(user, dict):
        base.update(user)
    # the device clock is the only clock available when the dashboard is
    # unreachable, which is exactly when NOLINK has to decide whether this
    # market is in session
    try:
        from app import net
        base["tz_offset"] = (config.INDIA_TZ_OFFSET if market == "india"
                             else net.ny_offset(config))
    except Exception:
        base.setdefault("tz_offset", None)
    return base


# -----------------------------------------------------------------------------
# pure evaluation -- no device, no state
# -----------------------------------------------------------------------------
def _norm(name):
    return " ".join(str(name).lower().split())


def muted_names(cfg):
    """The configured mute list, normalised. Exposed so a screen can mark
    those accounts: a mute you cannot see is a mute you forget about."""
    return set(_norm(n) for n in (cfg.get("mute_accounts") or ()))


def is_muted(name, cfg):
    return _norm(name) in muted_names(cfg)


def effective_mutes(market, cfg):
    """Everything muted for this market: config.py plus the touchscreen."""
    out = muted_names(cfg)
    try:
        from app import mute
        out = out | set(_norm(n) for n in mute.names(market))
    except Exception:
        pass
    return out


def _hms(data):
    """HH:MM:SS from the server's clock, or None."""
    s = str((data or {}).get("current_time_str", ""))
    return s[11:19] if len(s) >= 19 else None


def _date(data):
    s = str((data or {}).get("current_time_str", ""))
    return s[:10] if len(s) >= 10 else None


def _within(hms, lo, hi):
    if not hms or not lo or not hi:
        return False
    return lo <= hms <= hi


def feed_knows_holidays(data):
    """True when the endpoint carries a usable holiday object."""
    h = (data or {}).get("holiday")
    return isinstance(h, dict) and "closed" in h


def is_enabled(cfg, capable):
    e = cfg.get("enabled", False)
    if e == "auto":
        return bool(capable)
    return bool(e)


def market_closed(data, cfg):
    """True when no rule may fire at all.

    India sends holiday.closed. The US feed does not, so until it does the
    device falls back to a hand-kept list in config. When the US endpoint
    gains the field this starts using it with no code change."""
    h = (data or {}).get("holiday")
    if isinstance(h, dict) and "closed" in h:
        return bool(h.get("closed"))
    d = _date(data)
    if d and d in (cfg.get("holidays") or []):
        return True
    return False


def session_close(data, cfg):
    """An early close shifts the end windows. Only the endpoint can tell us."""
    h = (data or {}).get("holiday")
    if isinstance(h, dict) and h.get("session_close"):
        return str(h["session_close"])
    return None


def _shifted(cfg, key, data):
    """End-window times move with an early close when session_close is sent."""
    base = cfg.get(key)
    sc = session_close(data, cfg)
    if not base or not sc or len(sc) < 5:
        return base
    try:
        normal = 16 * 60          # the US regular close, in minutes
        early = int(sc[:2]) * 60 + int(sc[3:5])
        delta = normal - early
        if delta <= 0:
            return base
        m = int(base[:2]) * 60 + int(base[3:5]) - delta
        if m < 0:
            m = 0
        return "%02d:%02d%s" % (m // 60, m % 60, base[5:])
    except Exception:
        return base


def _accounts(data):
    a = (data or {}).get("accounts")
    return a if isinstance(a, list) else []


def _is_account(a):
    """A whole-broker failure arrives as an entry with no start_ok/stale.
    Those belong to FEED only."""
    return isinstance(a, dict) and "start_ok" in a


def _on_holiday(a):
    return bool(str(a.get("holiday") or "").strip())


def evaluate(data, cfg):
    """Conditions true on THIS poll. Returns {code: [names]}.

    Pure: same input, same output, no clock, no device."""
    out = {}
    if not data or market_closed(data, cfg):
        return out

    hms = _hms(data)
    if not hms:
        return out

    end = _shifted(cfg, "end", data)
    sig_end = _shifted(cfg, "signals_end", data)
    halt_end = _shifted(cfg, "halt_end", data)

    in_main = _within(hms, cfg.get("start"), end)
    in_sig = _within(hms, cfg.get("signals_start"), sig_end)
    in_halt = _within(hms, cfg.get("halt_start"), halt_end)
    in_login = _within(hms, cfg.get("login_warn_from"), cfg.get("login_warn_to"))

    accounts = _accounts(data)
    muted = muted_names(cfg)

    # ---- per account
    for a in accounts:
        if not isinstance(a, dict):
            continue
        name = str(a.get("name", "?"))

        if _norm(name) in muted:
            continue          # deliberately switched off; still on screen

        # FEED covers anything that could not be built, account or whole broker
        if not a.get("ok", False):
            out.setdefault("FEED", []).append(name)
            continue

        if _on_holiday(a):
            continue                      # this script stopped for a holiday

        if in_halt and a.get("halted"):
            out.setdefault("HALT", []).append(name)

        if not _is_account(a):
            continue

        if in_main:
            if not a.get("start_ok", False):
                out.setdefault("START", []).append(name)
            elif a.get("stale", False):
                out.setdefault("STOPPED", []).append(name)

        if in_login and not a.get("token_ok", True):
            out.setdefault("LOGIN", []).append(name)
        if cfg.get("login_warn_from") is None and not a.get("token_ok", True):
            out.setdefault("KEYS", []).append(name)

    # ---- signals
    #
    # When the whole status store is unreadable the signal file is in it, so
    # sig_age goes null too. That is one fault, not two: report FEED and stay
    # quiet about the signals.
    store_down = any(not _is_account(a) for a in accounts
                     if isinstance(a, dict) and not a.get("ok", False))

    if in_sig and not store_down:
        age = data.get("sig_age")
        if age is None or age > cfg.get("sig_max_age", 300):
            out.setdefault("SIGNALS", []).append("age")
        for r in (data.get("signal_rows") or []):
            if isinstance(r, dict) and str(r.get("value")) == "ERR":
                out.setdefault("SIGNALS", []).append(str(r.get("name", "?")))

    # ---- the publisher's feed
    #
    # A silent fall-back to the single-exchange feed is what produced the
    # 29-30 Oct TSLA divergence: live -8.3k on a day the backtest made +5.5k.
    # Worth a chime when it happens rather than a weekly review.
    if in_sig and not store_down:
        mode = str(data.get("feed_mode") or "")
        if mode and mode in (cfg.get("feed_bad") or ()):
            out.setdefault("FEEDMODE", []).append(mode)
    return out


NEEDS_POLLS = {"STOPPED": "stale_polls", "SIGNALS": "stale_polls",
               "FEED": "feed_polls", "FEEDMODE": "stale_polls"}


# -----------------------------------------------------------------------------
# logging. alog is imported lazily and every call is swallowed: a log that can
# break the alarm is worse than no log.
# -----------------------------------------------------------------------------
def _log(kind, **fields):
    try:
        from app import alog
        alog.event(kind, **fields)
    except Exception:
        pass


def snapshot(data, cfg, extra=None):
    """Enough of the poll to answer "why did that fire" a day later.

    Deliberately more than is needed. A field that turns out to be useless
    costs a few bytes of flash; a missing one costs another night of waiting
    for the fault to happen again."""
    snap = {}
    try:
        d = data or {}
        snap["clock"] = d.get("current_time_str")
        snap["sig_age"] = d.get("sig_age")
        snap["sig_ok"] = d.get("sig_ok")
        snap["algo_age"] = d.get("algo_age")
        snap["algo_ok"] = d.get("algo_ok")
        snap["closed"] = bool(market_closed(d, cfg))
        hol = d.get("holiday")
        if isinstance(hol, dict):
            snap["holiday"] = {k: hol.get(k)
                               for k in ("closed", "name", "session_close")
                               if k in hol}
        sysd = d.get("system")
        if isinstance(sysd, dict):
            snap["system"] = {k: sysd.get(k) for k in sorted(sysd)}
        pub = d.get("publisher")
        if isinstance(pub, dict):
            snap["publisher"] = {k: pub.get(k) for k in ("alert", "mode", "age")
                                 if k in pub}
        accts = []
        for a in _accounts(d):
            if not isinstance(a, dict):
                continue
            row = {}
            for k in ("name", "ok", "state", "halted", "stale", "start_ok",
                      "token_ok", "trade_age", "virtual", "error", "holiday"):
                if k in a:
                    row[k] = a.get(k)
            fl = a.get("flags")
            if isinstance(fl, dict):
                for k in ("signal", "signal_age_min", "position_age_min",
                          "pending", "phantom"):
                    if k in fl:
                        row[k] = fl.get(k)
            accts.append(row)
        if accts:
            snap["accounts"] = accts
    except Exception as e:
        snap["snapshot_error"] = str(e)
    if extra:
        snap.update(extra)
    return snap


# -----------------------------------------------------------------------------
# stateful engine, one per market
# -----------------------------------------------------------------------------
class Watchdog:
    def __init__(self, market, cfg):
        self.market = market
        self.cfg = cfg
        self.counts = {}        # "CODE|name" -> consecutive polls true
        self.firing = {}        # code -> [names]
        self.silenced_ms = None
        self.announced = set()  # "CODE|name" already sounded for
        self.last_good_ms = None
        self.link_bad = False
        self.had_any = False
        self.capable = False     # has this endpoint ever sent a holiday object
        self.last_closed = False  # what the last readable poll said
        self.fired_at = {}        # "CODE|name" -> ticks when it first fired
        self._nolink_logged = False
        self.clock_hms = None     # tests inject a clock here

    # ---- called on every poll result
    def update(self, data, ok, now_ms):
        cfg = self.cfg
        if ok and feed_knows_holidays(data):
            self.capable = True      # sticky, so an outage does not switch us off

        if not is_enabled(cfg, self.capable):
            self.firing = {}
            self.counts = {}
            self.announced = set()
            return

        if ok:
            self.last_good_ms = now_ms
            self.link_bad = False
            self.last_closed = bool(market_closed(data, cfg))
        elif self.last_good_ms is not None:
            gap = time.ticks_diff(now_ms, self.last_good_ms) // 1000
            self.link_bad = gap >= cfg.get("nolink_seconds", 180)

        hits = evaluate(data, self._effective(cfg)) if ok else {}

        # NOLINK runs off the device clock, not the server's
        if self.link_bad:
            if cfg.get("nolink_when_closed", False) or not self._closed_recently:
                hits.setdefault("NOLINK", ["link"])
            elif not self._nolink_logged:
                self._nolink_logged = True
                _log("nolink_quiet", market=self.market,
                     gap_s=self._link_gap(now_ms),
                     note="link down but this market is closed -- logged, "
                          "not sounded (nolink_when_closed)")
        else:
            self._nolink_logged = False

        fresh = {}
        seen = set()
        for code, names in hits.items():
            need = cfg.get(NEEDS_POLLS.get(code, ""), 1) if code in NEEDS_POLLS else 1
            kept = []
            for n in names:
                key = "%s|%s" % (code, n)
                seen.add(key)
                self.counts[key] = self.counts.get(key, 0) + 1
                if self.counts[key] >= need:
                    kept.append(n)
            if kept:
                fresh[code] = kept

        for key in list(self.counts):
            if key not in seen:
                del self.counts[key]

        quiet = cfg.get("quiet") or []
        fresh = {c: n for c, n in fresh.items() if c not in quiet}

        # a new code, or a new name under one, sounds even after a touch
        new = False
        now_keys = set()
        for code, names in fresh.items():
            for n in names:
                k = "%s|%s" % (code, n)
                now_keys.add(k)
                if k not in self.announced:
                    new = True
        self.announced = now_keys

        if new:
            self.silenced_ms = None

        # --- the log: one line per code that starts, one per code that ends
        was = self.firing
        for code, names in fresh.items():
            started = [n for n in names
                       if ("%s|%s" % (code, n)) not in self.fired_at]
            if not started:
                continue
            for n in started:
                self.fired_at["%s|%s" % (code, n)] = now_ms
            _log("alarm", market=self.market, code=code, names=started,
                 level=LEVELS.get(code, "WARN"),
                 link_bad=self.link_bad, link_gap_s=self._link_gap(now_ms),
                 also=sorted(k for k in fresh if k != code),
                 **snapshot(data if ok else None, cfg,
                            {"poll_ok": bool(ok)}))

        for code, names in was.items():
            gone = [n for n in names if n not in fresh.get(code, ())]
            for n in gone:
                k = "%s|%s" % (code, n)
                t0 = self.fired_at.pop(k, None)
                _log("clear", market=self.market, code=code, name=n,
                     held_s=(time.ticks_diff(now_ms, t0) // 1000
                             if t0 is not None else None),
                     still_firing=sorted(fresh))

        if fresh:
            self.had_any = True
        self.firing = fresh

    def _effective(self, cfg):
        """config.py's mute list plus whatever was set on the touchscreen.

        Merged per poll rather than at construction so a mute applies on the
        next cycle instead of needing a restart."""
        try:
            from app import mute
            stored = mute.names(self.market)
        except Exception:
            stored = ()
        if not stored:
            return cfg
        merged = dict(cfg)
        merged["mute_accounts"] = list(cfg.get("mute_accounts") or ()) + list(stored)
        return merged

    def _link_gap(self, now_ms):
        if self.last_good_ms is None:
            return None
        return time.ticks_diff(now_ms, self.last_good_ms) // 1000

    def _device_hms(self):
        """This market's local time from the DEVICE clock.

        When the dashboard is unreachable there is no server clock to read,
        and that is precisely the moment NOLINK has to decide."""
        if self.clock_hms is not None:
            return self.clock_hms()
        try:
            from app import net
            off = self.cfg.get("tz_offset")
            if off is None:
                return None
            return net.hhmmss(net.local_tuple(off))
        except Exception:
            return None

    @property
    def _closed_recently(self):
        """True when nothing else could be firing anyway: a holiday, or
        outside this market's own alarm window.

        This was hardcoded to False, so a three-minute link outage alarmed
        at any hour of the night -- which is what woke the small device at
        07:39 with both markets shut. If the hour cannot be established the
        answer is False, so an unknown clock alarms rather than goes quiet."""
        if self.last_closed:
            return True
        hms = self._device_hms()
        if not hms:
            return False
        return not _within(hms, self.cfg.get("start"), self.cfg.get("end"))

    # ---- what the device should do about it
    def sounding(self, now_ms):
        if not self.firing:
            return False
        if self.silenced_ms is None:
            return True
        rpt = self.cfg.get("repeat_after_touch_min", 10)
        if not rpt:
            return False
        return time.ticks_diff(now_ms, self.silenced_ms) >= rpt * 60000

    def silence(self, now_ms):
        self.silenced_ms = now_ms
        if self.firing:
            _log("silenced", market=self.market,
                 codes={c: n for c, n in self.firing.items()})

    def banner(self):
        if not self.firing:
            return None, None
        pre = PREFIX.get(self.market, "")
        order = ("MAINS", "START", "STOPPED", "HALT", "SIGNALS", "FEED",
                 "NOLINK", "FEEDMODE", "BATTERY", "LOGIN", "KEYS")
        parts = []
        worst = "WARN"
        for code in order:
            if code not in self.firing:
                continue
            if LEVELS.get(code) == "ALARM":
                worst = "ALARM"
            names = self.firing[code]
            if code == "NOLINK":
                parts.append(("%s DASHBOARD NOT REACHABLE" % pre).strip())
            elif code == "SIGNALS":
                parts.append("%s SIGNALS STALE" % pre)
            elif code == "FEEDMODE":
                parts.append("%s FEED MODE: %s" % (pre, names[0]))
            else:
                parts.append(("%s %s: %s" % (pre, code,
                                             ", ".join(names))).strip())
        return "   |   ".join(parts), worst


# -----------------------------------------------------------------------------
# device side -- sound and banner. ui imported lazily so the logic above
# stays testable off the device.
# -----------------------------------------------------------------------------
_last_sound_ms = 0
_was_firing = False


def tick_sound(dogs, now_ms, config):
    """Call once per loop. Beeps while anything is sounding, and plays one
    all-clear when the last condition goes."""
    global _last_sound_ms, _was_firing
    try:
        from app import ui
    except Exception:
        return

    active = [d for d in dogs if d.sounding(now_ms)]
    any_firing = any(d.firing for d in dogs)

    if active:
        if time.ticks_diff(now_ms, _last_sound_ms) >= 2000:
            _last_sound_ms = now_ms
            d = active[0]
            vol = int(d.cfg.get("volume", 100) * 255 / 100)
            # wake a dimmed screen: an alarm nobody can read is half an alarm
            try:
                ui.wake(60)        # an alarm nobody can read is half an alarm
            except Exception:
                pass
            # each tone now runs to completion before the next starts.
            # They used to be fired back to back, so every one but the last
            # was cut off after 80 ms -- audible as a click on the CoreS3
            # buzzer, inaudible on the Tab5's speaker.
            if d.cfg.get("tone") == "us":
                ui.play(((1400, 260), (1900, 260), (1400, 260)), vol)
            else:
                ui.play(((2000, 260), (2600, 260), (2000, 260)), vol)
        _was_firing = True
        return

    if _was_firing and not any_firing:
        _was_firing = False
        try:
            ui.play(((1800, 160), (2400, 220)), 160)
        except Exception:
            pass


BANNER_H = 46


def active_banner(dogs):
    for d in dogs:
        text, level = d.banner()
        if text:
            return text, level
    return None, None


def banner_h():
    """As tall as the screen's own header, so the banner replaces the title
    row rather than landing on top of the content below it. A flat 46 ate
    the first row of heartbeat dots on a 320x240 screen."""
    try:
        from app import ui
    except Exception:
        return BANNER_H
    return 28 if ui.W < 640 else BANNER_H


def draw_banner(dogs):
    """Drawn last, over whatever screen is in front. Returns its height so a
    screen can leave room, or 0."""
    try:
        from app import ui
    except Exception:
        return 0
    text, level = active_banner(dogs)
    if not text:
        return 0
    C = ui.C
    sm = ui.W < 640
    h = banner_h()
    bg = C["alert"] if level == "ALARM" else C["deesc"]
    ui.rect(0, 0, ui.W, h, bg)

    pad = 6 if sm else 14
    hint = "TAP TO SILENCE"
    ui.font(9 if sm else 12)
    hint_w = ui.tw(hint) + pad * 2
    hint_h = ui.fh()
    # reserve what the hint actually measures, not a fixed 260 px -- that
    # left 60 px for the message on a small screen, so "IND STOPPED:
    # lakshmi" came out as "IND.."
    ui.text_right(hint, ui.W - pad, (h - hint_h) // 2, C["bg"], bg)

    ui.font(12 if sm else 24)
    ui.text(ui.clip(text, ui.W - hint_w - pad * 2), pad,
            (h - ui.fh()) // 2, C["bg"], bg)
    return h


def handle_touch(dogs, tap, now_ms):
    """True when the tap was swallowed by the banner, so the screen beneath
    does not also act on it."""
    if not tap:
        return False
    text, _ = active_banner(dogs)
    if not text:
        return False
    if tap[1] <= banner_h():
        for d in dogs:
            d.silence(now_ms)
        return True
    for d in dogs:
        if d.sounding(now_ms):
            d.silence(now_ms)
            return True
    return False


def local(dog, code, names):
    """Raise or clear a device-side condition -- something the feed cannot
    tell us, such as mains power. Reuses the Watchdog's banner and sound so
    a power cut behaves exactly like any other alarm."""
    cur = dict(dog.firing)
    if names:
        if cur.get(code) != names:
            dog.silenced_ms = None      # a new fault sounds even after a touch
        cur[code] = list(names)
    elif code in cur:
        del cur[code]
    else:
        return
    dog.firing = cur


def device_dog():
    return Watchdog("device", {"enabled": True, "tone": "ind", "volume": 100,
                               "repeat_after_touch_min": 10, "quiet": []})
