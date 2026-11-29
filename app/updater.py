# =============================================================================
# app/updater.py  --  periodic OTA check while the app is running
#
# boot checks once; this is what makes config.OTA["check_interval_min"]
# actually mean something. Without it every update needed a power cycle.
#
# check_and_install() resets the device when it installs, so a successful
# update simply never returns.
# =============================================================================

import time

_last = None


def arm():
    """Called after the boot-time check so the first in-app check waits a
    full interval rather than firing immediately."""
    global _last
    _last = time.ticks_ms()


def maybe_check(config):
    global _last
    try:
        mins = (getattr(config, "OTA", {}) or {}).get("check_interval_min", 15)
    except Exception:
        mins = 15
    if not mins:
        return False

    now = time.ticks_ms()
    if _last is None:
        _last = now
        return False
    if time.ticks_diff(now, _last) < int(mins) * 60000:
        return False
    _last = now

    try:
        import ota
        return ota.check_and_install(config)
    except Exception as e:
        print("[ota] periodic check failed:", e)
        return False
