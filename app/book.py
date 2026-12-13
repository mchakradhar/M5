# =============================================================================
# app/book.py  --  book-level money maths, shared by every screen
#
# Lives apart from the screens because the Tab5 dashboard and the CoreS3
# status board need the same totals and must not disagree about them.
# =============================================================================


def fmt_num(v, dp=0):
    """Comma-grouped, matching how the server formats the pre-made strings."""
    try:
        n = float(v)
    except Exception:
        return "-"
    neg = n < 0
    n = abs(n)
    if dp:
        whole, frac = divmod(round(n * (10 ** dp)), 10 ** dp)
        tail = ".%0*d" % (dp, frac)
    else:
        whole, tail = int(round(n)), ""
    out = ""
    w = str(whole)
    while len(w) > 3:
        out = "," + w[-3:] + out
        w = w[:-3]
    out = w + out + tail
    return ("-" + out) if neg else out


def unfmt(v):
    """'22,772' / '$1,027' -> 22772.0. The India feed sends *_raw numbers; the
    US feed sends only the display strings, so totals fall back to parsing."""
    if v is None:
        return 0.0
    if isinstance(v, (int, float)):
        return float(v)
    out = ""
    for ch in str(v):
        if ch.isdigit() or ch in ".-":
            out += ch
    try:
        return float(out) if out not in ("", "-", ".", "-.") else 0.0
    except Exception:
        return 0.0


def compute_totals(d):
    """/livedata2/ sends per-account *_raw numbers but no totals object, so the
    book-level figures are summed here. If a future server build does send
    `totals`, that wins."""
    if (d or {}).get("totals"):
        return d["totals"]

    accounts = [a for a in (d or {}).get("accounts", []) or [] if a.get("ok")]
    if not accounts:
        return None

    def ssum(key, src=None, fallback=None, fb_src=None):
        t = 0.0
        for a in accounts:
            o = a.get(src) if src else a
            if not isinstance(o, dict):
                continue
            if key in o and o[key] is not None:
                t += unfmt(o[key])
            elif fallback:
                f = a.get(fb_src) if fb_src else a
                if isinstance(f, dict):
                    t += unfmt(f.get(fallback))
        return t

    margin = ssum("margin_raw", fallback="margin")
    invested = ssum("invested_raw", fallback="invested", fb_src="position")
    pl = ssum("pl_raw", fallback="pl", fb_src="position")

    t = {
        "margin": fmt_num(margin),
        "invested": fmt_num(invested),
        "pl": pl,
        "pl_fmt": fmt_num(pl, 1),
        "equity": fmt_num(margin + invested + pl),
        "n_accounts": len(accounts),
    }

    banks = [a["bank"] for a in accounts if isinstance(a.get("bank"), dict)]
    if banks:
        t["has_bank"] = True
        t["to_be_banked"] = fmt_num(ssum("to_be_banked_raw", "bank"))
        t["trading_money"] = fmt_num(ssum("trading_money_raw", "bank"))
        t["reseed"] = [a["name"] for a in accounts
                       if isinstance(a.get("bank"), dict)
                       and a["bank"].get("reseed_needed")]
    return t


