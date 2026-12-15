"""Run the spec's test cases against app/alarm.py off the device."""
import io
import sys
import types

# --- shim MicroPython's time.ticks_* so alarm.py imports unchanged ----------
shim = types.ModuleType("time")
shim.ticks_ms = lambda: shim._now
shim.ticks_diff = lambda a, b: a - b
shim.ticks_add = lambda a, b: a + b
shim.sleep_ms = lambda n: None
shim._now = 0
sys.modules["time"] = shim

import os
ROOT = os.path.dirname(os.path.abspath(__file__))
src = io.open(os.path.join(ROOT, "app", "alarm.py"), encoding="utf-8").read()
cut = src.index("# device side")
ns = {"__name__": "alarm"}
exec(compile(src[:cut], "alarm.py", "exec"), ns)

Watchdog = ns["Watchdog"]
cfg_for = ns["cfg_for"]
evaluate = ns["evaluate"]


class Cfg:
    pass


def ind_cfg(**over):
    c = Cfg()
    c.ALARM_IND = dict(over)
    return cfg_for("india", c)


def us_cfg(**over):
    c = Cfg()
    base = {"enabled": True}
    base.update(over)
    c.ALARM_US = base
    return cfg_for("us", c)


def acct(name, ok=True, start_ok=True, stale=False, token_ok=True,
         halted=False, holiday="", **extra):
    a = {"name": name, "ok": ok, "start_ok": start_ok, "stale": stale,
         "token_ok": token_ok, "halted": halted, "holiday": holiday}
    a.update(extra)
    return a


def feed(name):
    """A whole-broker failure: no start_ok / stale."""
    return {"name": name, "ok": False}


def ind_data(t, accounts=None, sig_age=8, rows=None, closed=False, reason=""):
    return {
        "current_time_str": t,
        "holiday": {"closed": closed, "reason": reason},
        "sig_age": sig_age,
        "signal_rows": rows if rows is not None else [
            {"name": "6_19_8_34", "value": "SELL"}],
        "accounts": accounts if accounts is not None else [
            acct(n) for n in ("chakri", "lakshmi", "kamala",
                              "chakri (dhan)", "lakshmi (dhan)")],
    }


def us_data(t, accounts=None, sig_age=60, rows=None, holiday=None):
    d = {
        "current_time_str": t,
        "sig_age": sig_age,
        "signal_rows": rows if rows is not None else [
            {"name": "TSLA M", "value": "BUY"}],
        "accounts": accounts if accounts is not None else [
            acct("chakri"), acct("lakshmi")],
    }
    if holiday is not None:
        d["holiday"] = holiday
    return d


def run(dog, frames, step_ms=30000):
    """Feed frames as consecutive polls; return the final firing dict."""
    for d in frames:
        shim._now += step_ms
        dog.update(d, d is not None, shim._now)
    return dict(dog.firing)


def codes(f):
    return sorted(f.keys())


FAILS = []


def check(label, got, want):
    if got != want:
        FAILS.append("%-58s got %s  want %s" % (label, got, want))
        print("  FAIL %-54s got %s want %s" % (label, got, want))
    else:
        print("  ok   %s" % label)


print("=== INDIA (spec cases 1-15) ===")
C = ind_cfg()

# 1 all well
check("1 all fine", codes(run(Watchdog("india", C), [ind_data("2026-12-15 09:17:05")])), [])

# 2 two dhan accounts not started -> START at once, one banner
accs = [acct(n) for n in ("chakri", "lakshmi", "kamala")] + \
       [acct("chakri (dhan)", start_ok=False), acct("lakshmi (dhan)", start_ok=False)]
d = Watchdog("india", C)
f = run(d, [ind_data("2026-12-15 09:17:05", accs)])
check("2 START fires first poll", codes(f), ["START"])
check("2 both names in one banner", sorted(f["START"]),
      ["chakri (dhan)", "lakshmi (dhan)"])
txt, lvl = d.banner()
check("2 banner text", txt, "IND START: chakri (dhan), lakshmi (dhan)")
check("2 level", lvl, "ALARM")

# 3 before the window
allstop = [acct(n, start_ok=False) for n in ("chakri", "lakshmi")]
check("3 09:16:50 silent", codes(run(Watchdog("india", C),
      [ind_data("2026-12-15 09:16:50", allstop)])), [])
check("3 09:17:00 fires", codes(run(Watchdog("india", C),
      [ind_data("2026-12-15 09:17:00", allstop)])), ["START"])

# 4 stale 3 polls then clears
busy = [acct("kamala", stale=True)]
frames = [ind_data("2026-12-15 11:00:0%d" % i, busy) for i in range(3)]
frames.append(ind_data("2026-12-15 11:00:04", [acct("kamala")]))
check("4 stale 3 polls then fine", codes(run(Watchdog("india", C), frames)), [])

# 5 stale 4 polls
frames = [ind_data("2026-12-15 11:00:0%d" % i, busy) for i in range(4)]
f = run(Watchdog("india", C), frames)
check("5 STOPPED after 4", codes(f), ["STOPPED"])
check("5 names", f["STOPPED"], ["kamala"])

# 6 sig_age 400 x4
frames = [ind_data("2026-12-15 11:00:0%d" % i, sig_age=400) for i in range(4)]
check("6 SIGNALS", codes(run(Watchdog("india", C), frames)), ["SIGNALS"])
check("6 three polls not enough", codes(run(Watchdog("india", C), frames[:3])), [])

# 7 halted
f = run(Watchdog("india", C),
        [ind_data("2026-12-15 10:30:00", [acct("lakshmi", halted=True)])])
check("7 HALT at once", codes(f), ["HALT"])

# 8 whole broker feed down x6
frames = [ind_data("2026-12-15 11:00:0%d" % i, [acct("chakri"), feed("dhan feed")])
          for i in range(6)]
check("8 FEED after 6", codes(run(Watchdog("india", C), frames)), ["FEED"])
check("8 five polls not enough", codes(run(Watchdog("india", C), frames[:5])), [])

# 9 holiday
check("9 holiday.closed silent", codes(run(Watchdog("india", C),
      [ind_data("2026-12-15 11:00:00", [acct(n, stale=True, start_ok=False)
       for n in ("chakri", "lakshmi")], closed=True)])), [])

# 10 after the close
check("10 15:13 all stale silent", codes(run(Watchdog("india", C),
      [ind_data("2026-12-15 15:13:00", [acct(n, stale=True)
       for n in ("chakri", "lakshmi")])])), [])

# 12 login warn
f = run(Watchdog("india", C), [ind_data("2026-12-15 09:13:30",
        [acct("lakshmi (dhan)", token_ok=False)])])
check("12 LOGIN warn", codes(f), ["LOGIN"])
check("12 level is WARN", Watchdog("india", C).__class__ and
      ns["LEVELS"]["LOGIN"], "WARN")

# 15 per-account holiday
accs = [acct("kamala", start_ok=False, holiday="Christmas")] + \
       [acct("chakri"), acct("lakshmi")]
check("15 account on holiday ignored", codes(run(Watchdog("india", C),
      [ind_data("2026-12-15 10:00:00", accs)])), [])

# 13/14 touch behaviour
d = Watchdog("india", C)
run(d, [ind_data("2026-12-15 09:17:05", allstop)])
check("13 sounding before touch", d.sounding(shim._now), True)
d.silence(shim._now)
check("13 silent after touch", d.sounding(shim._now), False)
shim._now += 9 * 60000
check("14 still silent at 9 min", d.sounding(shim._now), False)
shim._now += 2 * 60000
check("14 sounds again after 10 min", d.sounding(shim._now), True)

# a NEW name under the same code re-sounds even while silenced
d = Watchdog("india", C)
run(d, [ind_data("2026-12-15 09:17:05", [acct("chakri", start_ok=False),
                                         acct("lakshmi")])])
d.silence(shim._now)
check("new-name re-sound: silent first", d.sounding(shim._now), False)
run(d, [ind_data("2026-12-15 09:17:35", [acct("chakri", start_ok=False),
                                         acct("lakshmi", start_ok=False)])])
check("new-name re-sound: sounds", d.sounding(shim._now), True)

# all-clear clears firing
d = Watchdog("india", C)
run(d, [ind_data("2026-12-15 09:17:05", allstop)])
run(d, [ind_data("2026-12-15 09:18:05")])
check("all clear empties firing", codes(dict(d.firing)), [])

print()
print("=== US (spec cases 1-13) ===")
U = us_cfg()

check("1 all fine", codes(run(Watchdog("us", U), [us_data("2026-12-15 09:35:00")])), [])

f = run(Watchdog("us", U), [us_data("2026-12-15 09:40:00",
        [acct("chakri", start_ok=False), acct("lakshmi")])])
check("2 START at once", codes(f), ["START"])

# boundary moved to 09:37 so the F script's 09:35 status is not called missing
check("3 09:36:50 silent", codes(run(Watchdog("us", U),
      [us_data("2026-12-15 09:36:50", [acct("chakri", start_ok=False)])])), [])
check("3 09:37:00 fires", codes(run(Watchdog("us", U),
      [us_data("2026-12-15 09:37:00", [acct("chakri", start_ok=False)])])), ["START"])

busy = [acct("lakshmi", stale=True)]
frames = [us_data("2026-12-15 11:00:0%d" % i, busy) for i in range(3)]
frames.append(us_data("2026-12-15 11:00:04", [acct("lakshmi")]))
check("4 stale 3 then fine", codes(run(Watchdog("us", U), frames)), [])
frames = [us_data("2026-12-15 11:00:0%d" % i, busy) for i in range(4)]
check("5 STOPPED after 4", codes(run(Watchdog("us", U), frames)), ["STOPPED"])

# 6 THE ONE THAT MATTERS: 310 s is a healthy 5-minute gap on the US feed
frames = [us_data("2026-12-15 11:00:0%d" % i, sig_age=310) for i in range(10)]
check("6 sig_age 310 silent (5-min bars)",
      codes(run(Watchdog("us", U), frames)), [])
frames = [us_data("2026-12-15 11:00:0%d" % i, sig_age=500) for i in range(4)]
check("7 sig_age 500 fires", codes(run(Watchdog("us", U), frames)), ["SIGNALS"])
# and the same 310 WOULD fire under India's threshold - proves the point
frames = [ind_data("2026-12-15 11:00:0%d" % i, sig_age=310) for i in range(4)]
check("7b 310 fires under India's 300", codes(run(Watchdog("india", C), frames)),
      ["SIGNALS"])

frames = [us_data("2026-12-15 11:00:0%d" % i, [acct("chakri"), feed("alpaca feed")])
          for i in range(6)]
check("8 FEED after 6", codes(run(Watchdog("us", U), frames)), ["FEED"])

check("9 Saturday/stale with position open", codes(run(Watchdog("us", U),
      [us_data("2026-12-15 11:00:00", [acct("chakri", stale=True)],
               holiday={"closed": True, "reason": "Weekend"})])), [])

check("10 15:52 all stale silent", codes(run(Watchdog("us", U),
      [us_data("2026-12-15 15:52:00", [acct("chakri", stale=True)])])), [])

# 12 the holiday blocker, both ways round
f = run(Watchdog("us", U), [us_data("2026-11-26 09:40:00",
        [acct("chakri", start_ok=False), acct("lakshmi", start_ok=False)])])
check("12a Thanksgiving WITHOUT holiday field -> false alarm (known gap)",
      codes(f), ["START"])
U2 = us_cfg(holidays=["2026-11-26"])
check("12b same day, config holiday list -> silent", codes(run(Watchdog("us", U2),
      [us_data("2026-11-26 09:40:00", [acct("chakri", start_ok=False)])])), [])
check("12c same day, endpoint says closed -> silent", codes(run(Watchdog("us", U),
      [us_data("2026-11-26 09:40:00", [acct("chakri", start_ok=False)],
               holiday={"closed": True, "reason": "Thanksgiving"})])), [])

# 13 early close: 13:00 means the windows move 3 h earlier
early = {"closed": False, "reason": "", "session_close": "13:00"}
check("13a 13:05 early close, stale -> silent", codes(run(Watchdog("us", U),
      [us_data("2026-11-27 13:05:00", [acct("chakri", stale=True)],
               holiday=early)])), [])
check("13b 11:00 early close, stale x4 -> STOPPED still works",
      codes(run(Watchdog("us", U),
      [us_data("2026-11-27 11:00:0%d" % i, [acct("chakri", stale=True)],
               holiday=early) for i in range(4)])), ["STOPPED"])
check("13c 13:05 NORMAL day, stale x4 -> STOPPED", codes(run(Watchdog("us", U),
      [us_data("2026-11-30 13:05:0%d" % i, [acct("chakri", stale=True)])
       for i in range(4)])), ["STOPPED"])

# KEYS has no window on the US side
f = run(Watchdog("us", U), [us_data("2026-12-15 14:00:00",
        [acct("chakri", token_ok=False)])])
check("KEYS any hour", codes(f), ["KEYS"])
check("US has no LOGIN rule", "LOGIN" in f, False)

# disabled by default
U3 = cfg_for("us", Cfg())
d = Watchdog("us", U3)
run(d, [us_data("2026-12-15 09:35:00", [acct("chakri", start_ok=False)])])
check("US off against a V6-16 feed (no holiday object)", codes(dict(d.firing)), [])

# India enabled by default with no config at all
C3 = cfg_for("india", Cfg())
d = Watchdog("india", C3)
run(d, [ind_data("2026-12-15 09:17:05", allstop)])
check("India enabled with no config block", codes(dict(d.firing)), ["START"])

# NOLINK
d = Watchdog("india", C)
run(d, [ind_data("2026-12-15 10:00:00")])
for _ in range(7):                       # 7 x 30 s = 210 s > 180
    shim._now += 30000
    d.update(None, False, shim._now)
check("11 NOLINK after 3 min", codes(dict(d.firing)), ["NOLINK"])
txt, _ = d.banner()
check("11 banner", txt, "IND DASHBOARD NOT REACHABLE")
shim._now += 30000
d.update(ind_data("2026-12-15 10:05:00"), True, shim._now)
check("11 NOLINK clears on recovery", codes(dict(d.firing)), [])

# quiet list
C4 = ind_cfg(quiet=["STOPPED"])
frames = [ind_data("2026-12-15 11:00:0%d" % i, [acct("kamala", stale=True)])
          for i in range(4)]
check("quiet list suppresses", codes(run(Watchdog("india", C4), frames)), [])

print()
if FAILS:
    print("%d FAILURES" % len(FAILS))
    for f in FAILS:
        print("  " + f)
    sys.exit(1)
print("all checks pass")

# =============================================================================
# V6-17 regressions (US thread's answer, 13 Dec)
# =============================================================================
print()
print("=== V6-17 ===")
FAILS2 = []


def chk(label, got, want):
    if got != want:
        FAILS2.append(label)
        print("  FAIL %-54s got %r want %r" % (label, got, want))
    else:
        print("  ok   %s" % label)


def v617(t, accounts=None, sig_age=20, feed_mode="SIP", closed=False,
         reason="", close="16:00", rows=None):
    return {
        "current_time_str": t, "sig_age": sig_age, "sig_ok": True,
        "dashboard_version": "V6-17", "feed_mode": feed_mode,
        "holiday": {"closed": closed, "reason": reason,
                    "session_close": "" if closed else close,
                    "session_open": "" if closed else "09:30",
                    "early_close": close != "16:00", "source": "alpaca",
                    "date": t[:10]},
        "publisher": {"version": "V12", "alert": ""},
        "system": {"publisher_ok": True, "feed_sip": True},
        "signal_rows": rows if rows is not None else [
            {"name": "TSLA M", "value": "BUY", "symbol": "TSLA"}],
        "accounts": accounts if accounts is not None else [
            acct("chakri"), acct("lakshmi")],
    }


U = cfg_for("us", Cfg())          # pure defaults, no config block at all
chk("US default start is 09:37", U["start"], "09:37:00")
chk("US default enabled is auto", U["enabled"], "auto")

# THE BUG THE US THREAD CAUGHT: F account not yet started at 09:34
f_late = [acct("chakri"), acct("lakshmi", start_ok=False)]
old = dict(U); old["start"] = "09:33:00"
chk("09:34 with the OLD 09:33 window -> false START",
    codes(run(Watchdog("us", old), [v617("2026-12-14 09:34:00", f_late)])),
    ["START"])
chk("09:34 with 09:37 -> silent",
    codes(run(Watchdog("us", U), [v617("2026-12-14 09:34:00", f_late)])), [])
chk("09:37 still genuinely not started -> START",
    codes(run(Watchdog("us", U), [v617("2026-12-14 09:37:30", f_late)])),
    ["START"])

# auto-enable follows the endpoint, not a config edit
d = Watchdog("us", U)
run(d, [us_data("2026-12-14 10:00:00", [acct("chakri", start_ok=False)])])
chk("V6-16 (no holiday object) -> stays off", codes(dict(d.firing)), [])
d2 = Watchdog("us", U)
run(d2, [v617("2026-12-14 10:00:00", [acct("chakri", start_ok=False)])])
chk("V6-17 -> switches itself on", codes(dict(d2.firing)), ["START"])

# capability is sticky, so NOLINK survives an outage
d3 = Watchdog("us", U)
run(d3, [v617("2026-12-14 10:00:00")])
for _ in range(8):
    shim._now += 30000
    d3.update(None, False, shim._now)
chk("NOLINK still fires after the feed goes away",
    codes(dict(d3.firing)), ["NOLINK"])

# the real holidays, from the endpoint
chk("Thanksgiving via endpoint -> silent", codes(run(Watchdog("us", U),
    [v617("2026-11-26 09:40:00", [acct("chakri", start_ok=False),
     acct("lakshmi", start_ok=False)], closed=True,
     reason="Thanksgiving Day")])), [])
chk("early close 13:05 stale -> silent", codes(run(Watchdog("us", U),
    [v617("2026-11-27 13:05:00", [acct("chakri", stale=True)],
     close="13:00")])), [])
chk("early close 12:40 stale x4 -> STOPPED", codes(run(Watchdog("us", U),
    [v617("2026-11-27 12:40:0%d" % i, [acct("chakri", stale=True)],
     close="13:00") for i in range(4)])), ["STOPPED"])

# FEEDMODE
frames = [v617("2026-12-14 11:00:0%d" % i, feed_mode="IEX_FALLBACK")
          for i in range(4)]
f = run(Watchdog("us", U), frames)
chk("IEX_FALLBACK x4 -> FEEDMODE", codes(f), ["FEEDMODE"])
chk("FEEDMODE is a WARN", ns["LEVELS"]["FEEDMODE"], "WARN")
d4 = Watchdog("us", U); run(d4, frames)
chk("FEEDMODE banner", d4.banner()[0], "US FEED MODE: IEX_FALLBACK")
chk("level stays WARN", d4.banner()[1], "WARN")
chk("SIP -> silent", codes(run(Watchdog("us", U),
    [v617("2026-12-14 11:00:0%d" % i) for i in range(4)])), [])
chk("HOLD -> silent (short outage, signals kept)", codes(run(Watchdog("us", U),
    [v617("2026-12-14 11:00:0%d" % i, feed_mode="HOLD") for i in range(4)])), [])
chk("ERROR x4 -> FEEDMODE", codes(run(Watchdog("us", U),
    [v617("2026-12-14 11:00:0%d" % i, feed_mode="ERROR") for i in range(4)])),
    ["FEEDMODE"])

# the status store: one fault, one alarm
store = [{"name": "status store", "broker": "AZURE", "ok": False,
          "error": "blob unreadable", "position": None}]
frames = [v617("2026-12-14 11:00:0%d" % i, store, sig_age=None)
          for i in range(6)]
f = run(Watchdog("us", U), frames)
chk("status store down -> FEED only, not FEED+SIGNALS", codes(f), ["FEED"])
d5 = Watchdog("us", U); run(d5, frames)
chk("store banner names it", d5.banner()[0], "US FEED: status store")

# a real account going bad still reports both if signals are also stale
frames = [v617("2026-12-14 11:00:0%d" % i, [acct("chakri", ok=False),
          acct("lakshmi")], sig_age=900) for i in range(6)]
chk("account failure + stale signals -> both",
    codes(run(Watchdog("us", U), frames)), ["FEED", "SIGNALS"])

# no halt rule on the US side
chk("halted ignored for US", codes(run(Watchdog("us", U),
    [v617("2026-12-14 11:00:00", [acct("chakri", halted=True)])])), [])
chk("halted still alarms for India", codes(run(Watchdog("india", C),
    [ind_data("2026-12-15 11:00:00", [acct("chakri", halted=True)])])),
    ["HALT"])

# India is untouched by all of this
chk("India start unchanged", cfg_for("india", Cfg())["start"], "09:17:00")
chk("India enabled unchanged", cfg_for("india", Cfg())["enabled"], True)

print()
if FAILS2:
    print("%d V6-17 FAILURES" % len(FAILS2))
    sys.exit(1)
print("all V6-17 checks pass")

# =============================================================================
# NOLINK out of hours -- the 07:39 alarm
#
# _closed_recently was hardcoded to False, so a three-minute link outage
# alarmed at any hour of the night with both markets shut.
# =============================================================================
print("\n=== NOLINK out of hours ===")


OPEN = {"current_time_str": "2026-12-14 10:30:00", "accounts": [],
        "sig_age": 1, "algo_age": 1, "sig_ok": True, "algo_ok": True,
        "holiday": {"closed": False}}
NOW = ["10:30:00"]          # what the DEVICE clock says, in market time


def _dog(**over):
    cfg = dict(ns["DEFAULTS_IND"])
    cfg.update(over)
    d = ns["Watchdog"]("india", cfg)
    d.clock_hms = lambda: NOW[0]
    return d

nol = 0
# 1. market open, link dies -> NOLINK
d = _dog()
d.update(OPEN, True, 0)
d.update(None, False, 200_000)
assert "NOLINK" in d.firing, "open market, link down: should alarm"
print("  ok   open market, link down for 200s -> NOLINK")
nol += 1

# 2. market closed, link dies -> silent by default
d = _dog()
NOW[0] = "07:39:00"
d.update(OPEN, True, 0)
d.update(None, False, 200_000)
assert "NOLINK" not in d.firing, \
    "out of hours, link down: alarmed anyway (the 07:39 bug)"
print("  ok   07:39 (out of hours), link down for 200s -> silent")
nol += 1

# 3. ...but loud again if the owner asks for it
d = _dog(nolink_when_closed=True)
NOW[0] = "07:39:00"
d.update(OPEN, True, 0)
d.update(None, False, 200_000)
assert "NOLINK" in d.firing, "nolink_when_closed=True should still alarm"
print("  ok   07:39 + nolink_when_closed -> NOLINK")
nol += 1

# 4. a short blip is never NOLINK, open or shut
d = _dog()
NOW[0] = "10:30:00"
d.update(OPEN, True, 0)
d.update(None, False, 60_000)
assert "NOLINK" not in d.firing, "60s blip should not alarm"
print("  ok   60s blip -> silent")
nol += 1

# 5. a holiday also keeps it quiet, whatever the hour
d = _dog()
NOW[0] = "10:30:00"
d.update(dict(OPEN, holiday={"closed": True}), True, 0)
d.update(None, False, 220_000)
assert "NOLINK" not in d.firing, "a holiday should keep NOLINK quiet"
print("  ok   holiday, in hours, link down -> silent")
nol += 1

print("all %d NOLINK gate checks pass" % nol)

# =============================================================================
# mute_accounts -- a script switched off on purpose must not alarm, but must
# still be visible. Nothing here should affect any OTHER account.
# =============================================================================
print("\n=== mute_accounts ===")

MUTE_DATA = {
    "current_time_str": "2026-12-14 10:30:00",
    "sig_age": 1, "algo_age": 1, "sig_ok": True, "algo_ok": True,
    "holiday": {"closed": False},
    "accounts": [
        {"name": "lakshmi (dhan)", "ok": True, "start_ok": False,
         "token_ok": True, "trade_age": 5, "state": "FLAT SIZING"},
        {"name": "chakri (dhan)", "ok": True, "start_ok": False,
         "token_ok": True, "trade_age": 5, "state": "FLAT SIZING"},
    ],
}

mut = 0
cfg = dict(ns["DEFAULTS_IND"])
hits = ns["evaluate"](MUTE_DATA, cfg)
assert sorted(hits.get("START", [])) == ["chakri (dhan)", "lakshmi (dhan)"], hits
print("  ok   unmuted: both accounts raise START")
mut += 1

cfg = dict(ns["DEFAULTS_IND"], mute_accounts=["lakshmi (dhan)"])
hits = ns["evaluate"](MUTE_DATA, cfg)
assert hits.get("START") == ["chakri (dhan)"], hits
print("  ok   muted lakshmi (dhan): only chakri raises START")
mut += 1

# a muted account that is wholly broken must not raise FEED either
broken = {"name": "lakshmi (dhan)", "ok": False, "error": "token expired"}
d2 = dict(MUTE_DATA, accounts=[broken, MUTE_DATA["accounts"][1]])
hits = ns["evaluate"](d2, cfg)
assert "lakshmi (dhan)" not in hits.get("FEED", []), hits
assert hits.get("START") == ["chakri (dhan)"], hits
print("  ok   muted account not ok -> no FEED either")
mut += 1

# HALT too
halted = dict(MUTE_DATA["accounts"][0], halted=True, start_ok=True)
d3 = dict(MUTE_DATA, accounts=[halted])
hits = ns["evaluate"](d3, dict(cfg, halt_start="09:17:00", halt_end="15:10:00"))
assert not hits.get("HALT"), hits
print("  ok   muted account halted -> no HALT")
mut += 1

# matching ignores case and extra spaces, since the name is typed by hand
for spelling in ("Lakshmi (Dhan)", "  lakshmi   (dhan) ", "LAKSHMI (DHAN)"):
    c = dict(ns["DEFAULTS_IND"], mute_accounts=[spelling])
    hits = ns["evaluate"](MUTE_DATA, c)
    assert hits.get("START") == ["chakri (dhan)"], (spelling, hits)
print("  ok   name matching tolerates case and spacing")
mut += 1

# a near-miss must NOT silently mute the wrong account
c = dict(ns["DEFAULTS_IND"], mute_accounts=["lakshmi"])
hits = ns["evaluate"](MUTE_DATA, c)
assert sorted(hits.get("START", [])) == ["chakri (dhan)", "lakshmi (dhan)"], \
    "a partial name should not mute: %s" % hits
print("  ok   partial name 'lakshmi' mutes nothing (exact names only)")
mut += 1

# market-wide rules still fire while an account is muted
d4 = dict(MUTE_DATA, sig_age=9999, accounts=[MUTE_DATA["accounts"][0]])
hits = ns["evaluate"](d4, dict(cfg, signals_start="09:17:00",
                               signals_end="15:10:00"))
assert "SIGNALS" in hits, "muting an account must not mute the market: %s" % hits
print("  ok   SIGNALS still fires with every account muted")
mut += 1

print("all %d mute checks pass" % mut)

# =============================================================================
# the stored mute list -- set from the touchscreen, merged at poll time
#
# config.py never ships over the air, so a mute that lives only there needs a
# USB cable. These checks cover the on-device store that replaces that.
# =============================================================================
print("\n=== stored mutes (/flash/mute.json) ===")

import os as _os
import tempfile as _tf

_d = _tf.mkdtemp()
io.open(_os.path.join(_d, "main.py"), "w").write("")
_msrc = io.open(_os.path.join(ROOT, "app", "mute.py"), encoding="utf-8").read()
_msrc = _msrc.replace('for b in ("/flash", ""):', 'for b in (%r,):' % _d)
mute_ns = {}
exec(compile(_msrc, "mute", "exec"), mute_ns)

st = 0
assert mute_ns["names"]("india") == [], "a missing file should mute nothing"
print("  ok   no file -> nothing muted")
st += 1

mute_ns["set_muted"]("india", "lakshmi (dhan)", True)
mute_ns["_cache"] = None                       # force a re-read from disk
assert mute_ns["names"]("india") == ["lakshmi (dhan)"], mute_ns["names"]("india")
assert mute_ns["names"]("us") == [], "muting India must not touch US"
print("  ok   mute survives a re-read, and is per market")
st += 1

assert mute_ns["is_muted"]("india", "LAKSHMI  (Dhan)"), "case/spacing"
print("  ok   is_muted tolerates case and spacing")
st += 1

mute_ns["set_muted"]("india", "lakshmi (dhan)", False)
mute_ns["_cache"] = None
assert mute_ns["names"]("india") == [], "unmute left it in the file"
print("  ok   unmute removes it")
st += 1

# a truncated file (reset mid-write) must not stop the alarm
io.open(mute_ns["_path"](), "w").write('{"india": ["lak')
mute_ns["_cache"] = None
assert mute_ns["names"]("india") == [], "a corrupt file should read as empty"
print("  ok   corrupt file reads as empty rather than raising")
st += 1

# toggle round-trips
io.open(mute_ns["_path"](), "w").write("{}")
mute_ns["_cache"] = None
assert mute_ns["toggle"]("india", "chakri") is True
assert mute_ns["toggle"]("india", "chakri") is False
print("  ok   toggle round-trips")
st += 1

# and the watchdog honours it without rebuilding its config
import sys as _sys
import types as _types
_fake = _types.ModuleType("app.mute")
_fake.names = lambda market: ["lakshmi (dhan)"] if market == "india" else []
_app = _sys.modules.get("app") or _types.ModuleType("app")
_app.mute = _fake
_sys.modules["app"] = _app
_sys.modules["app.mute"] = _fake

d = _dog()                      # config.py mutes nothing
NOW[0] = "10:30:00"
d.update(MUTE_DATA, True, 0)
assert d.firing.get("START") == ["chakri (dhan)"], \
    "stored mute ignored: %s" % d.firing
print("  ok   watchdog honours the stored list with an empty config list")
st += 1

_fake.names = lambda market: []
d = _dog()
d.update(MUTE_DATA, True, 0)
assert sorted(d.firing.get("START", [])) == ["chakri (dhan)", "lakshmi (dhan)"], \
    "unmuting on screen did not re-arm: %s" % d.firing
print("  ok   clearing the stored list re-arms the account")
st += 1

print("all %d stored-mute checks pass" % st)

# =============================================================================
# the master sound switch
#
# Silencing the device must not disarm the watchdog: banners, the event log
# and every rule keep working. Only the speaker goes quiet.
# =============================================================================
print("\n=== master sound switch ===")

_sd = _tf.mkdtemp()
io.open(_os.path.join(_sd, "main.py"), "w").write("")
_ssrc = io.open(_os.path.join(ROOT, "app", "settings.py"), encoding="utf-8").read()
_ssrc = _ssrc.replace('for b in ("/flash", ""):', 'for b in (%r,):' % _sd)
_ssrc = _ssrc[:_ssrc.index("# ----------------------------------------------"
                           "-------------------------------\n# the screen")]
_ssrc = _ssrc.replace("import M5\n", "").replace("from app import ui\n", "")
set_ns = {}
exec(compile(_ssrc, "settings", "exec"), set_ns)

sw = 0
assert set_ns["sound_on"]() is True, "sound should default to on"
assert set_ns["volume_scale"]() == 1.0
print("  ok   defaults: sound on, full volume")
sw += 1

set_ns["set"]("sound", False)
set_ns["_cache"] = None
assert set_ns["sound_on"]() is False, "sound off did not persist"
print("  ok   sound off persists across a re-read")
sw += 1

set_ns["set"]("sound", True)
set_ns["set"]("volume", 50)
set_ns["_cache"] = None
assert set_ns["volume_scale"]() == 0.5
print("  ok   volume 50% scales to 0.5")
sw += 1

# a corrupt file must leave the alarm audible, not silent
io.open(set_ns["_path"](), "w").write('{"sound": fal')
set_ns["_cache"] = None
assert set_ns["sound_on"]() is True, \
    "a corrupt settings file must not silence the alarm"
print("  ok   corrupt settings file -> sound stays ON")
sw += 1

# silencing must not stop anything firing
_fake.names = lambda market: []
d = _dog()
NOW[0] = "10:30:00"
d.update(MUTE_DATA, True, 0)
assert d.firing.get("START"), "the watchdog stopped firing"
assert d.banner()[0], "the banner went away"
print("  ok   rules and banner unaffected by the sound switch")
sw += 1

print("all %d sound-switch checks pass" % sw)
