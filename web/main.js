// Routes, rendering and events.
var NAV = [["board", "Board"], ["calendar", "Calendar"], ["queue", "Review"], ["source", "Claims"], ["results", "Results"], ["admin", "Settings"]];
var OLD = { insights: "results", outbox: "admin/sending", evals: "admin/checks", brand: "admin/brand" }; // links published before
var VIEW = { board: board, calendar: calendar, post: postPage, queue: review, source: claimsPage, results: resultsPage, admin: settings };

function parse() {
  var h = location.hash.replace(/^#/, ""), q = h.split("?"), as = (q[1] || "").match(/(?:^|&)as=(\w+)/);
  if (as && Object.prototype.hasOwnProperty.call(D.users, as[1])) S.as = as[1];
  var r = q[0] || "board";
  if (Object.prototype.hasOwnProperty.call(OLD, r)) { history.replaceState(null, "", "#" + OLD[r]); r = OLD[r]; }
  var p = r.split("/");
  S.route = Object.prototype.hasOwnProperty.call(VIEW, p[0]) ? p[0] : "board"; S.arg = p[1] || null;
}
function rail() {
  var c = { queue: waiting(S.as).length, results: openProposals().length, source: st.fixes.filter(function (f) { return f.status === "open"; }).length, admin: role() === "brand" ? st.learnedRules().length : 0 }, u = D.users[S.as];
  var demo = function (k) { return H`<button type="button" class="demo ${k}" data-act="demo" aria-haspopup="dialog" aria-label="Demo clock, ${clock(st.nowAt)}"><span><small>Demo time</small><b>${clock(st.nowAt)}</b></span>${icon("forward")}</button>`; };
  var me = function (k) { return H`<button type="button" class="me ${k}" data-act="who" aria-haspopup="dialog" aria-label="${"Signed in as " + u.name + ", " + ROLE[role()]}">${av(S.as)}<span><b>${u.name}</b><small>${ROLE[role()]}</small></span></button>`; };
  var logo = H`<a class="logo" href="#board" aria-label="Cadence"><span class="mark"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 11v7M12 5v13M19 9v9" stroke-width="3.6"/></svg></span><span>Cadence</span></a>`;
  return H`<header class="mob">${logo}${demo("")}${me("")}</header><aside class="side">${logo}<nav class="nav" aria-label="Main">${NAV.map(function (x) {
    var on = S.route === x[0] || (x[0] === "board" && S.route === "post");
    return H`<a href="#${x[0]}" ${on ? new Html('aria-current="page"') : ""}><span class="ico">${icon(x[0])}</span><span>${x[1]}</span>${c[x[0]] ? H`<em class="count" aria-label="${c[x[0]] + " waiting"}">${c[x[0]]}</em>` : ""}</a>`; })}</nav><div class="side-foot">${demo("")}${me("")}</div></aside>`;
}
function render() {
  var tops = $$(".tray,.wk .body,.lanes,.scroll").map(function (e) { return [e.className.split(" ").pop(), e.scrollTop, e.scrollLeft]; }), y = window.scrollY, same = render.at === S.route + "/" + S.arg;
  var f = document.activeElement, key = f && f.dataset ? ["act", "ev", "a", "day", "ch", "opt", "ck", "move", "place", "tab", "ver", "audch", "only"].filter(function (k) { return f.dataset[k] !== undefined; })[0] : null, sel = key ? "[data-" + key + '="' + f.dataset[key] + '"]' : null;
  $("#app").innerHTML = H`${rail()}<main id="main-content" tabindex="-1">${VIEW[S.route]()}</main>`.s;
  keep(true);
  document.title = (S.route === "post" && st.ids().indexOf(S.arg) >= 0 ? title(S.arg) : NAV.filter(function (x) { return x[0] === S.route; }).map(function (x) { return x[1]; })[0] || "Cadence") + " · Cadence";
  if (same) { tops.forEach(function (k) { var e = $("." + k[0]); if (e) { e.scrollTop = k[1]; e.scrollLeft = k[2]; } }); if (window.scrollY !== y) window.scrollTo(0, y); }
  if (S.route === "board" && S.find) filterBoard();
  var tab = $(".subs [aria-current]"); if (tab) tab.parentNode.scrollLeft = tab.offsetLeft - 60;
  render.at = S.route + "/" + S.arg;
  if (sel) { var b = $(sel); if (b && !b.disabled) b.focus({ preventScroll: true }); }
}
function whoPop(near) {
  openPop(H`<div class="ph"><b>Switch person</b></div><ul class="opts2">${Object.keys(D.users).map(function (u) { var w = waiting(u).length; return H`<li><button type="button" data-as="${u}" aria-pressed="${u === S.as ? "true" : "false"}">${av(u)}<span><b>${D.users[u].name}</b><small>${ROLE[D.users[u].role]}</small></span>${w && D.users[u].role !== "admin" ? H`<em class="count">${w}</em>` : ""}</button></li>`; })}</ul>`, near, "Switch person");
}
function demoPop(near) {
  var e = nextEvent();
  openPop(H`<div class="ph"><b>${clock(st.nowAt)}</b><button type="button" class="b icon sm" data-act="closepop" aria-label="Close">${icon("close")}</button></div><p class="ex">Fieldnote, its customers and every number are made up.</p><div class="pa stack"><button type="button" class="b" data-act="next" ${e ? "" : new Html("disabled")}>${e ? "Skip to " + clock(Math.max(e.at, st.nowAt)) + (e.sent ? ", results" : ", next send") : "Nothing left to send"}</button><button type="button" class="b" data-act="day">Skip a day</button><button type="button" class="b" data-act="reset">Start over</button><a class="b" href="https://github.com/sibrahimpa1/content-pipeline">Code on GitHub</a></div>`, near, "Demo");
}
function toggle(list, v) { var i = list.indexOf(v); if (i < 0) list.push(v); else list.splice(i, 1); }

function toCalendar() { if (S.route !== "calendar") { S.keep = true; location.hash = "#calendar"; } }

// ---------- clicks ----------
var ACT = {
  undo: undo, closepop: closePop, who: function (b) { whoPop(b); }, demo: function (b) { demoPop(b); }, pause: function (b) { pausePop(b); }, new: function (b) { newPop(b); }, article: function (b) { articlePop(b); },
  next: function () { var e = nextEvent(); closePop(); if (e) advance(e.at); }, day: function () { closePop(); advance(st.nowAt + 24); }, reset: function () { keep.off = true; keep(false); location.reload(); },
  plan: function () { openPlan("plan", { rearrange: false, in_review: false }); if (S.plan) toCalendar(); }, closeplan: function () { S.plan = null; render(); }, applyplan: applyPlan,
  resume: function (b) {
    var p = st.pauses.filter(function (x) { return x.id === b.dataset.id; })[0];
    if (role() === "admin") return act("Sending resumed. Posts that waited are back in Approved", function () { st.displaced(null, p.channels).forEach(function (i) { st.posts[i].slot = null; st.posts[i].status = "approved"; }); st.resume(S.as, p.id); });
    openPlan("resume", { channels: p.channels }); if (S.plan) { S.plan.pause = p.id; toCalendar(); }
  },
  clearsel: function () { S.sel = []; render(); }, takeoff: function () { var ids = S.sel.slice(); S.sel = []; act(n(ids.length, "post") + " taken off the calendar", function () { ids.forEach(function (i) { st.unschedule(i, S.as); }); }); },
  off: function (b) { closePop(); act(title(b.dataset.id) + " taken off the calendar", function () { st.unschedule(b.dataset.id, S.as); }); },
  star: function (b) { var p = st.posts[b.dataset.id]; closePop(); act(p.priority ? "No longer priority" : "Marked as priority", function () { st.setPriority(p.id, S.as, !p.priority); }); },
  startmove: function (b) { startMove(b.dataset.id); toCalendar(); },
  approve: function (b) { var i = b.dataset.id; act(function (v) { return title(i) + (v.status === "in_review" ? " approved, " + names(v.requires.filter(function (r) { return !v.approvals[r]; }).map(function (r) { return ROLE[r]; })) + " is next" : v.status === "scheduled" ? " approved and scheduled for " + when(slotOf(v)) : " approved"); }, function () { return st.approve(i, S.as); }); },
  submit: function (b) { commit(); var i = b.dataset.id || S.arg; act(function (v) { return "Sent to " + names(v.requires.map(function (r) { return r === "brand" ? "Sam" : "Priya"; })); }, function () { return st.submit(i, S.as); }); },
  reopen: function () { act("Taken back to draft", function () { return st.reopen(S.arg, S.as); }); },
  fixall: function (b) { commit(); var i = b.dataset.id || S.arg; act("Fixed", function () { return st.fix(i, S.as); }); },
  copysum: function () {
    var t = summary(), file = function () { save("cadence-summary.txt", "text/plain", t); toast("Summary saved as a file"); };
    if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(t).then(function () { toast("Summary copied"); }, file); else file();
  },
  ics: function () { save("cadence-week.ics", "text/calendar", X.ics(posts(), D.week, CH)); toast("Calendar file saved"); },
  csv: function () { save("cadence-activity.csv", "text/csv", X.csv([["When", "Who", "What", "Post", "Detail"]].concat(st.log.map(function (l) { return [l.at === null ? "" : when(l.at), first(l.who), l.what, l.post || "", logText(l)]; })))); },
};
var ON = {
  as: function (b) { S.as = b.dataset.as; S.plan = null; S.move = null; S.sel = []; closePop.back = null; closePop(); render(); var m = $$("[data-act=who]").filter(function (x) { return x.offsetParent; })[0]; if (m) m.focus(); },
  audch: function (b) { S.aud = b.dataset.audch; render(); }, only: function (b) { S.only = b.dataset.only || null; render(); },
  ch: function (b) { S.off[b.dataset.ch] = !S.off[b.dataset.ch]; render(); }, day: function (b) { S.day = +b.dataset.day; render(); },
  place: function (b) { placePop(b.dataset.place, b); }, put: function (b) { putAt(b.dataset.put, +b.dataset.a); },
  tab: function (b) { commit(); S.tab = b.dataset.tab; render(); }, ver: function (b) { S.pick = +b.dataset.ver; render(); }, restore: function (b) { var v = +b.dataset.restore; S.pick = null; act("Version " + v + " restored", function () { return st.restore(S.arg, S.as, v); }); },
  fix: function (b) { commit(); act("Fixed", function () { return st.fix(S.arg, S.as, b.dataset.fix); }); },
  fact: function (b) { var t = $("#tx"), i = t.selectionStart; t.setRangeText(b.dataset.fact, i, t.selectionEnd, "end"); t.focus(); live(); },
  suggest: function (b) { act("Post drafted", function () { var v = st.suggest(b.dataset.suggest, S.as); location.hash = "#post/" + v.id; }); },
  how: function (b) { act("Closed", function () { return st.closeFix(b.dataset.id, S.as, b.dataset.how); }); },
  accept: function (b) { var x = openProposals().filter(function (p) { return p.post === b.dataset.accept; })[0]; act(title(x.post) + " moved to " + when(PL.ab(x.to)), function () { st.schedule(x.post, S.as, x.to[0], x.to[1]); x.status = "accepted"; }); },
  decline: function (b) { var x = openProposals().filter(function (p) { return p.post === b.dataset.decline; })[0]; act("Kept at " + when(PL.ab(x.from)), function () { x.status = "declined"; }); },
  learn: function (b) { ban(b.dataset.learn); }, pass: function (b) { act("“" + b.dataset.pass + "” stays allowed", function () { return st.passRule(S.as, b.dataset.pass); }); },
  unban: function (b) { act("“" + b.dataset.unban + "” is allowed again", function () { st.banned = st.banned.filter(function (w) { return w !== b.dataset.unban; }); st._log(S.as, "allowed a word", { word: b.dataset.unban }); }); },
  copyfix: function (b) {
    var t = st.correction(st.fixes.filter(function (f) { return f.id === b.dataset.copyfix; })[0]), file = function () { save("cadence-correction.txt", "text/plain", t); toast("Correction saved as a file"); };
    if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(t).then(function () { toast("Correction copied"); }, file); else file();
  },
  shift: function (b) {
    var by = +b.dataset.shift;
    if (!S.plan) return openPlan("shift", { posts: S.sel.slice(), hours: by, snap: false });
    S.plan.opts.hours += by; replan(); render();
  },
};
document.addEventListener("click", function (e) {
  var t = e.target.closest ? e.target : null; if (!t) return;
  if (t.closest("[data-skip]")) { e.preventDefault(); $("#main-content").focus(); return; }
  if (!$("#pop").hidden && !t.closest("#pop")) { closePop.back = null; closePop(); }
  var ev = t.closest(".ev");
  if (ev) {
    if (ev.hasAttribute("data-ghost")) return;
    var id = ev.dataset.ev;
    if ((e.metaKey || e.ctrlKey || e.shiftKey || S.sel.length) && canPlan() && st.posts[id].status !== "published" && !S.plan) { toggle(S.sel, id); return render(); }
    return eventPop(id, ev);
  }
  var cell = t.closest(".cell");
  if (cell) { var a = +cell.dataset.a; S.cell = a; if (S.move) { var m = S.move; if (m.map[a].length && a !== slotOf(st.posts[m.id])) return toast(sentence(m.map[a][0]), false, true); S.move = null; return putAt(m.id, a); } if (S.sel.length) { S.sel = []; return render(); } return S.plan ? null : cellPop(a, cell); }
  var b = t.closest("button,a"); if (!b || b.disabled) return;
  if (b.dataset.act) { e.preventDefault(); return ACT[b.dataset.act](b); }
  for (var k in ON) if (b.dataset[k] !== undefined) { e.preventDefault(); return ON[k](b); }
});
document.addEventListener("change", function (e) {
  var t = e.target, o = S.plan && S.plan.opts;
  if (t.dataset.story !== undefined) { S.story = t.value || null; return render(); }
  if (!o) return;
  if (t.dataset.move) { toggle(S.plan.skip, t.dataset.move); return render(); }
  if (t.dataset.ck) { o[t.dataset.ck] = t.checked; }
  else if (t.dataset.opt === "start") o.start = t.value ? +t.value : undefined;
  else if (t.dataset.opt) { o.rules = Object.assign({}, o.rules); o.rules[t.dataset.opt] = +t.value; }
  else return;
  S.plan.skip = []; replan(); render();
});
document.addEventListener("submit", function (e) {
  var f = e.target, v = new FormData(f), k = f.dataset.form; e.preventDefault();
  if (k === "pause") { var ch = v.getAll("ch"), why = v.get("why"); closePop(); act("Sending paused", function () { return st.pause(S.as, ch, why); }); }
  if (k === "new") { closePop(); act("Draft created", function () { var p = st.create(S.as, v.get("channel"), v.get("angle"), v.get("text"), null, null, v.get("story")); location.hash = "#post/" + p.id; }); }
  if (k === "article") {
    var made, was = snap();
    try { made = st.addStory(S.as, v.get("title"), v.get("url"), v.get("text"), D.users[S.as].name); } catch (x) { if (!(x instanceof Denied)) throw x; $("#art-err").textContent = sentence(x.message); return; }
    S.undo.push({ label: "Article added", before: was }); closePop(); toast(n(made.claims, "claim") + " found, " + n(made.posts.length, "draft") + " ready", true);
    if (location.hash === "#source/" + made.id) render(); else location.hash = "#source/" + made.id;
  }
  if (k === "changes") { act("Sent back to Nora", function () { return st.requestChanges(f.dataset.id, S.as, v.get("note")); }); }
  if (k === "claim") {
    var correct = e.submitter && e.submitter.value === "correct";
    act(function (r) { return (correct ? "Corrected" : "Withdrawn") + ". " + (r.carried && r.carried.length ? n(r.carried.length, "post") + " fixed and back in review, " : "") + (r.pulled.length || !(r.carried && r.carried.length) ? n(r.pulled.length, "post") + " went back, " : "") + n(r.live.length, "published post needs", "published posts need") + " a fix"; }, function () { return correct ? st.correctClaim(f.dataset.id, S.as, v.get("value"), v.get("why"), true) : st.withdrawClaim(f.dataset.id, S.as, v.get("why")); });
  }
  if (k === "ban") {
    ban(v.get("word").trim().toLowerCase().replace(/\s+/g, " "));
  }
});
function ban(w) {
  var hit = (banHits(w) || []).filter(function (p) { return ["in_review", "approved", "scheduled"].indexOf(p.status) >= 0; });
  act("“" + w + "” is banned" + (hit.length ? ". " + n(hit.length, "post") + " went back to Nora" : ""), function () {
    if (w.length < 2) throw new Denied("a banned word is 2 to 60 characters");
    if (st.kit().banned.indexOf(w) >= 0) throw new Denied("already banned");
    st.banned.push(w); st._log(S.as, "banned a word", { word: w });
    hit.forEach(function (p) { p.comments.push({ by: "brand kit", text: "“" + w + "” was added to the banned words." }); st._sendBack(p); });
  });
}
document.addEventListener("input", function (e) {
  if (e.target.id === "tx" || e.target.id === "alt") live();
  if (e.target.name === "value" && $("#impact")) { var f = e.target.form, c = st.ledger.claims.filter(function (x) { return x.id === f.dataset.id; })[0]; $("#impact").innerHTML = impactHtml(c, e.target.value).s; }
  if (e.target.id === "find") { S.find = e.target.value; filterBoard(); }
  if (e.target.id === "ban") { var h = banHits(e.target.value); $("#ban-hit").textContent = h ? (h.length ? "Used in " + names(h.map(function (p) { return p.angle; })) : "Not used in any post") : ""; }
});
document.addEventListener("focusout", function (e) { if (e.target.id === "tx" || e.target.id === "alt") commit(); });
document.addEventListener("scroll", function (e) { if (e.target.id === "tx") $("#hl").scrollTop = e.target.scrollTop; }, true);

// ---------- drag ----------
var drag = null;
document.addEventListener("dragstart", function (e) {
  var t = e.target.closest && e.target.closest('[draggable="true"]'); if (!t) return;
  drag = { id: t.dataset.ev || t.dataset.id }; drag.map = st.slotMap(drag.id);
  e.dataTransfer.effectAllowed = "move"; e.dataTransfer.setData("text/plain", drag.id);
  setTimeout(function () { if (drag) heat(drag.id, drag.map); }, 0);
});
document.addEventListener("dragover", function (e) { var c = drag && e.target.closest && e.target.closest(".cell"); $$(".cell.over").forEach(function (x) { if (x !== c) x.classList.remove("over"); }); if (c) { c.classList.add("over"); if (!drag.map[+c.dataset.a].length) e.preventDefault(); } else if (drag && e.target.closest && e.target.closest(".tray")) e.preventDefault(); });
document.addEventListener("drop", function (e) {
  if (!drag) return; e.preventDefault();
  var c = e.target.closest(".cell"), id = drag.id, p = st.posts[id]; drag = null; unheat();
  if (c) { if (+c.dataset.a !== slotOf(p)) putAt(id, +c.dataset.a); } else if (e.target.closest(".tray") && slotOf(p) !== null) act(p.angle + " taken off the calendar", function () { st.unschedule(id, S.as); });
});
document.addEventListener("dragend", function () { drag = null; unheat(); });

// ---------- keys ----------
document.addEventListener("keydown", function (e) {
  var t = e.target, typing = /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName) && t.type !== "checkbox", arrow = { ArrowUp: -1, ArrowDown: 1, ArrowLeft: -24, ArrowRight: 24 }[e.key];
  if (e.key === "Escape") { if (!$("#pop").hidden) return closePop(); if (S.move) { S.move = null; return render(); } if (S.plan) { S.plan = null; return render(); } if (S.sel.length) { S.sel = []; return render(); } }
  if (e.key === "Tab" && !$("#pop").hidden) { var f = $$("button:not([disabled]),a[href],input:not([disabled]),textarea,select", $("#pop")), i = f.indexOf(document.activeElement); if (f.length && (e.shiftKey ? i <= 0 : i === f.length - 1)) { e.preventDefault(); f[e.shiftKey ? f.length - 1 : 0].focus(); } return; }
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "z" && !typing) { e.preventDefault(); return undo(); }
  if (typing) return;
  if ((e.key === "Enter" || e.key === " ") && t.matches && t.matches("div[role=button]")) { e.preventDefault(); return t.click(); }
  if (S.move && arrow) { e.preventDefault(); return stepMove(arrow); }
  if (arrow && t.classList && t.classList.contains("cell")) {
    var a = +t.dataset.a + arrow, c = $('.cell[data-a="' + a + '"]'); e.preventDefault();
    if (c) { t.tabIndex = -1; c.tabIndex = 0; S.cell = a; c.focus(); }
  }
});
window.addEventListener("hashchange", function () {
  commit(); if (!S.keep) { S.move = null; S.plan = null; } S.keep = false; S.pick = null; closePop.back = null; closePop(); parse();
  render(); if (S.move) stepMove(0); else { window.scrollTo(0, 0); var d = $(".cdet"); if (d && narrow()) d.scrollIntoView(); }
});
var wide = narrow();
window.addEventListener("resize", function () { closePop.back = null; closePop(); if (narrow() !== wide) { wide = narrow(); render(); } });
window.addEventListener("beforeunload", function () { commit(); if (!keep.off) keep(true); });
document.addEventListener("pointermove", audienceTip);
parse(); render();
