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
        detect_weekday()
        return True
    except Exception as e:
        print("[ntp] failed:", e)
        return False


# -----------------------------------------------------------------------------
# US daylight saving
#
# EST is UTC-5, EDT is UTC-4. The switch is the second Sunday in March at
# 07:00 UTC and the first Sunday in November at 06:00 UTC. India has no DST,
# so INDIA_TZ_OFFSET stays a constant.
# -----------------------------------------------------------------------------
def _dow(y, m, d):
    """Sakamoto: 0 = Sunday. Avoids time.mktime, whose epoch varies by port."""
    t = (0, 3, 2, 5, 0, 3, 5, 1, 4, 6, 2, 4)
    if m < 3:
        y -= 1
    return (y + y // 4 - y // 100 + y // 400 + t[m - 1] + d) % 7


def _nth_sunday(year, month, first_day):
    for d in range(first_day, first_day + 7):
        if _dow(year, month, d) == 0:
            return d
    return first_day


def us_dst_active(t=None):
    """t is a UTC time tuple; defaults to now (the RTC is set to UTC by NTP)."""
    if t is None:
        t = time.gmtime()
    y, mo, d, h = t[0], t[1], t[2], t[3]
    start = _nth_sunday(y, 3, 8)     # second Sunday in March
    end = _nth_sunday(y, 11, 1)      # first Sunday in November

    if mo < 3 or mo > 11:
        return False
    if 3 < mo < 11:
        return True
    if mo == 3:
        return d > start or (d == start and h >= 7)
    return d < end or (d == end and h < 6)


def ny_offset(config):
    if getattr(config, "NY_TZ_AUTO_DST", True):
        return -4 * 3600 if us_dst_active() else -5 * 3600
    return config.NY_TZ_OFFSET


def local_tuple(offset_s):
    return time.localtime(time.time() + offset_s)


def hhmm(t):
    return "%02d:%02d" % (t[3], t[4])


def hhmmss(t):
    return "%02d:%02d:%02d" % (t[3], t[4], t[5])


# Which day index 0 means. MicroPython is documented as 0 = Monday, but on
# these M5 builds it is often 0 = Sunday -- the older working code detects it
# rather than trusting the docs, and it matters: with the wrong convention
# the market-open test treats Sunday as a trading day and Friday as a
# weekend, so the watchdog alarms on the wrong days.
_WD_SUN0 = None


def detect_weekday():
    """Compare what the clock reports against the real day for that date."""
    global _WD_SUN0
    try:
        t = time.localtime()                 # RTC is UTC after an NTP sync
        if t[0] < 2024:                      # clock not set yet; try later
            return None
        reported = int(t[6]) % 7
        sun0 = _dow(t[0], t[1], t[2])        # 0 = Sunday, from the calendar
        mon0 = (sun0 - 1) % 7
        if reported == mon0:
            _WD_SUN0 = False
        elif reported == sun0:
            _WD_SUN0 = True
        else:
            _WD_SUN0 = True                  # ambiguous: the safer of the two
        print("[time] weekday index: %s" % ("0=Sun" if _WD_SUN0 else "0=Mon"))
    except Exception:
        pass
    return _WD_SUN0


def weekday(t):
    """Day of week as 0 = Monday, whatever the board reports."""
    r = int(t[6]) % 7
    if _WD_SUN0 is None:
        detect_weekday()
    return (r - 1) % 7 if _WD_SUN0 else r


def is_weekday(t):
    return weekday(t) < 5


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
        ut = local_tuple(ny_offset(config))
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


def rssi():
    """Signal strength, or None. Logged beside every fetch failure: a drop
    that lines up with a weak signal is a different problem from one that
    does not."""
    try:
        import network
        return network.WLAN(network.STA_IF).status("rssi")
    except Exception:
        return None
