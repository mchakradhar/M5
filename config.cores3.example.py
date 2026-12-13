# =============================================================================
# config.py for the CoreS3 Lite status board  --  DEVICE-LOCAL. Never in the repo, never touched by OTA.
#
# This is the only file holding secrets. Install it by hand once; every
# future update leaves it alone.
# =============================================================================

# --- Display ---------------------------------------------------------------
ROTATION   = 1        # 1 = landscape 320x240
BRIGHTNESS = 120      # 0-255
THEME      = "dark"   # "dark" or "light"

# --- Wi-Fi -----------------------------------------------------------------
# Tried in order at boot. Networks you add from the on-screen picker are saved
# to /networks.json and tried before these.
WIFI_LIST = [
    {"ssid": "lilarecha",   "password": "YOUR_HOME_PASSWORD"},
    {"ssid": "YOUR_PHONE_HOTSPOT", "password": "YOUR_HOTSPOT_PASSWORD"},
]

# --- Over-the-air updates --------------------------------------------------
# Public repo: no token, no expiry, nothing secret on the device.
# raw_base is the raw.githubusercontent.com path to the branch root.
#
# If you ever switch the repo to private, set private=True and fill in
# owner/repo/branch/token -- private files come from the GitHub Contents API,
# because raw.githubusercontent.com will not serve them with a token. The
# token must be fine-grained, this repo only, Contents: Read-only.
OTA = {
    "enabled": True,
    "private": False,

    # THE LINE THAT MAKES THIS A CoreS3: it pulls its own, smaller file set.
    # Leave these out on the Tab5, which uses manifest.json / bundle.json.
    "manifest": "manifest_cores3.json",
    "bundle": "bundle_cores3.json",

    "raw_base": "https://raw.githubusercontent.com/mchakradhar/M5/main",

    # only used when private=True
    "owner":  "mchakradhar",
    "repo":   "M5",
    "branch": "main",
    "token":  None,

    "check_on_boot": True,
    "check_interval_min": 15,   # also polled while the app runs
}

# --- Data feeds ------------------------------------------------------------
INDIA = {
    "url": "https://YOUR-APP.azurewebsites.net/livedata2/",
    "headers": {},              # {"X-Dash-Key": "..."} if you set TAB5_KEY
    "refresh_s": 30,
    "mv_limit": 200,            # keep equal to IND_MV_LIMIT_DEFAULT
}

US = {
    "url": "https://YOUR-APP.azurewebsites.net/livedata_us/",
    "headers": {},
    "refresh_s": 30,
    "mv_limit": 200,
}

# --- Market hours, for the home screen's auto-pick -------------------------
# India has no DST, so its offset is constant.
INDIA_TZ_OFFSET = 19800

# New York is handled automatically: second Sunday in March to first Sunday
# in November. Set NY_TZ_AUTO_DST = False to pin NY_TZ_OFFSET yourself.
NY_TZ_AUTO_DST  = True
NY_TZ_OFFSET    = -18000        # only used when NY_TZ_AUTO_DST is False

INDIA_OPEN  = (9, 15)
INDIA_CLOSE = (15, 30)
US_OPEN     = (9, 30)
US_CLOSE    = (16, 0)

# --- Home screen -----------------------------------------------------------
HOME = {
    "auto_select_s": 30,        # countdown before it picks for you
    "default": "india",         # used when neither market is open
}

# --- Time sync -------------------------------------------------------------
NTP_HOST = "pool.ntp.org"
NTP_SYNC_INTERVAL_SEC = 21600

# --- Alerts ----------------------------------------------------------------
ALERTS = {
    "beep_on_signal_change": False,
    "beep_on_stale": False,
    "beep_volume": 60,
}

# --- Quiet hours (IST) -----------------------------------------------------
QUIET_HOURS = {
    "enabled": True,
    "bright_from": "08:45",
    "bright_to": "15:45",
    "dim_brightness": 25,
}


# --- Watchdog alarms -------------------------------------------------------
# Sounds when the trading scripts are not running, so a failed morning is
# noticed in minutes rather than the next day. Specs:
#   claude/tab5-india-alarm-spec-14-dec-2026.md
#   claude/tab5-us-alarm-spec-14-dec-2026.md
#
# Both blocks are OPTIONAL. Leave them out entirely and the device uses the
# defaults in app/alarm.py: India on, US off. Name only the keys you want to
# change.
#
# quiet = codes that show a banner but make no sound, e.g.
#   ["STOPPED", "SIGNALS"] to let only START wake you at night.
# Codes: START STOPPED SIGNALS HALT FEED NOLINK LOGIN KEYS

ALARM_IND = {
    "enabled": True,
    "start": "09:17:00",          # START / STOPPED / FEED from here (IST)
    "end": "15:10:00",            # nothing after this: the scripts stop 15:12
    "sig_max_age": 300,
    "stale_polls": 4,             # polls in a row before STOPPED / SIGNALS
    "feed_polls": 6,
    "repeat_after_touch_min": 10, # 0 = do not repeat that day
    "volume": 100,
    "quiet": [],
}

# "auto" = switches itself on as soon as /livedata_us/ sends a holiday object,
# which is dashboard V6-17 onwards. No cable needed: config.py is not shipped
# over the air, so anything requiring a hand edit here would need one.
# Set True to force it on, False to force it off.
ALARM_US = {
    "enabled": "auto",
    "start": "09:37:00",          # ET. The F script's first status is ~09:35
    "end": "15:45:00",
    "sig_max_age": 420,           # the signal file is rewritten every minute
    "stale_polls": 4,
    "feed_polls": 6,
    "repeat_after_touch_min": 10,
    "volume": 100,
    "quiet": [],
}


# --- CoreS3 Lite status board ----------------------------------------------
# Mains loss is an alarm on this device: when the power goes the Tab5 dies
# silently and its watchdog goes with it, while this one keeps running on the
# 1500 mAh module for roughly eight hours and can say so.
STATUS = {
    "mains_alarm": True,
    "low_battery_pct": 20,     # a warning below this while on battery
}
