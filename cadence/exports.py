"""Files people take away: the week as a calendar file, tables as CSV. web/exports.js ports this."""
import datetime


def cell(v):
    """One CSV cell. A leading = + - @ tab or return would run as a formula in a spreadsheet, so it gets a quote mark."""
    s = "" if v is None else str(v)
    if s[:1] in ("=", "+", "-", "@", "\t", "\r"):
        s = "'" + s
    return '"' + s.replace('"', '""') + '"' if any(c in s for c in ',"\n\r') else s


def csv(rows):
    return "".join(",".join(cell(v) for v in r) + "\r\n" for r in rows)


def ics(posts, week, names):
    """Every post with a slot as a half-hour event. Held slots are tentative."""
    def text(s):
        return s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r", "").replace("\n", "\\n")
    start = datetime.date.fromisoformat(week["start"])
    out = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Cadence//Campaign week//EN"]
    for p in sorted((p for p in posts if p["slot"] or p["hold"]), key=lambda p: (p["slot"] or p["hold"], p["id"])):
        d, h = p["slot"] or p["hold"]
        day = (start + datetime.timedelta(days=d)).strftime("%Y%m%d")
        out += ["BEGIN:VEVENT", f"UID:{p['id']}@cadence", f"DTSTAMP:{start.strftime('%Y%m%d')}T000000Z",
                f"DTSTART;TZID={week['tz']}:{day}T{h:02d}0000", f"DTEND;TZID={week['tz']}:{day}T{h:02d}3000",
                "SUMMARY:" + text(f"{names[p['channel']]}: {p['angle']}"), "DESCRIPTION:" + text(p["text"]),
                "STATUS:" + ("CONFIRMED" if p["slot"] else "TENTATIVE"), "END:VEVENT"]
    lines = []
    for line in out + ["END:VCALENDAR"]:
        while len(line) > 60:  # folded well under the 75 octets the format allows
            lines.append(line[:60])
            line = " " + line[60:]
        lines.append(line)
    return "\r\n".join(lines) + "\r\n"
