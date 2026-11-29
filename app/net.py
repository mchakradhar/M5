# =============================================================================
# app/net.py  --  shared HTTP, clock and market-hours helpers
# =============================================================================

import time
import gc

try:
    import requests2 as requests
except ImportError:
    import requests

_last_err = ""


def last_error():
    return _last_err


def fetch_json(url, headers=None, timeout_s=20):
    """Returns (data, error). Never raises."""
    global _last_err
    r = None
    try:
        r = requests.get(url, headers=headers or {})
        if r.status_code != 200:
            raise ValueError("HTTP %s" % r.status_code)
        data = r.json()
        _last_err = ""
        return data, None
    except Exception as e:
        _last_err = str(e)[:70]
        return None, _last_err
    finally:
        try:
            if r:
                r.close()
        except Exception:
            pass
        gc.collect()


# -----------------------------------------------------------------------------
# clock
# -----------------------------------------------------------------------------
_last_ntp = 0


def ntp_sync(host="pool.ntp.org", force=False, min_interval_s=21600):
    """Sets the RTC to UTC. Safe to call often; rate-limited internally."""
    global _last_ntp
    now = time.time()
    if not force and _last_ntp and (now - _last_ntp) < min_interval_s:
        return True
    try:
        import ntptime
        ntptime.host = host
        ntptime.settime()
        _last_ntp = time.time()
        return True
    except Exception as e:
        print("[ntp] failed:", e)
        return False


def local_tuple(offset_s):
    return time.localtime(time.time() + offset_s)


def hhmm(t):
    return "%02d:%02d" % (t[3], t[4])


def hhmmss(t):
    return "%02d:%02d:%02d" % (t[3], t[4], t[5])


def is_weekday(t):
    # MicroPython weekday: 0 = Monday
    return t[6] < 5


def minutes(t):
    return t[3] * 60 + t[4]


def market_open(t, open_hm, close_hm):
    if not is_weekday(t):
        return False
    m = minutes(t)
    return open_hm[0] * 60 + open_hm[1] <= m <= close_hm[0] * 60 + close_hm[1]


def which_market(config):
    """Returns 'india', 'us' or None, based on which is open right now."""
    try:
        it = local_tuple(config.INDIA_TZ_OFFSET)
        if market_open(it, config.INDIA_OPEN, config.INDIA_CLOSE):
            return "india"
        ut = local_tuple(config.NY_TZ_OFFSET)
        if market_open(ut, config.US_OPEN, config.US_CLOSE):
            return "us"
    except Exception as e:
        print("[clock] %s" % e)
    return None


def minutes_until_open(t, open_hm):
    """Minutes until the next open, for the countdown text. Rough is fine."""
    m = minutes(t)
    o = open_hm[0] * 60 + open_hm[1]
    d = o - m
    if d < 0:
        d += 24 * 60
    return d
