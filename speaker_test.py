"""speaker_test.py -- find out how to make a noise on this board.

Run it over the cable:

    .venv\\Scripts\\python.exe -m mpremote connect COM14 resume run speaker_test.py

It lists what the firmware actually binds, then tries each way of producing
a tone with a pause between them, saying what it is about to do first. Note
which ones you HEAR -- an attempt that raises nothing has still not
necessarily made a sound, which is the whole reason the alarm was silent on
one device and not the other.
"""
import time

try:
    import M5
except Exception as e:                                  # pragma: no cover
    print("no M5 module:", e)
    raise SystemExit


def line(*a):
    print(*a)
    time.sleep_ms(80) if hasattr(time, "sleep_ms") else time.sleep(0.08)


def members(obj, name):
    if obj is None:
        line("  %s: MISSING" % name)
        return []
    ms = sorted(d for d in dir(obj) if not d.startswith("_"))
    line("  %s: %s" % (name, ",".join(ms) if ms else "(nothing)"))
    return ms


line("=== what this firmware binds ===")
spk = getattr(M5, "Speaker", None)
mic = getattr(M5, "Mic", None)
members(spk, "M5.Speaker")
members(mic, "M5.Mic")
try:
    import machine
    line("  machine: %s" % ",".join(
        n for n in ("PWM", "DAC", "I2S") if hasattr(machine, n)))
except Exception as e:
    line("  machine: %s" % e)

if spk is None:
    line("\nM5.Speaker is not bound -- nothing here can make a tone.")
    raise SystemExit


def attempt(label, fn):
    line("\n--- %s ---" % label)
    line("    listen now...")
    time.sleep(1)
    try:
        fn()
        line("    no error raised")
    except Exception as e:
        line("    raised: %r" % (e,))
    time.sleep(1)


# 1. straight at it, the way the firmware shipped
attempt("1. setVolume(255) + tone(2000, 400)",
        lambda: (getattr(spk, "setVolume", lambda v: None)(255),
                 spk.tone(2000, 400)))

# 2. close the mic first -- Tab5 shares one I2S bus between mic and speaker,
#    and on a shared bus the speaker cannot start while the mic holds it
def with_mic_closed():
    end = getattr(mic, "end", None)
    if end:
        end()
    begin = getattr(spk, "begin", None)
    if begin:
        begin()
    sv = getattr(spk, "setVolume", None)
    if sv:
        sv(255)
    spk.tone(2000, 400)


attempt("2. Mic.end() + Speaker.begin() + tone(2000, 400)", with_mic_closed)

# 3. percentage volume, which some builds use instead
def pct():
    fn = getattr(spk, "setVolumePercentage", None)
    if fn is None:
        raise OSError("setVolumePercentage not bound")
    fn(100)
    spk.tone(1500, 400)


attempt("3. setVolumePercentage(100) + tone(1500, 400)", pct)

# 4. a long low tone -- a tiny speaker can be inaudible at 2 kHz but fine
#    lower down, which would look like silence without being a fault
attempt("4. tone(880, 900) -- long and low",
        lambda: spk.tone(880, 900))

# 5. anything else the firmware offers
for name in ("playWav", "playWavFile", "playRaw", "playMelody", "beep"):
    fn = getattr(spk, name, None)
    if fn:
        line("\n  (also bound: %s)" % name)

line("\n=== done ===")
line("Tell me which numbered attempt you could HEAR, and paste the lines above.")
