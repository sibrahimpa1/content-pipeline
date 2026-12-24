// State, escaping templates, undo, and the demo clock.
var D = window.CADENCE, BR = window.CadenceBrand, PL = window.CadencePlanner, X = window.CadenceExports, Denied = window.CadenceStudio.Denied;
var CH = {}, ORDER = Object.keys(D.brand.channels);
ORDER.forEach(function (c) { CH[c] = D.brand.channels[c].name; });
var GLYPH = { linkedin: "in", instagram: "ig", x: "X" };
var ROLE = { writer: "Writer", brand: "Brand lead", legal: "Legal", admin: "Admin" };
var STATUS = { draft: "Draft", in_review: "In review", changes_requested: "Changes requested", approved: "Approved", scheduled: "Scheduled", published: "Published", failed: "Failed" };

function copy(x) { return JSON.parse(JSON.stringify(x)); }
var st = new window.CadenceStudio.Studio(copy(Object.assign({}, D)));
st.nowAt = D.now;
st.outbox = copy(D.outbox);
var S = {
  as: "nora", route: "calendar", arg: null, sub: null, day: Math.floor(D.now / 24), sel: [], plan: null, move: null, off: {}, undo: [], tab: "checks", claim: null, pick: null,
  sim: { evidence: copy(D.evidence), sent: copy(D.sent), results: copy(D.results), proposals: copy(D.proposals) },
};

// ---------- templates: everything is escaped unless it came from H ----------
function Html(s) { this.s = s; }
Html.prototype.toString = function () { return this.s; };
function esc(v) { return String(v).replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; }); }
function put(v) { return v === null || v === undefined || v === false || v === true ? "" : v instanceof Html ? v.s : Array.isArray(v) ? v.map(put).join("") : esc(v); }
function H(parts) { var out = parts[0]; for (var i = 1; i < parts.length; i++) out += put(arguments[i]) + parts[i]; return new Html(out); }
function $(s, el) { return (el || document).querySelector(s); }
function $$(s, el) { return Array.prototype.slice.call((el || document).querySelectorAll(s)); }

// ---------- words ----------
function first(u) { return D.users[u] ? D.users[u].name.split(" ")[0] : { claude: "Claude", publisher: "Publisher", calendar: "Calendar", claims: "Claims", "brand kit": "Brand kit" }[u] || u; }
function role() { return D.users[S.as].role; }
function hh(h) { return PL.hh(h); }
function dayName(a) { return D.week.days[Math.floor(a / 24)]; }
function shortDay(a) { return dayName(a).split(" ")[0]; }
function when(a) { a = Math.floor(a + 1e-6); var d = Math.floor(a / 24); return d < 0 ? "Before Monday" : d >= D.week.days.length ? "After Sunday" : shortDay(a) + " " + hh(a - d * 24); }
function clock(a) { var d = Math.floor(a / 24), m = Math.round((a - d * 24) * 60), t = (m < 600 ? "0" : "") + Math.floor(m / 60) + ":" + (m % 60 < 10 ? "0" : "") + m % 60; return d < 0 ? "Last week" : (d < D.week.days.length ? D.week.days[d].split(" ")[0] : "Mon") + " " + t; }
function slotOf(p) { var s = p.slot || p.hold; return s ? PL.ab(s) : null; }
function n(count, one, many) { return count + " " + (count === 1 ? one : many || one + "s"); }
function names(list) { return list.length < 2 ? list.join("") : list.slice(0, -1).join(", ") + " and " + list[list.length - 1]; }
function named(s) { return s.replace(/P-\d+/g, function (i) { return st.posts[i] ? st.posts[i].angle : i; }); }
function sentence(s) { s = named(s); s = s.charAt(0).toUpperCase() + s.slice(1); return /[.!?]$/.test(s) ? s : s + "."; }
function clean(t) { return t.replace(/https?:\/\/\S+/g, "").replace(/\s+/g, " ").trim(); }
function title(pid) { return st.posts[pid] ? st.posts[pid].angle : pid; }
function posts(f) { return st.ids().map(function (i) { return st.posts[i]; }).filter(f || Boolean); }
function views(f) { return st.ids().map(function (i) { return st.view(i); }).filter(f || Boolean); }

// ---------- small parts ----------
function glyph(c) { return H`<span class="gl ${c}" title="${CH[c]}" aria-hidden="true">${GLYPH[c]}</span>`; }
function av(u) { return H`<span class="av u-${D.users[u] ? u : "sys"}" aria-hidden="true">${D.users[u] ? D.users[u].name.split(" ").map(function (w) { return w[0]; }).join("") : first(u)[0]}</span>`; }
function status(p) { return H`<span class="st st-${p.status}">${STATUS[p.status]}</span>`; }
function check(id, on, label, attr) { return H`<label class="ck"><input type="checkbox" data-ck="${id}" ${on ? new Html("checked") : ""} ${attr || ""}><span>${label}</span></label>`; }
var ICON = {
  calendar: "M4 6.5h16v13H4zM4 10.5h16M8.5 4v4M15.5 4v4", queue: "M5 12.5l4 4 10-10", source: "M7 5.5h10M7 9.5h10M7 13.5h6M5 3h14v18H5z", brand: "M5 19V7l7-3 7 3v12M9 19v-6h6v6",
  results: "M4 19.5h16M7 16v-5M12 16V6M17 16v-8", admin: "M4 7h9M17 7h3M4 12h3M11 12h9M4 17h9M17 17h3M15 5v4M9 10v4M15 15v4",
  undo: "M9 7L5 11l4 4M5 11h9a5 5 0 010 10h-2", star: "M12 4.5l2.3 4.8 5.2.7-3.8 3.6.9 5.2-4.6-2.5-4.6 2.5.9-5.2L4.500 10l5.2-.7z", pause: "M8.500 6v12M15.500 6v12", close: "M6 6l12 12M18 6L6 18", left: "M14 6l-6 6 6 6", right: "M10 6l6 6-6 6", download: "M12 4v11M7.500 11l4.500 4.500 4.500-4.500M5 20h14",
};
function icon(k) { return new Html('<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="' + ICON[k] + '"/></svg>'); }

// ---------- acting, with undo ----------
function snap() { return { st: st.state(), sim: copy(S.sim) }; }
function toast(text, undo, bad) {
  var el = $("#toast");
  el.innerHTML = H`<span>${text}</span>${undo ? H`<button type="button" data-act="undo">Undo</button>` : ""}`.s;
  el.className = "show" + (bad ? " bad" : "");
  clearTimeout(toast.t); toast.t = setTimeout(function () { el.className = ""; }, bad ? 6000 : 5000);
}
function act(label, fn) { // one change by the person: refused changes explain themselves, made ones can be undone
  var before = snap(), out;
  try { out = fn(); } catch (e) { if (!(e instanceof Denied)) throw e; toast(sentence(e.message), false, true); render(); return null; }
  S.undo.push({ label: label, before: before }); if (S.undo.length > 40) S.undo.shift();
  toast(typeof label === "function" ? label(out) : label, true);
  render();
  return out === undefined ? true : out;
}
function undo() {
  var u = S.undo.pop();
  if (!u) return toast("Nothing to undo");
  st.load(u.before.st); S.sim = u.before.sim; S.plan = null; S.move = null; S.sel = S.sel.filter(function (i) { return st.posts[i]; });
  toast("Undone"); render();
}

// ---------- the demo clock: what cadence/service.py does between now and a later hour ----------
function rate(p) { // made-up impressions and engagements; a post in its planned slot gets the ones the service demo uses
  var a = D.actual[p.id], seed = D.state.posts[p.id], s = 0;
  if (a && seed && String(seed.slot) === String(p.slot)) return a;
  for (var i = 0; i < p.text.length; i++) s = (s * 31 + p.text.charCodeAt(i)) % 9973;
  var seen = a ? a[0] : 2400 + s % 3000;
  return [seen, Math.max(1, Math.round(seen * D.base_rate[p.channel] * D.engagement[p.channel][PL.ab(p.slot)] * (0.7 + s % 60 / 100)))];
}
function peakLabel(c, i) {
  var pk = D.peaks[c][i], d = pk[0], days = d.length === 1 ? D.week.days[d[0]].split(" ")[0] : D.week.days[d[0]].split(" ")[0] + " to " + D.week.days[d[d.length - 1]].split(" ")[0];
  return days + ", " + hh(Math.floor(pk[1])).slice(0, 3) + (pk[1] % 1 ? "30" : "00");
}
function sendDue(p, at) {
  var v = st.view(p.id), slot = PL.ab(p.slot);
  if (st.paused(p.channel)) return null;
  var why = !v.requires.every(function (r) { return p.approvals[r] && p.approvals[r].version === p.version; }) ? "its approvals don't match the current version" : v.blocked ? "it breaks a rule added after it was approved" : null;
  if (why) { st._sendBack(p); p.comments.push({ by: "publisher", text: "Held at send time: " + why + "." }); st._log("publisher", "held", { post: p.id, why: why }); return "held"; }
  if (at - slot > D.late) { p.status = "approved"; p.slot = null; p.comments.push({ by: "publisher", text: "Held at send time: its slot passed " + Math.round(at - slot) + " hours ago." }); return "held"; }
  var key = p.id + "-v" + p.version;
  p.status = "published";
  st.outbox.push({ idempotency_key: key, post: p.id, status: "sent", attempt: 1, at: at, channel: p.channel, parts: v.thread || [p.text] });
  S.sim.sent.push({ post: p.id, channel: p.channel, slot: p.slot, due: slot, at: at, attempts: 1, key: key });
  st._log("publisher", "published", { post: p.id, attempts: 1 });
  return "sent";
}
function pullResult(s, at) {
  var r = rate(st.posts[s.post]), a = PL.ab(s.slot), i = D.peak[s.channel][a], forecast = D.base_rate[s.channel] * D.engagement[s.channel][a], real = r[1] / r[0], ratio = Math.round(real / forecast * 100) / 100, old = st.learned[s.channel][i];
  S.sim.evidence[s.channel][i].push(ratio);
  ORDER.forEach(function (c) { st.learned[c] = S.sim.evidence[c].map(function (e) { return PL.posterior(e).mult; }); });
  S.sim.results.push({ post: s.post, channel: s.channel, slot: s.slot, impressions: r[0], engagements: r[1], rate: real, forecast: forecast, ratio: ratio, weight: [old, st.learned[s.channel][i]], at: at });
  propose(s.channel, s.post, at);
}
function chance(c, a, b) { var ev = S.sim.evidence[c], i = D.peak[c][a], j = D.peak[c][b]; return PL.chanceBetter(D.engagement[c][a], PL.posterior(ev[i]), D.engagement[c][b], PL.posterior(ev[j]), i === j); }
function propose(c, because, at) {
  posts(function (p) { return p.channel === c && p.status === "scheduled"; }).forEach(function (p) {
    var cur = st.score(c, p.slot[0], p.slot[1]), b = st.bestSlots(p.id, 1)[0];
    if (!b || !cur || b.engagement * 1000 < cur * D.threshold || S.sim.proposals.some(function (x) { return x.post === p.id && x.status === "open"; })) return;
    S.sim.proposals.push({ post: p.id, channel: c, from: p.slot, to: [b.day, b.hour], now: cur / 1000, then: b.engagement, chance: chance(c, b.day * 24 + b.hour, PL.ab(p.slot)), because: because, at: at, status: "open" });
  });
}
function nextEvent() {
  var ev = posts(function (p) { return p.status === "scheduled" && !st.paused(p.channel); }).map(function (p) { return { at: PL.ab(p.slot), post: p }; });
  S.sim.sent.forEach(function (s) { if (!S.sim.results.some(function (r) { return r.post === s.post; })) ev.push({ at: s.at + 24, sent: s }); });
  return ev.sort(function (a, b) { return a.at - b.at || ((a.post ? a.post.id : a.sent.post) < (b.post ? b.post.id : b.sent.post) ? -1 : 1); })[0] || null;
}
function advance(to) {
  var out = { sent: [], held: [], results: [] }, e;
  while ((e = nextEvent()) && e.at <= to) {
    st.nowAt = Math.max(st.nowAt, e.at);
    if (e.sent) { pullResult(e.sent, st.nowAt); out.results.push(e.sent.post); }
    else { var r = sendDue(e.post, st.nowAt); (r === "sent" ? out.sent : out.held).push(e.post.id); }
  }
  st.nowAt = Math.max(st.nowAt, to);
  S.undo = []; S.plan = null; S.move = null; S.day = Math.min(D.week.days.length - 1, Math.floor(st.nowAt / 24));
  var say = [];
  if (out.sent.length) say.push("Sent " + names(out.sent.map(title)));
  if (out.held.length) say.push("Held " + names(out.held.map(title)));
  if (out.results.length) say.push("Results in for " + names(out.results.map(title)));
  toast(clock(st.nowAt) + ". " + (say.join(". ") || "Nothing was due") + ".");
  render();
}
function openProposals() { return S.sim.proposals.filter(function (p) { var x = st.posts[p.post]; return p.status === "open" && x && x.status === "scheduled" && x.slot[0] === p.from[0] && x.slot[1] === p.from[1]; }); }

// ---------- files ----------
function save(name, type, text) {
  var a = document.createElement("a"), url = URL.createObjectURL(new Blob([text], { type: type }));
  a.href = url; a.download = name; document.body.appendChild(a); a.click(); a.remove();
  setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
}
