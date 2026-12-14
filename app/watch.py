# =============================================================================
# app/watch.py  --  polls BOTH endpoints, whatever screen is in front
#
# The alarm has to work on the home screen, on the other market's screen and
# while the display is dimmed, so fetching cannot belong to the screen that
# happens to be showing. Screens read from here instead of fetching for
# themselves, which also means each endpoint is fetched once per cycle rather
# than once per screen.
#
# One endpoint per tick, never two in the same pass: the ESP32-C6 does not
# enjoy back-to-back TLS handshakes.
# =============================================================================

import time

from app import net
from app import alarm

MARKETS = ("india", "us")

_state = {}
_dogs = {}
_started = False
_last_fetch_ms = None
MIN_GAP_MS = 4000       # never two TLS handshakes back to back


def _cfg(market, config):
    return config.INDIA if market == "india" else config.US


def _log(kind, **fields):
    try:
        from app import alog
        alog.event(kind, **fields)
    except Exception:
        pass


def _host(url):
    """Host only. The URL carries a function key, which has no business in a
    log file that gets pasted into a chat."""
    try:
        u = str(url).split("://", 1)[-1]
        return u.split("/", 1)[0]
    except Exception:
        return "?"


def start(config):
    """Idempotent: screens may call it on every entry."""
    global _started
    for m in MARKETS:
        if m not in _state:
            _state[m] = {"data": None, "err": "", "fails": 0,
                         "next_ms": time.ticks_add(time.ticks_ms(),
                                                   0 if m == "india" else 8000),
                         "stamp": ""}
        if m not in _dogs:
            _dogs[m] = alarm.Watchdog(m, alarm.cfg_for(m, config))
    _started = True


def dogs():
    return [_dogs[m] for m in MARKETS if m in _dogs]


def data(market):
    return _state.get(market, {}).get("data")


def failure(market):
    s = _state.get(market, {})
    return s.get("fails", 0), s.get("err", "")


def _interval(market, config, focus):
    """The screen in front keeps its own cadence; the other market is polled
    briskly enough for the watchdog but no faster."""
    cfg = _cfg(market, config)
    base = cfg.get("refresh_s", 30)
    if market == focus:
        return base
    dog = _dogs.get(market)
    if dog and dog.cfg.get("enabled", False):
        return max(base, 30)
    return 300


def tick(config, focus=None, force=None):
    """Poll at most one endpoint. Returns True when `focus` got new data."""
    global _last_fetch_ms
    if not _started:
        start(config)

    now = time.ticks_ms()

    # a forced poll is a user action (tap, screen entry) and jumps the queue,
    # but still respects the gap so it cannot collide with a scheduled one
    due = None
    if force and force in _state:
        due = force
    else:
        for m in MARKETS:
            if time.ticks_diff(now, _state[m]["next_ms"]) >= 0:
                if due is None or m == focus:   # the screen in front wins a tie
                    due = m
    if due is None:
        return False

    if (_last_fetch_ms is not None
            and time.ticks_diff(now, _last_fetch_ms) < MIN_GAP_MS):
        return False

    cfg = _cfg(due, config)
    s = _state[due]
    _last_fetch_ms = now
    d, err = net.fetch_json(cfg["url"], cfg.get("headers"))

    if d:
        s["data"] = d
        if s["fails"]:
            # the recovery is as interesting as the failure: it says how long
            # the endpoint was really gone
            _log("fetch_ok", market=due, after_fails=s["fails"],
                 down_s=(time.ticks_diff(time.ticks_ms(), s.get("first_fail_ms"))
                         // 1000) if s.get("first_fail_ms") else None,
                 last_err=s.get("err"), rssi=net.rssi())
            s["first_fail_ms"] = None
        s["fails"] = 0
        s["err"] = ""
        s["stamp"] = str(d.get("current_time_str", ""))[11:19]
    else:
        s["fails"] += 1
        s["err"] = err or "?"
        if s["fails"] == 1:
            s["first_fail_ms"] = time.ticks_ms()
        # log the first failure, then sparsely: an hour-long outage should
        # not fill the log with one line every five seconds
        if s["fails"] in (1, 3, 10) or s["fails"] % 60 == 0:
            _log("fetch_fail", market=due, fails=s["fails"], err=s["err"],
                 host=_host(cfg.get("url")), rssi=net.rssi(),
                 down_s=(time.ticks_diff(time.ticks_ms(), s["first_fail_ms"])
                         // 1000) if s.get("first_fail_ms") else 0)

    try:
        _dogs[due].update(d, bool(d), time.ticks_ms())
    except Exception as e:
        print("[alarm] %s: %s" % (due, e))

    # a failing endpoint is retried briskly; NOLINK needs the attempts
    delay = 5 if not d else _interval(due, config, focus)
    s["next_ms"] = time.ticks_add(time.ticks_ms(), delay * 1000)
    return due == focus and bool(d)


def sound(config):
    try:
        alarm.tick_sound(dogs(), time.ticks_ms(), config)
    except Exception as e:
        print("[alarm] sound: %s" % e)


def touched(tap):
    try:
        return alarm.handle_touch(dogs(), tap, time.ticks_ms())
    except Exception:
        return False


def banner():
    return alarm.draw_banner(dogs())


def banner_text():
    """Cheap: lets a screen notice the banner changed without redrawing."""
    try:
        return alarm.active_banner(dogs())[0]
    except Exception:
        return None
