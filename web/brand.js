// Port of cadence/brand.py, the reading side of cadence/claims.py, and cadence/versions.py.
// tests/test_parity.py runs both on the same input and requires identical results.
(function (root) {
  "use strict";
  // ---------- claims ----------
  var UNITS = ["day", "team", "job", "callback"];
  function escRe(s) { return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"); }
  function matches(re, text) { var out = [], m; re = new RegExp(re.source, "g"); while ((m = re.exec(text))) out.push(m); return out; }
  function skips(text) { return matches(/https?:\/\/\S+|#\w+|\b\d+\/\d+\b/, text).map(function (m) { return [m.index, m.index + m[0].length]; }); }
  function inside(sk, i) { return sk.some(function (s) { return s[0] <= i && i < s[1]; }); }
  function norm(s) { return s.replace(/[’‘]/g, "'").replace(/\s+/g, " ").trim().toLowerCase().replace(/[.,!?;: ]+$/, ""); }
  function unitAfter(text, end) {
    var rest = text.slice(end, end + 80).split(/[.!?;:\n]|\d/)[0], ws = (rest.toLowerCase().match(/[a-z]+/g) || []).slice(0, 5);
    for (var i = 0; i < ws.length; i++) { if (UNITS.indexOf(ws[i]) >= 0) return ws[i]; var one = ws[i].replace(/s+$/, ""); if (UNITS.indexOf(one) >= 0) return one; }
    return null;
  }
  function numbers(text) {
    var sk = skips(text);
    return matches(/\d+(?:[.,]\d+)?%?/, text).filter(function (m) { return !inside(sk, m.index); }).map(function (m) { var b = m.index + m[0].length; return { value: m[0].replace(/,/g, "."), a: m.index, b: b, unit: unitAfter(text, b) }; });
  }
  function words(s) { return s.split(/\s+/).filter(Boolean); }
  function quotes(text) { return matches(/[“"]([^”"]{12,})[”"]/, text).filter(function (m) { return words(m[1]).length >= 4; }).map(function (m) { return { text: m[1], a: m.index + 1, b: m.index + 1 + m[1].length }; }); }
  function putNumber(text, old, now) { return text.replace(new RegExp("(?<![\\d.,])" + escRe(old).replace(/\\\./g, "[.,]") + "(?![\\d%]|[.,]\\d)", "g"), function () { return now; }); }
  function lookup(claims, value) {
    var now = claims.filter(function (c) { return c.kind === "number" && c.value === value; }), i;
    for (i = 0; i < now.length; i++) if (now[i].status === "current") return { claim: now[i], state: "current" };
    if (now.length) return { claim: now[0], state: "withdrawn" };
    for (i = 0; i < claims.length; i++) if (claims[i].was.indexOf(value) >= 0) return { claim: claims[i], state: claims[i].status === "withdrawn" ? "withdrawn" : "corrected" };
    return { claim: null, state: null };
  }
  function used(post, claims) {
    var out = [], seen = {};
    numbers(post.text).concat(numbers(post.alt || "")).forEach(function (n) { var f = lookup(claims, n.value); if (f.claim && !seen[f.claim.id + " " + n.value]) { seen[f.claim.id + " " + n.value] = 1; out.push({ id: f.claim.id, value: n.value, state: f.state }); } });
    var low = norm(post.text), qs = quotes(post.text);
    claims.forEach(function (c) { if (c.kind === "quote" && ((c.speaker && low.indexOf(c.speaker.toLowerCase()) >= 0) || qs.some(function (q) { return norm(c.value).indexOf(norm(q.text)) >= 0; }))) out.push({ id: c.id, value: c.speaker || "quote", state: c.status }); });
    return out;
  }
  function embargo(post, claims) {
    var best = null;
    used(post, claims).forEach(function (u) { var c = claims.filter(function (x) { return x.id === u.id; })[0]; if (c.embargo && (!best || c.embargo[0] * 24 + c.embargo[1] > best.embargo[0] * 24 + best.embargo[1])) best = c; });
    return best ? { slot: best.embargo, why: best.value + " is under embargo" + (best.embargo_why ? " (" + best.embargo_why + ")" : "") } : null;
  }
  function correct(ledger, cid, value, by, why) {
    var L = JSON.parse(JSON.stringify(ledger)), c = L.claims.filter(function (x) { return x.id === cid; })[0], src = L.source;
    value = value.trim().replace(/,/g, ".");
    if (c.kind !== "number" || c.status !== "current") throw new Error("only a current number can be corrected");
    if (!/^\d{1,9}(\.\d{1,4})?%?$/.test(value)) throw new Error("write the new value as a number, like 27%");
    if (/%$/.test(value) !== /%$/.test(c.value)) throw new Error(/%$/.test(c.value) ? "a percentage stays a percentage" : "this claim isn't a percentage");
    if (value === c.value) throw new Error("that is already the value");
    var old = c.value;
    c.where.forEach(function (w) { if (w === "title") src.title = putNumber(src.title, old, value); else src.paragraphs[w] = putNumber(src.paragraphs[w], old, value); });
    L.key_points.forEach(function (k) { k.text = putNumber(k.text, old, value); k.anchors = k.anchors.map(function (a) { return putNumber(a, old, value); }); });
    c.sentence = putNumber(c.sentence, old, value);
    c.was = c.was.filter(function (w) { return w !== value; }).concat([old]);
    c.value = value;
    L.changes.push({ claim: cid, from: old, to: value, by: by, why: why });
    return L;
  }
  function withdraw(ledger, cid, by, why) {
    var L = JSON.parse(JSON.stringify(ledger)), c = L.claims.filter(function (x) { return x.id === cid; })[0];
    if (c.status !== "current") throw new Error("already withdrawn");
    c.status = "withdrawn";
    L.changes.push({ claim: cid, from: c.value, to: null, by: by, why: why });
    return L;
  }
  // ---------- versions ----------
  function diff(a, b) {
    var A = a.match(/\s+|\S+/g) || [], B = b.match(/\s+|\S+/g) || [], L = [], i, j, out = [];
    for (i = 0; i <= A.length; i++) L.push(new Array(B.length + 1).fill(0));
    for (i = A.length - 1; i >= 0; i--) for (j = B.length - 1; j >= 0; j--) L[i][j] = A[i] === B[j] ? L[i + 1][j + 1] + 1 : Math.max(L[i + 1][j], L[i][j + 1]);
    function put(op, w) { if (out.length && out[out.length - 1][0] === op) out[out.length - 1][1] += w; else out.push([op, w]); }
    i = 0; j = 0;
    while (i < A.length || j < B.length) {
      if (i < A.length && j < B.length && A[i] === B[j]) { put("=", A[i]); i++; j++; }
      else if (j === B.length || (i < A.length && L[i + 1][j] >= L[i][j + 1])) { put("-", A[i]); i++; }
      else { put("+", B[j]); j++; }
    }
    return out;
  }

  function make(B, SOURCE, SOURCE_URL, CAMPAIGN) {
    var EMOJI = /[\u{1F300}-\u{1FAFF}☀-➿]/gu;
    var esc = escRe;
    function term(w) { return new RegExp("(?<![\\w%])" + esc(w.toLowerCase()) + "(?!\\w)", "g"); }
    function utm(ch) { return SOURCE_URL + "?utm_source=" + ch + "&utm_medium=social&utm_campaign=" + CAMPAIGN; }
    function spans(re, text) { var out = [], m; re.lastIndex = 0; while ((m = re.exec(text))) { out.push([m.index, m.index + m[0].length, m[0]]); if (!re.global) break; } return out; }
    function check(post) {
      var ch = B.channels[post.channel], text = post.text, low = text.toLowerCase(), out = [];
      function add(rule, sev, msg, fix, span) { out.push({ rule: rule, severity: sev, message: msg, fix: fix || null, span: span || null }); }
      var claims = B.claims, sk = skips(text);
      function skipped(i) { return inside(sk, i); }
      [["", numbers(text)], [" in the alt text", numbers(post.alt || "")]].forEach(function (g) {
        g[1].forEach(function (n) {
          var f = lookup(claims, n.value), c = f.claim, span = g[0] ? null : [n.a, n.b];
          if (!c) add("claim", "block", n.value + g[0] + " isn't in the article. Every number has to come from the source.", null, span);
          else if (f.state === "corrected") add("corrected", "block", n.value + g[0] + " was corrected to " + c.value + ".", g[0] ? null : { kind: "number", from: n.value, to: c.value }, span);
          else if (f.state === "withdrawn") add("withdrawn", "block", n.value + g[0] + " was withdrawn from the article.", null, span);
          else if (n.unit && c.units.length && c.units.indexOf(n.unit) < 0 && claims.some(function (x) { return x.units.indexOf(n.unit) >= 0; }))
            add("unit", "block", "In the article " + n.value + " counts " + c.units.map(function (u) { return u + "s"; }).join(" and ") + ", not " + n.unit + "s.", null, span);
        });
      });
      var said = claims.filter(function (c) { return c.kind === "quote"; });
      quotes(text).forEach(function (q) {
        if (said.some(function (c) { return norm(c.value).indexOf(norm(q.text)) >= 0; })) return;
        var ws = new Set(words(norm(q.text))), near = said.filter(function (c) { var cw = new Set(words(norm(c.value))), k = 0; ws.forEach(function (w) { if (cw.has(w)) k++; }); return c.status === "current" && k * 5 >= ws.size * 3; });
        add("quote", "block", near.length ? "The quote isn't word for word what the article says." : "This quote isn't in the article.", near.length ? { kind: "replace", from: q.text, to: near[0].value } : null, [q.a, q.b]);
      });
      used(post, claims).forEach(function (u) {
        var c = claims.filter(function (x) { return x.id === u.id; })[0];
        if (c.kind === "quote" && c.status === "withdrawn") add("withdrawn", "block", "The quote from " + (c.speaker || "the article") + " was withdrawn.");
        else if (c.kind === "quote" && c.channels && c.channels.length && c.channels.indexOf(post.channel) < 0) add("consent", "block", c.speaker + " agreed to be quoted on " + c.channels.map(function (x) { return B.channels[x].name; }).join(" and ") + ", not " + ch.name + ".");
      });
      B.banned.forEach(function (w) { spans(term(w), low).forEach(function (m) { add("banned", "block", "“" + text.slice(m[0], m[1]) + "” is on the banned-words list.", null, [m[0], m[1]]); }); });
      B.absolute.forEach(function (w) { spans(term(w), low).forEach(function (m) { add("absolute", "block", "“" + text.slice(m[0], m[1]) + "” is an absolute claim we can't back.", null, [m[0], m[1]]); }); });
      B.competitors.forEach(function (c) { spans(term(c), low).forEach(function (m) { add("competitor", "block", "Mentions " + c + ". We don't name competitors in social posts.", null, [m[0], m[1]]); }); });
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
      if (f.kind === "number") return putNumber(text, f.from, f.to);
      if (f.kind === "append") return text.replace(/\s+$/, "") + f.text;
      if (f.kind === "exclamations") { var n = (text.match(/!/g) || []).length, seen = 0; return text.replace(/!/g, function () { seen++; return seen === n ? "!" : "."; }); }
      if (f.kind === "hashtags") { (text.match(/#\w+/g) || []).slice(f.keep).forEach(function (t) { text = text.replace(new RegExp("\\s*" + esc(t) + "\\b"), ""); }); return text; }
      if (f.kind === "emoji") { var k = 0; return text.replace(EMOJI, function (m) { k++; return k <= f.keep ? m : ""; }); }
      return text;
    }
    function fixAll(post) {
      var text = post.text;
      for (var i = 0; i < 30; i++) {
        var fx = check(Object.assign({}, post, { text: text })).filter(function (x) { return x.fix; });
        if (!fx.length) break;
        text = applyFix(text, fx[0].fix);
      }
      return text;
    }
    function requires(post) {
      var need = ["brand"], low = post.text.toLowerCase();
      if (B.quoted_people.some(function (p) { return low.indexOf(p.toLowerCase()) >= 0; }) || /\d+%/.test(post.text) || used(post, B.claims).some(function (u) { return B.claims.some(function (c) { return c.kind === "quote" && c.id === u.id; }); })) need.push("legal");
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
  var api = { make: make, numbers: numbers, quotes: quotes, lookup: lookup, used: used, embargo: embargo, correct: correct, withdraw: withdraw, diff: diff, putNumber: putNumber };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.CadenceBrand = api;
})(this);
