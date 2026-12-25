// The week: tray, grid, moving posts, plans, pause.
var H0 = D.week.window[0], H1 = D.week.window[1], ROWS = H1 - H0, DAYS = D.week.days.length;
function narrow() { return window.matchMedia("(max-width: 760px)").matches; }
function share(c, a) { var sc = st.scores()[c], best = 0; for (var i = 0; i < sc.length; i++) if (i % 24 >= H0 && i % 24 < H1) best = Math.max(best, sc[i]); return Math.floor((sc[a] * 200 + best) / (2 * best)); }
function canPlan() { return role() === "writer" || role() === "brand"; }

function trayRow(p) {
  var v = st.look(p), bad = v.issues.filter(function (i) { return i.severity === "block"; }).length, drag = canPlan() && (p.status === "approved" || p.status === "in_review");
  var need = v.requires.filter(function (r) { return !p.approvals[r]; }).map(function (r) { return ROLE[r]; });
  var meta = p.status === "in_review" ? "Waiting for " + names(need) : p.status === "changes_requested" ? "Changes requested" : p.status === "draft" ? (bad ? n(bad, "problem") : "Ready for review") : clean(p.text);
  return H`<li><a class="tr ${drag ? "drag" : ""}" href="#post/${p.id}" data-id="${p.id}" draggable="${drag ? "true" : "false"}">${glyph(p.channel)}<span class="tx"><b>${p.angle}</b><small class="${bad || p.status === "changes_requested" ? "bad" : ""}">${meta}</small></span></a>${
    drag ? H`<button type="button" class="b sm" data-place="${p.id}" aria-label="${(p.hold ? "Move " : "Place ") + p.angle}">${p.status === "in_review" ? "Hold" : "Place"}</button>` : ""}</li>`;
}
function tray() {
  var show = function (p) { return !S.off[p.channel]; };
  var groups = [["Approved", posts(function (p) { return p.status === "approved" && show(p); })], ["In review", posts(function (p) { return p.status === "in_review" && !p.hold && show(p); })], ["Drafts", posts(function (p) { return (p.status === "draft" || p.status === "changes_requested") && show(p); })]];
  return H`<aside class="card tray" aria-label="Posts without a slot">${
    groups.map(function (g) { return H`<section><h3>${g[0]} <em>${g[1].length}</em></h3>${g[1].length ? H`<ul>${g[1].map(trayRow)}</ul>` : H`<p class="none">None</p>`}</section>`; })}</aside>`;
}

// events of one day, split into lanes when two share an hour
function lanes(evs) {
  var byHour = {};
  evs.forEach(function (e) { (byHour[e.a] = byHour[e.a] || []).push(e); });
  Object.keys(byHour).forEach(function (k) { byHour[k].forEach(function (e, i) { e.lane = i; e.of = byHour[k].length; }); });
  return evs;
}
function events() {
  var out = [], moves = {};
  if (S.plan) S.plan.result.moves.forEach(function (m) { if (S.plan.skip.indexOf(m.id) < 0) moves[m.id] = m; });
  posts(function (p) { return (p.slot || p.hold) && !S.off[p.channel]; }).forEach(function (p) {
    var a = slotOf(p), m = moves[p.id], gone = m && m.to !== a;
    out.push({ p: p, a: a, kind: p.status === "published" ? "done" : p.hold ? "hold" : "sched", gone: gone });
  });
  Object.keys(moves).forEach(function (id) { var m = moves[id], p = st.posts[id]; if (m.to !== null && m.to >= 0 && m.to < DAYS * 24 && m.to !== slotOf(p) && !S.off[p.channel]) out.push({ p: p, a: m.to, kind: m.ok ? "ghost" : "clash", why: m.why }); });
  if (S.move) out.push({ p: st.posts[S.move.id], a: S.move.a, kind: S.move.bad.length ? "clash" : "ghost", why: S.move.bad[0] });
  return out;
}
function eventHtml(e) {
  var p = e.p, a = e.a, h = a % 24, res = S.sim.results.filter(function (r) { return r.post === p.id; })[0], late = e.kind === "sched" && a <= st.nowAt;
  var top = (h - H0) / ROWS * 100, state = e.kind === "done" ? (res ? res.ratio.toFixed(2) + "× forecast" : "Sent") : e.kind === "hold" ? "Held" : e.kind === "ghost" ? "New" : e.kind === "clash" ? named(e.why) : late ? "Waiting" : "";
  var style = new Html('style="top:' + top.toFixed(3) + "%;height:" + (100 / ROWS).toFixed(3) + "%;left:" + (e.lane / e.of * 100) + "%;width:" + (100 / e.of) + '%"');
  var fixed = e.kind === "ghost" || e.kind === "clash", drag = canPlan() && (e.kind === "sched" || e.kind === "hold") && !S.plan;
  return H`<div role="button" class="ev ${p.channel} k-${e.kind} ${e.gone ? "gone" : ""} ${S.sel.indexOf(p.id) >= 0 ? "sel" : ""} ${st.paused(p.channel) && e.kind !== "done" ? "held" : ""}" ${style} data-ev="${p.id}" ${fixed ? new Html('tabindex="-1" data-ghost') : new Html('tabindex="0"')} draggable="${drag ? "true" : "false"}" aria-label="${CH[p.channel] + ", " + p.angle + ", " + when(a) + (state ? ", " + state : ", " + STATUS[p.status])}"><span class="in"><span class="l1">${glyph(p.channel, "xs")}<b>${hh(h)}</b>${p.priority ? icon("star") : ""}</span><span class="l2">${p.angle}</span>${state ? H`<span class="l3">${state}</span>` : ""}</span></div>`;
}
function grid() {
  var days = narrow() ? [S.day] : D.week.days.map(function (_, i) { return i; }), evs = events(), today = Math.floor(st.nowAt / 24), nowH = st.nowAt - today * 24;
  var head = D.week.days.map(function (d, i) {
    var w = d.split(" ");
    return narrow() ? H`<button type="button" class="dh ${i === today ? "today" : ""} ${i === S.day ? "on" : ""}" data-day="${i}" aria-pressed="${i === S.day ? "true" : "false"}"><small>${w[0]}</small><b>${w[1]}</b><i>${new Html(evs.filter(function (e) { return Math.floor(e.a / 24) === i; }).slice(0, 4).map(function (e) { return '<em class="' + e.p.channel + '"></em>'; }).join(""))}</i></button>`
      : H`<div class="dh ${i === today ? "today" : ""}"><small>${w[0]}</small><b>${w[1]}</b></div>`;
  });
  var cols = days.map(function (d) {
    var off = D.week.blackout[String(d)], cells = [];
    for (var h = H0; h < H1; h++) { var a = d * 24 + h; cells.push(H`<div role="button" class="cell ${a <= st.nowAt ? "past" : ""}" data-a="${a}" tabindex="${a === (S.cell === undefined ? days[0] * 24 + H0 : S.cell) ? 0 : -1}" aria-label="${dayName(a) + " " + hh(h)}"></div>`); }
    return H`<div class="col ${off ? "off" : ""} ${d === today ? "today" : ""}">${cells}${off ? H`<span class="offn">${off.split(":")[0]}</span>` : ""}${lanes(evs.filter(function (e) { return Math.floor(e.a / 24) === d; })).map(eventHtml)}${
      d === today && nowH >= H0 && nowH <= H1 ? new Html('<span class="now" style="top:' + ((nowH - H0) / ROWS * 100).toFixed(2) + '%"></span>') : ""}</div>`;
  });
  var hours = []; for (var h = H0; h < H1; h++) hours.push(H`<span>${hh(h)}</span>`);
  return H`<div class="card wk ${narrow() ? "one" : ""}"><div class="heads">${narrow() ? "" : H`<div class="tz" title="${D.week.tz}">CET</div>`}${head}</div><div class="body"><div class="hours" aria-hidden="true">${hours}</div>${cols}</div></div>`;
}

function pausedStrip() {
  var open = st.pauses.filter(function (p) { return !p.ended; });
  return open.map(function (p) {
    var held = posts(function (x) { return x.status === "scheduled" && p.channels.indexOf(x.channel) >= 0 && PL.ab(x.slot) <= st.nowAt; }).length;
    return H`<div class="card note" role="status"><span class="tileic warn">${icon("pause")}</span><span class="grow"><b>Sending is paused on ${names(p.channels.map(function (c) { return CH[c]; }))}</b><small>${sentence(p.why)} ${first(p.by)}, ${when(p.since)}.${held ? " " + n(held, "post is", "posts are") + " waiting." : ""}</small></span>${
      role() === "brand" || role() === "admin" ? H`<button type="button" class="b hot" data-act="resume" data-id="${p.id}">Resume</button>` : H`<span class="muted">Sam or Omar can resume</span>`}</div>`;
  });
}
function calendar() {
  var head = H`<header class="head"><div class="grow"><h1>Calendar</h1><p>30 November to 6 December</p></div>${undoButton()}<button type="button" class="b icon" data-act="ics" aria-label="Download as .ics" title="Download as .ics">${icon("download")}</button><button type="button" class="b" data-act="pause">${icon("pause")}Pause</button>${
    canPlan() ? H`<button type="button" class="b hot" data-act="plan">${icon("wand")}Plan week</button>` : ""}</header>`;
  var bar1 = H`<div class="bar1"><div class="legend" role="group" aria-label="Channels shown">${ORDER.map(function (c) { return H`<button type="button" class="lg ${c}" data-ch="${c}" aria-pressed="${S.off[c] ? "false" : "true"}">${glyph(c, "xs")}${CH[c]}</button>`; })}</div></div>`;
  var sel = S.sel.filter(function (i) { return st.posts[i] && slotOf(st.posts[i]) !== null && st.posts[i].status !== "published"; });
  S.sel = sel;
  var bar = sel.length && !S.plan && canPlan() ? H`<div class="selbar" role="toolbar" aria-label="Selected posts"><b>${n(sel.length, "post")}</b>${[["−1 day", -24], ["+1 day", 24], ["−1 hour", -1], ["+1 hour", 1]].map(function (b) { return H`<button type="button" class="b" data-shift="${b[1]}">${b[0]}</button>`; })}<button type="button" class="b" data-act="takeoff">Take off</button><button type="button" class="b icon" data-act="clearsel" aria-label="Clear selection">${icon("close")}</button></div>` : "";
  return H`${head}${pausedStrip()}${bar1}<div class="cal ${S.plan ? "planning" : ""}">${S.plan ? planPanel() : tray()}<section class="week" aria-label="Campaign week">${grid()}${bar}</section></div>`;
}

// ---------- plans ----------
function openPlan(kind, opts) {
  S.plan = { kind: kind, opts: opts || {}, skip: [], result: null };
  S.sel = []; S.move = null; closePop();
  if (!replan()) { S.plan = null; }
  render();
}
function replan() {
  var o = S.plan.opts;
  try { S.plan.result = st.makePlan(S.plan.kind === "resume" && role() === "admin" ? "sam" : S.as, S.plan.kind, o); } catch (e) { if (!(e instanceof Denied)) throw e; toast(sentence(e.message), false, true); return false; }
  return true;
}
function opt(name, value, list) { return H`<select data-opt="${name}">${list.map(function (x) { return H`<option value="${x[0]}" ${String(x[0]) === String(value) ? new Html("selected") : ""}>${x[1]}</option>`; })}</select>`; }
function planPanel() {
  var P = S.plan, o = P.opts, r = P.result, moves = r.moves.filter(function (m) { return P.kind !== "plan" || m.to !== m.from || m.to === null; }), stay = r.moves.length - moves.length;
  var go = moves.filter(function (m) { return m.ok && P.skip.indexOf(m.id) < 0; }), bad = moves.filter(function (m) { return !m.ok; });
  var names3 = { plan: "Plan week", shift: "Move " + n(r.moves.length, "post"), resume: "Resume sending" };
  var rules = o.rules || {};
  var form = P.kind === "plan" ? H`<div class="opts">${check("rearrange", o.rearrange, "Rearrange scheduled posts")}${check("in_review", o.in_review, "Hold slots for posts in review")}<div class="two"><label>Per channel a day ${opt("max_per_day", rules.max_per_day || D.week.max_per_day, [[1, "1"], [2, "2"], [3, "3"]])}</label><label>Hours apart ${opt("min_gap_hours", rules.min_gap_hours || D.week.min_gap_hours, [[2, "2"], [4, "4"], [6, "6"], [8, "8"]])}</label></div></div>`
    : P.kind === "resume" ? H`<div class="opts"><label>Start again ${opt("start", o.start || "", [["", "Now"]].concat([24, 48, 72, 96].map(function (k) { var a = (Math.floor(st.nowAt / 24)) * 24 + k + H0; return [a, a < DAYS * 24 ? when(a) : null]; }).filter(function (x) { return x[1]; })))}</label></div>`
      : H`<div class="opts"><div class="nudge">${[["−1 day", -24], ["+1 day", 24], ["−1 hour", -1], ["+1 hour", 1]].map(function (b) { return H`<button type="button" class="b sm" data-shift="${b[1]}">${b[0]}</button>`; })}</div>${check("snap", o.snap, "Use the nearest free slot")}</div>`;
  return H`<aside class="card tray plan" aria-label="${names3[P.kind]}"><div class="th"><h2 tabindex="-1" id="plan-h">${names3[P.kind]}</h2><button type="button" class="b icon sm" data-act="closeplan" aria-label="Close">${icon("close")}</button></div>${form}${
    moves.length ? H`<ul class="moves">${moves.map(function (m) { var p = st.posts[m.id], off = P.skip.indexOf(m.id) >= 0; return H`<li class="${off ? "skip" : ""} ${m.ok ? "" : "no"}"><label><input type="checkbox" data-move="${m.id}" ${off || !m.ok ? "" : new Html("checked")} ${m.ok ? "" : new Html("disabled")}><span>${glyph(p.channel)}<b>${p.angle}</b><span class="mv">${m.from !== null ? H`<s>${when(m.from)}</s> ` : ""}${m.to === null ? "No slot" : m.to >= 0 && m.to < DAYS * 24 ? when(m.to) : "Outside the week"}${m.share !== null && m.share !== undefined ? H`<em title="Of the best hour's forecast">${m.share}%</em>` : ""}</span><small>${P.kind === "shift" && m.ok && m.why ? "Nearest free slot. " : ""}${sentence(m.why || (p.status === "in_review" ? "Held until approved" : "Fits"))}</small></span></label></li>`; })}</ul>`
      : H`<p class="none">${P.kind === "resume" ? "Nothing was held back." : "Nothing to move."}</p>`}${stay ? H`<p class="none">${n(stay, "post stays", "posts stay")} in place</p>` : ""}<div class="foot">${bad.length && P.kind === "shift" ? H`<p class="bad">${n(bad.length, "post doesn't", "posts don't")} fit.</p>` : ""}${r.optimal !== null ? H`<p class="proof">${badge(r.optimal ? "good" : "", r.optimal ? "Best possible plan" : "Best plan found in time", r.optimal ? "check" : "clock")}</p>` : ""}<button type="button" class="b hot wide" data-act="applyplan" ${go.length || P.kind === "resume" ? "" : new Html("disabled")}>${P.kind === "resume" ? "Resume sending" : "Apply " + n(go.length, "move")}</button></div></aside>`;
}
function applyPlan() {
  var P = S.plan, ids = P.result.moves.filter(function (m) { return m.ok && P.skip.indexOf(m.id) < 0; }).map(function (m) { return m.id; });
  var done = act(P.kind === "resume" ? "Sending resumed" : function (r) { return n(r.moved.length, "post") + " moved"; }, function () {
    var r = { moved: [] };
    if (P.kind === "resume") {
      if (role() === "brand") r = st.applyPlan(S.as, P.result, ids);
      st.displaced(null, P.opts.channels).forEach(function (i) { st.posts[i].slot = null; st.posts[i].status = "approved"; });
      st.resume(S.as, P.pause);
      return r;
    }
    return st.applyPlan(S.as, P.result, ids);
  });
  if (done) { S.plan = null; render(); }
}

// ---------- one post: popover, drag, keyboard ----------
function closePop() { var el = $("#pop"); if (el.hidden) return; el.hidden = true; el.innerHTML = ""; if (closePop.back && document.contains(closePop.back)) closePop.back.focus(); closePop.back = null; }
function openPop(html, near, label) {
  var el = $("#pop"), r = near.getBoundingClientRect();
  closePop.back = near; $("#toast").className = "";
  el.innerHTML = html.s; el.hidden = false; el.setAttribute("role", "dialog"); el.setAttribute("aria-label", label);
  var w = el.offsetWidth, h = el.offsetHeight, x = r.right + 8, y = Math.min(r.top, window.innerHeight - h - 12);
  if (x + w > window.innerWidth - 12) x = r.left - w - 8;
  if (x < 12) { x = Math.max(12, Math.min(r.left, window.innerWidth - w - 12)); y = r.bottom + 8 + h < window.innerHeight ? r.bottom + 8 : Math.max(12, r.top - h - 8); }
  el.style.left = x + "px"; el.style.top = Math.max(12, y) + "px";
  var f = $("[data-focus],button,a,input,textarea,select", el); if (f) f.focus();
}
function eventPop(pid, near) {
  var p = st.posts[pid], a = slotOf(p), can = canPlan() && p.status !== "published", s = share(p.channel, a), res = S.sim.results.filter(function (r) { return r.post === pid; })[0];
  openPop(H`<div class="ph">${glyph(p.channel)}<b>${p.angle}</b><button type="button" class="b icon sm" data-act="closepop" aria-label="Close">${icon("close")}</button></div><dl><dt>${p.status === "published" ? "Sent" : p.hold ? "Held" : "Goes out"}</dt><dd>${dayName(a)}, ${hh(a % 24)}</dd>${
    res ? H`<dt>Result</dt><dd>${res.ratio.toFixed(2)}× forecast, ${res.impressions.toLocaleString("en")} impressions</dd>` : p.status === "published" ? H`<dt>Result</dt><dd>Due ${when(a + 24)}</dd>` : H`<dt>Forecast</dt><dd>${s}% of the best hour</dd>`}</dl><p class="ex">${clean(p.text).length > 170 ? clean(p.text).slice(0, 170).replace(/\s+\S*$/, "") + "…" : clean(p.text)}</p><div class="pa"><a class="b" href="#post/${pid}" data-focus>Open</a>${
    can ? H`<button type="button" class="b" data-act="startmove" data-id="${pid}">Move</button><button type="button" class="b" data-act="off" data-id="${pid}">Take off</button><button type="button" class="b icon ${p.priority ? "on" : ""}" data-act="star" data-id="${pid}" aria-pressed="${p.priority ? "true" : "false"}" aria-label="Priority" title="Priority">${icon("star")}</button>` : ""}</div>`, near, p.angle);
}
function cellPop(a, near) {
  var c = posts(function (p) { return p.status === "approved" || (p.status === "in_review" && !p.hold); }).map(function (p) { return { p: p, bad: st.slotProblems(p.id, Math.floor(a / 24), a % 24), s: share(p.channel, a) }; }).sort(function (x, y) { return x.bad.length - y.bad.length || y.s - x.s; });
  var past = a <= st.nowAt;
  openPop(H`<div class="ph"><b>${dayName(a)}, ${hh(a % 24)}</b><button type="button" class="b icon sm" data-act="closepop" aria-label="Close">${icon("close")}</button></div>${
    past ? H`<p class="none">This hour has passed.</p>` : !canPlan() ? H`<p class="none">Nora and Sam schedule posts.</p>` : c.length ? H`<ul class="opts2">${c.map(function (x) { return H`<li><button type="button" data-put="${x.p.id}" data-a="${a}" ${x.bad.length ? new Html("disabled") : ""}>${glyph(x.p.channel)}<span><b>${x.p.angle}</b><small>${x.bad.length ? sentence(x.bad[0]) : (x.p.status === "in_review" ? "Hold until approved" : "Approved")}</small></span>${x.bad.length ? "" : H`<em>${x.s}%</em>`}</button></li>`; })}</ul>` : H`<p class="none">No approved posts are waiting.</p>`}`, near, "Schedule at " + when(a));
}
function placePop(pid, near) {
  var p = st.posts[pid], best = st.bestSlots(pid, 5);
  openPop(H`<div class="ph">${glyph(p.channel)}<b>${p.angle}</b><button type="button" class="b icon sm" data-act="closepop" aria-label="Close">${icon("close")}</button></div>${best.length ? H`<ul class="opts2">${best.map(function (b) { var a = b.day * 24 + b.hour; return H`<li><button type="button" data-put="${pid}" data-a="${a}"><span><b>${dayName(a)}, ${hh(b.hour)}</b></span><em>${share(p.channel, a)}%</em></button></li>`; })}</ul>` : H`<p class="none">No free slot is left this week.</p>`}<div class="pa"><button type="button" class="b" data-act="startmove" data-id="${pid}">Pick on the calendar</button></div>`, near, "Slots for " + p.angle);
}
function putAt(pid, a) {
  var p = st.posts[pid], d = Math.floor(a / 24);
  closePop();
  act((p.status === "in_review" ? "Held for " : "Scheduled for ") + dayName(a) + ", " + hh(a % 24), function () { return p.status === "in_review" ? st.holdSlot(pid, S.as, d, a % 24) : st.schedule(pid, S.as, d, a % 24); });
}
function startMove(pid) {
  var p = st.posts[pid], b = st.bestSlots(pid, 1)[0], a = slotOf(p);
  if (a === null || a <= st.nowAt) a = b ? b.day * 24 + b.hour : Math.min(DAYS * 24 - 1, Math.ceil(st.nowAt));
  closePop(); S.move = { id: pid, a: a, map: st.slotMap(pid) }; stepMove(0);
}
function stepMove(by) {
  var m = S.move, a = m.a + by;
  if (by) { var h = a - Math.floor(a / 24) * 24; if (Math.abs(by) === 1 && (h < H0 || h >= H1)) a = by > 0 ? (Math.floor(m.a / 24) + 1) * 24 + H0 : (Math.floor(m.a / 24) - 1) * 24 + H1 - 1; if (a < 0 || a >= DAYS * 24) return; }
  m.a = a; m.bad = a === slotOf(st.posts[m.id]) ? [] : m.map[a]; S.day = Math.floor(a / 24);
  render();
  heat(m.id, m.map);
  var c = $('.cell[data-a="' + a + '"]'); if (c) c.focus({ preventScroll: false });
  $("#live").textContent = when(a) + ", " + (m.bad.length ? named(m.bad[0]) : share(st.posts[m.id].channel, a) + "% of the best hour");
}
function heat(pid, map) { // while a post moves, every hour shows whether it fits and how good it is
  var c = st.posts[pid].channel;
  $$(".cell").forEach(function (el) {
    var a = +el.dataset.a, bad = map[a].length;
    el.classList.add(bad ? "no" : "yes");
    if (!bad) { var s = share(c, a); el.dataset.h = Math.min(4, Math.floor(s / 20)); el.dataset.t = hh(a % 24) + "  " + s + "%"; } else el.dataset.t = named(map[a][0]);
  });
  var w = $(".wk"); if (w) w.classList.add("moving", "m-" + c);
}
function unheat() { $$(".cell").forEach(function (el) { el.classList.remove("yes", "no", "over"); delete el.dataset.h; delete el.dataset.t; }); var w = $(".wk"); if (w) w.className = w.className.replace(/ moving| m-\w+/g, ""); }

function pausePop(near) {
  openPop(H`<form data-form="pause"><div class="ph"><b>Pause sending</b><button type="button" class="b icon sm" data-act="closepop" aria-label="Close">${icon("close")}</button></div><div class="cks">${ORDER.map(function (c) { return H`<label class="ck"><input type="checkbox" name="ch" value="${c}" ${st.paused(c) ? new Html("disabled") : new Html("checked")}><span>${CH[c]}${st.paused(c) ? ", paused" : ""}</span></label>`; })}</div><label class="fl">Reason<input name="why" required maxlength="200" autocomplete="off" data-focus></label><div class="pa"><button class="b hot wide">Pause</button></div></form>`, near, "Pause sending");
}
function articlePop(near) {
  openPop(H`<form data-form="article"><div class="ph"><b>New article</b><button type="button" class="b icon sm" data-act="closepop" aria-label="Close">${icon("close")}</button></div><label class="fl">Title<input name="title" required maxlength="200" autocomplete="off" data-focus></label><label class="fl">Link<input name="url" type="url" required maxlength="300" placeholder="https://" autocomplete="off"></label><label class="fl">Text<textarea name="text" required maxlength="40000" rows="8"></textarea></label><p class="small bad" id="art-err" role="alert"></p><div class="pa"><button class="b hot wide">Find claims and draft posts</button></div></form>`, near, "New article");
}
function newPop(near) {
  openPop(H`<form data-form="new"><div class="ph"><b>New post</b><button type="button" class="b icon sm" data-act="closepop" aria-label="Close">${icon("close")}</button></div><div class="seg pick" role="radiogroup" aria-label="Channel">${ORDER.map(function (c, i) { return H`<label><input type="radio" name="channel" value="${c}" ${i ? "" : new Html("checked")}><span>${CH[c]}</span></label>`; })}</div>${st.stories().length > 1 ? H`<label class="fl">Article<select name="story">${st.stories().map(function (s) { return H`<option value="${s.id}" ${S.story === s.id ? new Html("selected") : ""}>${s.source.title}</option>`; })}</select></label>` : ""}<label class="fl">Title<input name="angle" required maxlength="120" autocomplete="off" data-focus></label><label class="fl">Text<textarea name="text" required maxlength="5000" rows="5"></textarea></label><div class="pa"><button class="b hot wide">Create draft</button></div></form>`, near, "New post");
}
