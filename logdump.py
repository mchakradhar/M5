"""logdump.py -- read the device's event log over the cable.

    .venv\\Scripts\\python.exe -m mpremote connect COM14 resume run logdump.py

Prints a readable summary first (what alarmed, when, and what the state was),
then the raw JSON lines so nothing is lost. Add nothing to this file that
writes to the device: it is a reader.

To wipe the log afterwards:
    mpremote connect COM14 resume exec "from app import alog; alog.init(); alog.clear()"
"""
import sys

sys.path.insert(0, "/flash")

try:
    from app import alog
except Exception as e:                                  # pragma: no cover
    print("cannot import app.alog:", e)
    raise SystemExit

alog.init()
print("=== files ===")
for path, n in alog.size():
    print("  %-22s %7d bytes" % (path, n))

N = 300
lines = alog.tail(N, alog.PREV) + alog.tail(N)
print("\n=== %d events (oldest first) ===" % len(lines))

INTERESTING = ("alarm", "clear", "silenced", "boot", "ota_installed",
               "ota_fail", "fetch_fail", "fetch_ok", "nolink_quiet")


def field(line, key):
    """Pull one value out without a JSON parser -- ujson is on the device,
    but a half-written last line should not stop the dump."""
    tag = '"%s":' % key
    i = line.find(tag)
    if i < 0:
        return None
    j = i + len(tag)
    if j < len(line) and line[j] == '"':
        k = line.find('"', j + 1)
        return line[j + 1:k] if k > 0 else None
    k = j
    while k < len(line) and line[k] not in ",}":
        k += 1
    return line[j:k]


print("\n--- summary ---")
shown = 0
for ln in lines:
    ev = field(ln, "ev")
    if ev not in INTERESTING:
        continue
    t = field(ln, "t")
    dev = field(ln, "dev")
    bits = []
    for k in ("market", "code", "names", "name", "level", "reason", "err",
              "version", "fails", "down_s", "held_s", "gap_s", "link_gap_s",
              "closed", "sig_age", "rssi", "ssid", "reset_cause", "speaker",
              "note"):
        v = field(ln, k)
        if v not in (None, "", "null"):
            bits.append("%s=%s" % (k, v))
    print("%-19s %-7s %-13s %s" % (t or "?", dev or "?", ev, "  ".join(bits)))
    shown += 1

if not shown:
    print("  (nothing yet -- the log starts at the next boot)")

print("\n--- raw ---")
for ln in lines:
    print(ln)
