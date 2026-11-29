# =============================================================================
# config.py  --  DEVICE-LOCAL. Never in the repo, never touched by OTA.
#
# This is the only file holding secrets. Install it by hand once; every
# future update leaves it alone.
# =============================================================================

# --- Display ---------------------------------------------------------------
ROTATION   = 1        # 1 = landscape 1280x720
BRIGHTNESS = 130      # 0-255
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
# Offsets in seconds from UTC. NY is -5 standard / -4 daylight; set it when
# the US clocks change, or leave it and accept an hour's drift in the auto-pick.
INDIA_TZ_OFFSET = 19800
NY_TZ_OFFSET    = -18000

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
