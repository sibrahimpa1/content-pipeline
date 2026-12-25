// Port of cadence/story.py: from any article to claims, key points and first drafts, by rule.
// tests/test_story.py runs both on the same articles and requires identical results.
(function (root) {
  "use strict";
  var node = typeof module !== "undefined" && module.exports, BR = node ? require("./brand.js") : root.CadenceBrand;
  var UP = "A-ZÀ-ÖØ-ÞČĆĐŠŽŁŚŻİŞĞ", LOW = "a-zA-ZÀ-ɏ'’-", NAME = "([" + UP + "][" + LOW + "]+(?: [" + UP + "][" + LOW + "]+){1,2})", SAYS = "(?:says|said|explains|explained|adds|added)";
  var AFTER = new RegExp("(?:^|[ ,])" + SAYS + " " + NAME), BEFORE = new RegExp(NAME + "(?:, [^.“”\"]{1,80},)? " + SAYS + "(?=[ ,:]|$)");
  var NOT_UNITS = "this less across does plus minus times always perhaps versus thus various previous towards besides".split(" ");
  var STOP = ("a about above after again all also an and any are as at back be because been before being between both but by can could did do does down each even every few for from " +
    "had has have he her here him his how i if in into is it its just last less like made make many may more most much must my new no none nor not now of off on once one only or other our out over " +
    "own per same she should so some such than that the their them then there these they this those through to too two under until up us use used very was we were what when where which while who whose " +
    "why will with would you your").split(" ");
  var LEAN = "None It Its They Their That This These Those But And So Or He She Both However Also Then There Instead Yet".split(" ");
  var ORDER = /^(?:First|Second|Third|Fourth|Fifth|Finally|Last|Next)(?:ly)?, /, QUOTES = /[“”"]/;
  var MAX_TEXT = 40000, MAX_PARAGRAPHS = 200;
  function len(s) { return Array.from(s).length; }
  function cut(s, n) { return Array.from(s).slice(0, n).join(""); }
  function has(list, x) { return list.indexOf(x) >= 0; }
  function trim(s) { return s.replace(/^ +| +$/g, ""); }
  function all(re, s) { return s.match(re) || []; }

  function tidy(s) {
    return s.replace(/\r\n/g, "\n").replace(/\r/g, "\n").replace(/[\x00-\x09\x0b-\x1f\x7f-\xa0\u1680\u2000-\u200b\u2028\u2029\u202f\u205f\u3000\ufeff]/g, " ").replace(/ +/g, " ");
  }
  function slugOf(s) { return s.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, ""); }
  function read(title, url, text, author) {
    title = trim(tidy(title).replace(/\n/g, " ")); author = trim(tidy(author || "").replace(/\n/g, " ")); url = url.trim();
    if (len(title) < 5 || len(title) > 200) throw new Error("the title is 5 to 200 characters");
    if (!/^https?:\/\/[a-zA-Z0-9.-]+(?::[0-9]{1,5})?(?:\/[a-zA-Z0-9._~%/+-]*)?(?:[?#][^ <>"']*)?$/.test(url) || len(url) > 300) throw new Error("the link is a full web address, like https://example.com/article");
    if (len(text) > MAX_TEXT) throw new Error("the article is over 40,000 characters");
    var paras = tidy(text).split("\n").map(function (l) { return trim(l).replace(/^(?:#{1,6}|[-*>•]|[0-9]{1,2}[.)]) +/, "").replace(/\*\*/g, ""); }).filter(Boolean);
    if (paras.length > MAX_PARAGRAPHS) throw new Error("the article has over " + MAX_PARAGRAPHS + " paragraphs");
    if (paras.reduce(function (n, p) { return n + len(p); }, 0) < 200) throw new Error("the article is too short to make posts from");
    url = url.split(/[?#]/)[0].replace(/\/+$/, "");
    var slug = slugOf(url.replace(/^https?:\/\/[^/]*/, "").split("/").pop()) || slugOf(title);
    return { title: title, url: url, slug: slug.slice(0, 40).replace(/^-+|-+$/g, "") || "article", author: cut(author, 120), paragraphs: paras };
  }

  function counted(paras) {
    var out = [];
    paras.forEach(function (p) {
      BR.numbers(p).forEach(function (m) {
        var ws = all(/[a-z]+/g, p.slice(m.b, m.b + 60).split(/[.!?;:,\n]|\p{Nd}/u)[0].toLowerCase()).slice(0, 3);
        for (var i = 0; i < ws.length; i++) if (ws[i].length >= 4 && /[^s]s$/.test(ws[i]) && !has(NOT_UNITS, ws[i])) { if (!has(out, ws[i].slice(0, -1))) out.push(ws[i].slice(0, -1)); break; }
      });
    });
    return out.slice(0, 12);
  }
  function speaker(p) { var rest = tidy(p.replace(/[“"][^”"]*[”"]/g, " ")), m = rest.match(AFTER) || rest.match(BEFORE); return m ? m[1] : null; }
  function standing(paras) {
    var out = [];
    paras.forEach(function (p) {
      if (QUOTES.test(p)) return;
      p.split(/(?<=[.!?]) +/).forEach(function (s) { if (len(s) >= 30 && len(s) <= 240 && /[.!]$/.test(s) && new RegExp("^[" + UP + "0-9]").test(s) && !has(LEAN, s.split(/[ ,]/)[0])) out.push(s); });
    });
    return out;
  }
  function weight(s, title) {
    var found = BR.numbers(s), w = found.some(function (n) { return /%$/.test(n.value); }) ? 4 : found.length ? 3 : 0, mine = all(/[a-z]+/g, s.toLowerCase());
    if (ORDER.test(s)) w += 2;
    if (all(/[a-z]+/g, title.toLowerCase()).some(function (x) { return x.length >= 5 && has(mine, x); })) w++;
    return w - (len(s) > 160 ? 1 : 0);
  }
  function plain(s) { s = Array.from(s.replace(ORDER, "")); return (s[0] || "").toUpperCase() + s.slice(1).join(""); }
  function clip(s, n) {
    s = s.replace(/[.!]+$/, "");
    if (len(s) <= n) return s;
    var c = cut(s, n - 1), k = c.lastIndexOf(" ");
    return (k >= 0 ? c.slice(0, k) : c).replace(/[ ,;:]+$/, "") + "…";
  }
  function count(hay, x) { return hay.split(x).length - 1; }
  function anchors(s, text) {
    var out = [], ws = [], m, re = /[a-zA-Z][a-zA-Z-]*[a-zA-Z]/g, low = text.toLowerCase(), good, pairs = [];
    BR.numbers(s).forEach(function (n) {
      var w = s.slice(n.b).match(/^ [a-zA-Z-]+/), got = /%$/.test(n.value) ? s.slice(n.a, n.b) : w ? s.slice(n.a, n.b) + w[0] : n.b - n.a > 1 ? s.slice(n.a, n.b) : null;
      if (got && !has(out, got)) out.push(got);
    });
    if (out.length) return out;
    while ((m = re.exec(s))) ws.push([m[0], m.index]);
    good = ws.filter(function (w) { return w[0].length >= 4 && !has(STOP, w[0].toLowerCase()); });
    for (var i = 1; i < good.length; i++) if (good[i][1] === good[i - 1][1] + good[i - 1][0].length + 1) pairs.push(good[i - 1][0] + " " + good[i][0]);
    if (pairs.length) return [pairs.map(function (p, i) { return [count(low, p.toLowerCase()), -p.length, i, p]; }).sort(order)[0][3]];
    return good.length ? [good.map(function (w, i) { return [-w[0].length, i, w[0]]; }).sort(order)[0][2]] : [];
  }
  function order(a, b) { for (var i = 0; i < a.length - 1; i++) if (a[i] !== b[i]) return a[i] - b[i]; return 0; }
  function ranked(list, title, get) { return list.map(function (x, i) { return [-weight(get(x), title), i, x]; }).sort(order).map(function (x) { return [x[1], x[2]]; }); }

  function compose(article, sid, nClaims, nPoints) {
    var paras = article.paragraphs, src = { title: article.title, author: article.author, url: article.url, paragraphs: paras }, units = counted(paras.concat([src.title])), people = [], text = paras.join("\n"), points = [], seen = [];
    var found = BR.build(src, units, nClaims, sid);
    found.forEach(function (c) { if (c.kind === "quote") { c.speaker = speaker(c.sentence); if (c.speaker && !has(people, c.speaker)) people.push(c.speaker); } });
    ranked(standing(paras), src.title, function (s) { return s; }).forEach(function (x) {
      if (points.length === 5) return;
      var s = x[1], a = anchors(s, text);
      if (a.length && !has(seen, s) && weight(s, src.title) > 0) { seen.push(s); points.push([x[0], { text: clip(plain(s), 110), anchors: a, sentence: plain(s) }]); }
    });
    points = points.sort(function (a, b) { return a[0] - b[0]; }).map(function (p) { return p[1]; });
    if (people.length) points.push({ text: "Quote from " + people[0], anchors: [people[0]] });
    points = points.map(function (p, i) { return Object.assign(p, { id: "K" + (nPoints + i + 1), story: sid }); });
    return { story: { id: sid, url: article.url, slug: article.slug, source: src, people: people, units: units }, claims: found, key_points: points };
  }

  // ---------- drafts ----------
  function rules(kit) { return BR.make(kit, null, kit.url, kit.campaign); }
  function passes(post, kit) {
    var B = rules(kit); post = Object.assign({}, post, { text: B.fixAll(post) });
    return B.check(post).some(function (i) { return i.severity === "block"; }) ? null : post;
  }
  function onX(s, title, kit) { var B = rules(kit), t = s + " " + B.utm("x"); return B.xlen(t) <= 280 ? passes({ channel: "x", angle: title, text: t }, kit) : null; }
  function fromPoint(k, kit) { return onX(k.sentence, clip(k.text, 48), kit) || { channel: "linkedin", angle: clip(k.text, 48), text: k.sentence + "\n\nThe full article: " + rules(kit).utm("linkedin") }; }
  function first(list, fn) { for (var i = 0; i < list.length; i++) { var r = fn(list[i]); if (r) return r; } return null; }
  function drafts(story, points, kit) {
    var title = story.source.title, paras = story.source.paragraphs, lines = points.filter(function (k) { return k.sentence; }), more = "\n\nThe full article: " + rules(kit).utm("linkedin"), out = [];
    var best = ranked(lines, title, function (k) { return k.sentence; }).map(function (x) { return x[1]; });
    if (best.length > 1) out.push(passes({ channel: "linkedin", angle: clip(title, 60), text: best[0].sentence + "\n\n" + lines.filter(function (k) { return k !== best[0]; }).slice(0, 3).map(function (k) { return "• " + k.sentence; }).join("\n") + more }, kit));
    var short = null;
    out.push(first(best.slice(1).concat(best.slice(0, 1)), function (k) { var p = onX(k.sentence, clip(k.text, 48), kit); if (p) short = k; return p; }));
    out.push(first(kit.claims, function (c) { return c.kind === "quote" && c.speaker ? onX("“" + (/[.!?]$/.test(c.value) ? c.value : c.value + ".") + "” " + c.speaker, "In " + c.speaker + "'s words", kit) : null; }));
    out.push(first(best.slice(1).filter(function (k) { return k !== short; }), function (k) {
      var p = paras.filter(function (p) { return p.indexOf(Array.from(k.sentence).slice(1).join("")) >= 0 && !QUOTES.test(p) && len(p) > len(k.sentence) + 40; })[0];
      return p ? passes({ channel: "linkedin", angle: clip(k.text, 48), text: p + more }, kit) : null;
    }));
    return out.filter(Boolean);
  }

  // ---------- wording ----------
  function phrases(text) {
    var out = [];
    BR.unskip(tidy(text).replace(/’/g, "'").toLowerCase()).split(/[^a-z' -]+/).forEach(function (part) {
      var ws = part.split(" ").map(function (w) { return w.replace(/^['-]+|['-]+$/g, ""); }).filter(Boolean);
      ws.forEach(function (_, i) { [3, 2, 1].forEach(function (n) {
        var g = ws.slice(i, i + n), s = g.join(" ");
        if (g.length === n && !has(STOP, g[0]) && !has(STOP, g[n - 1]) && (n > 1 || g[0].length >= 5) && !has(out, s)) out.push(s);
      }); });
    });
    return out;
  }
  var api = { read: read, compose: compose, drafts: drafts, fromPoint: fromPoint, phrases: phrases };
  if (node) module.exports = api; else root.CadenceStory = api;
})(this);
