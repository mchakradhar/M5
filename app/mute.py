# =============================================================================
# app/mute.py  --  accounts the watchdog ignores, set from the touchscreen
#
# config.py deliberately never ships over the air (it holds the Wi-Fi password
# and the dashboard function keys), so a mute that lives only in config needs
# a USB cable. That is the wrong dependency for something you want to change
# the morning you switch a script off.
#
# This stores the list on the device instead, in /flash/mute.json, written
# when you tap an account and confirm. It merges with whatever config.py
# says: config is the permanent list, this is the one you change by hand.
# =============================================================================

import os

PATH = None
_cache = None


def _base():
    """Root is not a writable filesystem on these boards."""
    for b in ("/flash", ""):
        try:
            os.stat(b + "/main.py")
            return b
        except Exception:
            pass
    return ""


def _path():
    global PATH
    if PATH is None:
        PATH = _base() + "/mute.json"
    return PATH


def _norm(name):
    return " ".join(str(name).lower().split())


def _load():
    """Hand-rolled reader rather than ujson: a truncated file from a reset
    mid-write must not stop the alarm from running."""
    global _cache
    if _cache is not None:
        return _cache
    _cache = {}
    try:
        with open(_path()) as f:
            raw = f.read()
    except Exception:
        return _cache
    try:
        import ujson as _json
    except Exception:
        try:
            import json as _json
        except Exception:
            _json = None
    if _json is not None:
        try:
            d = _json.loads(raw)
            if isinstance(d, dict):
                _cache = {k: [str(x) for x in v]
                          for k, v in d.items() if isinstance(v, list)}
                return _cache
        except Exception:
            pass
    _cache = {}
    return _cache


def names(market):
    """Muted account names for this market, as stored."""
    return list(_load().get(market, ()))


def is_muted(market, name):
    return _norm(name) in set(_norm(n) for n in names(market))


def _save():
    try:
        import ujson as _json
    except Exception:
        import json as _json
    tmp = _path() + ".tmp"
    with open(tmp, "w") as f:
        f.write(_json.dumps(_cache))
    try:
        os.remove(_path())
    except Exception:
        pass
    os.rename(tmp, _path())


def set_muted(market, name, muted):
    """Add or remove one account. Returns True when the file changed."""
    d = _load()
    cur = [n for n in d.get(market, ()) if _norm(n) != _norm(name)]
    changed = len(cur) != len(d.get(market, ()))
    if muted:
        cur.append(str(name))
        changed = True
    if not cur:
        d.pop(market, None)
    else:
        d[market] = cur
    if not changed:
        return False
    try:
        _save()
    except Exception as e:
        print("[mute] save failed:", e)
        return False
    try:
        from app import alog
        alog.event("mute_changed", market=market, name=str(name),
                   muted=bool(muted), now=d.get(market, []))
    except Exception:
        pass
    return True


def toggle(market, name):
    now = not is_muted(market, name)
    set_muted(market, name, now)
    return now


def all_muted():
    return dict(_load())
