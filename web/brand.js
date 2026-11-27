// Port of cadence/brand.py for live checks in the editor.
// tests/test_parity.py runs both on the same posts and requires identical results.
(function (root) {
  "use strict";
  function make(B, SOURCE, SOURCE_URL, CAMPAIGN) {
    var NUM = /\d+(?:[.,]\d+)?%?/g;
    var EMOJI = /[\u{1F300}-\u{1FAFF}☀-➿]/gu;
    function esc(s) { return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"); }
    function sourceNumbers() {
      var t = SOURCE.paragraphs.join(" ") + " " + SOURCE.title, out = {};
      (t.match(NUM) || []).forEach(function (n) { out[n.replace(",", ".")] = 1; });
      return out;
    }
    function utm(ch) { return SOURCE_URL + "?utm_source=" + ch + "&utm_medium=social&utm_campaign=" + CAMPAIGN; }
    function spans(re, text) { var out = [], m; re.lastIndex = 0; while ((m = re.exec(text))) { out.push([m.index, m.index + m[0].length, m[0]]); if (!re.global) break; } return out; }
    function check(post) {
      var ch = B.channels[post.channel], text = post.text, low = text.toLowerCase(), out = [];
      function add(rule, sev, msg, fix, span) { out.push({ rule: rule, severity: sev, message: msg, fix: fix || null, span: span || null }); }
      var known = sourceNumbers();
      var skip = spans(/https?:\/\/\S+|#\w+|\b\d+\/\d+\b/g, text);
      function skipped(i) { return skip.some(function (s) { return s[0] <= i && i < s[1]; }); }
      spans(NUM, text).forEach(function (m) {
        var n = m[2].replace(",", ".");
        if (skipped(m[0])) return;
        if (!known[n] && !known[n.replace(/%$/, "")]) add("claim", "block", n + " isn't in the article. Every number has to come from the source.", null, [m[0], m[1]]);
      });
      B.banned.forEach(function (w) { spans(new RegExp("\\b" + esc(w) + "\\b", "g"), low).forEach(function (m) { add("banned", "block", "“" + text.slice(m[0], m[1]) + "” is on the banned-words list.", null, [m[0], m[1]]); }); });
      B.absolute.forEach(function (w) { spans(new RegExp("(?<![\\w%])" + esc(w) + "(?![\\w])", "g"), low).forEach(function (m) { add("absolute", "block", "“" + text.slice(m[0], m[1]) + "” is an absolute claim we can't back.", null, [m[0], m[1]]); }); });
      B.competitors.forEach(function (c) { spans(new RegExp("\\b" + esc(c.toLowerCase()) + "\\b", "g"), low).forEach(function (m) { add("competitor", "block", "Mentions " + c + ". We don't name competitors in social posts.", null, [m[0], m[1]]); }); });
      spans(/\bfield ?note\b/gi, text).forEach(function (m) {
        if (m[2] !== B.product && !skipped(m[0])) add("product_name", "warn", "Write “" + B.product + "”, not “" + m[2] + "”.", { kind: "replace", from: m[2], to: B.product }, [m[0], m[1]]);
      });
      var bangs = (text.match(/!/g) || []).length;
      if (bangs > B.max_exclamations) add("exclamations", "warn", bangs + " exclamation marks; the brand allows " + B.max_exclamations + ".", { kind: "exclamations" });
      var tags = text.match(/#\w+/g) || [];
      if (tags.length > ch.hashtags) add("hashtags", "warn", tags.length + " hashtags; " + ch.name + " posts use at most " + ch.hashtags + ".", { kind: "hashtags", keep: ch.hashtags });
      var emojis = text.match(EMOJI) || [];
      if (emojis.length > ch.emoji) add("emoji", "warn", emojis.length + " emoji; " + ch.name + " posts use at most " + ch.emoji + ".", { kind: "emoji", keep: ch.emoji });
      var links = text.match(/https?:\/\/\S+/g) || [];
      links.forEach(function (l) { if (l.indexOf(SOURCE_URL) === 0 && l.indexOf("utm_source=") < 0) add("utm", "warn", "The article link has no tracking, so this post won't show up in campaign reports.", { kind: "replace", from: l, to: utm(post.channel) }); });
      if (!links.length && post.channel !== "instagram") add("link", "warn", "No link to the article.", { kind: "append", text: " " + utm(post.channel) });
      var body = text.replace(/https?:\/\/\S+/g, "xxxxxxxxxxxxxxxxxxxxxxx");
      if (!ch.thread && body.length > ch.hard) add("length", "block", body.length + " characters; " + ch.name + " allows " + ch.hard + ".");
      else if (body.length > ch.soft && !ch.thread) add("length", "warn", body.length + " characters; posts over " + ch.soft + " get cut off behind “see more”.");
      if (ch.image && !post.image) add("image", "block", ch.name + " posts need an image.");
      if (ch.image && post.image && !(post.alt || "").trim()) add("alt", "block", "The image has no alt text.");
      return out;
    }
    function score(iss) { var b = 0, w = 0; iss.forEach(function (i) { if (i.severity === "block") b++; else w++; }); return Math.max(0, 100 - 25 * b - 8 * w); }
    function applyFix(text, f) {
      if (f.kind === "replace") return text.replace(f.from, function () { return f.to; });
      if (f.kind === "append") return text.replace(/\s+$/, "") + f.text;
      if (f.kind === "exclamations") { var n = (text.match(/!/g) || []).length, seen = 0; return text.replace(/!/g, function () { seen++; return seen === n ? "!" : "."; }); }
      if (f.kind === "hashtags") { (text.match(/#\w+/g) || []).slice(f.keep).forEach(function (t) { text = text.replace(new RegExp("\\s*" + esc(t) + "\\b"), ""); }); return text; }
      if (f.kind === "emoji") { var k = 0; return text.replace(EMOJI, function (m) { k++; return k <= f.keep ? m : ""; }); }
      return text;
    }
    function fixAll(post) {
      var text = post.text;
      for (var i = 0; i < 10; i++) {
        var fx = check(Object.assign({}, post, { text: text })).filter(function (x) { return x.fix; });
        if (!fx.length) break;
        text = applyFix(text, fx[0].fix);
      }
      return text;
    }
    function requires(post) {
      var need = ["brand"], low = post.text.toLowerCase();
      if (B.quoted_people.some(function (p) { return low.indexOf(p.toLowerCase()) >= 0; }) || /\d+%/.test(post.text)) need.push("legal");
      return need;
    }
    function splitThread(text, limit) {
      limit = limit || 280;
      var body = text.replace(/\s+/g, " ").trim();
      if (body.length <= limit) return [body];
      var sents = body.split(/(?<=[.!?])\s+/), parts = [], cur = "", room = limit - 6;
      sents.forEach(function (s) {
        if (s.length > room) { s.split(" ").forEach(function (w) { if (cur.length + w.length + 1 > room) { parts.push(cur.trim()); cur = ""; } cur += " " + w; }); return; }
        if (cur.length + s.length + 1 > room) { parts.push(cur.trim()); cur = ""; }
        cur += " " + s;
      });
      if (cur.trim()) parts.push(cur.trim());
      return parts.map(function (p, i) { return p + " " + (i + 1) + "/" + parts.length; });
    }
    return { check: check, score: score, applyFix: applyFix, fixAll: fixAll, requires: requires, splitThread: splitThread };
  }
  if (typeof module !== "undefined" && module.exports) module.exports = { make: make };
  else root.CadenceBrand = { make: make };
})(this);
