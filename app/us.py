# =============================================================================
# app/us.py  --  the US market screen
#
# Reuses the India renderer (app/india.py) with US labels and currency, so any
# layout fix lands on both screens at once.
#
# Expects config.US["url"] (the /livedata_us/ route) to return the SAME JSON
# shape as /livedata2/, with these differences:
#
#   current_time_str : "YYYY-MM-DD HH:MM:SS" in ET
#   signal_rows[]    : add "symbol" ("QQQ" / "TSLA"); "name" is the signal
#                      (e.g. "7_21_11_25 WTO-ADX"), "value" is BUY/SELL/ERR
#   accounts[]       : identical keys to the India side -- name, broker, ok,
#                      margin, allocation, state, color, tsl, mv, fill_pct,
#                      atm, expiry, position{invested,pl,buy,ltp,pct},
#                      virtual, stale, token_ok, start_ok, trade_age
#   system{}         : whatever heartbeats apply; unknown keys just show red
#
# Until that route exists the screen shows a clear "endpoint not live yet"
# panel rather than an error, so it is safe to ship now.
# =============================================================================

import M5
import time

from app import ui
from app import india

import config


def _waiting(err):
    C = ui.C
    ui.start()
    ui.fill_screen(C["bg"])
    ui.rect(0, 0, ui.W, 6, C["spine"])
    ui.font(40)
    ui.text("US Market", 28, 28, C["text"], C["bg"])
    ui.font(24)
    ui.text_right("tap header for home", ui.W - 28, 38, C["faint"], C["bg"])

    ui.rrect_fill(28, 140, ui.W - 56, 300, 12, C["panel"])
    ui.rrect_line(28, 140, ui.W - 56, 300, 12, C["line"])
    ui.font(40)
    ui.text("endpoint not live yet", 60, 180, C["deesc"], C["panel"])
    ui.font(24)
    ui.text(ui.clip(config.US.get("url", ""), ui.W - 140), 60, 250, C["muted"], C["panel"])
    ui.text(ui.clip(err or "no response", ui.W - 140), 60, 300, C["faint"], C["panel"])
    ui.font(18)
    ui.text("Add the /livedata_us/ route and this screen fills in by itself.",
            60, 370, C["faint"], C["panel"])
    ui.end()


def run():
    """Same loop as the India screen, with US labelling."""
    # swap the renderer's labels, then put them back on the way out
    prev = (india.TITLE, india.CUR, india.TZ, india.SIGNAL_COL)
    india.TITLE = "US Ladder Room"
    india.CUR = "$"
    india.TZ = "ET"
    india.SIGNAL_COL = "DIRECTION"

    cfg = config.US
    try:
        # probe once; if the route isn't there yet, show the waiting panel
        from app import watch
        watch.start(config)
        watch.tick(config, focus="us", force="us")
        d = watch.data("us")
        _, err = watch.failure("us")
        if d is None:
            touch = ui.Touch()
            _waiting(err)
            shown = time.ticks_ms()
            while True:
                M5.update()
                tap = touch.poll()
                if tap:
                    return "home"
                watch.tick(config, focus="us")
                watch.sound(config)
                if time.ticks_diff(time.ticks_ms(), shown) > 15000:
                    watch.tick(config, focus="us", force="us")
                    d = watch.data("us")
                    _, err = watch.failure("us")
                    if d is not None:
                        break
                    _waiting(err)
                    shown = time.ticks_ms()
                time.sleep_ms(60)

        return india.run(cfg, market="us")
    finally:
        india.TITLE, india.CUR, india.TZ, india.SIGNAL_COL = prev
