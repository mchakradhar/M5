"""The alarm's sound path, off the device.

The watchdog logic was always right -- both screens showed the banner. What
failed was the beep: three tone() calls fired back to back, each cutting the
last off after 80 ms. That is a click on the CoreS3's buzzer and nothing at
all on the Tab5's speaker. These checks pin the durations."""
import io
import os
import sys
import time as _t
import types

ROOT = os.path.dirname(os.path.abspath(__file__))

played = []
fake_ui = types.SimpleNamespace(
    beep=lambda f, ms, v=60: (played.append((f, ms, v)), True)[1],
    play=lambda seq, vol=255: [played.append((f, ms, vol)) for f, ms in seq],
    wake=lambda s: None)
appmod = types.ModuleType('app')
appmod.ui = fake_ui
sys.modules['app'] = appmod
sys.modules['app.ui'] = fake_ui

# MicroPython's ticks_* are not in CPython's time
mtime = types.ModuleType('time')
mtime.ticks_ms = lambda: int(_t.time() * 1000)
mtime.ticks_diff = lambda a, b: a - b
mtime.ticks_add = lambda a, b: a + b
mtime.sleep_ms = lambda ms: None
mtime.sleep = lambda s: None
mtime.time = _t.time
mtime.localtime = _t.localtime
sys.modules['time'] = mtime

src = io.open(os.path.join(ROOT, 'app', 'alarm.py'), encoding='utf-8').read()
ns = {}
exec(compile(src, 'alarm', 'exec'), ns)


class Dog:
    def __init__(self, tone, firing=None):
        self.cfg = {"volume": 100, "tone": tone}
        self.firing = {"STOPPED": ["lakshmi"]} if firing is None else firing

    def sounding(self, now):
        return bool(self.firing)


checks = 0
for tone, label in (("ind", "India"), ("us", "US")):
    played.clear()
    ns['_last_sound_ms'] = 0
    ns['tick_sound']([Dog(tone)], 10_000, None)
    assert played, "%s alarm produced no sound at all" % label
    short = [p for p in played if p[1] < 200]
    assert not short, \
        "%s: tones under 200ms are the bug just fixed: %s" % (label, short)
    quiet = [p for p in played if p[2] < 200]
    assert not quiet, "%s: alarm volume too low: %s" % (label, quiet)
    print("  %-6s %d tones, %d ms of sound, vol %d"
          % (label, len(played), sum(p[1] for p in played), played[0][2]))
    checks += 1

# the two markets must not sound the same
played.clear()
ns['_last_sound_ms'] = 0
ns['tick_sound']([Dog("ind")], 10_000, None)
ind = [p[0] for p in played]
played.clear()
ns['_last_sound_ms'] = 0
ns['tick_sound']([Dog("us")], 10_000, None)
us = [p[0] for p in played]
assert ind != us, "India and US alarms are indistinguishable"
print("  tones differ: India %s vs US %s" % (ind, us))
checks += 1

# the all-clear is quieter and shorter than the alarm
played.clear()
ns['_was_firing'] = True
ns['tick_sound']([Dog("ind", firing={})], 20_000, None)
assert played, "no all-clear played"
assert played[0][2] < 200, "the all-clear should be quieter than the alarm"
print("  clear  %d tones, %d ms, vol %d"
      % (len(played), sum(p[1] for p in played), played[0][2]))
checks += 1

# repeats are rate-limited, not fired every loop
played.clear()
ns['_last_sound_ms'] = 0
d = Dog("ind")
ns['tick_sound']([d], 10_000, None)
first = len(played)
ns['tick_sound']([d], 10_100, None)      # 100 ms later
assert len(played) == first, "alarm re-fires on every loop"
ns['tick_sound']([d], 12_100, None)      # 2.1 s later
assert len(played) > first, "alarm never repeats"
print("  repeat gate: silent at +100ms, sounds again at +2.1s")
checks += 1

print("\nall %d sound checks pass" % checks)
