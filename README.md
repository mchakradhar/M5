# Tab5 Ladder Room — firmware

MicroPython for an M5Stack Tab5 (ESP32-P4, UIFlow2 v2.5.5, 1280×720) that
shows the India and US trading dashboards and updates itself over Wi-Fi.

## How updating works

The device polls `manifest.json` in this repo. When `version` changes it
downloads the listed files, checks each against its SHA-256, and only then
swaps them in and resets. Lose Wi-Fi mid-download and nothing is touched.

```
edit code  →  python release.py  →  push  →  device updates itself
```

No cable, no IDE, no LAN — it works on any network with internet, which is
the point: the device can travel.

## Files

| File | Ships OTA? | Notes |
| --- | --- | --- |
| `main.py` | **no** | Recovery file, in UIFlow2's user-program slot. Cable only, so a bad push can't kill it. |
| `config.py` | **no** | Your Wi-Fi, repo URL, dashboard URLs. Lives only on the device. |
| `ota.py` | yes | Manifest check, verify, install, rollback |
| `wifi_setup.py` | yes | On-screen network picker + keyboard |
| `app/ui.py` | yes | Guarded M5GFX drawing layer |
| `app/net.py` | yes | HTTP, NTP, market hours |
| `app/home.py` | yes | US / India chooser, 30s auto-select |
| `app/india.py` | yes | Ladder Room screen (`/livedata2/`) |
| `app/us.py` | yes | US screen (`/livedata_us/`) |

## First install (once, by cable)

```
copy config.example.py config.py      # then fill it in
.venv\Scripts\python.exe install.py COM10
```

Find the port with `.venv\Scripts\python.exe -m serial.tools.list_ports`.

## Releasing

```
python release.py
```

Regenerates `manifest.json` with a timestamp version, commits and pushes. It
refuses to release if any shipped file fails to compile.

## When something goes wrong

**App crashes three times within 20s of boot** → `ota.py` rolls back to the
previous version automatically. Nothing for you to do.

**Device won't boot at all** → hold a finger on the screen while powering on.
Safe mode skips the app and runs only Wi-Fi + OTA, so a fixed version can
still arrive over the air.

**Totally stuck** → cable, then `install.py COM10 --wipe`.

**Really totally stuck** → HOLD the power button for BOOT mode and
reflash UIFlow2 with M5Burner. The chip is always reachable this way.

## On-screen controls

- **Home** — tap a panel to pick a market; bottom-left for Wi-Fi, bottom-right to reboot
- **India / US** — tap the header to go home, tap anywhere else to refresh now

## The US endpoint

`app/us.py` expects `/livedata_us/` to return the same JSON shape as
`/livedata2/`, with `current_time_str` in ET and an optional `symbol` on each
signal row. Until that route exists the screen shows a "not live yet" panel
and retries every 15 seconds — it is safe to ship before the server side is
ready.
