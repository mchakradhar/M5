# =============================================================================
# config.py  --  ONE file, BOTH devices. DEVICE-LOCAL, never shipped over the
# air, never committed.
#
# Copy the same file to the Tab5 and to the CoreS3 Lite. Each works out which
# machine it is at boot and reads only its own block, so the Wi-Fi password
# and the dashboard URLs are written once and cannot drift apart.
#
#   install.py COM7            -> Tab5
#   install.py COM9 --cores3   -> CoreS3 Lite
#
# Both get this identical file.
# =============================================================================

# -----------------------------------------------------------------------------
# Which machine is this?
#
# Three ways, in order, so neither a missing file nor an unknown board can
# leave it guessing:
#
#   1. DEVICE_OVERRIDE below, if you set it.
#   2. id.py -- one line, written by install.py, never shipped over the air.
#      This is the one that normally decides.
#   3. what MicroPython reports, as a backstop. The Tab5 is the only
#      ESP32-P4 here and the CoreS3 Lite the only ESP32-S3.
#
# id.py looks like this, and install.py writes it for you:
#
#       # written by install.py -- do not ship over the air
#       DEVICE = "TAB5"        # or "CORES3"
# -----------------------------------------------------------------------------
DEVICE_OVERRIDE = None          # "tab5" or "cores3" to force it

_NAMES = {"tab5": "tab5", "m5tab5": "tab5", "tab": "tab5",
          "cores3": "cores3", "m5cores3": "cores3", "cores3lite": "cores3",
          "cores3_lite": "cores3", "s3": "cores3"}


def _from_id():
    try:
        import id as dev_id
    except Exception:
        return None
    name = str(getattr(dev_id, "DEVICE", "")).strip().lower().replace("-", "")
    return _NAMES.get(name)


def _from_hardware():
    import sys
    marks = []
    for get in (lambda: sys.implementation._build,        # "M5STACK_Tab5"
                lambda: sys.implementation._machine,
                lambda: __import__("os").uname().machine):
        try:
            marks.append(str(get()))
        except Exception:
            pass
    blob = " ".join(marks).lower()

    if "tab5" in blob:
        return "tab5", blob
    if "cores3" in blob or "core s3" in blob:
        return "cores3", blob
    if "esp32p4" in blob or "esp32-p4" in blob:
        return "tab5", blob
    if "esp32s3" in blob or "esp32-s3" in blob:
        return "cores3", blob

    # last resort: the screen. main.py calls M5.begin() before importing this,
    # so the panel is already up.
    try:
        import M5
        return ("tab5" if M5.Lcd.width() >= 640 else "cores3"), blob + " [screen]"
    except Exception:
        return None, blob


if DEVICE_OVERRIDE:
    DEVICE, _HOW = DEVICE_OVERRIDE, "DEVICE_OVERRIDE"
else:
    DEVICE, _HOW = _from_id(), "id.py"
    if DEVICE is None:
        DEVICE, _seen = _from_hardware()
        _HOW = "hardware (%s)" % _seen

if DEVICE not in ("tab5", "cores3"):
    # Guessing here would hand the device the wrong OTA file set and send it
    # into a crash-and-rollback loop, so stop with something readable.
    raise ValueError("cannot tell which device this is (%s). "
                     "Set DEVICE_OVERRIDE at the top of config.py." % _HOW)

print("[config] device: %s  (by %s)" % (DEVICE, _HOW))

_TAB5 = DEVICE == "tab5"

# =============================================================================
# SHARED -- edit these. They are the same on both devices.
# =============================================================================

# --- Wi-Fi -----------------------------------------------------------------
# Tried in order at boot. Networks added from the on-screen picker are saved
# to the device and tried before these.
WIFI_LIST = [
    {"ssid": "lilarecha_iot", "password": "YOUR_PASSWORD"},
    {"ssid": "YOUR_PHONE_HOTSPOT", "password": "YOUR_HOTSPOT_PASSWORD"},
]

# --- Data feeds ------------------------------------------------------------
INDIA = {
    "url": "https://YOUR-APP.azurewebsites.net/livedata2/",
    "headers": {},
    "refresh_s": 30,
    "mv_limit": 200,
}

US = {
    "url": "https://YOUR-US-APP.azurewebsites.net/livedata_us/",
    "headers": {},
    "refresh_s": 30,
    "mv_limit": 200,
}

# --- Over-the-air updates --------------------------------------------------
# The manifest and bundle names are set per device further down: the two
# machines carry different file sets and must not pull each other's.
OTA = {
    "enabled": True,
    "private": False,
    "raw_base": "https://raw.githubusercontent.com/mchakradhar/M5/main",
    "owner": "mchakradhar",
    "repo": "M5",
    "branch": "main",
    "token": None,
    "check_on_boot": True,
    "check_interval_min": 15,
}

# --- Watchdog alarms -------------------------------------------------------
# Specs: claude/tab5-india-alarm-spec-14-dec-2026.md
#        claude/tab5-us-alarm-spec-14-dec-2026.md
# Any key left out falls back to the defaults in app/alarm.py.
# quiet = codes that show a banner but make no sound.
# Codes: START STOPPED SIGNALS HALT FEED NOLINK LOGIN KEYS FEEDMODE MAINS
ALARM_IND = {
    "enabled": True,
    "start": "09:17:00",
    "end": "15:10:00",
    "sig_max_age": 300,
    "repeat_after_touch_min": 10,
    "volume": 100,
    "quiet": [],                 # whole rule types to ignore, e.g. ["HALT"]
    # Accounts the watchdog ignores, by the name the dashboard shows. They
    # still appear on screen with all their data and a MUTED chip -- this
    # only stops them raising alarms. For a script deliberately switched
    # off, so it does not cry NOT STARTED every morning.
    "mute_accounts": [],         # e.g. ["lakshmi (dhan)"]
    # raise NOLINK while this market is out of hours? Default: log it, do
    # not sound it -- there is nothing to do about it before the open.
    "nolink_when_closed": False,
}

# "auto" = on as soon as /livedata_us/ sends a holiday object (dashboard
# V6-17 onwards). 09:37 because the F script's first status is about 09:35.
ALARM_US = {
    "enabled": "auto",
    "start": "09:37:00",
    "end": "15:45:00",
    "sig_max_age": 420,
    "repeat_after_touch_min": 10,
    "volume": 100,
    "quiet": [],
}

# --- Market hours ----------------------------------------------------------
INDIA_TZ_OFFSET = 19800          # India has no daylight saving
NY_TZ_AUTO_DST = True            # New York works itself out; see app/net.py
NY_TZ_OFFSET = -18000            # only used when NY_TZ_AUTO_DST is False

INDIA_OPEN = (9, 15)
INDIA_CLOSE = (15, 30)
US_OPEN = (9, 30)
US_CLOSE = (16, 0)

# --- Time sync -------------------------------------------------------------
NTP_HOST = "pool.ntp.org"
NTP_SYNC_INTERVAL_SEC = 21600

# --- Totals strip ----------------------------------------------------------
# show_reseed: the red "RESEED: <accounts>" line under the book totals. Worth
# having on the Tab5, where it is the one field that asks you to do something.
# Left out on a small screen by default, where it crowds everything else.
TOTALS = {
    "show_reseed": None,          # None = on for the Tab5, off for the CoreS3
}

# --- Alerts ----------------------------------------------------------------
ALERTS = {
    "beep_on_signal_change": False,
    "beep_on_stale": False,
    "beep_volume": 60,
}

# =============================================================================
# PER DEVICE -- rarely touched. Each machine reads only its own column.
# =============================================================================

THEME = "dark"

# --- Screen ---------------------------------------------------------------
# ROTATION: 0 and 2 are portrait, 1 and 3 landscape. Going from 1 to 0 turns
# the picture a quarter turn one way, 1 to 3 the other -- if 0 comes out
# upside down for how the device sits, use 2 (and 3 in place of 1).
#
# Brightness is 0-255.
#   brightness        the resting level
#   touch_brightness  while you are actually looking; any touch lifts it here,
#                     and an alarm does too
#   touch_seconds     how long it stays up before settling back
#   dim_brightness    during quiet hours (see QUIET_HOURS below)
DISPLAY = {
    "brightness": 200,
    "touch_brightness": 255,
    "touch_seconds": 20,
    "dim_brightness": 60,
}

if _TAB5:
    # --- M5Stack Tab5, 1280x720, mains powered ------------------------------
    ROTATION = 1                 # landscape
    BRIGHTNESS = DISPLAY["brightness"]
    OTA["manifest"] = "manifest.json"
    OTA["bundle"] = "bundle.json"

    HOME = {
        "auto_select_s": 30,
        "default": "india",
        # hand the screen back to the chooser when the OTHER market opens,
        # so the Tab5 does not sit on India all through the US session
        "auto_switch": True,
        # a market picked by hand sticks this long before auto_switch applies
        "manual_hold_min": 60,
    }

    # India time, from the device's own clock. Set enabled False to hold one
    # brightness all day.
    QUIET_HOURS = {
        "enabled": True,
        "bright_from": "08:45",
        "bright_to": "15:45",
    }

else:
    # --- M5Stack CoreS3 Lite, 320x240, battery module -----------------------
    # The status board. Mains loss is an alarm here: when the power goes the
    # Tab5 dies silently and its watchdog with it, while this one keeps
    # running on the 1500 mAh module and can say so.
    ROTATION = 0                 # a quarter turn; try 2 if it lands inverted
    BRIGHTNESS = DISPLAY["brightness"]
    OTA["manifest"] = "manifest_cores3.json"
    OTA["bundle"] = "bundle_cores3.json"

    HOME = {"auto_select_s": 0, "default": "india"}   # no chooser on this one

    QUIET_HOURS = {"enabled": False}      # it is a status light; keep it lit

    STATUS = {
        "mains_alarm": True,
        "low_battery_pct": 20,
    }
