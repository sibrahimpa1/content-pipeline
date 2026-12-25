// Port of cadence/brand.py, the reading side of cadence/claims.py, and cadence/versions.py.
// tests/test_parity.py runs both on the same input and requires identical results.
(function (root) {
  "use strict";
  // ---------- claims ----------
  var UNITS = ["day", "team", "job", "callback"];
  var W = "[\\p{L}\\p{N}_]", ND = "\\p{Nd}"; // what \w and \d mean in the Python rules, for any alphabet
  var TAG = new RegExp("#" + W + "+", "gu"), END = "(?=[.,!?;:)\\]”\"'’]*(?:\\s|$))", LINK = new RegExp("https?:\\/\\/\\S+?" + END, "gu"); // a link ends before the punctuation around it
  function escRe(s) { return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"); }
  function matches(re, text) { var out = [], m; re = new RegExp(re.source, "gu"); while ((m = re.exec(text))) out.push(m); return out; }
  function skips(text) { return matches(new RegExp("https?:\\/\\/\\S+|#" + W + "+|(?<!" + W + ")" + ND + "+\\/" + ND + "+(?!" + W + ")"), text).map(function (m) { return [m.index, m.index + m[0].length]; }); }
  function inside(sk, i) { return sk.some(function (s) { return s[0] <= i && i < s[1]; }); }
  function norm(s) { return s.replace(/[’‘]/g, "'").replace(/\s+/g, " ").trim().toLowerCase().replace(/[.,!?;: ]+$/, ""); }
  function unitAfter(text, end, units) {
    var rest = text.slice(end, end + 80).split(/[.!?;:\n]|\p{Nd}/u)[0], ws = (rest.toLowerCase().match(/[a-z]+/g) || []).slice(0, 5);
    for (var i = 0; i < ws.length; i++) { if (units.indexOf(ws[i]) >= 0) return ws[i]; var one = ws[i].replace(/s+$/, ""); if (units.indexOf(one) >= 0) return one; }
    return null;
  }
  var NUM = new RegExp(ND + "{1,3}(?:," + ND + "{3})+(?!" + ND + ")(?:\\." + ND + "+)?%?|" + ND + "+(?:[.,]" + ND + "+)?%?");
  function canon(n) { return /^\p{Nd}{1,3}(?:,\p{Nd}{3})+(?!\p{Nd})/u.test(n) ? n.replace(/,/g, "") : n.replace(/,/g, "."); }
  function numbers(text, units) {
    var sk = skips(text);
    return matches(NUM, text).filter(function (m) { return !inside(sk, m.index); }).map(function (m) { var b = m.index + m[0].length; return { value: canon(m[0]), a: m.index, b: b, unit: unitAfter(text, b, units || UNITS) }; });
  }
  function words(s) { return s.split(/\s+/).filter(Boolean); }
  function quotes(text) { return matches(/[“"]([^”"]{12,})[”"]/, text).filter(function (m) { return words(m[1]).length >= 4; }).map(function (m) { return { text: m[1], a: m.index + 1, b: m.index + 1 + m[1].length }; }); }
  function putNumber(text, old, now) {
    var k = old.indexOf("."), whole = (k < 0 ? old : old.slice(0, k)).replace(/(?<=\d)(?=(?:\d{3})+(?!\d))/g, ",?"), sk = skips(text);
    return text.replace(new RegExp("(?<![\\p{Nd}.,])" + whole + (k < 0 ? "" : "[.,]" + old.slice(k + 1)) + "(?![\\p{Nd}%]|[.,]\\p{Nd})", "gu"), function (m, i) { return inside(sk, i) ? m : now; });
  }
  function unskip(text) { var out = "", at = 0; skips(text).forEach(function (s) { out += text.slice(at, s[0]) + "."; at = s[1]; }); return out + text.slice(at); }
  function sentenceAt(text, i) { var at = 0, all = text.split(/(?<=[.!?])\s+/), k; for (var j = 0; j < all.length; j++) { k = text.indexOf(all[j], at); at = k + all[j].length; if (k <= i && i < at) return all[j]; } return text; }
  function of(x) { return x.story || "S1"; }
  function build(source, units, start, story) { // the claims of an added article
    var out = [];
    function claim(kind, value, where, sentence) {
      var c = out.filter(function (x) { return x.kind === kind && x.value === value; })[0];
      if (!c) { c = { id: "C" + (start + out.length + 1), kind: kind, value: value, units: [], where: [], sentence: sentence, status: "current", was: [], speaker: null, channels: null, embargo: null, embargo_why: null, story: story }; out.push(c); }
      if (c.where.indexOf(where) < 0) c.where.push(where);
      return c;
    }
    source.paragraphs.concat([source.title]).forEach(function (p, i) {
      var where = i < source.paragraphs.length ? i : "title";
      numbers(p, units).forEach(function (n) { var c = claim("number", n.value, where, sentenceAt(p, n.a)); if (n.unit && c.units.indexOf(n.unit) < 0) c.units.push(n.unit); });
      quotes(p).forEach(function (q) { claim("quote", q.text.replace(/,+$/, ""), where, p); });
    });
    return out;
  }
  function spelled(c) { var f = numbers(c.sentence).filter(function (n) { return n.value === c.value; })[0]; return f ? c.sentence.slice(f.a, f.b) : c.value; }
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
    var low = norm(post.text + "\n" + (post.alt || "")), qs = quotes(post.text).concat(quotes(post.alt || ""));
    claims.forEach(function (c) { if (c.kind === "quote" && ((c.speaker && low.indexOf(c.speaker.toLowerCase()) >= 0) || qs.some(function (q) { return norm(c.value).indexOf(norm(q.text)) >= 0; }))) out.push({ id: c.id, value: c.speaker || "quote", state: c.status }); });
    return out;
  }
  function embargo(post, claims) {
    var best = null;
    used(post, claims).forEach(function (u) { var c = claims.filter(function (x) { return x.id === u.id; })[0]; if (c.embargo && (!best || c.embargo[0] * 24 + c.embargo[1] > best.embargo[0] * 24 + best.embargo[1])) best = c; });
    return best ? { slot: best.embargo, why: best.value + " is under embargo" + (best.embargo_why ? " (" + best.embargo_why + ")" : "") } : null;
  }
  function correct(ledger, cid, value, by, why) {
    var L = JSON.parse(JSON.stringify(ledger)), c = L.claims.filter(function (x) { return x.id === cid; })[0], src = ((L.stories || []).filter(function (s) { return s.id === of(c); })[0] || L).source;
    var shown = value.trim(); value = canon(shown);
    if (shown.replace(/,/g, ".") === value) shown = value;
    if (c.kind !== "number" || c.status !== "current") throw new Error("only a current number can be corrected");
    if (!/^\d{1,9}(\.\d{1,4})?%?$/.test(value)) throw new Error("write the new value as a number, like 27%");
    if (/%$/.test(value) !== /%$/.test(c.value)) throw new Error(/%$/.test(c.value) ? "a percentage stays a percentage" : "this claim isn't a percentage");
    if (value === c.value) throw new Error("that is already the value");
    var old = c.value;
    c.where.forEach(function (w) { if (w === "title") src.title = putNumber(src.title, old, shown); else src.paragraphs[w] = putNumber(src.paragraphs[w], old, shown); });
    L.key_points.filter(function (k) { return of(k) === of(c); }).forEach(function (k) { if (k.sentence) k.sentence = putNumber(k.sentence, old, shown); k.text = putNumber(k.text, old, shown); k.anchors = k.anchors.map(function (a) { return putNumber(a, old, shown); }); });
    c.sentence = putNumber(c.sentence, old, shown);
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
    function find(w, text) { // a word or phrase on its own, also across a line break
      var re = "(?<!" + W + "|%)" + w.toLowerCase().replace(/’/g, "'").split(/\s+/).filter(Boolean).map(function (x) { return esc(x); }).join("\\s+") + "(?!" + W + ")";
      return spans(new RegExp(re, "giu"), text.replace(/’/g, "'"));
    }
    function xlen(s) { // length as X counts it: a link is 23, most Latin text 1 a character, everything wider 2
      var n = 0, rest = s.replace(LINK, function () { n += 23; return ""; });
      Array.from(rest).forEach(function (c) { var o = c.codePointAt(0); n += o <= 4351 || (o >= 8192 && o <= 8205) || (o >= 8208 && o <= 8223) || (o >= 8242 && o <= 8247) ? 1 : 2; });
      return n;
    }
    function utm(ch) { return SOURCE_URL + "?utm_source=" + ch + "&utm_medium=social&utm_campaign=" + CAMPAIGN; }
    function spans(re, text) { var out = [], m; re.lastIndex = 0; while ((m = re.exec(text))) { out.push([m.index, m.index + m[0].length, m[0]]); if (!re.global) break; } return out; }
    function check(post) {
      var ch = B.channels[post.channel], text = post.text, alt = post.alt || "", out = [];
      function add(rule, sev, msg, fix, span) { out.push({ rule: rule, severity: sev, message: msg, fix: fix || null, span: span || null }); }
      var claims = B.claims, sk = skips(text);
      function skipped(i) { return inside(sk, i); }
      [["", numbers(text, B.units)], [" in the alt text", numbers(alt, B.units)]].forEach(function (g) {
        g[1].forEach(function (n) {
          var f = lookup(claims, n.value), c = f.claim, span = g[0] ? null : [n.a, n.b];
          if (!c) add("claim", "block", n.value + g[0] + " isn't in the article. Every number has to come from the source.", null, span);
          else if (f.state === "corrected") add("corrected", "block", n.value + g[0] + " was corrected to " + c.value + ".", g[0] ? null : { kind: "number", from: n.value, to: spelled(c) }, span);
          else if (f.state === "withdrawn") add("withdrawn", "block", n.value + g[0] + " was withdrawn from the article.", null, span);
          else if (n.unit && c.units.length && c.units.indexOf(n.unit) < 0 && claims.some(function (x) { return x.units.indexOf(n.unit) >= 0; }))
            add("unit", "block", "In the article " + n.value + " counts " + c.units.map(function (u) { return u + "s"; }).join(" and ") + ", not " + n.unit + "s.", null, span);
        });
      });
      var said = claims.filter(function (c) { return c.kind === "quote"; });
      quotes(text).concat(quotes(alt).map(function (q) { return { text: q.text, a: null }; })).forEach(function (q) {
        if (said.some(function (c) { return norm(c.value).indexOf(norm(q.text)) >= 0; })) return;
        var ws = new Set(words(norm(q.text))), near = said.filter(function (c) { var cw = new Set(words(norm(c.value))), k = 0; ws.forEach(function (w) { if (cw.has(w)) k++; }); return c.status === "current" && k * 5 >= ws.size * 3; });
        add("quote", "block", near.length ? "The quote isn't word for word what the article says." : "This quote isn't in the article.", near.length && q.a !== null ? { kind: "replace", from: q.text, to: near[0].value } : null, q.a === null ? null : [q.a, q.b]);
      });
      used(post, claims).forEach(function (u) {
        var c = claims.filter(function (x) { return x.id === u.id; })[0];
        if (c.kind === "quote" && c.status === "withdrawn") add("withdrawn", "block", "The quote from " + (c.speaker || "the article") + " was withdrawn.");
        else if (c.kind === "quote" && c.channels && c.channels.length && c.channels.indexOf(post.channel) < 0) add("consent", "block", c.speaker + " agreed to be quoted on " + c.channels.map(function (x) { return B.channels[x].name; }).join(" and ") + ", not " + ch.name + ".");
      });
      [["banned", B.banned], ["absolute", B.absolute], ["competitor", B.competitors]].forEach(function (g) {
        g[1].forEach(function (w) {
          [["", text], [" in the alt text", alt]].forEach(function (t) {
            find(w, t[1]).forEach(function (m) {
              var said = "“" + t[1].slice(m[0], m[1]) + "”" + t[0] + " is ";
              add(g[0], "block", g[0] === "competitor" ? "Mentions " + w + t[0] + ". We don't name competitors in social posts." : said + (g[0] === "banned" ? "on the banned-words list." : "an absolute claim we can't back."), null, t[0] ? null : [m[0], m[1]]);
            });
          });
        });
      });
      spans(new RegExp("(?<!" + W + ")field ?note(?!" + W + ")", "giu"), text).forEach(function (m) {
        if (m[2] !== B.product && !skipped(m[0])) add("product_name", "warn", "Write “" + B.product + "”, not “" + m[2] + "”.", { kind: "replace", from: m[2], to: B.product }, [m[0], m[1]]);
      });
      var bangs = (text.match(/!/g) || []).length;
      if (bangs > B.max_exclamations) add("exclamations", "warn", bangs + " exclamation marks; the brand allows " + B.max_exclamations + ".", { kind: "exclamations" });
      var tags = text.match(TAG) || [];
      if (tags.length > ch.hashtags) add("hashtags", "warn", tags.length + " hashtags; " + ch.name + " posts use at most " + ch.hashtags + ".", { kind: "hashtags", keep: ch.hashtags });
      var emojis = text.match(EMOJI) || [];
      if (emojis.length > ch.emoji) add("emoji", "warn", emojis.length + " emoji; " + ch.name + " posts use at most " + ch.emoji + ".", { kind: "emoji", keep: ch.emoji });
      var links = text.match(LINK) || [];
      links.forEach(function (l) {
        if (l.indexOf(SOURCE_URL) !== 0 || !/^(?:[/?#]|$)/.test(l.slice(SOURCE_URL.length))) return;
        var src = l.match(/[?&]utm_source=([^&#]*)/);
        if (!src || src[1] !== post.channel) add("utm", "warn", src ? "The article link is tracked as " + (src[1] || "nothing") + ", so its clicks would count for the wrong channel." : "The article link has no tracking, so this post won't show up in campaign reports.", { kind: "link", from: l, to: utm(post.channel) });
      });
      if (!links.length && post.channel !== "instagram") add("link", "warn", "No link to the article.", { kind: "append", text: " " + utm(post.channel) });
      var body = Array.from(text.replace(LINK, "xxxxxxxxxxxxxxxxxxxxxxx"));
      if (!ch.thread && body.length > ch.hard) add("length", "block", body.length + " characters; " + ch.name + " allows " + ch.hard + ".");
      else if (body.length > ch.soft && !ch.thread) add("length", "warn", body.length + " characters; posts over " + ch.soft + " get cut off behind “see more”.");
      if (ch.image && !post.image) add("image", "block", ch.name + " posts need an image.");
      if (ch.image && post.image && !(post.alt || "").trim()) add("alt", "block", "The image has no alt text.");
      return out;
    }
    function score(iss) { var b = 0, w = 0; iss.forEach(function (i) { if (i.severity === "block") b++; else w++; }); return Math.max(0, 100 - 25 * b - 8 * w); }
    function applyFix(text, f) {
      if (f.kind === "replace") return text.replace(f.from, function () { return f.to; });
      if (f.kind === "link") return text.replace(new RegExp(esc(f.from) + END, "u"), function () { return f.to; });
      if (f.kind === "number") return putNumber(text, f.from, f.to);
      if (f.kind === "append") return text.replace(/\s+$/, "") + f.text;
      if (f.kind === "exclamations") { var n = (text.match(/!/g) || []).length, seen = 0; return text.replace(/!/g, function () { seen++; return seen === n ? "!" : "."; }); }
      if (f.kind === "hashtags") { (text.match(TAG) || []).slice(f.keep).forEach(function (t) { text = text.replace(new RegExp("\\s*" + t + "(?!" + W + ")", "u"), ""); }); return text; }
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
      var need = ["brand"], said = post.text + "\n" + (post.alt || ""), low = said.toLowerCase();
      if (B.quoted_people.some(function (p) { return low.indexOf(p.toLowerCase()) >= 0; }) || /\p{Nd}+%/u.test(said) || used(post, B.claims).some(function (u) { return B.claims.some(function (c) { return c.kind === "quote" && c.id === u.id; }); })) need.push("legal");
      return need;
    }
    function splitThread(text, limit) {
      limit = limit || 280;
      var body = text.trim(), room = limit - 6, parts = [], cur = "", cut;
      if (xlen(body) <= limit) return [body];
      function pieces(s, sep) { // [space before, text] in the biggest pieces that fit
        if (xlen(s) <= room) return [[sep, s]];
        var c = s.split(/(\s+)/), out = [], one = "", i;
        if (c.length > 1) { for (i = 0; i < c.length; i += 2) out = out.concat(pieces(c[i], i ? c[i - 1] : sep)); return out; }
        Array.from(s).forEach(function (x) { if (xlen(one + x) > room) { out.push(one); one = ""; } one += x; });
        return out.concat([one]).map(function (x, k) { return [k ? "" : sep, x]; });
      }
      cut = body.split(/(?<=[.!?])(\s+)/);
      for (var i = 0; i < cut.length; i += 2) pieces(cut[i], i ? cut[i - 1] : "").forEach(function (x) {
        if (cur && xlen(cur + x[0] + x[1]) > room) { parts.push(cur); cur = x[1]; } else cur = cur ? cur + x[0] + x[1] : x[1];
      });
      parts.push(cur);
      return parts.map(function (p, i) { return p + " " + (i + 1) + "/" + parts.length; });
    }
    return { check: check, score: score, applyFix: applyFix, fixAll: fixAll, requires: requires, splitThread: splitThread, xlen: xlen, find: find, utm: utm };
  }
  var api = { make: make, build: build, of: of, unskip: unskip, numbers: numbers, quotes: quotes, lookup: lookup, used: used, embargo: embargo, correct: correct, withdraw: withdraw, diff: diff, putNumber: putNumber, spelled: spelled };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.CadenceBrand = api;
})(this);
