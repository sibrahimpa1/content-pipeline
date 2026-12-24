"""Files people take away: the week as a calendar file, tables as CSV. web/exports.js ports this."""
import datetime
from zoneinfo import ZoneInfo


def cell(v):
    """One CSV cell. A leading = + - @ tab or return would run as a formula in a spreadsheet, so it gets a quote mark."""
    s = "" if v is None else str(v)
    if s[:1] in ("=", "+", "-", "@", "\t", "\r"):
        s = "'" + s
    return '"' + s.replace('"', '""') + '"' if any(c in s for c in ',"\n\r') else s


def csv(rows):
    return "".join(",".join(cell(v) for v in r) + "\r\n" for r in rows)


def fold(line, most=74):
    """The format allows 75 octets a line, and a character can take four of them."""
    out, cur, size = [], "", 0
    for c in line:
        n = len(c.encode("utf-8", "replace"))
        if size + n > most:
            out.append(cur)
            cur, size = " ", 1
        cur, size = cur + c, size + n
    return out + [cur]


def zone(week):
    """The week's time zone, spelled out: without it some calendars read the hours as their own."""
    tz, at = ZoneInfo(week["tz"]), datetime.datetime.fromisoformat(week["start"]).replace(tzinfo=datetime.timezone.utc) - datetime.timedelta(days=1)

    def off(t):
        return int(t.astimezone(tz).utcoffset().total_seconds()) // 60

    def sign(m):
        return f"{'-' if m < 0 else '+'}{abs(m) // 60:02d}{abs(m) % 60:02d}"
    was, out = off(at), ["BEGIN:VTIMEZONE", f"TZID:{week['tz']}"]

    def part(kind, start, a, b):
        return [f"BEGIN:{kind}", f"DTSTART:{start}", f"TZOFFSETFROM:{sign(a)}", f"TZOFFSETTO:{sign(b)}", f"END:{kind}"]
    out += part("STANDARD", "19700101T000000", was, was)
    for h in range((len(week["days"]) + 2) * 24):  # clocks may change during the week
        t = at + datetime.timedelta(hours=h)
        now = off(t)
        if now != was:
            out += part("DAYLIGHT" if now > was else "STANDARD", (t + datetime.timedelta(minutes=was)).strftime("%Y%m%dT%H%M%S"), was, now)
            was = now
    return out + ["END:VTIMEZONE"]


def ics(posts, week, names):
    """Every post with a slot as a half-hour event. Held slots are tentative."""
    def text(s):
        return s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r", "").replace("\n", "\\n")
    start = datetime.date.fromisoformat(week["start"])
    out = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Cadence//Campaign week//EN"] + zone(week)
    for p in sorted((p for p in posts if p["slot"] or p["hold"]), key=lambda p: (p["slot"] or p["hold"], p["id"])):
        d, h = p["slot"] or p["hold"]
        day = (start + datetime.timedelta(days=d)).strftime("%Y%m%d")
        out += ["BEGIN:VEVENT", f"UID:{p['id']}@cadence", f"DTSTAMP:{start.strftime('%Y%m%d')}T000000Z",
                f"DTSTART;TZID={week['tz']}:{day}T{h:02d}0000", f"DTEND;TZID={week['tz']}:{day}T{h:02d}3000",
                "SUMMARY:" + text(f"{names[p['channel']]}: {p['angle']}"), "DESCRIPTION:" + text(p["text"]),
                "STATUS:" + ("CONFIRMED" if p["slot"] else "TENTATIVE"), "END:VEVENT"]
    return "\r\n".join(x for line in out + ["END:VCALENDAR"] for x in fold(line)) + "\r\n"
