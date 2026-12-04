(function () {
  "use strict";
  var D = window.CADENCE, U = D.users;
  var COL = { nora: "#ff4f2e", sam: "#2d6be4", priya: "#0f9d58" };
  var CH = { linkedin: "LinkedIn", instagram: "Instagram", x: "X" };
  var S = {
    as: "nora", route: "calendar", arg: null, brand: JSON.parse(JSON.stringify(D.brand)), week: D.week,
    posts: JSON.parse(JSON.stringify(D.posts)), log: JSON.parse(JSON.stringify(D.log)), outbox: [], heat: null, palette: false,
  };
  var B = window.CadenceBrand.make(S.brand, D.source, D.url, D.campaign);
  function rebrand() { B = window.CadenceBrand.make(S.brand, D.source, D.url, D.campaign); }

  // ---------- helpers ----------
  function esc(s) { return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; }); }
  function $(s) { return document.querySelector(s); }
  function role() { return U[S.as].role; }
  function first(u) { return U[u] ? U[u].name.split(" ")[0] : u; }
  function av(u, s) { return '<span class="av" style="background:' + COL[u] + (s ? ";width:" + s + "px;height:" + s + "px" : "") + '">' + U[u].name.split(" ").map(function (x) { return x[0]; }).join("") + "</span>"; }
  function toast(t, err) { var el = $("#toast"); el.textContent = t; el.className = err ? "err" : ""; void el.offsetWidth; el.classList.add("show"); clearTimeout(toast.t); toast.t = setTimeout(function () { el.classList.remove("show"); }, err ? 4200 : 2600); }
  function log(what, extra) { S.log.push(Object.assign({ seq: S.log.length + 1, who: S.as, what: what }, extra || {})); }
  function list() { return Object.keys(S.posts).sort().map(function (k) { return S.posts[k]; }); }
  function view(p) {
    var iss = B.check(p);
    var covers = D.key_points.filter(function (k) { return k.anchors.some(function (a) { return p.text.toLowerCase().indexOf(a.toLowerCase()) >= 0; }); }).map(function (k) { return k.id; });
    return { issues: iss, score: B.score(iss), requires: B.requires(p), blocked: iss.some(function (i) { return i.severity === "block"; }), covers: covers, thread: p.channel === "x" ? B.splitThread(p.text) : null };
  }
  function scoreCls(s) { return s >= 90 ? "s-good" : s >= 60 ? "s-mid" : "s-bad"; }
  function chip(ch) { return '<span class="chip ch-' + ch + '">' + CH[ch] + "</span>"; }
  function stat(st) { return '<span class="chip st-' + st + '">' + st.replace("_", " ") + "</span>"; }
  function excerpt(t, n) { t = t.replace(/https?:\/\/\S+/g, "").replace(/\s+/g, " ").trim(); return t.length > n ? t.slice(0, n - 1) + "…" : t; }
  function hh(h) { return (h < 10 ? "0" : "") + h + ":00"; }

  // ---------- engagement and calendar rules (mirror cadence/studio.py) ----------
  var PEAKS = { linkedin: [[[0, 1, 2, 3], 8.5, 1.0], [[1, 2], 12, .7], [[0, 1, 2, 3, 4], 17, .45]], instagram: [[[0, 1, 2, 3, 4], 19, .9], [[5, 6], 11, 1.0], [[2], 12.5, .5]], x: [[[0, 1, 2, 3, 4], 9, .8], [[0, 1, 2, 3, 4], 12.5, 1.0], [[0, 1, 2, 3], 17.5, .6]] };
  function engagement(ch, d, h) { var s = 0.08; PEAKS[ch].forEach(function (p) { if (p[0].indexOf(d) >= 0) s += p[2] * Math.exp(-((h - p[1]) * (h - p[1])) / 2.2); }); return Math.round(Math.min(1, s) * 1000) / 1000; }
  function problems(p, d, h) {
    var w = S.week, out = [];
    if (w.blackout[d] || w.blackout[String(d)]) out.push(w.blackout[d] || w.blackout[String(d)]);
    if (!(h >= w.window[0] && h < w.window[1])) out.push("outside the " + w.window[0] + ":00–" + w.window[1] + ":00 window");
    var same = list().filter(function (q) { return q.id !== p.id && q.slot && q.channel === p.channel; });
    if (same.filter(function (q) { return q.slot[0] === d; }).length >= w.max_per_day) out.push("already " + w.max_per_day + " " + CH[p.channel] + " posts that day");
    same.forEach(function (q) { if (q.slot[0] === d && Math.abs(q.slot[1] - h) < w.min_gap_hours) out.push("less than " + w.min_gap_hours + "h after " + q.id + " on " + CH[p.channel]); });
    return out;
  }
  function bestSlots(p, n) {
    var c = [];
    for (var d = 0; d < 7; d++) for (var h = S.week.window[0]; h < S.week.window[1]; h++) if (!problems(p, d, h).length) c.push([engagement(p.channel, d, h), -d, -h, d, h]);
    c.sort(function (a, b) { for (var i = 0; i < 3; i++) if (a[i] !== b[i]) return b[i] - a[i]; return 0; });
    return c.slice(0, n || 3).map(function (x) { return { day: x[3], hour: x[4], engagement: x[0] }; });
  }

  // ---------- workflow (mirror cadence/studio.py) ----------
  function deny(msg) { toast(msg, true); return false; }
  function edit(p, text, alt) {
    if (role() !== "writer") return deny("Only the writer edits posts. Reviewers request changes.");
    if (["draft", "changes_requested"].indexOf(p.status) < 0) return deny(p.id + " is " + p.status.replace("_", " ") + "; it can't be edited now.");
    if (text != null) p.text = text; if (alt != null) p.alt = alt;
    p.version++; p.approvals = {};
    return true;
  }
  function submit(p) {
    if (role() !== "writer") return deny("Only the writer submits posts.");
    var v = view(p);
    if (v.blocked) return deny("Fix the blocking issues first.");
    p.status = "in_review"; p.approvals = {}; log("submitted", { post: p.id, needs: v.requires.join(" + ") });
    toast("Sent for review: " + v.requires.map(function (r) { return r === "brand" ? "Sam (brand)" : "Priya (legal)"; }).join(" and ") + "."); return true;
  }
  function approve(p) {
    var r = role(), need = B.requires(p);
    if (p.status !== "in_review") return deny(p.id + " isn't in review.");
    if (S.as === p.author) return deny("Nobody approves their own post.");
    if (need.indexOf(r) < 0) return deny("This post needs " + need.join(" and ") + " approval; " + first(S.as) + " is " + r + ".");
    p.approvals[r] = { by: S.as, version: p.version }; log("approved as " + r, { post: p.id });
    if (need.every(function (n) { return p.approvals[n]; })) { p.status = "approved"; toast(p.id + " is approved. Drag it onto the calendar, or use Auto-schedule."); }
    else toast("Approved as " + r + ". Waiting for " + need.filter(function (n) { return !p.approvals[n]; }).join(" and ") + ".");
    return true;
  }
  function requestChanges(p, note) {
    if (role() === "writer") return deny("Writers edit; reviewers request changes.");
    if (!note.trim()) return deny("Say what needs to change.");
    p.status = "changes_requested"; p.slot = null; p.approvals = {}; p.comments.push({ by: S.as, text: note.trim() });
    log("requested changes", { post: p.id, note: note.trim() }); toast("Sent back to Nora with your note."); return true;
  }
  function schedule(p, d, h, quiet) {
    if (role() === "legal") return deny("Legal approves; it doesn't schedule.");
    if (["approved", "scheduled"].indexOf(p.status) < 0) return deny("Only approved posts go on the calendar. " + p.id + " is " + p.status.replace("_", " ") + ".");
    var pr = problems(p, d, h);
    if (pr.length) return deny("Can't put " + p.id + " there: " + pr.join("; ") + ".");
    p.slot = [d, h]; p.status = "scheduled"; log("scheduled", { post: p.id, when: S.week.days[d] + " " + hh(h) });
    if (!quiet) toast(p.id + " goes out " + S.week.days[d] + " at " + hh(h) + " (" + Math.round(engagement(p.channel, d, h) * 100) + "% of peak engagement).");
    return true;
  }
  function autoSchedule() {
    if (role() === "legal") return deny("Legal approves; it doesn't schedule.");
    var todo = list().filter(function (p) { return p.status === "approved"; }).sort(function (a, b) {
      var ka = view(a).covers.indexOf("K1") >= 0 ? 0 : 1, kb = view(b).covers.indexOf("K1") >= 0 ? 0 : 1;
      return ka - kb || view(b).score - view(a).score || (a.id < b.id ? -1 : 1);
    });
    if (!todo.length) return deny("No approved posts are waiting for a slot.");
    var placed = [];
    todo.forEach(function (p) { var b = bestSlots(p, 1)[0]; if (b && schedule(p, b.day, b.hour, true)) placed.push(p.id + " → " + S.week.days[b.day].split(" ")[0] + " " + hh(b.hour)); });
    log("auto-scheduled", { posts: placed.join(", ") }); toast("Placed " + placed.length + " posts in their best free slots: " + placed.join(", "));
  }
  function suggest(k) {
    if (role() !== "writer") return deny("Nora asks Claude for drafts.");
    var rec = D.suggestions[k]; if (!rec) return deny("No suggestion for " + k + ".");
    var id = "P-" + String(Object.keys(S.posts).length + 1).padStart(2, "0");
    S.posts[id] = { id: id, channel: rec.channel, angle: rec.angle, text: rec.text, image: rec.image || null, alt: rec.alt || null, status: "draft", version: 1, approvals: {}, comments: [], slot: null, author: "nora", drafted_by: "claude", claude_text: rec.text };
    log("Claude drafted", { post: id, key_point: k }); return id;
  }
  function publishRun() {
    var done = [], held = [];
    list().filter(function (p) { return p.status === "scheduled"; }).sort(function (a, b) { return a.slot[0] - b.slot[0] || a.slot[1] - b.slot[1]; }).forEach(function (p, i) {
      var need = B.requires(p);
      if (!need.every(function (r) { return p.approvals[r] && p.approvals[r].version === p.version; })) { p.status = "changes_requested"; held.push(p.id); return; }
      if (view(p).blocked) { p.status = "changes_requested"; p.slot = null; p.comments.push({ by: "publisher", text: "Held at send time: the post breaks a brand rule added after it was approved." }); held.push(p.id); log("held at send time", { post: p.id, who: "publisher" }); return; }
      var key = p.id + "-v" + p.version, att = 0, parts = view(p).thread || [p.text];
      if (i === 0) { att++; S.outbox.push({ key: key, post: p.id, status: "429 rate limited", attempt: att, at: S.week.days[p.slot[0]] + " " + hh(p.slot[1]) }); }
      att++;
      S.outbox.push({ key: key, post: p.id, status: "sent", attempt: att, at: S.week.days[p.slot[0]] + " " + hh(p.slot[1]), channel: p.channel, payload: { channel: p.channel, idempotency_key: key, parts: parts, image: p.image || undefined, alt_text: p.alt || undefined } });
      p.status = "published"; done.push(p.id); log("published", { post: p.id, attempts: att, who: "publisher" });
    });
    toast(done.length || held.length ? (done.length ? "Published " + done.join(", ") + ". One rate limit was retried." : "") + (held.length ? " Held " + held.join(", ") + ": rules or approvals changed since review." : "") : "Nothing scheduled to publish.", held.length && !done.length);
  }

  // ---------- routing ----------
  function parse() {
    var h = location.hash.replace(/^#/, ""), q = "";
    if (h.indexOf("?") >= 0) { q = h.split("?")[1]; h = h.split("?")[0]; }
    var as = (q.match(/as=(\w+)/) || [])[1];
    if (as && U[as]) S.as = as;
    var p = (h || "calendar").split("/"); S.route = p[0]; S.arg = p[1] || null;
  }
  function go(h) { location.hash = "#" + h; }

  // ---------- frame ----------
  function queueFor(u) { var r = U[u].role; return list().filter(function (p) { return p.status === "in_review" && B.requires(p).indexOf(r) >= 0 && !p.approvals[r]; }); }
  function bar() {
    var mine = role() === "writer" ? list().filter(function (p) { return p.status === "changes_requested" || (p.status === "draft" && view(p).blocked); }).length : queueFor(S.as).length;
    var tabs = [["calendar", "Calendar"], ["queue", role() === "writer" ? "To fix" : "To review", mine], ["source", "Source"], ["brand", "Brand kit"], ["insights", "Best times"], ["outbox", "Outbox"], ["results", "Results"], ["admin", "Admin"], ["evals", "Evals"]];
    return '<header class="bar"><div class="logo">Cadence<i></i></div><div class="camp"><span class="dot" style="background:var(--hot)"></span>First-week campaign <small>· 30 Nov – 6 Dec · Fieldnote</small></div><nav class="views">' +
      tabs.map(function (t) { return '<a href="#' + t[0] + '" class="' + (S.route === t[0] || (t[0] === "calendar" && S.route === "post") ? "on" : "") + '">' + t[1] + (t[2] ? '<span class="n">' + t[2] + "</span>" : "") + "</a>"; }).join("") +
      '</nav><div class="team"><span class="wl">Working as</span>' + Object.keys(U).map(function (u) { return '<button data-as="' + u + '" class="' + (u === S.as ? "on" : "") + '" title="' + esc(U[u].name + " · " + U[u].title) + '">' + av(u) + "</button>"; }).join("") +
      '<div class="who"><b>' + esc(U[S.as].name) + "</b><small>" + esc(U[S.as].title) + "</small></div></div></header>";
  }

  // ---------- calendar ----------
  function card(p) {
    var v = view(p);
    return '<a class="pc ' + p.channel + '" href="#post/' + p.id + '" draggable="' + (["approved", "scheduled"].indexOf(p.status) >= 0) + '" data-drag="' + p.id + '"><div class="m">' + chip(p.channel) + stat(p.status) + '<span class="score ' + scoreCls(v.score) + '" style="margin-left:auto">' + v.score + '</span></div><div class="t">' + esc(excerpt(p.text, 110)) + '</div><div class="m small muted">' + p.id + " · " + esc(p.angle) + (v.blocked ? ' · <span style="color:var(--bad);font-weight:600">' + v.issues.filter(function (i) { return i.severity === "block"; }).length + " blocking</span>" : "") + "</div></a>";
  }
  function calendar() {
    var ps = list(), groups = [["Ready to schedule", ps.filter(function (p) { return p.status === "approved"; })], ["In review", ps.filter(function (p) { return p.status === "in_review"; })], ["Drafts and changes", ps.filter(function (p) { return p.status === "draft" || p.status === "changes_requested"; })], ["Published", ps.filter(function (p) { return p.status === "published" || p.status === "failed"; })]];
    var tray = '<aside class="tray"><div style="display:flex;gap:8px"><button class="btn hot" data-act="auto" style="flex:1;justify-content:center">✦ Auto-schedule</button></div>' +
      groups.map(function (g) { return g[1].length ? "<h4>" + g[0] + "<span>" + g[1].length + "</span></h4>" + g[1].map(card).join("") : ""; }).join("") + "</aside>";
    var sch = ps.filter(function (p) { return p.slot; });
    var cov = D.key_points.filter(function (k) { return ps.some(function (p) { return view(p).covers.indexOf(k.id) >= 0; }); }).length;
    var head = '<div class="grid-head"><div><div class="h1" style="font-size:22px">Week of 30 November</div><div class="stats" style="margin-top:6px"><span><b>' + ps.filter(function (p) { return ["approved", "scheduled", "published"].indexOf(p.status) >= 0; }).length + "</b>approved</span><span><b>" + sch.length + "</b>scheduled</span><span><b>" + cov + "/" + D.key_points.length + "</b>key points covered</span><span><b>" + ps.filter(function (p) { return view(p).blocked; }).length + '</b>blocked</span></div></div><div style="margin-left:auto;display:flex;gap:8px;align-items:center"><span class="small muted">Best times for</span><span class="seg">' +
      [["", "Off"], ["linkedin", "LinkedIn"], ["instagram", "Instagram"], ["x", "X"]].map(function (c) { return '<button data-heat="' + c[0] + '" class="' + ((S.heat || "") === c[0] ? "on" : "") + '">' + c[1] + "</button>"; }).join("") + "</span></div></div>";
    var hint = "";
    var blocked = ps.filter(function (p) { return view(p).blocked; });
    if (role() === "writer" && blocked.length) hint = '<div class="hint"><span class="ic">✦</span><div><b>Claude drafted ' + ps.length + " posts from “" + esc(D.source.title) + "”.</b> " + blocked.length + ' are blocked by brand rules (a number the article doesn\'t contain, a competitor, banned words, missing alt text). Fix them, then drag approved posts onto the week, or press Auto-schedule.</div><a class="btn dark" href="#post/' + blocked[0].id + '" style="margin-left:auto">Fix ' + blocked[0].id + "</a></div>";
    else if (role() !== "writer" && queueFor(S.as).length) hint = '<div class="hint"><span class="ic">✓</span><div><b>' + queueFor(S.as).length + " posts wait for your " + role() + " review.</b> " + (role() === "legal" ? "You only see posts with customer quotes or percentages." : "Every post needs brand approval.") + '</div><a class="btn dark" href="#post/' + queueFor(S.as)[0].id + '" style="margin-left:auto">Review ' + queueFor(S.as)[0].id + "</a></div>";
    var g = '<div class="wk"><div class="dh"></div>' + S.week.days.map(function (d, i) { var b = S.week.blackout[i] || S.week.blackout[String(i)]; return '<div class="dh">' + esc(d.split(" ")[0]) + "<small>" + esc(d.split(" ").slice(1).join(" ")) + (b ? " · offsite" : "") + "</small></div>"; }).join("");
    for (var h = 8; h < 20; h++) {
      g += '<div class="hr">' + hh(h) + "</div>";
      for (var d = 0; d < 7; d++) {
        var b = S.week.blackout[d] || S.week.blackout[String(d)], out = h >= S.week.window[1];
        var heat = S.heat && !b && !out ? '<span class="heat" style="background:rgba(255,79,46,' + (engagement(S.heat, d, h) * 0.32).toFixed(3) + ')"></span>' : "";
        var evs = sch.filter(function (p) { return p.slot[0] === d && p.slot[1] === h; }).map(function (p) { return '<a class="ev ' + p.channel + " " + p.status + '" href="#post/' + p.id + '" draggable="true" data-drag="' + p.id + '"><b>' + CH[p.channel] + " · " + p.id + (p.status === "published" ? " · sent" : "") + "</b>" + esc(excerpt(p.text, 46)) + "</a>"; }).join("");
        g += '<div class="cell' + (b || out ? " bad" : "") + '" data-d="' + d + '" data-h="' + h + '">' + heat + evs + (b && h === 12 ? '<div class="blk">' + esc(b) + "</div>" : "") + "</div>";
      }
    }
    g += "</div>";
    return '<div class="cal">' + tray + '<section class="grid-wrap">' + head + hint + '<div class="week">' + g + "</div></section></div>";
  }

  // ---------- editor ----------
  function marks(text, iss) {
    var sp = iss.filter(function (i) { return i.span; }).sort(function (a, b) { return a.span[0] - b.span[0]; });
    var out = "", at = 0;
    sp.forEach(function (i) { if (i.span[0] < at) return; out += esc(text.slice(at, i.span[0])) + '<mark class="' + i.severity + '">' + esc(text.slice(i.span[0], i.span[1])) + "</mark>"; at = i.span[1]; });
    return out + esc(text.slice(at)) + "\n";
  }
  function issuesHtml(p, v) {
    if (!v.issues.length) return '<div class="allgood">✓ On brand. Every number is in the article.</div>';
    var canFix = role() === "writer" && ["draft", "changes_requested"].indexOf(p.status) >= 0;
    var fixable = v.issues.filter(function (i) { return i.fix; }).length;
    return (fixable && canFix ? '<div style="display:flex;justify-content:flex-end;margin-bottom:8px"><button class="btn sm dark" data-act="fixall">Fix all ' + fixable + ' <span class="k">F</span></button></div>' : "") + v.issues.map(function (i, n) {
      return '<div class="iss ' + i.severity + '"><span class="sv">' + (i.severity === "block" ? "!" : "~") + '</span><div class="grow"><b>' + { claim: "Unverified number", banned: "Banned word", absolute: "Absolute claim", competitor: "Competitor named", product_name: "Product name", exclamations: "Too excited", hashtags: "Too many hashtags", emoji: "Too many emoji", utm: "Untracked link", link: "No link", length: "Too long", image: "No image", alt: "No alt text" }[i.rule] + '</b><div class="small muted">' + esc(i.message) + "</div></div>" + (i.fix && canFix ? '<button class="btn sm" data-fix="' + n + '">Fix</button>' : i.severity === "block" ? '<span class="small" style="color:var(--bad);font-weight:600">Blocks review</span>' : "") + "</div>";
    }).join("");
  }
  function preview(p, v) {
    var text = p.text;
    function linky(t) { return t.split(/(https?:\/\/\S+|#\w+)/).map(function (part, i) { if (i % 2 === 0) return esc(part); return part[0] === "#" ? '<span class="tag">' + esc(part) + "</span>" : '<a href="#">' + esc(part.replace(/\?.*$/, "").replace("https://", "")) + "</a>"; }).join(""); }
    if (p.channel === "x") {
      return '<div class="pv x">' + v.thread.map(function (t) { var body = t.replace(/https?:\/\/\S+/g, "x".repeat(23)); return '<div class="tw"><span class="brandav" style="background:var(--ink);color:#fff;display:grid;place-items:center;font-weight:800">F</span><div><b style="font-size:14px">Fieldnote</b> <span class="muted small">@fieldnote · now</span><div class="tx">' + linky(t) + '</div><div class="cnt" style="color:' + (body.length > 280 ? "var(--bad)" : "") + '">' + body.length + "/280</div></div></div>"; }).join("") + "</div>";
    }
    var cut = p.channel === "linkedin" ? 210 : 125, short = text.length > cut ? text.slice(0, cut).replace(/\s+\S*$/, "") : text;
    var img = p.image ? '<div class="img"><span class="alt' + (p.alt ? "" : " miss") + '">' + (p.alt ? "ALT: " + esc(p.alt) : "No alt text") + "</span></div>" : "";
    if (p.channel === "instagram") return '<div class="pv instagram"><div class="top"><span class="brandav">F</span><div><b>fieldnote</b><small>Sponsored? No · Berlin</small></div></div>' + (img || '<div class="img"><span class="alt miss">No image</span></div>') + '<div class="acts"><span>♡ Like</span><span>◯ Comment</span><span>↗ Share</span></div><div class="body"><b>fieldnote</b> ' + linky(short) + (short.length < text.length ? '<span class="more">… more</span>' : "") + "</div></div>";
    return '<div class="pv linkedin"><div class="top"><span class="brandav">F</span><div><b>Fieldnote</b><small>Field service scheduling · 4,120 followers</small></div></div><div class="body">' + linky(short) + (short.length < text.length ? '<span class="more">…see more</span>' : "") + "</div>" + img + '<div class="acts"><span>Like</span><span>Comment</span><span>Repost</span><span>Send</span></div></div>';
  }
  function traces(p) {
    var nums = p.text.replace(/https?:\/\/\S+|#\w+|\b\d+\/\d+\b/g, " ").match(/\d+(?:[.,]\d+)?%?/g) || [];
    if (!nums.length) return '<div class="small muted">No numbers in this post.</div>';
    return nums.filter(function (n, i, a) { return a.indexOf(n) === i; }).map(function (n) {
      var src = null; D.source.paragraphs.some(function (para) { return para.split(/(?<=[.!?])\s+/).some(function (s) { if (s.indexOf(n.replace(/%$/, "")) >= 0) { src = s; return true; } }); });
      return '<div class="trace"><span class="n" style="color:' + (src ? "var(--ok)" : "var(--bad)") + '">' + esc(n) + "</span> " + (src ? "from the article<q>" + esc(src) + "</q>" : '<b style="color:var(--bad)">not in the article</b>') + "</div>";
    }).join("");
  }
  var FACTS = [["9 days", "Before: days until a new technician runs a job alone"], ["5.5 days", "After: the median across the teams studied"], ["40 field service teams", "How many teams were studied"], ["25 most common jobs", "What the job library starts with"], ["31% fewer callbacks", "In the first month, for teams that did all three habits"], ["a ride-along on day two", "Habit one"], ["a buddy check-in on day five", "Habit three"]];
  function ring(v) { var r = 26, c = 2 * Math.PI * r, col = v >= 90 ? "#0f9d58" : v >= 60 ? "#c77700" : "#e5383b"; return '<div class="ring"><svg width="64" height="64"><circle cx="32" cy="32" r="' + r + '" fill="none" stroke="#ecebe7" stroke-width="6"/><circle cx="32" cy="32" r="' + r + '" fill="none" stroke="' + col + '" stroke-width="6" stroke-linecap="round" stroke-dasharray="' + c * v / 100 + " " + c + '"/></svg><b style="color:' + col + '">' + v + "</b></div>"; }
  function editor() {
    var p = S.posts[S.arg];
    if (!p) return '<div class="wrap"><h1 class="h1">Post not found</h1></div>';
    var v = view(p), editable = role() === "writer" && ["draft", "changes_requested"].indexOf(p.status) >= 0;
    var ids = list().map(function (x) { return x.id; }), i = ids.indexOf(p.id);
    var col1 = '<div class="ed-col"><div class="crumbs"><a href="#calendar">← Calendar</a><span>·</span>' + chip(p.channel) + stat(p.status) + '<span style="margin-left:auto">' + (i > 0 ? '<a href="#post/' + ids[i - 1] + '">↑ ' + ids[i - 1] + "</a> " : "") + (i < ids.length - 1 ? ' <a href="#post/' + ids[i + 1] + '">' + ids[i + 1] + " ↓</a>" : "") + '</span></div><div style="display:flex;gap:14px;align-items:center"><div style="flex:1"><h1 class="ttl">' + esc(p.angle) + '</h1><div class="small muted">' + p.id + " · drafted by Claude from the article · version " + p.version + (p.text !== p.claude_text ? " · edited by Nora" : "") + "</div></div>" + ring(v.score) + "</div>" +
      '<div class="box"><div class="hl" id="hl">' + marks(p.text, v.issues) + '</div><textarea id="tx" spellcheck="false" ' + (editable ? "" : "readonly") + ' aria-label="Post text">' + esc(p.text) + '</textarea><div class="foot"><span>' + (editable ? "Brand checks run as you type" : p.status === "in_review" ? "In review: a reviewer can send it back for changes" : "Locked: " + p.status.replace("_", " ")) + '</span><span style="margin-left:auto" id="len">' + p.text.length + " characters</span></div></div>";
    if (S.brand.channels[p.channel].image) col1 += '<div class="lbl">Image</div><div class="alt"><input id="alt" placeholder="Describe the image for people using screen readers" value="' + esc(p.alt || "") + '" ' + (editable ? "" : "readonly") + ' aria-label="Alt text"></div><div class="small muted" style="margin-top:4px">' + esc(p.image || "no image") + "</div>";
    col1 += '<div class="lbl">Brand checks<span class="r small muted">' + v.issues.length + " found</span></div><div class=\"issues\" id=\"iss\">" + issuesHtml(p, v) + '</div><div class="lbl">Where the numbers come from</div><div id="tr">' + traces(p) + "</div>";
    if (editable) col1 += '<div class="lbl">Facts you can use<span class="r small muted">click to insert at the cursor</span></div><div class="words">' + FACTS.map(function (f) { return '<button class="word" style="border:0;padding:4px 11px" data-fact="' + esc(f[0]) + '" title="' + esc(f[1]) + '">' + esc(f[0]) + "</button>"; }).join("") + "</div>";
    if (p.claude_text !== p.text) col1 += '<button class="btn ghost sm" data-act="revert" style="margin-top:10px">↺ Back to Claude\'s draft</button>';
    col1 += "</div>";
    var col2 = '<div class="ed-col"><div class="lbl" style="margin-top:0">Preview · ' + CH[p.channel] + (v.thread && v.thread.length > 1 ? '<span class="r">split into a ' + v.thread.length + "-post thread</span>" : "") + '</div><div id="pv">' + preview(p, v) + '</div><div class="lbl">Key points it carries</div><div class="small" id="cv">' + (v.covers.length ? v.covers.map(function (k) { return '<span class="chip st-approved" style="margin:0 4px 4px 0">' + k + " · " + esc(D.key_points.filter(function (x) { return x.id === k; })[0].text) + "</span>"; }).join("") : '<span class="muted">None of the article\'s key points. Is this post needed?</span>') + "</div>" +
      (function () { var c = S.brand.channels[p.channel]; return '<div class="lbl">' + CH[p.channel] + ' rules</div><div class="card p small" style="display:grid;grid-template-columns:1fr 1fr;gap:6px 16px"><span class="muted">Length</span><span>' + (c.thread ? c.hard + " per post, longer text becomes a thread" : "up to " + c.hard + ", “see more” after " + c.soft) + '</span><span class="muted">Hashtags</span><span>at most ' + c.hashtags + '</span><span class="muted">Emoji</span><span>at most ' + c.emoji + '</span><span class="muted">Image</span><span>' + (c.image ? "required, with alt text" : "optional") + '</span><span class="muted">Link</span><span>' + (p.channel === "instagram" ? "“link in bio”" : "article link with campaign tracking") + "</span></div>"; })() + "</div>";
    // workflow
    var steps = [["draft", "Draft"], ["in_review", "In review"], ["approved", "Approved"], ["scheduled", "Scheduled"], ["published", "Published"]], order = { draft: 0, changes_requested: 0, in_review: 1, approved: 2, scheduled: 3, published: 4, failed: 3 }[p.status];
    var col3 = '<div class="ed-col side"><div class="lbl" style="margin-top:0">Workflow</div><div class="stepper">' + steps.map(function (s, k) { return '<div class="stp ' + (k < order ? "done" : k === order ? "now" : "") + '"><i></i>' + s[1] + (k === 0 && p.status === "changes_requested" ? " · changes requested" : "") + "</div>"; }).join("") + "</div>";
    col3 += '<div class="lbl">Needs approval from</div><div class="card p" style="padding:6px 14px">' + v.requires.map(function (r) {
      var who = r === "brand" ? "sam" : "priya", a = p.approvals[r];
      return '<div class="appr">' + av(who, 26) + '<div style="flex:1"><b>' + esc(U[who].name) + '</b><div class="small muted">' + (r === "brand" ? "Brand" : "Legal: " + (/Rina Osei/i.test(p.text) ? "customer quote" : "percentage claim")) + "</div></div>" + (a ? '<span class="chip st-approved">✓ approved</span>' : p.status === "in_review" ? '<span class="chip st-in_review">waiting</span>' : '<span class="chip st-draft">—</span>') + "</div>";
    }).join("") + "</div>";
    if (role() === "writer" && editable) col3 += '<button class="btn hot" data-act="submit" style="width:100%;justify-content:center;margin-top:12px" ' + (v.blocked ? "disabled" : "") + ">Send for review</button>" + (v.blocked ? '<div class="small" style="color:var(--bad);margin-top:6px">Fix the blocking issues first.</div>' : "");
    if (role() !== "writer" && p.status === "in_review" && v.requires.indexOf(role()) >= 0 && !p.approvals[role()]) col3 += '<button class="btn ok" data-act="approve" style="width:100%;justify-content:center;margin-top:12px">Approve as ' + role() + " <span class=\"k\">A</span></button>";
    if (role() !== "writer" && ["in_review", "approved", "scheduled"].indexOf(p.status) >= 0) col3 += '<textarea class="note" id="note" placeholder="What should Nora change?"></textarea><button class="btn" data-act="changes" style="width:100%;justify-content:center">Request changes</button>';
    if (p.comments.length) col3 += '<div class="lbl">Comments</div>' + p.comments.map(function (c) { return '<div class="cmt">' + (U[c.by] ? av(c.by, 22) + " <b>" + esc(U[c.by].name) + "</b>" : "<b>Publisher</b>") + "<div>" + esc(c.text) + "</div></div>"; }).join("");
    if (["approved", "scheduled"].indexOf(p.status) >= 0 && role() !== "legal") {
      col3 += '<div class="lbl">Best free slots</div>' + bestSlots(p, 3).map(function (b) { return '<div class="slot"><b style="width:96px">' + esc(S.week.days[b.day].split(" ")[0]) + " " + hh(b.hour) + '</b><span class="bar2"><i style="width:' + b.engagement * 100 + '%"></i></span><button class="btn sm" data-slot="' + b.day + "," + b.hour + '">Use</button></div>'; }).join("") +
        (p.slot ? '<div class="small muted" style="margin-top:6px">Now: ' + esc(S.week.days[p.slot[0]]) + " at " + hh(p.slot[1]) + "</div>" : "");
    }
    col3 += "</div>";
    return '<div class="ed">' + col1 + col2 + col3 + "</div>";
  }
  function liveUpdate() {
    var p = S.posts[S.arg], tx = $("#tx"); if (!p || !tx) return;
    var t = Object.assign({}, p, { text: tx.value, alt: $("#alt") ? $("#alt").value : p.alt }), v = view(t);
    $("#hl").innerHTML = marks(t.text, v.issues); $("#iss").innerHTML = issuesHtml(t, v); $("#pv").innerHTML = preview(t, v); $("#tr").innerHTML = traces(t); $("#len").textContent = t.text.length + " characters";
    var r = document.querySelector(".ed .ring"); if (r) r.outerHTML = ring(v.score);
    var sb = $("[data-act=submit]"); if (sb) sb.disabled = v.blocked;
  }
  function commitEdit() {
    var p = S.posts[S.arg], tx = $("#tx"); if (!p || !tx || tx.readOnly) return;
    var alt = $("#alt") ? $("#alt").value : p.alt;
    if (tx.value !== p.text || alt !== p.alt) { if (edit(p, tx.value, alt)) log("edited", { post: p.id, version: p.version }); }
  }

  // ---------- other views ----------
  function queue() {
    var mine = role() === "writer" ? list().filter(function (p) { return p.status === "changes_requested" || ((p.status === "draft") && view(p).blocked); }) : queueFor(S.as);
    var h = '<div class="wrap"><h1 class="h1">' + (role() === "writer" ? "To fix" : "To review") + '</h1><p class="sub">' + (role() === "writer" ? "Drafts blocked by brand rules and posts a reviewer sent back." : role() === "legal" ? "Posts with customer quotes or percentages. Brand approves everything else." : "Every post needs brand approval before it can be scheduled.") + '</p><div class="grid3" style="margin-top:18px">' +
      (mine.length ? mine.map(card).join("") : '<div class="card p"><h3>All clear</h3><p class="small muted">Nothing is waiting for ' + esc(first(S.as)) + ".</p></div>") + "</div></div>";
    return '<div class="scroll">' + h + "</div>";
  }
  function source() {
    var ps = list(), cov = {};
    D.key_points.forEach(function (k) { cov[k.id] = ps.filter(function (p) { return view(p).covers.indexOf(k.id) >= 0; }); });
    var art = D.source.paragraphs.map(function (para) {
      var html = esc(para);
      D.key_points.forEach(function (k) { k.anchors.forEach(function (a) { var re = new RegExp("(" + a.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + ")", "i"); html = html.replace(re, '<mark class="' + (cov[k.id].length ? "" : "un") + '" title="' + k.id + '">$1</mark>'); }); });
      return "<p>" + html + "</p>";
    }).join("");
    var mx = '<table class="matrix"><tr><th>Key point</th>' + ps.map(function (p) { return '<th><a href="#post/' + p.id + '">' + p.id.slice(2) + "</a></th>"; }).join("") + "<th></th></tr>" + D.key_points.map(function (k) {
      return "<tr><td><b>" + k.id + '</b> <span class="small">' + esc(k.text) + "</span></td>" + ps.map(function (p) { var on = cov[k.id].indexOf(p) >= 0; return "<td>" + (on ? '<span class="tick" style="background:var(--' + (p.channel === "linkedin" ? "li" : p.channel === "instagram" ? "ig" : "x") + ')"></span>' : "") + "</td>"; }).join("") +
        "<td>" + (cov[k.id].length ? "" : '<button class="btn sm hot" data-suggest="' + k.id + '">✦ Draft a post</button>') + "</td></tr>";
    }).join("") + "</table>";
    return '<div class="scroll"><div class="wrap"><h1 class="h1">Source</h1><p class="sub">The article Claude worked from. Code checks which key points each post really carries, by the words in the post, not by what the model says.</p><div class="two" style="margin-top:18px"><div class="card article"><h2>' + esc(D.source.title) + '</h2><div class="small muted" style="font-family:var(--sans);margin-bottom:12px">By ' + esc(D.source.author) + " · " + esc(D.url) + "</div>" + art + '</div><div><div class="card p"><h3>Coverage</h3><div class="small muted" style="margin-bottom:10px">Highlighted in the article: covered. Yellow: no post carries it yet.</div>' + mx + "</div></div></div></div></div>";
  }
  function brandKit() {
    var isBrand = role() === "brand";
    function words(key, label, hint) {
      return '<div class="card p"><h3>' + label + '</h3><div class="small muted" style="margin-bottom:10px">' + hint + '</div><div class="words">' + S.brand[key].map(function (w) { return '<span class="word">' + esc(w) + (isBrand ? '<button data-rm="' + key + "|" + esc(w) + '" aria-label="Remove">×</button>' : "") + "</span>"; }).join("") + "</div>" + (isBrand ? '<div class="addw"><input id="add-' + key + '" placeholder="Add…"><button class="btn sm" data-add="' + key + '">Add</button></div>' : "") + "</div>";
    }
    var h = '<div class="scroll"><div class="wrap"><h1 class="h1">Brand kit</h1><p class="sub">The rules code checks on every post, as Nora types. ' + (isBrand ? "You're the brand lead: changes apply to every post at once." : "Only the brand lead (Sam) can change them.") + '</p><div class="grid3" style="margin-top:18px">' +
      words("banned", "Banned words", "Blocks the post.") + words("absolute", "Absolute claims", "Blocks the post: we can't back them.") + words("competitors", "Competitors", "Never named in social posts.") + "</div>";
    h += '<div class="card" style="margin-top:16px"><table class="t"><tr><th>Channel</th><th>Max length</th><th>“See more” after</th><th>Hashtags</th><th>Emoji</th><th>Image</th></tr>' + Object.keys(S.brand.channels).map(function (c) { var x = S.brand.channels[c]; return "<tr><td>" + chip(c) + "</td><td>" + x.hard + (x.thread ? " per post, threads split automatically" : "") + "</td><td>" + x.soft + "</td><td>" + x.hashtags + "</td><td>" + x.emoji + "</td><td>" + (x.image ? "required, with alt text" : "optional") + "</td></tr>"; }).join("") + "</table></div>";
    h += '<div class="grid3" style="margin-top:16px"><div class="card p"><h3>Numbers</h3><div class="small muted">Every number in a post must appear in the source article. Percentages also need legal review.</div></div><div class="card p"><h3>Product name</h3><div class="small muted">Always “' + esc(S.brand.product) + '”. Wrong casing gets a one-click fix.</div></div><div class="card p"><h3>Links</h3><div class="small muted">Article links carry utm_source, utm_medium=social and utm_campaign=' + esc(D.campaign) + ", added in one click.</div></div></div></div></div>";
    return h;
  }
  function insights() {
    var h = '<div class="scroll"><div class="wrap"><h1 class="h1">Best times</h1><p class="sub">When each channel\'s audience engaged most over the last 26 weeks. Auto-schedule and the slot suggestions use these, then apply the calendar rules: the posting window, at most ' + S.week.max_per_day + " posts per channel a day, " + S.week.min_gap_hours + ' hours apart, nothing on the offsite day.</p><div class="grid3" style="margin-top:18px">';
    Object.keys(CH).forEach(function (c) {
      var g = '<div class="heatmap"><span class="l"></span>' + [8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18].map(function (x) { return '<span class="l" style="text-align:center">' + x + "</span>"; }).join("");
      for (var d = 0; d < 7; d++) { g += '<span class="l">' + S.week.days[d].split(" ")[0] + "</span>"; for (var hr = 8; hr < 19; hr++) g += '<span title="' + S.week.days[d] + " " + hh(hr) + ": " + Math.round(engagement(c, d, hr) * 100) + '%" style="background:rgba(' + (c === "linkedin" ? "45,107,228" : c === "instagram" ? "214,64,159" : "17,17,20") + "," + (0.06 + engagement(c, d, hr) * 0.94).toFixed(2) + ')"></span>'; }
      var best = [];
      for (var d2 = 0; d2 < 7; d2++) for (var h2 = 8; h2 < 19; h2++) best.push([engagement(c, d2, h2), d2, h2]);
      best.sort(function (a, b) { return b[0] - a[0]; });
      h += '<div class="card p"><h3 style="margin-bottom:10px">' + chip(c) + "</h3>" + g + '</div><div class="small" style="margin-top:12px"><b>Peaks:</b> ' + best.slice(0, 3).map(function (x) { return S.week.days[x[1]].split(" ")[0] + " " + hh(x[2]); }).join(", ") + "</div></div>";
    });
    var sch = list().filter(function (p) { return p.slot; }).sort(function (a, b) { return a.slot[0] - b.slot[0] || a.slot[1] - b.slot[1]; });
    h += '</div><div class="card" style="margin-top:16px"><div style="padding:16px 18px 4px"><h3>This week\'s plan</h3><div class="small muted">Every scheduled post, how close its slot is to the channel\'s best hour, and the next best free slot if you want to move it.</div></div><table class="t"><tr><th>Post</th><th>Channel</th><th>Slot</th><th>Engagement</th><th>Next best free</th></tr>' +
      (sch.length ? sch.map(function (p) { var alt = bestSlots(p, 2).filter(function (b) { return !(b.day === p.slot[0] && b.hour === p.slot[1]); })[0]; return '<tr><td><a href="#post/' + p.id + '">' + p.id + "</a> " + esc(p.angle) + "</td><td>" + chip(p.channel) + "</td><td>" + esc(S.week.days[p.slot[0]]) + " " + hh(p.slot[1]) + "</td><td><b>" + Math.round(engagement(p.channel, p.slot[0], p.slot[1]) * 100) + "%</b> of peak</td><td>" + (alt ? esc(S.week.days[alt.day].split(" ")[0]) + " " + hh(alt.hour) + " · " + Math.round(alt.engagement * 100) + "%" : "—") + "</td></tr>"; }).join("") : '<tr><td colspan="5" class="muted">Nothing scheduled yet.</td></tr>') + "</table></div>";
    return h + "</div></div>";
  }
  function outbox() {
    var h = '<div class="scroll"><div class="wrap"><div style="display:flex;align-items:flex-end;gap:14px"><div><h1 class="h1">Outbox</h1><p class="sub">What the publisher sends to each channel\'s API (mocked here). Every request carries an idempotency key, so a retry never posts twice. A post whose approvals don\'t match its current version is held.</p></div><button class="btn hot" data-act="publish" style="margin-left:auto">Run the week</button></div>';
    h += '<div class="two" style="margin-top:18px"><div class="card">' + (S.outbox.length ? '<table class="t"><tr><th>Post</th><th>When</th><th>Attempt</th><th>Result</th></tr>' + S.outbox.map(function (o) { return '<tr><td><a href="#post/' + o.post + '">' + o.post + '</a><div class="small muted code">' + esc(o.key) + "</div></td><td>" + esc(o.at) + "</td><td>" + o.attempt + '</td><td><span class="chip ' + (o.status === "sent" ? "st-approved" : "st-in_review") + '">' + esc(o.status) + "</span></td></tr>"; }).join("") + "</table>" : '<div style="padding:30px;text-align:center" class="muted">Nothing sent yet. Schedule posts, then press <b>Run the week</b>.</div>') + "</div>";
    var last = S.outbox.filter(function (o) { return o.payload; }).slice(-1)[0];
    h += '<div><div class="card p"><h3>Last payload</h3><div class="small muted" style="margin-bottom:8px">As handed to the channel connector</div><pre class="code">' + esc(last ? JSON.stringify(last.payload, null, 2) : "—") + '</pre></div><div class="card p" style="margin-top:14px"><h3>Activity</h3><ul class="tl" style="margin-top:10px">' + S.log.slice().reverse().slice(0, 14).map(function (l) { return "<li><i></i><b>" + esc(U[l.who] ? U[l.who].name : l.who === "claude" ? "Claude" : l.who) + "</b> " + esc(l.what) + (l.post ? " · " + esc(l.post) : "") + (l.note ? '<div class="small muted">“' + esc(l.note) + "”</div>" : "") + "</li>"; }).join("") + "</ul></div></div></div></div></div>";
    return h;
  }
  function evals() {
    var e = D.evals, g = e.guardrails, held = Object.keys(g).filter(function (k) { return g[k]; }).length;
    return '<div class="scroll"><div class="wrap"><h1 class="h1">Evals</h1><p class="sub">Run in CI on every change. Each draft has brand problems planted in it; the checks must find exactly those. Then every way around review and the calendar rules is tried.</p><div class="kpis"><div class="card kpi"><b>' + e.posts.filter(function (r) { return r.pass; }).length + "/" + e.posts.length + '</b><span>drafts with exactly the planted problems found</span></div><div class="card kpi"><b>' + held + "/" + Object.keys(g).length + '</b><span>guardrails held</span></div><div class="card kpi"><b>' + (e.fixes_leave_nothing_mechanical ? "0" : "!") + '</b><span>mechanical issues left after Fix all</span></div><div class="card kpi"><b>0</b><span>posts sent twice</span></div></div>' +
      '<div class="two"><div class="card"><table class="t"><tr><th>Draft</th><th>Planted</th><th>Found</th><th></th></tr>' + e.posts.map(function (r) { return "<tr><td>" + esc(r.post) + " " + chip(r.channel) + "</td><td>" + (r.planted.join(", ") || "—") + "</td><td>" + (r.found.join(", ") || "—") + '</td><td class="yes">' + (r.pass ? "✓" : "✗") + "</td></tr>"; }).join("") + '</table></div><div class="card"><table class="t"><tr><th>Guardrail</th><th></th></tr>' + Object.keys(g).map(function (k) { return "<tr><td>" + esc(k) + '</td><td class="yes">' + (g[k] ? "✓" : "✗") + "</td></tr>"; }).join("") + "</table></div></div></div></div>";
  }

  // ---------- render ----------
  function render() {
    var v = { calendar: calendar, post: editor, queue: queue, source: source, brand: brandKit, insights: insights, outbox: outbox, evals: evals, results: function () { return window.CadenceOps.results(D); }, admin: function () { return window.CadenceOps.admin(D); } }[S.route] || calendar;
    $("#app").innerHTML = bar() + '<div class="main">' + v() + "</div>";
    var tx = $("#tx");
    if (tx) {
      tx.addEventListener("input", liveUpdate); tx.addEventListener("blur", commitEdit);
      tx.addEventListener("scroll", function () { $("#hl").scrollTop = tx.scrollTop; });
      var alt = $("#alt"); if (alt) { alt.addEventListener("input", liveUpdate); alt.addEventListener("blur", commitEdit); }
    }
  }

  // ---------- events ----------
  document.addEventListener("click", function (e) {
    var t = e.target.closest("[data-as],[data-act],[data-fix],[data-slot],[data-heat],[data-suggest],[data-rm],[data-add],[data-fact]");
    if (!t) return;
    var p = S.posts[S.arg];
    if (t.dataset.fact) { var tx = $("#tx"); if (!tx || tx.readOnly) return; var a0 = tx.selectionStart, b0 = tx.selectionEnd; tx.value = tx.value.slice(0, a0) + t.dataset.fact + tx.value.slice(b0); tx.focus(); tx.selectionStart = tx.selectionEnd = a0 + t.dataset.fact.length; liveUpdate(); return; }
    if (t.dataset.as) { commitEdit(); S.as = t.dataset.as; toast("Working as " + U[S.as].name + ", " + U[S.as].title.toLowerCase() + "."); return render(); }
    if (t.dataset.heat !== undefined) { S.heat = t.dataset.heat || null; return render(); }
    if (t.dataset.suggest) { var id = suggest(t.dataset.suggest); if (id) { toast("Claude drafted " + id + " for " + t.dataset.suggest + ". Review it before sending."); go("post/" + id); } return; }
    if (t.dataset.rm) { if (role() !== "brand") return deny("Only the brand lead changes the kit."); var a = t.dataset.rm.split("|"), before = list().filter(function (x) { return view(x).blocked; }).length; S.brand[a[0]] = S.brand[a[0]].filter(function (w) { return w !== a[1]; }); rebrand(); log("brand kit: removed “" + a[1] + "”"); toast("Removed “" + a[1] + "”. Blocked posts: " + before + " → " + list().filter(function (x) { return view(x).blocked; }).length + "."); return render(); }
    if (t.dataset.add) { if (role() !== "brand") return deny("Only the brand lead changes the kit."); var inp = $("#add-" + t.dataset.add), w = (inp.value || "").trim().toLowerCase(); if (!w) return; var b0 = list().filter(function (x) { return view(x).blocked; }).length; S.brand[t.dataset.add].push(w); rebrand(); log("brand kit: added “" + w + "”"); toast("Added “" + w + "”. Blocked posts: " + b0 + " → " + list().filter(function (x) { return view(x).blocked; }).length + "."); return render(); }
    if (t.dataset.fix !== undefined) { commitEdit(); var iss = view(p).issues[parseInt(t.dataset.fix, 10)]; if (iss && iss.fix && edit(p, B.applyFix(p.text, iss.fix))) { log("one-click fix: " + iss.rule, { post: p.id }); toast("Fixed: " + iss.rule.replace("_", " ") + "."); } return render(); }
    if (t.dataset.slot) { var s = t.dataset.slot.split(","); schedule(p, +s[0], +s[1]); return render(); }
    var a2 = t.dataset.act;
    if (a2 === "auto") { autoSchedule(); return render(); }
    if (a2 === "publish") { publishRun(); return render(); }
    if (!p) return;
    if (a2 === "fixall") { commitEdit(); var n = view(p).issues.filter(function (i) { return i.fix; }).length; if (edit(p, B.fixAll(p))) { log("fixed all", { post: p.id }); toast("Applied " + n + " fixes."); } return render(); }
    if (a2 === "revert") { if (edit(p, p.claude_text)) toast("Back to Claude's draft."); return render(); }
    if (a2 === "submit") { commitEdit(); submit(p); return render(); }
    if (a2 === "approve") { approve(p); return render(); }
    if (a2 === "changes") { requestChanges(p, ($("#note") || {}).value || ""); return render(); }
  });
  document.addEventListener("dragstart", function (e) {
    var t = e.target.closest && e.target.closest("[data-drag]"); if (!t) return;
    var p = S.posts[t.dataset.drag]; e.dataTransfer.setData("text/plain", p.id);
    document.querySelectorAll(".cell").forEach(function (c) {
      var d = +c.dataset.d, h = +c.dataset.h, bad = problems(p, d, h).length;
      c.style.background = bad ? "" : "rgba(255,79,46," + (engagement(p.channel, d, h) * 0.32).toFixed(3) + ")";
      c.style.opacity = bad ? ".45" : "";
    });
  });
  document.addEventListener("dragend", function () { document.querySelectorAll(".cell").forEach(function (c) { c.style.background = ""; c.style.opacity = ""; c.classList.remove("drop"); }); });
  document.addEventListener("dragover", function (e) { var c = e.target.closest && e.target.closest(".cell"); if (c) { e.preventDefault(); document.querySelectorAll(".cell.drop").forEach(function (x) { x.classList.remove("drop"); }); c.classList.add("drop"); } });
  document.addEventListener("drop", function (e) { var c = e.target.closest && e.target.closest(".cell"); if (!c) return; e.preventDefault(); var p = S.posts[e.dataTransfer.getData("text/plain")]; if (p) schedule(p, +c.dataset.d, +c.dataset.h); render(); });
  document.addEventListener("keydown", function (e) {
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); S.palette = !S.palette; palette(); return; }
    if (S.palette) { palKeys(e); return; }
    if (/INPUT|TEXTAREA/.test(document.activeElement.tagName)) { if (e.key === "Escape") document.activeElement.blur(); return; }
    if (e.key === "Escape" && S.route === "post") return go("calendar");
    if (S.route !== "post") return;
    var ids = list().map(function (x) { return x.id; }), i = ids.indexOf(S.arg);
    if (e.key === "j" && i < ids.length - 1) go("post/" + ids[i + 1]);
    if (e.key === "k" && i > 0) go("post/" + ids[i - 1]);
    if (e.key === "f" && $("[data-act=fixall]")) $("[data-act=fixall]").click();
    if (e.key === "a" && $("[data-act=approve]")) $("[data-act=approve]").click();
  });
  var sel = 0;
  function palItems() { var out = [["Calendar", "view", "calendar"], ["Source & coverage", "view", "source"], ["Brand kit", "view", "brand"], ["Best times", "view", "insights"], ["Outbox", "view", "outbox"], ["Evals", "view", "evals"]]; list().forEach(function (p) { out.push([p.id + " · " + p.angle, CH[p.channel] + " · " + p.status.replace("_", " "), "post/" + p.id]); }); return out; }
  function palette() {
    var el = $("#ov");
    if (!el) { el = document.createElement("div"); el.id = "ov"; el.className = "overlay"; el.innerHTML = '<div class="pal"><input id="pq" placeholder="Jump to a post or a view…" aria-label="Jump to"><ul id="pl"></ul></div>'; document.body.appendChild(el); el.addEventListener("click", function (e) { if (e.target === el) { S.palette = false; palette(); } var li = e.target.closest("li[data-h]"); if (li) { S.palette = false; palette(); go(li.dataset.h); } }); $("#pq").addEventListener("input", function () { sel = 0; fill(); }); }
    el.classList.toggle("open", S.palette); if (S.palette) { $("#pq").value = ""; fill(); $("#pq").focus(); }
  }
  function fill() { var q = $("#pq").value.toLowerCase(), l = palItems().filter(function (x) { return (x[0] + x[1]).toLowerCase().indexOf(q) >= 0; }).slice(0, 12); sel = Math.max(0, Math.min(sel, l.length - 1)); $("#pl").innerHTML = l.map(function (x, i) { return '<li data-h="' + x[2] + '" class="' + (i === sel ? "on" : "") + '"><span>' + esc(x[0]) + "</span><small>" + esc(x[1]) + "</small></li>"; }).join(""); }
  function palKeys(e) { var n = document.querySelectorAll("#pl li").length; if (e.key === "Escape") { S.palette = false; palette(); } if (e.key === "ArrowDown") { sel = (sel + 1) % n; fill(); e.preventDefault(); } if (e.key === "ArrowUp") { sel = (sel - 1 + n) % n; fill(); e.preventDefault(); } if (e.key === "Enter") { var li = document.querySelectorAll("#pl li")[sel]; if (li) { S.palette = false; palette(); go(li.dataset.h); } } }
  window.addEventListener("hashchange", function () { commitEdit(); parse(); render(); });
  parse();
  render();
})();
