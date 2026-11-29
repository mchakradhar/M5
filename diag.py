"""diag.py -- find out why writes fail from inside the app.

    .venv\\Scripts\\python.exe -m mpremote connect COM14 resume run diag.py

Prints filesystem facts, then reproduces the write loop under the same
conditions the updater runs in (Wi-Fi up, display up, ~55KB held in RAM).
Writes only into /_diag, and removes it at the end.
"""
import gc
import os
import sys


def line(*a):
    print(*a)


def space(tag):
    for mp in ("/", "/flash", "/sd", ""):
        try:
            st = os.statvfs(mp or "/")
            line("  statvfs(%r): bsize=%d blocks=%d bfree=%d bavail=%d"
                 % (mp, st[0], st[2], st[3], st[4]))
        except Exception as e:
            line("  statvfs(%r): %s" % (mp, e))


def rt(p):
    try:
        st = os.stat(p)
    except OSError:
        return
    if st[0] & 0x4000:
        for n in os.listdir(p):
            rt(p + "/" + n)
        os.rmdir(p)
    else:
        os.remove(p)


line("=== platform ===")
line(" ", sys.implementation)
try:
    line("  uname:", os.uname())
except Exception:
    pass

line("=== filesystem ===")
space("start")
line("  listdir('/'):", os.listdir("/"))
try:
    line("  mounts:", [m for m in os.ilistdir("/")][:20])
except Exception:
    pass

line("=== memory ===")
gc.collect()
line("  free:", gc.mem_free(), " alloc:", gc.mem_alloc())

line("=== wifi ===")
try:
    import network
    w = network.WLAN(network.STA_IF)
    line("  active:", w.active(), " connected:", w.isconnected())
except Exception as e:
    line("  n/a:", e)

line("=== write loop (the actual test) ===")
# hold roughly a bundle's worth of data in RAM, as the updater does
ballast = {"f%02d" % i: ("x" * 5500).encode() for i in range(10)}
gc.collect()
line("  holding %d bytes of ballast; free now %d"
     % (sum(len(v) for v in ballast.values()), gc.mem_free()))

rt("/_diag")
try:
    os.mkdir("/_diag")
except OSError:
    pass

written = 0
for i, (k, data) in enumerate(sorted(ballast.items())):
    p = "/_diag/%s.bin" % k
    try:
        with open(p, "wb") as f:
            f.write(data)
        written += 1
    except Exception as e:
        line("  FAILED at file %d (%s): %r" % (i + 1, p, e))
        line("  free mem at failure:", gc.mem_free())
        space("at failure")
        break
    gc.collect()
else:
    line("  all %d files written OK" % written)

line("  wrote %d of %d" % (written, len(ballast)))
space("after")

line("=== same loop with wifi off ===")
rt("/_diag")
try:
    os.mkdir("/_diag")
except OSError:
    pass
try:
    import network
    w = network.WLAN(network.STA_IF)
    w.active(False)
    line("  wifi deactivated")
except Exception as e:
    line("  could not deactivate:", e)

gc.collect()
written2 = 0
for i, (k, data) in enumerate(sorted(ballast.items())):
    try:
        with open("/_diag/%s.bin" % k, "wb") as f:
            f.write(data)
        written2 += 1
    except Exception as e:
        line("  FAILED at file %d: %r" % (i + 1, e))
        break
    gc.collect()
else:
    line("  all %d files written OK with wifi off" % written2)

rt("/_diag")
line("=== done; /_diag removed ===")
