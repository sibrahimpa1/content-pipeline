// Post, review, claims, results, settings.
var RULE = { claim: "Number not in the article", corrected: "Corrected number", withdrawn: "Withdrawn claim", unit: "Wrong unit", quote: "Quote changed", consent: "No permission", banned: "Banned word", absolute: "Absolute claim", competitor: "Competitor named", product_name: "Product name", exclamations: "Exclamation marks", hashtags: "Too many hashtags", emoji: "Too many emoji", utm: "Untracked link", link: "No link", length: "Too long", image: "No image", alt: "No alt text" };
function editable(p) { return role() === "writer" && (p.status === "draft" || p.status === "changes_requested"); }
function blocks(v) { return v.issues.filter(function (i) { return i.severity === "block"; }); }

function marks(text, issues) {
  var out = "", at = 0;
  issues.filter(function (i) { return i.span; }).sort(function (a, b) { return a.span[0] - b.span[0]; }).forEach(function (i) {
    if (i.span[0] < at) return;
    out += esc(text.slice(at, i.span[0])) + '<mark class="' + i.severity + '">' + esc(text.slice(i.span[0], i.span[1])) + "</mark>"; at = i.span[1];
  });
  return new Html(out + esc(text.slice(at)) + "\n");
}
function rich(t) { return t.split(/(https?:\/\/\S+|#\w+)/).map(function (s, i) { return i % 2 ? H`<span class="lk">${s[0] === "#" ? s : s.replace(/\?.*$/, "").replace("https://", "")}</span>` : s; }); }
function preview(p, v) { // the post as its channel shows it, cut where the channel cuts it
  var c = p.channel, day = slotOf(p) === null ? "Not scheduled" : when(slotOf(p));
  function acts(list) { return H`<div class="pva" aria-hidden="true">${list.map(function (k) { return icon(k); })}</div>`; }
  if (c === "x") return H`<div class="pv x">${v.thread.map(function (t, i) { return H`<div class="tw">${logoF()}<div><p class="ptop"><b>Fieldnote</b> <span class="muted">@fieldnote</span></p><p class="ptx">${rich(t)}</p>${acts(["comment", "repeat", "heart", "bookmark"])}<small class="${t.length > 280 ? "bad" : "muted"}">${t.length} of 280</small></div></div>`; })}</div>`;
  var cut = c === "linkedin" ? 210 : 125, short = p.text.length > cut ? p.text.slice(0, cut).replace(/[\s.,;:]+\S*$/, "") : p.text, more = short.length < p.text.length;
  var img = D.brand.channels[c].image || p.image ? H`<div class="im"${p.image ? H` title="${p.alt || "No alt text"}"` : ""}>${picture(p)}</div>` : "";
  var body = H`<p class="ptx">${c === "instagram" ? H`<b>fieldnote</b> ` : ""}${rich(short)}${more ? H`<span class="muted">… more</span>` : ""}</p>`;
  return H`<div class="pv ${c}"><div class="ptop">${logoF()}<div><b>${c === "instagram" ? "fieldnote" : "Fieldnote"}</b><small>${day}</small></div></div>${c === "instagram" ? [img, acts(["heart", "comment", "send"]), body] : [body, img, acts(["like", "comment", "repeat", "send"])]}</div>`;
}
function checksHtml(p, v) {
  if (!v.issues.length) return H`<p class="allok">${icon("check")}No problems</p>`;
  var can = editable(p), fixable = v.issues.filter(function (i) { return i.fix; }).length;
  return H`${can && fixable > 1 ? H`<button type="button" class="b sm" data-act="fixall">${icon("wand")}Fix ${fixable} automatically</button>` : ""}<ul class="iss">${v.issues.slice().sort(function (a, b) { return (a.severity === "warn") - (b.severity === "warn"); }).map(function (i) { return H`<li class="${i.severity}"><span class="tileic ${i.severity === "block" ? "bad" : "warn"}">${icon("warn")}</span><div><b>${RULE[i.rule]}</b><small>${i.message}</small></div>${i.fix && can ? H`<button type="button" class="b sm" data-fix="${i.rule}">Fix</button>` : ""}</li>`; })}</ul>`;
}
function claimsHtml(p, v) {
  if (!v.claims.length) return H`<p class="none">No numbers or quotes</p>`;
  return H`<ul class="cl">${v.claims.map(function (u) {
    var c = st.claim(u.id);
    return H`<li><a href="#source/${c.id}"><b class="val ${u.state === "current" ? "" : "bad"}">${c.kind === "quote" ? icon("source") : u.value}</b><span>${c.sentence}${c.embargo ? H`<small>Embargo until ${when(PL.ab(c.embargo))}</small>` : ""}${c.channels ? H`<small>Agreed for ${names(c.channels.map(function (x) { return CH[x]; }))}</small>` : ""}</span></a></li>`;
  })}</ul>`;
}
function historyHtml(p) {
  var hs = p.history.slice().reverse(), pick = S.pick && p.history.some(function (h) { return h.version === S.pick; }) ? S.pick : p.version, i = p.history.map(function (h) { return h.version; }).indexOf(pick), prev = p.history[i - 1], cur = p.history[i];
  return H`<ul class="hist">${hs.map(function (h) { return H`<li><button type="button" data-ver="${h.version}" aria-pressed="${h.version === pick ? "true" : "false"}"><b>Version ${h.version}</b><small>${first(h.by)}${h.note ? ", " + h.note.charAt(0).toLowerCase() + h.note.slice(1) : ", edited"}</small></button></li>`; })}</ul><div class="diff">${prev ? BR.diff(prev.text, cur.text).map(function (d) { return d[0] === "=" ? d[1] : d[0] === "-" ? H`<del>${d[1]}</del>` : H`<ins>${d[1]}</ins>`; }) : cur.text}</div>${pick !== p.version && editable(p) ? H`<button type="button" class="b sm" data-restore="${pick}">Restore version ${pick}</button>` : ""}`;
}
function lower(p, v) { return S.tab === "claims" ? claimsHtml(p, v) : S.tab === "history" ? historyHtml(p) : checksHtml(p, v); }
function tabs(p, v) {
  return H`<div class="seg" role="tablist">${[["checks", "Checks", v.issues.length], ["claims", "Claims", v.claims.length], ["history", "History", p.history.length]].map(function (t) { return H`<button type="button" role="tab" data-tab="${t[0]}" aria-selected="${S.tab === t[0] ? "true" : "false"}">${t[1]} <span id="n-${t[0]}">${t[2]}</span></button>`; })}</div>`;
}
function approvals(p, v) {
  return H`<ul class="appr">${v.requires.map(function (r) {
    var u = Object.keys(D.users).filter(function (k) { return D.users[k].role === r; })[0], a = p.approvals[r];
    return H`<li>${av(u)}<span><b>${D.users[u].name}</b><small>${r === "brand" ? "Brand" : "Legal, for " + (v.claims.some(function (c) { return st.claim(c.id).kind === "quote"; }) ? "a quote" : "a percentage")}</small></span>${a ? badge("good", "Approved", "check") : p.status === "in_review" ? badge("warn", "Waiting") : ["published", "scheduled", "approved"].indexOf(p.status) >= 0 ? "" : badge("", "Not asked")}</li>`;
  })}</ul>`;
}
function comments(p) { return p.comments.length ? H`<section class="card">${chip("note", "Notes")}<ul class="notes">${p.comments.slice().reverse().map(function (c) { return H`<li>${av(c.by)}<div><b>${first(c.by)}</b><p>${c.text}</p></div></li>`; })}</ul></section>` : ""; }
function reviewBox(p, v) {
  var mine = role() !== "writer" && p.status === "in_review" && v.requires.indexOf(role()) >= 0 && !p.approvals[role()], can = (role() === "brand" || role() === "legal") && ["in_review", "approved", "scheduled"].indexOf(p.status) >= 0;
  return can ? H`<form data-form="changes" data-id="${p.id}" class="card rv">${mine ? H`<button type="button" class="b hot wide" data-act="approve" data-id="${p.id}">${icon("check")}Approve</button>` : ""}<label class="fl">Ask for changes<textarea name="note" rows="2" maxlength="1000" required></textarea></label><button class="b wide">Send back</button></form>` : "";
}
function covers(v) { return v.covers.length ? H`<ul class="kp">${st.ledger.key_points.filter(function (k) { return v.covers.indexOf(k.id) >= 0; }).map(function (k) { return H`<li>${icon("check")}${k.text}</li>`; })}</ul>` : H`<p class="none">None of the key points</p>`; }
function slotCard(p) {
  var a = slotOf(p), res = S.sim.results.filter(function (x) { return x.post === p.id; })[0], can = canPlan() && p.status !== "published";
  if (a === null) return "";
  return H`<section class="card hero slot"><div class="ht"><span class="badge">${p.status === "published" ? "Sent" : p.hold ? "Held slot" : "Goes out"}</span>${glyph(p.channel)}</div><p>${dayName(a)}</p><h2>${hh(a % 24)}</h2><p>${res ? res.ratio.toFixed(2) + "× forecast" : p.status === "published" ? "Result " + when(sentAt(p) + 24) : share(p.channel, a) + "% of the best hour"}</p>${can ? H`<button type="button" class="b" data-place="${p.id}">Change</button>` : ""}</section>`;
}
function postPage() {
  var p = st.ids().indexOf(S.arg) >= 0 ? st.posts[S.arg] : null;
  if (!p) return H`<section class="card empty"><span class="tileic">${icon("search")}</span><h1>Post not found</h1><a class="b hot" href="#board">Back to the board</a></section>`;
  var v = st.look(p), ed = editable(p), ids = st.ids(), i = ids.indexOf(p.id);
  var main = ed ? H`<button type="button" class="b hot" data-act="submit" ${v.blocked ? new Html("disabled") : ""}>${icon("send")}Send for review</button>`
    : p.status === "approved" && canPlan() ? H`<button type="button" class="b hot" data-place="${p.id}">${icon("calendar")}Schedule</button>` : p.status === "in_review" && canPlan() && !p.hold ? H`<button type="button" class="b" data-place="${p.id}">Hold a slot</button>` : "";
  var back = role() === "writer" && ["in_review", "approved", "scheduled"].indexOf(p.status) >= 0 ? H`<button type="button" class="b" data-act="reopen">Take back to edit</button>` : "";
  function step(k, to, label) { return H`<a class="b icon ${to ? "" : "dis"}" ${to ? new Html('href="#post/' + to + '"') : new Html('aria-disabled="true"')} aria-label="${label}">${icon(k)}</a>`; }
  return H`<header class="head"><div class="grow hp">${glyph(p.channel, "lg")}<div><h1>${p.angle}</h1><p>${CH[p.channel]}, version ${p.version}${st.stories().length > 1 ? H`, <a class="lk" href="#source/${BR.of(p)}">${storyOf(p).source.title}</a>` : ""}</p></div>${status(p)}</div>${step("left", ids[i - 1], "Previous post")}${step("right", ids[i + 1], "Next post")}${back}${main}</header>
<div class="cols"><section class="card wr"><div class="box ${ed ? "" : "ro"}"><div class="hl" id="hl" aria-hidden="true">${marks(p.text, v.issues)}</div><textarea id="tx" spellcheck="false" ${ed ? "" : new Html("readonly")} aria-label="Post text">${p.text}</textarea></div>${
    D.brand.channels[p.channel].image ? H`<label class="fl">Alt text for ${p.image || "the image"}<input id="alt" value="${p.alt || ""}" maxlength="1000" ${ed ? "" : new Html("readonly")}></label>` : ""}${
    ed ? H`<div class="facts">${facts().map(function (f) { return H`<button type="button" data-fact="${f}">${icon("plus")}${f}</button>`; })}</div>` : ""}${tabs(p, v)}<div id="lower">${lower(p, v)}</div></section>
<section class="well pvw">${chip("eye", "Preview")}<div id="pv">${preview(p, v)}</div></section>
<div class="sd">${slotCard(p)}<section class="card">${chip("shield", "Approvals")}<div id="appr">${approvals(p, v)}</div></section>${reviewBox(p, v)}<section class="card">${chip("target", "Key points")}${covers(v)}</section>${comments(p)}</div></div>`;
}
function facts() {
  return st._claims(BR.of(st.posts[S.arg])).filter(function (c) { return c.status === "current" && c.kind === "number"; }).map(function (c) { var m = c.sentence.match(new RegExp("(?<![\\d.])" + c.value.replace(/[.%]/g, "\\$&") + "(?:\\s+[a-z]+){1,4}")), w = m ? m[0].split(" ") : [c.value], i = w.findIndex(function (x) { return c.units.indexOf(x.replace(/s$/, "")) >= 0; }); return i > 0 ? w.slice(0, i + 1).join(" ") : c.value; });
}
function live() { // as the writer types
  var p = st.posts[S.arg], tx = $("#tx"); if (!p || !tx) return;
  var t = Object.assign({}, p, { text: tx.value, alt: $("#alt") ? $("#alt").value : p.alt }), v = st.look(t), b = $("[data-act=submit]");
  $("#hl").innerHTML = marks(t.text, v.issues).s; $("#pv").innerHTML = preview(t, v).s;
  if (S.tab !== "history") $("#lower").innerHTML = lower(t, v).s;
  $("#appr").innerHTML = approvals(t, v).s;
  $("#n-checks").textContent = v.issues.length; $("#n-claims").textContent = v.claims.length;
  if (b) b.disabled = v.blocked;
}
function commit() { // typed text becomes a version when the writer leaves the field
  var p = st.posts[S.arg], tx = $("#tx"); if (S.route !== "post" || !p || !tx || tx.readOnly || !editable(p)) return;
  var alt = $("#alt") ? $("#alt").value : p.alt;
  if (tx.value === p.text && (alt || "") === (p.alt || "")) return;
  var before = snap();
  st.edit(p.id, S.as, tx.value, alt); S.undo.push({ label: "Edited", before: before });
  $("#n-history").textContent = p.history.length;
}

// ---------- review ----------
function waiting(u) {
  var r = D.users[u].role;
  return views(function (v) { return r === "writer" ? v.status === "changes_requested" || v.status === "draft" : v.status === "in_review" && v.requires.indexOf(r) >= 0 && !v.approvals[r]; });
}
function review() {
  var mine = waiting(S.as), other = views(function (v) { return v.status === "in_review" && !mine.some(function (m) { return m.id === v.id; }); }), all = mine.concat(other), cur = all.filter(function (v) { return v.id === S.arg; })[0] || all[0];
  var fc = st.reviewForecast();
  function row(v) {
    var b = blocks(v).length, need = v.requires.filter(function (r) { return !v.approvals[r]; }).map(function (r) { return ROLE[r]; });
    return H`<li><a href="#queue/${v.id}" aria-current="${cur && v.id === cur.id ? "true" : "false"}">${glyph(v.channel)}<span class="tx"><b>${v.angle}</b><small class="${b || v.status === "changes_requested" ? "bad" : ""}">${v.status === "in_review" ? names(need) + (fc[v.id] && fc[v.id][0] < DAYS * 24 ? ", expected by " + shortDay(fc[v.id][0]) : "") : v.status === "changes_requested" ? "Changes requested" : b ? n(b, "problem") : "Ready for review"}</small></span></a></li>`;
  }
  return H`<header class="head"><div class="grow"><h1>Review</h1><p>${mine.length ? n(mine.length, "post") + (role() === "writer" ? " to finish" : " waiting for you") : "Nothing waits for you"}</p></div></header><div class="split"><aside class="card flush list">${mine.length ? H`<h3>${role() === "writer" ? "For you to finish" : "Waiting for you"} <em>${mine.length}</em></h3><ul>${mine.map(row)}</ul>` : ""}${other.length ? H`<h3>Waiting for others <em>${other.length}</em></h3><ul>${other.map(row)}</ul>` : ""}${all.length ? "" : H`<p class="allok">${icon("check")}All clear</p>`}</aside>${cur ? reviewPane(cur) : H`<section class="card empty"><span class="tileic">${icon("check")}</span><h2>Nothing in review</h2></section>`}</div>`;
}
function reviewPane(v) {
  var p = st.posts[v.id], ed = editable(p);
  return H`<div class="rp"><section class="card pane"><div class="card-head">${glyph(v.channel, "lg")}<div class="grow"><h2>${v.angle}</h2><p class="muted">From ${first(v.author)}, version ${v.version}</p></div>${status(v)}</div><div class="full">${marks(v.text, v.issues)}</div>${p.image ? H`<div class="im">${picture(p)}</div><p class="altl"><b>Alt text</b> ${v.alt || H`<span class="bad">Missing</span>`}</p>` : ""}<h3>Checks</h3>${checksHtml(Object.assign({}, p, { status: "x" }), v)}<h3>Claims</h3>${claimsHtml(p, v)}</section><div class="sd">${ed ? H`<section class="card acts2"><button type="button" class="b hot wide" data-act="submit" data-id="${v.id}" ${v.blocked ? new Html("disabled") : ""}>${icon("send")}Send for review</button>${v.issues.some(function (i) { return i.fix; }) ? H`<button type="button" class="b wide" data-act="fixall" data-id="${v.id}">${icon("wand")}Fix automatically</button>` : ""}<a class="b wide" href="#post/${v.id}">Edit</a></section>` : reviewBox(p, v)}<section class="card">${chip("shield", "Approvals")}${approvals(p, v)}</section>${comments(p)}${ed ? "" : H`<a class="b wide" href="#post/${v.id}">Open post</a>`}</div></div>`;
}

// ---------- claims ----------
function storyOf(x) { return st.stories().filter(function (s) { return s.id === BR.of(x); })[0]; }
function usersOf(c) { return views(function (v) { return v.claims.some(function (u) { return u.id === c.id; }); }); }
function postLink(p) { return H`<a class="pl" href="#post/${p.id}">${glyph(p.channel, "xs")}${p.angle}</a>`; }
function claimsPage() {
  var arts = st.stories(), sel = st.ledger.claims.filter(function (c) { return c.id === S.arg; })[0], art = sel ? storyOf(sel) : arts.filter(function (s) { return s.id === (S.arg || S.art); })[0] || arts[0];
  S.art = art.id;
  var L = { claims: st._claims(art.id), key_points: st.ledger.key_points.filter(function (k) { return BR.of(k) === art.id; }), source: art.source }, may = role() === "brand" || role() === "legal", open = st.fixes.filter(function (f) { return f.status === "open"; });
  function para(t, w) {
    var hits = [];
    L.claims.forEach(function (c) { if (c.where.indexOf(w) < 0) return; if (c.kind === "quote") { var k = t.indexOf(c.value); if (k >= 0) hits.push([k, k + c.value.length, c]); } });
    BR.numbers(t).forEach(function (m) { var c = L.claims.filter(function (x) { return x.kind === "number" && x.value === m.value; })[0]; if (c) hits.push([m.a, m.b, c]); });
    var out = [], at = 0;
    hits.sort(function (a, b) { return a[0] - b[0]; }).forEach(function (h) { if (h[0] < at) return; out.push(t.slice(at, h[0]), H`<a href="#source/${h[2].id}" class="cm ${h[2].kind} ${h[2].status} ${sel && sel.id === h[2].id ? "on" : ""}">${t.slice(h[0], h[1])}</a>`); at = h[1]; });
    return out.concat([t.slice(at)]);
  }
  var cov = {}; L.key_points.forEach(function (k) { cov[k.id] = views(function (v) { return v.covers.indexOf(k.id) >= 0; }); });
  function limit(c) {
    if (c.status === "withdrawn") return badge("bad", "Withdrawn");
    if (c.embargo) return PL.ab(c.embargo) > st.nowAt ? badge("warn", "Embargo until " + when(PL.ab(c.embargo)), "lock") : badge("good", "Open since " + when(PL.ab(c.embargo)));
    return c.channels ? badge("", names(c.channels.map(function (x) { return CH[x]; })) + " only") : "";
  }
  return H`<header class="head"><div class="grow"><h1>Claims</h1><p>${n(L.claims.length, "claim")} ${arts.length > 1 ? "from this article" : "from the article"}</p></div>${role() === "writer" ? H`<button type="button" class="b hot new" data-act="article">${icon("plus")}<span class="tx2">New article</span></button>` : ""}</header>${arts.length > 1 ? H`<nav class="arts" aria-label="Articles">${arts.map(function (s) { var k = posts(function (p) { return BR.of(p) === s.id; }).length; return H`<a href="#source/${s.id}" ${s.id === art.id ? new Html('aria-current="page"') : ""}><span class="tileic">${icon("article")}</span><span class="tx"><b>${s.source.title}</b><small>${n(k, "post")}</small></span></a>`; })}</nav>` : ""}${open.map(function (f) {
      return H`<div class="card note"><span class="tileic bad">${icon("warn")}</span><span class="grow"><b>${title(f.post)}</b><small>Live with ${f.was}${f.now ? ", now " + f.now : ", now withdrawn"}</small></span><button type="button" class="b sm" data-copyfix="${f.id}">${icon("copy")}Copy correction</button>${window.CadenceStudio.HOW.map(function (h) { return H`<button type="button" class="b sm" data-how="${h}" data-id="${f.id}">${h.charAt(0).toUpperCase() + h.slice(1)}</button>`; })}</div>`; })}
<div class="ledger"><div class="lcol"><section class="card flush"><div class="card-head">${chip("source", "Claims")}</div><ul class="cr">${L.claims.map(function (c) {
    var u = usersOf(c), on = sel && sel.id === c.id;
    return H`<li><a href="#source/${on ? "" : c.id}" aria-current="${on ? "true" : "false"}"><b class="val ${c.status}">${c.kind === "quote" ? icon("source") : c.value}</b><span class="tx"><b>${claimName(c)}</b><small>${c.was.length ? "Was " + c.was.join(", ") : c.sentence}</small></span>${limit(c)}<span class="coins">${u.length ? H`${ORDER.map(function (ch) { return u.some(function (v) { return v.channel === ch; }) ? glyph(ch, "xs") : ""; })}<em>${n(u.length, "post")}</em>` : H`<em>Unused</em>`}</span></a></li>`; })}</ul></section>
<section class="card flush"><div class="card-head">${chip("target", "Key points")}</div><ul class="cov">${L.key_points.map(function (k) { return H`<li><span>${k.text}</span>${cov[k.id].length ? H`<span class="coins">${ORDER.map(function (ch) { var x = cov[k.id].filter(function (v) { return v.channel === ch; }); return x.length ? H`<span title="${names(x.map(function (v) { return v.angle; }))}">${glyph(ch)}<em>${x.length}</em></span>` : ""; })}</span>` : role() === "writer" && (D.suggestions[k.id] || k.sentence) ? H`<button type="button" class="b sm" data-suggest="${k.id}">${icon("sparkles")}Draft a post</button>` : badge("bad", "No post")}</li>`; })}</ul></section></div>
<div class="lcol">${sel ? claimDetail(sel, usersOf(sel), may) : ""}<article class="card art"><div class="card-head">${chip("article", "Article")}</div><h2>${para(L.source.title, "title")}</h2><p class="muted">${L.source.author}</p>${L.source.paragraphs.map(function (t, i) { return H`<p>${para(t, i)}</p>`; })}</article></div></div>`;
}
function snip(diff) { // the changed words with a little around them
  return diff.map(function (d, i) {
    var t = d[1].replace(/https?:\/\/\S+/g, "…"), w = t.split(/(\s+)/), first = i === 0, last = i === diff.length - 1;
    if (d[0] === "-") return H`<del>${t}</del>`;
    if (d[0] === "+") return H`<ins>${t}</ins>`;
    if (w.length <= 15) return t;
    return first ? "… " + w.slice(-11).join("").trimStart() : last ? w.slice(0, 13).join("").trimEnd() + " …" : w.slice(0, 7).join("") + " … " + w.slice(-7).join("");
  });
}
function impactHtml(c, value) { // what the correction does to every post, before anyone presses the button
  var u = usersOf(c), flight = u.filter(function (v) { return ["in_review", "approved", "scheduled"].indexOf(v.status) >= 0; }).length, out = u.filter(function (v) { return v.status === "published"; }).length, r;
  if (!value.trim()) return H`<p class="small">${flight ? n(flight, "post") + " in flight" : "No post in flight uses it"}${out ? ", " + n(out, "post") + " live" : ""}.</p>`;
  try { r = st.impact(c.id, value); } catch (e) { if (!(e instanceof Denied)) throw e; return H`<p class="small bad">${sentence(e.message)}</p>`; }
  if (!r.posts.length) return H`<p class="small">No post uses it.</p>`;
  var KIND = { carry: ["good", "Fixed, back in review"], back: ["warn", "To Nora"], live: ["bad", "Live"], draft: ["", "Draft"] };
  return H`<ul class="imp">${["carry", "back", "live", "draft"].map(function (k) { return r.posts.filter(function (x) { return x.action === k; }).map(function (x) {
    var p = st.posts[x.id];
    return H`<li class="${k}">${glyph(p.channel)}<div><p class="it"><b>${p.angle}</b>${badge(KIND[k][0], KIND[k][1])}</p>${k === "carry" ? H`<p class="sn">${snip(x.diff)}</p><p class="im2">${x.slot ? H`<span>${icon("lock")}${when(PL.ab(x.slot))} held</span>` : ""}<span>${names(x.needs.map(function (q) { return ROLE[q]; }))} to approve</span>${x.late ? H`<span class="bad">Review may miss the slot</span>` : ""}</p>` : k === "live" ? H`<p class="sn">${clean(x.reply)}</p>` : k === "back" ? H`<p class="sn">Has another problem to fix first</p>` : ""}</div></li>`; }); })}</ul>`;
}
function claimName(c) { return c.kind === "quote" ? c.speaker || "Speaker not named" : c.units.map(function (x) { return x + "s"; }).join(", ") || "Number"; }
function claimDetail(c, u, may) {
  var change = st.ledger.changes.filter(function (x) { return x.claim === c.id; }).slice(-1)[0];
  return H`<section class="card cdet" aria-label="Claim"><div class="card-head"><b class="val ${c.status}">${c.kind === "quote" ? icon("source") : c.value}</b><h2 class="grow">${claimName(c)}</h2><a class="b icon sm" href="#source" aria-label="Close">${icon("close")}</a></div><blockquote>${c.sentence}</blockquote>${change ? H`<p class="small">${first(change.by)}: ${change.why}</p>` : ""}${u.length ? H`<div class="pls">${u.map(postLink)}</div>` : ""}${
    c.status !== "current" ? "" : may ? H`<form data-form="claim" data-id="${c.id}"><div class="two">${c.kind === "number" ? H`<label class="fl">Correct value<input name="value" inputmode="decimal" placeholder="${c.value}" autocomplete="off" maxlength="12"></label>` : ""}<label class="fl grow">Reason<input name="why" maxlength="300" autocomplete="off"></label></div><div id="impact" aria-live="polite">${impactHtml(c, "")}</div><div class="pa">${c.kind === "number" ? H`<button class="b hot" name="do" value="correct">Correct everywhere</button>` : ""}<button class="b" name="do" value="withdraw">Withdraw</button></div></form>` : H`<p class="small">Sam or Priya can correct or withdraw it.</p>`}</section>`;
}

// ---------- brand kit ----------
function brandKit() {
  var may = role() === "brand", kit = st.kit();
  function words(key) { return H`<ul class="wd">${kit[key].map(function (w) { return H`<li>${w}${may && key === "banned" && st.banned.indexOf(w) >= 0 ? H`<button type="button" data-unban="${w}" aria-label="Allow ${w} again">${icon("close")}</button>` : ""}</li>`; })}</ul>`; }
  var rows = [["Longest post", function (c) { return c.thread ? c.hard + ", then a thread" : c.hard.toLocaleString("en"); }], ["Cut off after", function (c) { return c.thread ? "" : c.soft.toLocaleString("en"); }], ["Hashtags", function (c) { return "Up to " + c.hashtags; }], ["Emoji", function (c) { return "Up to " + c.emoji; }], ["Image", function (c) { return c.image ? "Required" : "Optional"; }]];
  var learned = st.learnedRules();
  return H`${learned.map(function (r) {
    var back = r.hits.filter(function (h) { return ["in_review", "approved", "scheduled"].indexOf(h.status) >= 0; });
    return H`<section class="card learn"><span class="tileic">${icon("sparkles")}</span><div class="grow"><h2>Ban “${r.word}”?</h2><p class="muted">Taken out after review in ${n(r.posts.length, "post")}</p><div class="pls">${r.posts.map(function (i) { return postLink(st.posts[i]); })}</div></div><div class="grow"><p class="muted">${back.length ? "Goes back to Nora" : "No post in flight uses it"}</p><div class="pls">${back.map(function (h) { return postLink(st.posts[h.id]); })}</div></div>${may ? H`<div class="pa"><button type="button" class="b hot" data-learn="${r.word}">Ban</button><button type="button" class="b" data-pass="${r.word}">Keep allowed</button></div>` : ""}</section>`; })}<div class="kit"><section class="card">${chip("brand", "Banned words")}${words("banned")}${may ? H`<form data-form="ban" class="ban"><label class="vh" for="ban">Ban a word</label><input id="ban" name="word" placeholder="Ban a word" maxlength="60" autocomplete="off"><button class="b hot">Ban</button><p class="muted" id="ban-hit"></p></form>` : ""}</section><section class="card">${chip("warn", "Absolute claims")}${words("absolute")}</section><section class="card">${chip("team", "Competitors")}${words("competitors")}</section></div>
<div class="g3">${ORDER.map(function (c) { return H`<section class="card"><div class="card-head">${glyph(c, "lg")}<h2>${CH[c]}</h2></div><dl>${rows.map(function (r) { var t = r[1](kit.channels[c]); return t ? H`<dt>${r[0]}</dt><dd>${t}</dd>` : ""; })}</dl></section>`; })}</div>
<section class="card">${chip("calendar", "Calendar rules")}<dl class="rules"><div><dt>Posting hours</dt><dd>${hh(H0)} to ${hh(H1)}</dd></div><div><dt>Per channel a day</dt><dd>${D.week.max_per_day}</dd></div><div><dt>Hours apart</dt><dd>${D.week.min_gap_hours}</dd></div>${Object.keys(D.week.blackout).map(function (d) { return H`<div><dt>${D.week.days[d]}</dt><dd>${D.week.blackout[d].split(":")[0]}</dd></div>`; })}</dl></section>`;
}
function banHits(word) {
  word = word.trim().toLowerCase().replace(/\s+/g, " ");
  if (word.length < 2) return null;
  return st.banHits(word).map(function (h) { return st.posts[h.id]; });
}

// ---------- results ----------
function plannedRate(p) { return D.base_rate[p.channel] * D.engagement[p.channel][PL.ab(p.slot)]; }
function ratesChart() { // forecast beside result, for every post with a slot
  var list = posts(function (p) { return p.slot; }).sort(function (a, b) { return slotOf(a) - slotOf(b); }).map(function (p) { var r = S.sim.results.filter(function (x) { return x.post === p.id; })[0]; return { p: p, f: r ? r.forecast : plannedRate(p), r: r ? r.rate : null }; });
  var top = Math.max.apply(null, [0.01].concat(list.map(function (x) { return Math.max(x.f, x.r || 0); }))) * 1.15, step = top > 0.05 ? 0.02 : 0.01, lines = [];
  for (var y = 0; y < top; y += step) lines.push(y);
  var pct = function (x) { return (x * 100).toFixed(1) + "%"; }, h = function (x) { return new Html('style="height:' + (x / top * 100).toFixed(1) + '%"'); };
  return H`<section class="card rates"><div class="card-head">${chip("results", "Engagement rate")}<span class="key end"><i class="f"></i>Forecast<i></i>Result</span></div><div class="rc"><div class="ys" aria-hidden="true">${lines.map(function (y) { return H`<span ${new Html('style="bottom:' + (y / top * 100).toFixed(1) + '%"')}>${Math.round(y * 100)}%</span>`; })}</div>${list.map(function (x) {
    return H`<a class="rb" href="#post/${x.p.id}" aria-label="${x.p.angle + ", forecast " + pct(x.f) + (x.r === null ? ", no result yet" : ", result " + pct(x.r))}"><span class="bars"><i class="f" ${h(x.f)}><em>${pct(x.f)}</em></i>${x.r === null ? "" : H`<i ${h(x.r)}><em>${pct(x.r)}</em></i>`}</span>${glyph(x.p.channel, "xs")}<small>${when(slotOf(x.p))}</small></a>`; })}</div></section>`;
}
function proposal(x, main) {
  var bad = st.slotProblems(x.post, x.to[0], x.to[1]), more = Math.round((x.then / x.now - 1) * 100);
  var does = role() === "brand" ? H`<div class="pa"><button type="button" class="b ${main ? "" : "hot"}" data-accept="${x.post}" ${bad.length ? new Html("disabled") : ""}>Move</button><button type="button" class="b ghost" data-decline="${x.post}">Keep</button></div>` : H`<p>Sam decides</p>`;
  return main ? H`<section class="card hero"><div class="ht"><span class="badge">Suggested move</span>${glyph(x.channel)}</div><h2>${title(x.post)}</h2><p class="mvs">${when(PL.ab(x.from))}${icon("arrow")}<b>${when(PL.ab(x.to))}</b></p><p class="huge">+${more}%</p><p>${bad.length ? sentence(bad[0]) : x.chance + "% likely to be better"}</p>${does}</section>`
    : H`<div class="card note">${glyph(x.channel, "lg")}<span class="grow"><b>${title(x.post)}</b><small>${when(PL.ab(x.from))} to ${when(PL.ab(x.to))}, +${more}%, ${bad.length ? sentence(bad[0]) : x.chance + "% likely to be better"}</small></span>${does}</div>`;
}
function resultsPage() {
  var R = S.sim.results, sent = S.sim.sent.slice().sort(function (a, b) { return b.at - a.at; }), open = openProposals(), q = stats(), best = R.slice().sort(function (a, b) { return b.ratio - a.ratio; })[0];
  return H`<header class="head"><div class="grow"><h1>Results</h1><p>${R.length} of ${sent.length} posts measured</p></div><button type="button" class="b" data-act="copysum">${icon("copy")}Copy summary</button></header>
<div class="g4">${[["Sent", q.sent, badge("", q.ahead + " to go")], ["Impressions", q.seen.toLocaleString("en"), ""], ["Engagements", q.got.toLocaleString("en"), against(q.ratio)], ["Best post", best ? best.ratio.toFixed(2) + "×" : "None", best ? glyph(best.channel) : ""]].map(function (k) { return H`<div class="card tile"><p>${k[0]}</p><b>${k[1]}</b>${k[2]}</div>`; })}</div>
<div class="${open.length ? "gs" : ""}">${ratesChart()}${open.length ? proposal(open[0], true) : ""}</div>${open.slice(1).map(function (x) { return proposal(x); })}
<section class="card flush"><div class="card-head">${chip("send", "Sent posts")}</div><div class="scroll"><table class="res"><thead><tr><th>Post</th><th class="r">Impressions</th><th class="r hm">Engagement</th><th>Against forecast</th></tr></thead><tbody>${sent.map(function (s) {
    var r = R.filter(function (x) { return x.post === s.post; })[0], p = st.posts[s.post];
    return H`<tr><td><a class="cellp" href="#post/${p.id}">${glyph(p.channel)}<span><b>${p.angle}</b><small>${when(s.at)}${s.attempts > 1 ? ", " + s.attempts + " attempts" : ""}</small></span></a></td><td class="r">${r ? r.impressions.toLocaleString("en") : ""}</td><td class="r hm">${r ? (r.rate * 100).toFixed(1) + "%" : ""}</td><td>${r ? bullet(r) : badge("", "Due " + when(s.at + 24))}</td></tr>`; })}</tbody></table>${sent.length ? "" : H`<p class="none">Nothing has gone out yet</p>`}</div></section>
<div class="bar1">${chip("clock", "Good hours")}<p class="muted">80% range. The line is the best hour before results.</p></div><div class="g3">${ORDER.map(hoursCard)}</div>`;
}
function bullet(r) { var w = Math.min(100, r.ratio * 50); return H`<span class="bl ${r.ratio < 0.8 ? "low" : ""}"><span class="tk"><i ${new Html('style="width:' + w + '%"')}></i><s></s></span>${badge(r.ratio < 0.8 ? "warn" : "good", r.ratio.toFixed(2) + "×")}</span>`; }
function hoursCard(c) {
  var ev = S.sim.evidence[c].map(PL.posterior), pk = D.peaks[c], ad = PL.advice(pk, ev), max = 1.45, base = Math.max.apply(null, pk.map(function (p) { return p[2]; }));
  function x(v) { return Math.max(0, Math.min(100, (v - 0.2) / (max - 0.2) * 100)).toFixed(1); }
  var rows = pk.map(function (p, i) { return { i: i, lab: peakLabel(c, i), lo: p[2] / base * ev[i].lo, hi: p[2] / base * ev[i].hi, mid: p[2] / base * ev[i].mult, n: ev[i].n }; }).sort(function (a, b) { return b.mid - a.mid; });
  return H`<section class="card hrs"><div class="card-head">${glyph(c, "lg")}<h2>${CH[c]}</h2></div><ul>${rows.map(function (r) { return H`<li><span class="lb">${r.lab}<small>${n(r.n, "post")}</small></span><span class="iv" role="img" aria-label="${"Likely between " + r.lo.toFixed(2) + " and " + r.hi.toFixed(2) + " times the usual best hour"}"><i ${new Html('style="left:' + x(r.lo) + "%;width:" + (x(r.hi) - x(r.lo)).toFixed(1) + '%"')}></i><b ${new Html('style="left:' + x(r.mid) + '%"')}></b><s ${new Html('style="left:' + x(1) + '%"')}></s></span><em>${r.i === ad.best ? badge("good", "Best") : r.i === ad.test ? H`<span class="badge accent" title="It could beat the best hour, but few posts have tried it">Try it</span>` : ""}</em></li>`; })}</ul></section>`;
}
function summary() {
  var R = S.sim.results, best = R.slice().sort(function (a, b) { return b.ratio - a.ratio; })[0], held = posts(function (p) { return p.comments.some(function (c) { return ["publisher", "brand kit", "claims"].indexOf(c.by) >= 0; }); });
  return ["Campaign week, " + clock(st.nowAt), S.sim.sent.length + " posts sent, " + R.reduce(function (s, r) { return s + r.impressions; }, 0).toLocaleString("en") + " impressions so far",
    best ? "Best against forecast: " + title(best.post) + " (" + best.ratio.toFixed(2) + "x)" : "", "Still scheduled: " + posts(function (p) { return p.status === "scheduled"; }).length, "Held back: " + (names(held.map(function (p) { return p.angle; })) || "none")].filter(Boolean).join("\n");
}

// ---------- settings ----------
var SUB = [["brand", "Brand kit"], ["sending", "Sending"], ["activity", "Activity"], ["team", "Team"], ["connections", "Connections"], ["checks", "Rule tests"]];
var CAN = { "week.queue": "Plan and schedule posts", "brand.edit": "Edit the brand kit", "proposal.decide": "Decide on suggested moves", "sending.resume": "Resume after a pause", "report.send": "Send the weekly report", "channel.reconnect": "Reconnect a channel", "errors.manage": "Retry or drop failed sends", "settings.edit": "Change settings", "read": "See posts and results", "admin.read": "See jobs, logs and the audit trail" };
function settings() {
  var sub = SUB.some(function (s) { return s[0] === S.arg; }) ? S.arg : "brand";
  return H`<header class="head"><div class="grow"><h1>Settings</h1></div></header><nav class="seg subs" aria-label="Settings">${SUB.map(function (s) { return H`<a href="#admin/${s[0]}" ${s[0] === sub ? new Html('aria-current="page"') : ""}>${s[1]}</a>`; })}</nav>${{ brand: brandKit, sending: sending, activity: activity, team: team, connections: connections, checks: checks }[sub]()}`;
}
function table(ic, name, head, rows, none, end, cls) { return H`<section class="card flush"><div class="card-head">${chip(ic, name)}${end ? H`<span class="end">${end}</span>` : ""}</div>${rows.length ? H`<div class="scroll"><table class="${cls || ""}"><thead><tr>${head.map(function (h) { return H`<th class="${h[1] || ""}">${h[0]}</th>`; })}</tr></thead><tbody>${rows}</tbody></table></div>` : H`<p class="none">${none}</p>`}</section>`; }
function postCell(p, sub) { return H`<td><a class="cellp" href="#post/${p.id}">${glyph(p.channel)}<span><b>${p.angle}</b><small>${sub}</small></span></a></td>`; }
function sending() {
  var next = posts(function (p) { return p.status === "scheduled"; }).sort(function (a, b) { return slotOf(a) - slotOf(b); });
  return H`${table("send", "Next", [["Post"], ["Status"], ["Request key", "hm"]], next.map(function (p) { return H`<tr>${postCell(p, when(slotOf(p)))}<td>${st.paused(p.channel) ? badge("bad", "Paused", "pause") : badge("accent", "Scheduled")}</td><td class="code hm">${p.id}-v${p.version}</td></tr>`; }), "Nothing is scheduled")}${
    role() === "admin" ? table("activity", "Requests", [["Post"], ["Request key", "hm"], ["Attempt", "r"], ["Answer"]], st.outbox.slice().reverse().map(function (o) { return H`<tr>${postCell(st.posts[o.post], clock(o.at))}<td class="code hm">${o.idempotency_key}</td><td class="r">${o.attempt}</td><td>${o.status === "sent" ? badge("good", "Sent", "check") : badge("warn", o.status === "error 429" ? "Rate limited, tried again" : o.status)}</td></tr>`; }), "No requests yet") : ""}`;
}
function logText(l) { return l.word || l.note || l.why || (l.was ? l.was + (l.now ? " to " + l.now : "") : "") || (l.day ? l.day + ", " + hh(l.hour) : "") || (l.posts ? names(l.posts.map(title)) : "") || (l.channels ? names(l.channels.map(function (c) { return CH[c]; })) : ""); }
function activity() {
  if (role() !== "admin") return H`<section class="card empty"><span class="tileic">${icon("lock")}</span><h2>Only Omar can see the audit trail</h2></section>`;
  return table("history", "Audit trail", [["Who"], ["What"], ["Post"], ["Detail"]], st.log.slice().reverse().slice(0, 120).map(function (l) { return H`<tr><td><span class="cellp">${av(l.who)}<span><b>${first(l.who)}</b><small>${l.at === null ? "" : when(l.at)}</small></span></span></td><td class="nw">${l.what.charAt(0).toUpperCase() + l.what.slice(1)}</td><td>${l.post && st.posts[l.post] ? H`<a class="pl" href="#post/${l.post}">${glyph(st.posts[l.post].channel, "xs")}${title(l.post)}</a>` : ""}</td><td>${logText(l)}</td></tr>`; }), "Nothing yet",
    H`${D.verify.ok ? badge("good", "Chain intact", "shield") : badge("bad", "Chain broken", "warn")}<button type="button" class="b sm" data-act="csv">${icon("download")}CSV</button>`, "log");
}
function team() {
  var m = D.roles;
  return table("team", "Roles", [[""]].concat(m.roles.map(function (r) { return [H`<b>${r}</b><small>${names(Object.keys(D.people).filter(function (u) { return D.people[u].role === r; }).map(first))}</small>`, "c"]; })), Object.keys(m.actions).map(function (a) { return H`<tr><th scope="row">${CAN[a] || a}</th>${m.actions[a].map(function (y) { return H`<td class="c">${y ? H`<span class="yes">${icon("check")}<span class="vh">Yes</span></span>` : H`<span class="muted"><span class="vh">No</span><span aria-hidden="true">–</span></span>`}</td>`; })}</tr>`; }), "", "", "roles");
}
function connections() { return H`<div class="g3">${D.integrations.map(function (i) { return H`<section class="card conn"><span class="tileic">${icon("link")}</span><h2>${i.name}</h2>${i.mode === "mock" ? badge("", "Simulated") : badge("good", "Live")}<p class="code">${i.env.join(", ")}</p></section>`; })}</div>`; }
function checks() {
  var E = D.evals, f = function (l) { return l.length ? l.map(function (k) { return badge("", RULE[k]); }) : H`<span class="muted">None</span>`; };
  return H`${table("shield", "Rules", [["Rule"], ["Result", "r"]], Object.keys(E.guardrails).map(function (g) { return H`<tr><td>${g}</td><td class="r">${E.guardrails[g] ? badge("good", "Holds", "check") : badge("bad", "Broken", "warn")}</td></tr>`; }))}${table("tests", "Planted problems", [["Draft"], ["Planted"], ["Found"], ["Result", "r"]], E.posts.map(function (r) { return H`<tr><td class="nw"><b>${r.post.replace("suggest:", "Suggestion ")}</b></td><td><span class="bds">${f(r.planted)}</span></td><td><span class="bds">${f(r.found)}</span></td><td class="r">${r.pass ? badge("good", "Match", "check") : badge("bad", "Missed", "warn")}</td></tr>`; }))}`;
}
