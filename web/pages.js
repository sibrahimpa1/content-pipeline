// Post, review, claims, brand kit, results, settings.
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
function preview(p, v) {
  if (p.channel === "x") return H`<div class="pv x">${v.thread.map(function (t) { return H`<div class="tw"><span class="logo">F</span><div><b>Fieldnote</b> <span class="muted">@fieldnote</span><p>${rich(t)}</p><small class="${t.length > 280 ? "bad" : "muted"}">${t.length} of 280</small></div></div>`; })}</div>`;
  var cut = p.channel === "linkedin" ? 210 : 125, short = p.text.length > cut ? p.text.slice(0, cut).replace(/[\s.,;:]+\S*$/, "") : p.text, more = short.length < p.text.length;
  var img = D.brand.channels[p.channel].image || p.image ? H`<div class="im ${p.image ? "" : "miss"}"><span>${p.image ? (p.alt || "No alt text") : "No image"}</span></div>` : "";
  var body = H`<p>${p.channel === "instagram" ? H`<b>fieldnote</b> ` : ""}${rich(short)}${more ? H`<span class="muted">… more</span>` : ""}</p>`;
  return H`<div class="pv ${p.channel}"><div class="who"><span class="logo">F</span><b>${p.channel === "instagram" ? "fieldnote" : "Fieldnote"}</b></div>${p.channel === "instagram" ? [img, body] : [body, img]}</div>`;
}
function checksHtml(p, v) {
  if (!v.issues.length) return H`<p class="ok">No problems found.</p>`;
  var can = editable(p), fixable = v.issues.filter(function (i) { return i.fix; }).length;
  return H`${can && fixable > 1 ? H`<button type="button" class="b sm" data-act="fixall">Fix ${fixable} automatically</button>` : ""}<ul class="iss">${v.issues.slice().sort(function (a, b) { return (a.severity === "warn") - (b.severity === "warn"); }).map(function (i) { return H`<li class="${i.severity}"><div><b>${RULE[i.rule]}</b><small>${i.message}</small></div>${i.fix && can ? H`<button type="button" class="b sm" data-fix="${i.rule}">Fix</button>` : ""}</li>`; })}</ul>`;
}
function claimsHtml(p, v) {
  if (!v.claims.length) return H`<p class="none">This post states no numbers or quotes.</p>`;
  return H`<ul class="cl">${v.claims.map(function (u) {
    var c = st.claim(u.id);
    return H`<li><a href="#source/${c.id}"><b class="${u.state === "current" ? "" : "bad"}">${u.value}</b><span>${c.sentence}${c.embargo ? H`<small>Embargo until ${when(PL.ab(c.embargo))}</small>` : ""}${c.channels ? H`<small>Agreed for ${names(c.channels.map(function (x) { return CH[x]; }))}</small>` : ""}</span></a></li>`;
  })}</ul>`;
}
function historyHtml(p) {
  var hs = p.history.slice().reverse(), pick = S.pick && p.history.some(function (h) { return h.version === S.pick; }) ? S.pick : p.version, i = p.history.map(function (h) { return h.version; }).indexOf(pick), prev = p.history[i - 1], cur = p.history[i];
  return H`<ul class="hist">${hs.map(function (h) { return H`<li><button type="button" data-ver="${h.version}" aria-pressed="${h.version === pick ? "true" : "false"}"><b>Version ${h.version}</b><small>${first(h.by)}${h.note ? ", " + h.note.charAt(0).toLowerCase() + h.note.slice(1) : ", edited"}</small></button></li>`; })}</ul><div class="diff">${prev ? BR.diff(prev.text, cur.text).map(function (d) { return d[0] === "=" ? d[1] : d[0] === "-" ? H`<del>${d[1]}</del>` : H`<ins>${d[1]}</ins>`; }) : cur.text}</div>${pick !== p.version && editable(p) ? H`<button type="button" class="b sm" data-restore="${pick}">Restore version ${pick}</button>` : ""}`;
}
function lower(p, v) { return S.tab === "claims" ? claimsHtml(p, v) : S.tab === "history" ? historyHtml(p) : checksHtml(p, v); }
function tabs(p, v) {
  return H`<div class="tabs" role="tablist">${[["checks", "Checks", v.issues.length], ["claims", "Claims", v.claims.length], ["history", "History", p.history.length]].map(function (t) { return H`<button type="button" role="tab" data-tab="${t[0]}" aria-selected="${S.tab === t[0] ? "true" : "false"}">${t[1]} <span id="n-${t[0]}">${t[2]}</span></button>`; })}</div>`;
}
function approvals(p, v) {
  return H`<ul class="appr">${v.requires.map(function (r) {
    var u = Object.keys(D.users).filter(function (k) { return D.users[k].role === r; })[0], a = p.approvals[r];
    return H`<li>${av(u)}<span><b>${D.users[u].name}</b><small>${r === "brand" ? "Brand" : "Legal, for " + (v.claims.some(function (c) { return st.claim(c.id).kind === "quote"; }) ? "a quote" : "a percentage")}</small></span><em class="${a ? "ok" : "muted"}">${a ? "Approved" : p.status === "in_review" ? "Waiting" : ["published", "scheduled", "approved"].indexOf(p.status) >= 0 ? "" : "Not asked"}</em></li>`;
  })}</ul>`;
}
function comments(p) { return p.comments.length ? H`<h3>Notes</h3><ul class="notes">${p.comments.slice().reverse().map(function (c) { return H`<li>${av(c.by)}<div><b>${first(c.by)}</b><p>${c.text}</p></div></li>`; })}</ul>` : ""; }
function reviewBox(p, v) {
  var mine = role() !== "writer" && p.status === "in_review" && v.requires.indexOf(role()) >= 0 && !p.approvals[role()], can = (role() === "brand" || role() === "legal") && ["in_review", "approved", "scheduled"].indexOf(p.status) >= 0;
  return can ? H`<form data-form="changes" data-id="${p.id}" class="rv">${mine ? H`<button type="button" class="b hot wide" data-act="approve" data-id="${p.id}">Approve</button>` : ""}<label class="fl">Ask for changes<textarea name="note" rows="2" maxlength="1000" required></textarea></label><button class="b">Send back</button></form>` : "";
}
function postPage() {
  var p = st.ids().indexOf(S.arg) >= 0 ? st.posts[S.arg] : null;
  if (!p) return H`<div class="page"><header class="top"><h1>Post not found</h1></header><p><a class="b" href="#calendar">Back to the calendar</a></p></div>`;
  var v = st.look(p), ed = editable(p), a = slotOf(p), ids = st.ids(), i = ids.indexOf(p.id);
  var main = ed ? H`<button type="button" class="b hot" data-act="submit" ${v.blocked ? new Html("disabled") : ""}>Send for review</button>`
    : p.status === "approved" && canPlan() ? H`<button type="button" class="b hot" data-place="${p.id}">Schedule</button>` : p.status === "in_review" && canPlan() && !p.hold ? H`<button type="button" class="b" data-place="${p.id}">Hold a slot</button>` : "";
  var back = role() === "writer" && ["in_review", "approved", "scheduled"].indexOf(p.status) >= 0 ? H`<button type="button" class="b" data-act="reopen">Take back to edit</button>` : "";
  return H`<div class="post"><header class="top"><a class="b icon" href="#calendar" aria-label="Back to the calendar">${icon("left")}</a><h1>${p.angle}</h1>${glyph(p.channel)}${status(p)}<div class="acts"><a class="b icon ${i > 0 ? "" : "dis"}" ${i > 0 ? new Html('href="#post/' + ids[i - 1] + '"') : ""} aria-label="Previous post">${icon("left")}</a><a class="b icon ${i < ids.length - 1 ? "" : "dis"}" ${i < ids.length - 1 ? new Html('href="#post/' + ids[i + 1] + '"') : ""} aria-label="Next post">${icon("right")}</a>${back}${main}</div></header>
<div class="cols"><section class="wr"><div class="box ${ed ? "" : "ro"}"><div class="hl" id="hl" aria-hidden="true">${marks(p.text, v.issues)}</div><textarea id="tx" spellcheck="false" ${ed ? "" : new Html("readonly")} aria-label="Post text">${p.text}</textarea></div>${
    D.brand.channels[p.channel].image ? H`<label class="fl">Alt text for ${p.image || "the image"}<input id="alt" value="${p.alt || ""}" maxlength="1000" ${ed ? "" : new Html("readonly")}></label>` : ""}${
    ed ? H`<div class="facts"><span>Insert</span>${facts().map(function (f) { return H`<button type="button" data-fact="${f}">${f}</button>`; })}</div>` : ""}${tabs(p, v)}<div id="lower">${lower(p, v)}</div></section>
<section class="pvw"><div id="pv">${preview(p, v)}</div></section>
<aside class="sd">${a !== null ? H`<h3>${p.status === "published" ? "Sent" : p.hold ? "Held slot" : "Slot"}</h3><p class="slot"><b>${dayName(a)}, ${hh(a % 24)}</b>${p.status === "published" || !canPlan() ? "" : H`<button type="button" class="b sm" data-place="${p.id}">Change</button>`}</p>` : ""}<h3>Approvals</h3><div id="appr">${approvals(p, v)}</div>${reviewBox(p, v)}<h3>Covers</h3>${v.covers.length ? H`<ul class="kp">${st.ledger.key_points.filter(function (k) { return v.covers.indexOf(k.id) >= 0; }).map(function (k) { return H`<li>${k.text}</li>`; })}</ul>` : H`<p class="none">None of the key points</p>`}${comments(p)}</aside></div></div>`;
}
function facts() {
  return st.ledger.claims.filter(function (c) { return c.status === "current" && c.kind === "number"; }).map(function (c) { var m = c.sentence.match(new RegExp("(?<![\\d.])" + c.value.replace(/[.%]/g, "\\$&") + "(?:\\s+[a-z]+){1,4}")), w = m ? m[0].split(" ") : [c.value], i = w.findIndex(function (x) { return c.units.indexOf(x.replace(/s$/, "")) >= 0; }); return i > 0 ? w.slice(0, i + 1).join(" ") : c.value; });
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
  return H`<div class="split"><aside class="list"><div class="th"><h1>Review</h1></div><h3>${role() === "writer" ? "For you to finish" : "Waiting for you"} <span>${mine.length}</span></h3>${mine.length ? H`<ul>${mine.map(row)}</ul>` : H`<p class="none">Nothing waits for you.</p>`}${other.length ? H`<h3>Waiting for others <span>${other.length}</span></h3><ul>${other.map(row)}</ul>` : ""}</aside><section class="pane">${cur ? reviewPane(cur) : ""}</section></div>`;
}
function reviewPane(v) {
  var p = st.posts[v.id], ed = editable(p);
  return H`<header class="top"><h2>${v.angle}</h2>${status(v)}<div class="acts">${ed && v.issues.some(function (i) { return i.fix; }) ? H`<button type="button" class="b" data-act="fixall" data-id="${v.id}">Fix automatically</button>` : ""}<a class="b" href="#post/${v.id}">${ed ? "Edit" : "Open"}</a>${ed ? H`<button type="button" class="b hot" data-act="submit" data-id="${v.id}" ${v.blocked ? new Html("disabled") : ""}>Send for review</button>` : ""}</div></header><div class="rp"><div><div class="full">${marks(v.text, v.issues)}</div>${v.alt !== null && D.brand.channels[v.channel].image ? H`<p class="altl"><b>Alt text</b> ${v.alt || "Missing"}</p>` : ""}<h3>Checks</h3>${checksHtml(Object.assign({}, p, { status: "x" }), v)}<h3>Claims</h3>${claimsHtml(p, v)}</div><aside>${reviewBox(p, v)}<h3>Approvals</h3>${approvals(p, v)}${comments(p)}</aside></div>`;
}

// ---------- claims ----------
function usersOf(c) { return views(function (v) { return v.claims.some(function (u) { return u.id === c.id; }); }); }
function postLink(p) { return H`<a class="pl" href="#post/${p.id}">${glyph(p.channel)}${p.angle}</a>`; }
function claimsPage() {
  var L = st.ledger, sel = L.claims.filter(function (c) { return c.id === S.arg; })[0], may = role() === "brand" || role() === "legal", open = st.fixes.filter(function (f) { return f.status === "open"; });
  function para(t, w) {
    var hits = [];
    L.claims.forEach(function (c) { if (c.where.indexOf(w) < 0) return; if (c.kind === "quote") { var k = t.indexOf(c.value); if (k >= 0) hits.push([k, k + c.value.length, c]); } });
    BR.numbers(t).forEach(function (m) { var c = L.claims.filter(function (x) { return x.kind === "number" && x.value === m.value; })[0]; if (c) hits.push([m.a, m.b, c]); });
    var out = [], at = 0;
    hits.sort(function (a, b) { return a[0] - b[0]; }).forEach(function (h) { if (h[0] < at) return; out.push(t.slice(at, h[0]), H`<a href="#source/${h[2].id}" class="cm ${h[2].status} ${sel && sel.id === h[2].id ? "on" : ""}">${t.slice(h[0], h[1])}</a>`); at = h[1]; });
    return out.concat([t.slice(at)]);
  }
  var cov = {}; L.key_points.forEach(function (k) { cov[k.id] = views(function (v) { return v.covers.indexOf(k.id) >= 0; }); });
  return H`<div class="page"><header class="top"><h1>Claims</h1></header>${open.map(function (f) {
      return H`<div class="strip"><span><b>${title(f.post)}</b> is live with ${f.was}${f.now ? ", now " + f.now : ", now withdrawn"}.</span>${window.CadenceStudio.HOW.map(function (h) { return H`<button type="button" class="b sm" data-how="${h}" data-id="${f.id}">${h.charAt(0).toUpperCase() + h.slice(1)}</button>`; })}</div>`; })}<div class="ledger"><div class="cr"><table class="t"><thead><tr><th>Claim</th><th>Limits</th><th>Used in</th></tr></thead><tbody>${L.claims.map(function (c) {
    var u = usersOf(c), on = sel && sel.id === c.id;
    return H`<tr class="${on ? "on" : ""}"><td><a href="#source/${on ? "" : c.id}" aria-expanded="${on ? "true" : "false"}"><b class="${c.kind} ${c.status}">${c.kind === "quote" ? c.speaker : c.value}</b> <span>${c.kind === "quote" ? "Quote" : c.units.map(function (x) { return x + "s"; }).join(", ")}</span></a>${c.was.length ? H`<small>Was ${c.was.join(", ")}</small>` : ""}</td><td>${c.status === "withdrawn" ? H`<span class="bad">Withdrawn</span>` : c.embargo ? (PL.ab(c.embargo) > st.nowAt ? "Embargo until " : "Embargo lifted ") + when(PL.ab(c.embargo)) : c.channels ? names(c.channels.map(function (x) { return CH[x]; })) + " only" : H`<span class="muted">None</span>`}</td><td class="num">${n(u.length, "post")}</td></tr>${on ? H`<tr class="det"><td colspan="3">${claimDetail(c, u, may)}</td></tr>` : ""}`; })}</tbody></table><h2>Key points</h2><ul class="cov">${L.key_points.map(function (k) { return H`<li><span>${k.text}</span><span class="on">${cov[k.id].length ? ORDER.map(function (ch) { var x = cov[k.id].filter(function (v) { return v.channel === ch; }); return x.length ? H`<span title="${names(x.map(function (v) { return v.angle; }))}">${glyph(ch)}${x.length > 1 ? x.length : ""}</span>` : ""; }) : role() === "writer" && D.suggestions[k.id] ? H`<button type="button" class="b sm" data-suggest="${k.id}">Draft a post</button>` : H`<span class="bad">No post</span>`}</span></li>`; })}</ul></div><article class="art"><h2>${para(L.source.title, "title")}</h2><p class="by">${L.source.author}</p>${L.source.paragraphs.map(function (t, i) { return H`<p>${para(t, i)}</p>`; })}</article></div></div>`;
}
function claimDetail(c, u, may) {
  var back = u.filter(function (v) { return ["in_review", "approved", "scheduled"].indexOf(v.status) >= 0; }), out = u.filter(function (v) { return v.status === "published"; });
  var change = st.ledger.changes.filter(function (x) { return x.claim === c.id; }).slice(-1)[0];
  return H`<div class="cd"><blockquote>${c.sentence}</blockquote>${change ? H`<p class="small">${first(change.by)}: ${change.why}</p>` : ""}${u.length ? H`<div class="pls">${u.map(postLink)}</div>` : ""}${
    c.status !== "current" ? "" : may ? H`<form data-form="claim" data-id="${c.id}"><div class="two">${c.kind === "number" ? H`<label class="fl">Correct value<input name="value" inputmode="decimal" placeholder="${c.value}" autocomplete="off" maxlength="12"></label>` : ""}<label class="fl grow">Reason<input name="why" maxlength="300" autocomplete="off"></label></div><p class="small">${back.length ? n(back.length, "post goes", "posts go") + " back to Nora" : "No post in flight uses it"}${out.length ? ", " + n(out.length, "published post needs", "published posts need") + " a fix" : ""}.</p><div class="pa">${c.kind === "number" ? H`<button class="b hot" name="do" value="correct">Correct</button>` : ""}<button class="b" name="do" value="withdraw">Withdraw</button></div></form>` : H`<p class="small">Sam or Priya can correct or withdraw it.</p>`}</div>`;
}

// ---------- brand kit ----------
function brandPage() {
  var may = role() === "brand", kit = st.kit();
  function words(key, label) { return H`<section><h2>${label}</h2><ul class="wd">${kit[key].map(function (w) { return H`<li>${w}${may && key === "banned" && st.banned.indexOf(w) >= 0 ? H`<button type="button" data-unban="${w}" aria-label="Allow ${w} again">${icon("close")}</button>` : ""}</li>`; })}</ul>${may && key === "banned" ? H`<form data-form="ban" class="ban"><label class="vh" for="ban">Ban a word</label><input id="ban" name="word" placeholder="Ban a word" maxlength="60" autocomplete="off"><button class="b">Ban</button><p class="small" id="ban-hit"></p></form>` : ""}</section>`; }
  return H`<div class="page"><header class="top"><h1>Brand kit</h1>${may ? "" : H`<span class="muted">Sam edits this</span>`}</header><div class="kit"><div>${words("banned", "Banned words")}${words("absolute", "Absolute claims")}${words("competitors", "Competitors")}</div><section><h2>Channels</h2><table class="t"><thead><tr><th></th>${ORDER.map(function (c) { return H`<th>${glyph(c)} ${CH[c]}</th>`; })}</tr></thead><tbody>${[["Longest post", function (c) { return c.thread ? c.hard + ", then a thread" : c.hard.toLocaleString("en"); }], ["Cut off after", function (c) { return c.thread ? "" : c.soft.toLocaleString("en"); }], ["Hashtags", function (c) { return "up to " + c.hashtags; }], ["Emoji", function (c) { return "up to " + c.emoji; }], ["Image", function (c) { return c.image ? "Required" : "Optional"; }]].map(function (r) { return H`<tr><th scope="row">${r[0]}</th>${ORDER.map(function (c) { return H`<td>${r[1](kit.channels[c])}</td>`; })}</tr>`; })}</tbody></table><h2>Calendar</h2><table class="t"><tbody><tr><th scope="row">Posting hours</th><td>${hh(H0)} to ${hh(H1)}</td></tr><tr><th scope="row">Per channel a day</th><td>${D.week.max_per_day}</td></tr><tr><th scope="row">Hours apart</th><td>${D.week.min_gap_hours}</td></tr>${Object.keys(D.week.blackout).map(function (d) { return H`<tr><th scope="row">${D.week.days[d]}</th><td>${D.week.blackout[d]}</td></tr>`; })}</tbody></table></section></div></div>`;
}
function banHits(word) {
  word = word.trim().toLowerCase().replace(/\s+/g, " ");
  if (word.length < 2) return null;
  var B = BR.make(Object.assign({}, st.kit(), { banned: [word] }), null, D.url, D.campaign);
  return posts(function (p) { return B.check(p).some(function (i) { return i.rule === "banned"; }); });
}

// ---------- results ----------
function resultsPage() {
  var R = S.sim.results, sent = S.sim.sent.slice().sort(function (a, b) { return b.at - a.at; }), reach = R.reduce(function (s, r) { return s + r.impressions; }, 0), open = openProposals();
  var exp = R.reduce(function (s, r) { return s + r.forecast * r.impressions; }, 0), got = R.reduce(function (s, r) { return s + r.engagements; }, 0);
  return H`<div class="page"><header class="top"><h1>Results</h1><p class="sum"><b>${sent.length}</b> sent <b>${reach.toLocaleString("en")}</b> impressions <b>${got.toLocaleString("en")}</b> engagements, ${Math.round(exp).toLocaleString("en")} forecast</p><div class="acts"><button type="button" class="b" data-act="copysum">Copy summary</button></div></header>${open.map(function (x) {
    var bad = st.slotProblems(x.post, x.to[0], x.to[1]);
    return H`<div class="prop">${glyph(x.channel)}<div><b>Move ${title(x.post)} from ${when(PL.ab(x.from))} to ${when(PL.ab(x.to))}</b><p>${Math.round((x.then / x.now - 1) * 100)}% more engagement expected, ${x.chance}% likely to be better. ${bad.length ? sentence(bad[0]) : ""}</p></div>${role() === "brand" ? H`<button type="button" class="b hot" data-accept="${x.post}" ${bad.length ? new Html("disabled") : ""}>Move</button><button type="button" class="b" data-decline="${x.post}">Keep</button>` : H`<span class="muted">Sam decides</span>`}</div>`; })}<h2>Posts</h2><div class="scr"><table class="t res"><thead><tr><th>Post</th><th>Sent</th><th class="r hm">Impressions</th><th class="r hm">Engagement</th><th>Against forecast</th></tr></thead><tbody>${sent.map(function (s) {
    var r = R.filter(function (x) { return x.post === s.post; })[0];
    return H`<tr><td>${postLink(st.posts[s.post])}</td><td class="nw">${when(s.at)}${s.attempts > 1 ? H`<small>${s.attempts} attempts</small>` : ""}</td><td class="r hm">${r ? r.impressions.toLocaleString("en") : ""}</td><td class="r hm">${r ? (r.rate * 100).toFixed(1) + "%" : ""}</td><td>${r ? bullet(r) : H`<span class="muted">Due ${when(s.at + 24)}</span>`}</td></tr>`; })}</tbody></table></div><h2>Good hours</h2><p class="cap">Likely engagement, 80% range. The line is the best hour before any results.</p><div class="hrs">${ORDER.map(hoursCard)}</div></div>`;
}
function bullet(r) { var w = Math.min(100, r.ratio * 50); return H`<span class="bl ${r.ratio < 0.8 ? "low" : ""}"><span class="tk"><i ${new Html('style="width:' + w + '%"')}></i><s></s></span><b>${r.ratio.toFixed(2)}×</b></span>`; }
function hoursCard(c) {
  var ev = S.sim.evidence[c].map(PL.posterior), pk = D.peaks[c], ad = PL.advice(pk, ev), max = 1.6, base = Math.max.apply(null, pk.map(function (p) { return p[2]; }));
  function x(v) { return Math.min(100, v / max * 100).toFixed(1); }
  var rows = pk.map(function (p, i) { return { i: i, lab: peakLabel(c, i), lo: p[2] / base * ev[i].lo, hi: p[2] / base * ev[i].hi, mid: p[2] / base * ev[i].mult, n: ev[i].n }; }).sort(function (a, b) { return b.mid - a.mid; });
  return H`<section><h3>${glyph(c)} ${CH[c]}</h3><ul>${rows.map(function (r) { return H`<li><span class="lb">${r.lab}<small>${n(r.n, "post")}</small></span><span class="iv" role="img" aria-label="${"Likely between " + r.lo.toFixed(2) + " and " + r.hi.toFixed(2) + " times the usual best hour"}"><i ${new Html('style="left:' + x(r.lo) + "%;width:" + (x(r.hi) - x(r.lo)).toFixed(1) + '%"')}></i><b ${new Html('style="left:' + x(r.mid) + '%"')}></b><s ${new Html('style="left:' + x(1) + '%"')}></s></span><em>${r.i === ad.best ? "Best" : r.i === ad.test ? H`<span title="It could beat the best hour, but few posts have tried it">Try it</span>` : ""}</em></li>`; })}</ul></section>`;
}
function summary() {
  var R = S.sim.results, best = R.slice().sort(function (a, b) { return b.ratio - a.ratio; })[0], held = posts(function (p) { return p.comments.some(function (c) { return ["publisher", "brand kit", "claims"].indexOf(c.by) >= 0; }); });
  return ["First-week campaign, " + clock(st.nowAt), S.sim.sent.length + " posts sent, " + R.reduce(function (s, r) { return s + r.impressions; }, 0).toLocaleString("en") + " impressions so far",
    best ? "Best against forecast: " + title(best.post) + " (" + best.ratio.toFixed(2) + "x)" : "", "Still scheduled: " + posts(function (p) { return p.status === "scheduled"; }).length, "Held back: " + (names(held.map(function (p) { return p.angle; })) || "none")].filter(Boolean).join("\n");
}

// ---------- settings ----------
var SUB = [["sending", "Sending"], ["activity", "Activity"], ["team", "Team"], ["connections", "Connections"], ["checks", "Rule tests"]];
var CAN = { "week.queue": "Plan and schedule posts", "brand.edit": "Edit the brand kit", "proposal.decide": "Decide on suggested moves", "sending.resume": "Resume after a pause", "report.send": "Send the weekly report", "channel.reconnect": "Reconnect a channel", "errors.manage": "Retry or drop failed sends", "settings.edit": "Change settings", "read": "See posts and results", "admin.read": "See jobs, logs and the audit trail" };
function settings() {
  var sub = SUB.some(function (s) { return s[0] === S.arg; }) ? S.arg : "sending";
  return H`<div class="page set"><header class="top"><h1>Settings</h1></header><nav class="subs" aria-label="Settings">${SUB.map(function (s) { return H`<a href="#admin/${s[0]}" aria-current="${s[0] === sub ? "page" : "false"}">${s[1]}</a>`; })}</nav><div class="scr">${{ sending: sending, activity: activity, team: team, connections: connections, checks: checks }[sub]()}</div></div>`;
}
function sending() {
  var next = posts(function (p) { return p.status === "scheduled"; }).sort(function (a, b) { return slotOf(a) - slotOf(b); });
  return H`<h2>Next</h2><table class="t"><thead><tr><th>Post</th><th>Goes out</th><th>Request key</th></tr></thead><tbody>${next.length ? next.map(function (p) { var pa = st.paused(p.channel); return H`<tr><td>${postLink(p)}</td><td class="nw">${when(slotOf(p))}${pa ? H`<small class="bad">Paused</small>` : ""}</td><td class="code">${p.id}-v${p.version}</td></tr>`; }) : H`<tr><td colspan="3" class="none">Nothing is scheduled.</td></tr>`}</tbody></table>${role() === "admin" ? requests() : ""}`;
}
function requests() {
  return H`<h2>Requests</h2><table class="t req"><thead><tr><th>Time</th><th>Post</th><th class="hm">Request key</th><th class="r">Attempt</th><th>Answer</th></tr></thead><tbody>${st.outbox.slice().reverse().map(function (o) { return H`<tr><td class="nw">${clock(o.at)}</td><td>${postLink(st.posts[o.post])}</td><td class="code hm">${o.idempotency_key}</td><td class="r">${o.attempt}</td><td>${o.status === "sent" ? "Sent" : H`<span class="bad">${o.status === "error 429" ? "Rate limited, tried again" : o.status}</span>`}</td></tr>`; })}</tbody></table>`;
}
function logText(l) { var x = l.word || l.note || l.why || (l.was ? l.was + (l.now ? " to " + l.now : "") : "") || (l.day ? l.day + ", " + hh(l.hour) : "") || (l.posts ? names(l.posts.map(title)) : "") || (l.channels ? names(l.channels.map(function (c) { return CH[c]; })) : ""); return x; }
function activity() {
  if (role() !== "admin") return H`<p class="none">Only Omar can see the audit trail.</p>`;
  return H`<div class="row"><p class="small">${D.verify.ok ? "The audit chain is intact." : "The audit chain is broken."}</p><button type="button" class="b" data-act="csv">Download CSV</button></div><table class="t log"><thead><tr><th>Time</th><th>Who</th><th>What</th><th>Post</th><th>Detail</th></tr></thead><tbody>${st.log.slice().reverse().slice(0, 120).map(function (l) { return H`<tr><td class="nw">${l.at === null ? "" : when(l.at)}</td><td>${first(l.who)}</td><td>${l.what.charAt(0).toUpperCase() + l.what.slice(1)}</td><td>${l.post && st.posts[l.post] ? H`<a href="#post/${l.post}">${title(l.post)}</a>` : ""}</td><td>${logText(l)}</td></tr>`; })}</tbody></table>`;
}
function team() {
  var m = D.roles;
  return H`<table class="t"><thead><tr><th></th>${m.roles.map(function (r) { return H`<th class="c">${r}<small>${names(Object.keys(D.people).filter(function (u) { return D.people[u].role === r; }).map(first))}</small></th>`; })}</tr></thead><tbody>${Object.keys(m.actions).map(function (a) { return H`<tr><th scope="row">${CAN[a] || a}</th>${m.actions[a].map(function (y) { return H`<td class="c">${y ? H`<span class="ok">Yes</span>` : H`<span class="muted">No</span>`}</td>`; })}</tr>`; })}</tbody></table>`;
}
function connections() { return H`<table class="t"><thead><tr><th>Service</th><th>Mode</th><th>Needs</th></tr></thead><tbody>${D.integrations.map(function (i) { return H`<tr><td><b>${i.name}</b></td><td>${i.mode === "mock" ? "Simulated" : "Live"}</td><td class="code">${i.env.join(", ")}</td></tr>`; })}</tbody></table>`; }
function checks() {
  var E = D.evals;
  return H`<table class="t"><thead><tr><th>Rule</th><th class="r">Result</th></tr></thead><tbody>${Object.keys(E.guardrails).map(function (g) { return H`<tr><td>${g}</td><td class="r">${E.guardrails[g] ? H`<span class="ok">Holds</span>` : H`<span class="bad">Broken</span>`}</td></tr>`; })}</tbody></table><h2>Planted problems</h2><table class="t"><thead><tr><th>Draft</th><th>Planted</th><th>Found</th></tr></thead><tbody>${E.posts.map(function (r) { var f = function (l) { return l.length ? l.map(function (k) { return RULE[k]; }).join(", ") : H`<span class="muted">None</span>`; }; return H`<tr><td>${r.post.replace("suggest:", "Suggestion ")}</td><td>${f(r.planted)}</td><td class="${r.pass ? "" : "bad"}">${f(r.found)}</td></tr>`; })}</tbody></table>`;
}
