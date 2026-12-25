// The board: how the campaign is doing, what to do next, and every post as its channel will show it.
var STAGES = [["Drafts", ["draft", "changes_requested"]], ["In review", ["in_review"]], ["Approved", ["approved", "scheduled"]], ["Sent", ["published", "failed"]]];

function stats() {
  var R = S.sim.results, sum = function (f) { return R.reduce(function (s, r) { return s + f(r); }, 0); };
  var o = { sent: S.sim.sent.length, ahead: posts(function (p) { return p.status === "scheduled"; }).length, seen: sum(function (r) { return r.impressions; }), got: sum(function (r) { return r.engagements; }), want: sum(function (r) { return r.forecast * r.impressions; }) };
  o.ratio = o.want ? o.got / o.want : null;
  return o;
}
function against(x) { return x === null ? "" : badge(x >= 0.95 ? "good" : "warn", (x >= 1 ? "+" : "−") + Math.abs(Math.round((x - 1) * 100)) + "%", x >= 1 ? "up" : "down"); }

// ---------- the audience of one channel, hour by hour, with the posts that ride on it ----------
function freeHour(c) { // the best hour a new post on this channel could still take
  var prob = st.problem([]), taken = prob.posts.map(function (q) { return [q.id, q.channel, q.slot]; }), p = { id: "", channel: c, points: [], gates: [] }, best = null;
  for (var a = Math.max(0, Math.floor(st.nowAt)); a < DAYS * 24; a++) if (!PL.whyNot(prob, p, a, taken).length && (best === null || prob.scores[c][a] > prob.scores[c][best])) best = a;
  return best;
}
function curve(v) { // monotone through every hour, so the line never overshoots what the model says
  var n = v.length, m = [], d = [], i, s = "";
  for (i = 0; i < n - 1; i++) d.push(v[i + 1] - v[i]);
  for (i = 0; i < n; i++) m.push(i === 0 ? d[0] : i === n - 1 ? d[n - 2] : d[i - 1] * d[i] <= 0 ? 0 : 2 * d[i - 1] * d[i] / (d[i - 1] + d[i]));
  for (i = 0; i < n - 1; i++) s += "C" + [i + 1 / 3, v[i] + m[i] / 3, i + 2 / 3, v[i + 1] - m[i + 1] / 3, i + 1, v[i + 1]].map(function (x) { return +x.toFixed(2); }).join(" ");
  return "M0 " + v[0] + s;
}
function audience() {
  var c = S.aud, best = freeHour(c), now = st.nowAt, today = Math.floor(now / 24), last = H1 - 1 - H0;
  var days = D.week.days.map(function (name, d) {
    var off = D.week.blackout[String(d)], v = [], x = function (a) { return (a - d * 24 - H0) / last * 100; };
    for (var h = H0; h < H1; h++) v.push(100 - share(c, d * 24 + h) * 0.86);
    var line = curve(v), past = d < today, w = name.split(" ");
    var pins = posts(function (p) { return p.channel === c && slotOf(p) !== null && Math.floor(slotOf(p) / 24) === d; }).map(function (p) {
      var a = slotOf(p); return H`<a class="pin ${p.status === "published" ? "sent" : ""}" href="#post/${p.id}" ${new Html('style="left:' + x(a).toFixed(1) + "%;top:" + v[a % 24 - H0] + '%"')} aria-label="${p.angle + ", " + when(a)}">${glyph(c)}</a>`; });
    return H`<div class="ad ${off ? "off" : ""} ${past ? "past" : ""} ${d === today ? "today" : ""}" data-aud="${d}"><div class="plot">${off ? H`<span>${off.split(":")[0]}</span>` : H`<svg viewBox="0 0 ${last} 100" preserveAspectRatio="none" aria-hidden="true"><path class="fill" fill="url(#aud)" d="${line + "V100H0Z"}"/><path class="line" d="${line}"/></svg>${pins}`}${d === today && x(now) >= 0 && x(now) <= 100 ? new Html('<i class="nowl" style="left:' + x(now).toFixed(1) + '%"></i>') : ""}</div><b>${w[0]} <span>${w[1]}</span></b></div>`;
  });
  return H`<section class="card aud"><div class="card-head"><div><p class="muted">Best free hour</p><p class="big">${best === null ? "None left" : when(best)}${best === null ? "" : badge("accent", share(c, best) + "% of peak")}</p></div><div class="seg end" role="group" aria-label="Channel">${ORDER.map(function (k) { return H`<button type="button" data-audch="${k}" aria-pressed="${k === c ? "true" : "false"}">${CH[k]}</button>`; })}</div></div><svg class="defs" aria-hidden="true"><defs><linearGradient id="aud" x2="0" y2="1"><stop stop-color="var(--a1)" stop-opacity=".34"/><stop offset="1" stop-color="var(--a2)" stop-opacity=".03"/></linearGradient></defs></svg><div class="chart" role="group" aria-label="${CH[c]} audience by hour">${days}<span class="tip" hidden></span></div></section>`;
}
function audienceTip(e) { // hover values
  var box = $(".aud .chart"), tip = box && $(".tip", box), d = e.target.closest && e.target.closest(".ad:not(.off)");
  if (!tip) return;
  if (!d) { tip.hidden = true; return; }
  var plot = $(".plot", d).getBoundingClientRect(), all = box.getBoundingClientRect(), i = Math.max(0, Math.min(ROWS - 1, Math.round((e.clientX - plot.left) / plot.width * (ROWS - 1)))), a = +d.dataset.aud * 24 + H0 + i, s = share(S.aud, a);
  tip.hidden = false; tip.textContent = when(a) + "  " + s + "%";
  tip.style.left = Math.max(48, Math.min(all.width - 48, plot.left - all.left + i / (ROWS - 1) * plot.width)) + "px";
  tip.style.top = plot.top - all.top + (100 - s * 0.86) / 100 * plot.height + "px";
}

// ---------- one thing to do next ----------
function hero() {
  var mine = waiting(S.as), r = role(), ready = posts(function (p) { return p.status === "approved"; }), next = posts(function (p) { return p.status === "scheduled" && !st.paused(p.channel); }).sort(function (a, b) { return slotOf(a) - slotOf(b); })[0], tag, head, sub, go, coins = [];
  if ((r === "brand" || r === "legal") && mine.length) { tag = "Waiting for you"; head = mine[0].angle; sub = CH[mine[0].channel] + ", from " + first(mine[0].author); go = H`<a class="b" href="#queue/${mine[0].id}">Review${icon("arrow")}</a>`; coins = mine; }
  else if (canPlan() && ready.length) { tag = "Ready for a slot"; head = n(ready.length, "approved post"); sub = names(ready.slice(0, 3).map(function (p) { return p.angle; })); go = H`<button type="button" class="b" data-act="plan">Plan week${icon("arrow")}</button>`; coins = ready; }
  else if (r === "writer" && mine.length) { tag = "For you to finish"; head = mine[0].angle; sub = blocks(mine[0]).length ? n(blocks(mine[0]).length, "problem") + " to fix" : "Ready for review"; go = H`<a class="b" href="#post/${mine[0].id}">Open${icon("arrow")}</a>`; coins = mine; }
  else if (next) { tag = "Next send"; head = next.angle; sub = CH[next.channel]; go = H`<a class="b" href="#post/${next.id}">Open${icon("arrow")}</a>`; coins = [next]; }
  else { tag = "Week done"; head = "Every post is out"; sub = ""; go = H`<a class="b" href="#results">See results${icon("arrow")}</a>`; }
  return H`<section class="card hero"><div class="ht"><span class="badge">${tag}</span><span class="coins">${coins.slice(0, 4).map(function (p) { return glyph(p.channel); })}</span></div><h2>${head}</h2><p>${sub}</p>${go}${next && tag !== "Next send" ? H`<a class="hn" href="#post/${next.id}">${icon("send")}<span>${next.angle}</span><b>${when(slotOf(next))}</b></a>` : ""}</section>`;
}

// ---------- posts ----------
function mini(p, v) {
  var text = clean(p.text), pic = p.image || D.brand.channels[p.channel].image;
  if (p.channel === "instagram") return H`<span class="shot ${p.image ? "" : "miss"}">${picture(p)}</span><span class="mt two2"><b>fieldnote</b> ${text}</span>`;
  return H`<span class="by">${logoF()}<b>Fieldnote</b>${v.thread && v.thread.length > 1 ? H`<small class="end nw">Thread of ${v.thread.length}</small>` : p.channel === "x" ? H`<small>@fieldnote</small>` : ""}</span><span class="mt">${text}</span>${pic ? H`<span class="shot">${picture(p)}</span>` : ""}`;
}
function logoF() { return new Html('<span class="logo-f" aria-hidden="true">F</span>'); }
function picture(p) { return p.image ? ART(p.image) || H`<span class="noart">${p.image}</span>` : H`<span class="noart">${icon("image")}No image</span>`; }
function boardCard(v) {
  var p = st.posts[v.id], bad = blocks(v).length, a = slotOf(p), res = S.sim.results.filter(function (r) { return r.post === p.id; })[0], need = v.requires.filter(function (r) { return !p.approvals[r]; }), foot;
  if (p.status === "published") foot = [H`<span class="tm">${when(sentAt(p))}</span>`, res ? badge(res.ratio < 0.8 ? "warn" : "good", res.ratio.toFixed(2) + "× forecast") : badge("", "Result " + when(sentAt(p) + 24))];
  else if (p.status === "in_review") foot = [H`<span class="who2">${v.requires.map(function (r) { return H`<span class="${p.approvals[r] ? "yes" : ""}">${av(reviewer(r))}</span>`; })}</span>`, badge("warn", names(need.map(function (r) { return ROLE[r]; })))];
  else if (p.status === "approved") foot = [badge("", "No slot")];
  else if (p.status === "scheduled") foot = [H`<span class="tm">${when(a)}</span>`, st.paused(p.channel) ? badge("bad", "Paused", "pause") : badge("accent", "Scheduled")];
  else foot = [p.status === "changes_requested" ? badge("bad", "Changes requested") : bad ? badge("bad", n(bad, "problem")) : badge("good", "Ready for review")];
  return H`<li data-find="${(p.angle + " " + p.text).toLowerCase()}"><a class="pc" href="#post/${p.id}"><span class="pt">${glyph(p.channel)}<b>${p.angle}</b>${p.priority ? icon("star") : ""}</span><span class="pm ${p.channel}">${mini(p, v)}</span><span class="pf">${foot}</span></a></li>`;
}
function reviewer(r) { return Object.keys(D.users).filter(function (k) { return D.users[k].role === r; })[0]; }
function sentAt(p) { var s = S.sim.sent.filter(function (x) { return x.post === p.id; })[0]; return s ? s.at : slotOf(p); }
function board() {
  var q = stats(), arts = st.stories(), all = views(function (v) { return (!S.only || v.channel === S.only) && (!S.story || BR.of(v) === S.story); });
  return H`<header class="head"><div class="grow"><h1>Campaign week</h1><p>30 November to 6 December</p></div>${undoButton()}${role() === "writer" ? H`<button type="button" class="b new" data-act="article" aria-label="New article">${icon("article")}<span class="tx2">New article</span></button><button type="button" class="b hot new" data-act="new" aria-label="New post">${icon("plus")}<span class="tx2">New post</span></button>` : ""}</header>${pausedStrip()}
<div class="row1"><div class="perf">${audience()}<div class="tiles"><div class="card tile"><p>Sent</p><b>${q.sent}</b>${badge("", q.ahead + " to go")}</div><div class="card tile"><p>Impressions</p><b>${q.seen.toLocaleString("en")}</b></div><div class="card tile"><p>Engagements</p><b>${q.got.toLocaleString("en")}</b>${against(q.ratio)}</div></div></div>${hero()}</div>
<section class="brd" aria-label="Posts"><div class="bar1">${chip("board", "Posts")}<div class="seg" role="group" aria-label="Channel">${[["", "All"]].concat(ORDER.map(function (c) { return [c, CH[c]]; })).map(function (x) { return H`<button type="button" data-only="${x[0]}" aria-pressed="${(S.only || "") === x[0] ? "true" : "false"}">${x[1]}</button>`; })}</div>${arts.length > 1 ? H`<select class="pickart" data-story aria-label="Article"><option value="">All articles</option>${arts.map(function (s) { return H`<option value="${s.id}" ${S.story === s.id ? new Html("selected") : ""}>${s.source.title}</option>`; })}</select>` : ""}<div class="search end">${icon("search")}<input id="find" type="search" placeholder="Search" aria-label="Search posts" value="${S.find || ""}" autocomplete="off"></div></div><div class="lanes">${STAGES.map(function (s) {
    var list = all.filter(function (v) { return s[1].indexOf(v.status) >= 0; }).sort(function (a, b) { var x = slotOf(a), y = slotOf(b); return s[0] === "Sent" ? y - x : (x === null ? -1 : x) - (y === null ? -1 : y) || (a.id < b.id ? -1 : 1); });
    return H`<section class="lane"><h3>${s[0]} <em>${list.length}</em></h3>${list.length ? H`<ul>${list.map(boardCard)}</ul>` : H`<p class="none">Nothing here</p>`}</section>`; })}</div></section>`;
}
function filterBoard() {
  var q = (S.find || "").trim().toLowerCase();
  $$(".lane").forEach(function (l) { var k = 0; $$("li", l).forEach(function (li) { li.hidden = q && li.dataset.find.indexOf(q) < 0; if (!li.hidden) k++; }); $("h3 em", l).textContent = k; });
}
function undoButton() { return H`<button type="button" class="b icon" data-act="undo" aria-label="Undo" title="Undo" ${S.undo.length ? "" : new Html("disabled")}>${icon("undo")}</button>`; }
