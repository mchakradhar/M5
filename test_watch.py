"""Integration test for app/watch.py with a stubbed network."""
import sys
import types

import os
REPO = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, REPO)

shim = types.ModuleType("time")
shim.ticks_ms = lambda: shim._now
shim.ticks_diff = lambda a, b: a - b
shim.ticks_add = lambda a, b: a + b
shim.sleep_ms = lambda n: None
shim._now = 0
sys.modules["time"] = shim

# --- stub app.net ----------------------------------------------------------
app_pkg = types.ModuleType("app")
app_pkg.__path__ = [REPO + "/app"]
sys.modules["app"] = app_pkg

net = types.ModuleType("app.net")
CALLS = []
RESPOND = {"india": True, "us": True}


def fetch_json(url, headers=None, timeout_s=20):
    m = "india" if "livedata2" in url else "us"
    CALLS.append((shim._now, m))
    if not RESPOND[m]:
        return None, "stubbed failure"
    t = "2026-12-15 09:20:00" if m == "india" else "2026-12-15 10:20:00"
    return {"current_time_str": t, "sig_age": 10,
            "holiday": {"closed": False},
            "signal_rows": [], "accounts": [
                {"name": "a", "ok": True, "start_ok": True, "stale": False,
                 "token_ok": True, "halted": False, "holiday": ""}]}, None


net.fetch_json = fetch_json
net.rssi = lambda: -42
sys.modules["app.net"] = net

from app import watch  # noqa: E402


class Config:
    INDIA = {"url": "https://x/livedata2/", "refresh_s": 30}
    US = {"url": "https://x/livedata_us/", "refresh_s": 30}
    ALARM_IND = {"enabled": True}
    ALARM_US = {"enabled": True}
    BRIGHTNESS = 130


cfg = Config()
FAILS = []


def check(label, got, want):
    if got != want:
        FAILS.append(label)
        print("  FAIL %-50s got %r want %r" % (label, got, want))
    else:
        print("  ok   %s" % label)


def advance(ms, focus="india", passes=None):
    """Simulate the screen loop: tick every 50 ms."""
    n = passes if passes else ms // 50
    for _ in range(n):
        shim._now += 50
        watch.tick(cfg, focus=focus)


watch.start(cfg)
CALLS.clear()

# --- both markets get polled, neither starves ------------------------------
advance(120000, focus="india")
ind = [c for c in CALLS if c[1] == "india"]
us = [c for c in CALLS if c[1] == "us"]
check("india polled over 2 min", len(ind) >= 3, True)
check("us polled over 2 min", len(us) >= 3, True)

# --- no two fetches closer than the gap ------------------------------------
gaps = [CALLS[i + 1][0] - CALLS[i][0] for i in range(len(CALLS) - 1)]
check("min gap between any two fetches >= 4000 ms",
      min(gaps) >= watch.MIN_GAP_MS, True)

# --- the focused market is polled at least as often as the background one --
check("focus polled >= background", len(ind) >= len(us), True)

# --- a failing endpoint is retried fast, and NOLINK fires ------------------
CALLS.clear()
RESPOND["us"] = False
advance(260000, focus="india")
us_calls = [c for c in CALLS if c[1] == "us"]
check("failing endpoint retried several times", len(us_calls) >= 8, True)
us_dog = [d for d in watch.dogs() if d.market == "us"][0]
check("US NOLINK fired", "NOLINK" in us_dog.firing, True)
ind_dog = [d for d in watch.dogs() if d.market == "india"][0]
check("India unaffected by the US outage", dict(ind_dog.firing), {})

# --- recovery clears it ----------------------------------------------------
RESPOND["us"] = True
advance(60000, focus="india")
check("US NOLINK cleared on recovery", dict(us_dog.firing), {})

# --- force jumps the queue -------------------------------------------------
CALLS.clear()
shim._now += watch.MIN_GAP_MS + 1
watch.tick(cfg, focus="us", force="us")
check("force polls that market now", CALLS and CALLS[-1][1] == "us", True)

# --- data is readable and failure counters reported ------------------------
check("watch.data returns a dict", isinstance(watch.data("india"), dict), True)
fails, err = watch.failure("india")
check("failure counter zero when healthy", fails, 0)

# --- a disabled market is polled slowly, not never -------------------------
cfg.ALARM_US = {"enabled": False}
watch._dogs.clear()
watch._state.clear()
watch._started = False
watch.start(cfg)
CALLS.clear()
advance(600000, focus="india")
us = [c for c in CALLS if c[1] == "us"]
check("disabled market still polled (card must render)", len(us) >= 1, True)
check("but slowly", len(us) <= 4, True)

print()
if FAILS:
    print("%d FAILURES" % len(FAILS))
    sys.exit(1)
print("all watch checks pass")
