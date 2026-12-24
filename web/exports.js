// Port of cadence/exports.py (tests/test_parity.py compares the output).
(function (root) {
  "use strict";
  function cell(v) {
    var s = v === null || v === undefined ? "" : String(v);
    if (/^[=+\-@\t\r]/.test(s)) s = "'" + s;
    return /[,"\n\r]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
  }
  function csv(rows) { return rows.map(function (r) { return r.map(cell).join(",") + "\r\n"; }).join(""); }
  function fold(line) { // 75 octets a line at most, and a character can take four of them
    var out = [], cur = "", size = 0;
    Array.from(line).forEach(function (c) { var o = c.codePointAt(0), n = o < 128 ? 1 : o < 2048 ? 2 : o < 65536 ? 3 : 4; if (size + n > 74) { out.push(cur); cur = " "; size = 1; } cur += c; size += n; });
    return out.concat([cur]);
  }
  function zone(week) { // the time zone spelled out: without it some calendars read the hours as their own
    var at = Date.parse(week.start + "T00:00:00Z") - 864e5, f = new Intl.DateTimeFormat("en-US", { timeZone: week.tz, hourCycle: "h23", year: "numeric", month: "numeric", day: "numeric", hour: "numeric", minute: "numeric" });
    function off(t) { var o = {}; f.formatToParts(new Date(t)).forEach(function (p) { o[p.type] = +p.value; }); return (Date.UTC(o.year, o.month - 1, o.day, o.hour, o.minute) - t) / 6e4; }
    function sign(m) { var a = Math.abs(m); return (m < 0 ? "-" : "+") + ("0" + Math.floor(a / 60)).slice(-2) + ("0" + a % 60).slice(-2); }
    function part(kind, start, a, b) { return ["BEGIN:" + kind, "DTSTART:" + start, "TZOFFSETFROM:" + sign(a), "TZOFFSETTO:" + sign(b), "END:" + kind]; }
    var was = off(at), out = ["BEGIN:VTIMEZONE", "TZID:" + week.tz].concat(part("STANDARD", "19700101T000000", was, was));
    for (var h = 0; h < (week.days.length + 2) * 24; h++) { // clocks may change during the week
      var t = at + h * 36e5, now = off(t);
      if (now !== was) { out = out.concat(part(now > was ? "DAYLIGHT" : "STANDARD", new Date(t + was * 6e4).toISOString().slice(0, 19).replace(/[-:]/g, ""), was, now)); was = now; }
    }
    return out.concat(["END:VTIMEZONE"]);
  }
  function ics(posts, week, names) {
    function text(s) { return s.replace(/\\/g, "\\\\").replace(/;/g, "\\;").replace(/,/g, "\\,").replace(/\r/g, "").replace(/\n/g, "\\n"); }
    function day(n) { return new Date(Date.parse(week.start + "T00:00:00Z") + n * 864e5).toISOString().slice(0, 10).replace(/-/g, ""); }
    function two(n) { return (n < 10 ? "0" : "") + n; }
    var out = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Cadence//Campaign week//EN"].concat(zone(week)), lines = [];
    posts.filter(function (p) { return p.slot || p.hold; }).map(function (p) { return { p: p, s: p.slot || p.hold }; })
      .sort(function (a, b) { return a.s[0] - b.s[0] || a.s[1] - b.s[1] || (a.p.id < b.p.id ? -1 : 1); }).forEach(function (x) {
        var p = x.p, at = ";TZID=" + week.tz + ":" + day(x.s[0]) + "T" + two(x.s[1]);
        out.push("BEGIN:VEVENT", "UID:" + p.id + "@cadence", "DTSTAMP:" + day(0) + "T000000Z", "DTSTART" + at + "0000", "DTEND" + at + "3000",
          "SUMMARY:" + text(names[p.channel] + ": " + p.angle), "DESCRIPTION:" + text(p.text), "STATUS:" + (p.slot ? "CONFIRMED" : "TENTATIVE"), "END:VEVENT");
      });
    out.concat(["END:VCALENDAR"]).forEach(function (line) { lines = lines.concat(fold(line)); });
    return lines.join("\r\n") + "\r\n";
  }
  var api = { cell: cell, csv: csv, ics: ics };
  if (typeof module !== "undefined" && module.exports) module.exports = api; else root.CadenceExports = api;
})(this);
