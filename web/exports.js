// Port of cadence/exports.py (tests/test_parity.py compares the output).
(function (root) {
  "use strict";
  function cell(v) {
    var s = v === null || v === undefined ? "" : String(v);
    if (/^[=+\-@\t\r]/.test(s)) s = "'" + s;
    return /[,"\n\r]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
  }
  function csv(rows) { return rows.map(function (r) { return r.map(cell).join(",") + "\r\n"; }).join(""); }
  function ics(posts, week, names) {
    function text(s) { return s.replace(/\\/g, "\\\\").replace(/;/g, "\\;").replace(/,/g, "\\,").replace(/\r/g, "").replace(/\n/g, "\\n"); }
    function day(n) { return new Date(Date.parse(week.start + "T00:00:00Z") + n * 864e5).toISOString().slice(0, 10).replace(/-/g, ""); }
    function two(n) { return (n < 10 ? "0" : "") + n; }
    var out = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Cadence//Campaign week//EN"], lines = [];
    posts.filter(function (p) { return p.slot || p.hold; }).map(function (p) { return { p: p, s: p.slot || p.hold }; })
      .sort(function (a, b) { return a.s[0] - b.s[0] || a.s[1] - b.s[1] || (a.p.id < b.p.id ? -1 : 1); }).forEach(function (x) {
        var p = x.p, at = ";TZID=" + week.tz + ":" + day(x.s[0]) + "T" + two(x.s[1]);
        out.push("BEGIN:VEVENT", "UID:" + p.id + "@cadence", "DTSTAMP:" + day(0) + "T000000Z", "DTSTART" + at + "0000", "DTEND" + at + "3000",
          "SUMMARY:" + text(names[p.channel] + ": " + p.angle), "DESCRIPTION:" + text(p.text), "STATUS:" + (p.slot ? "CONFIRMED" : "TENTATIVE"), "END:VEVENT");
      });
    out.concat(["END:VCALENDAR"]).forEach(function (line) {
      var c = Array.from(line);
      while (c.length > 60) { lines.push(c.slice(0, 60).join("")); c = [" "].concat(c.slice(60)); }
      lines.push(c.join(""));
    });
    return lines.join("\r\n") + "\r\n";
  }
  var api = { cell: cell, csv: csv, ics: ics };
  if (typeof module !== "undefined" && module.exports) module.exports = api; else root.CadenceExports = api;
})(this);
