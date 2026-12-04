/* Results and Admin pages. Everything here comes from the campaign week run on the Python service
   (cadence/service.py, demo_run) and saved into the page: publish jobs, results against forecast,
   what the best-time model learned, proposals, the brand-kit recheck, jobs and the audit chain. */
window.CadenceOps = (function () {
  "use strict";
  var esc = function (s) { return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; }); };
  var CH = { linkedin: "LinkedIn", instagram: "Instagram", x: "X" };
  var chip = function (c) { return '<span class="chip ch-' + c + '">' + CH[c] + "</span>"; };
  var tag = function (cls, t) { return '<span class="chip ' + cls + '">' + esc(t) + "</span>"; };
  var pct = function (x) { return (x * 100).toFixed(1) + "%"; };
  var num = function (n) { return String(n).replace(/\B(?=(\d{3})+(?!\d))/g, ","); };

  function results(D) {
    var V = D.svc, U = V.users, R = V.report;
    var who = function (u) { return U[u] ? U[u].name : u; };
    var h = '<div class="scroll"><div class="wrap"><h1 class="h1">Results</h1><p class="sub">The campaign week as the service ran it. Each post went out on its own job at its slot; a day later its results came back and were compared with the forecast its slot was chosen on. The best-time model learned from the gap, and a rule change reached posts days before they were due.</p>';
    h += '<div class="kpis five">' + [[V.sent.length, "posts out, each sent once"], [num(R.reach), "impressions in the first day"], [R.vs_forecast.toFixed(2) + "×", "engagement against forecast"], [V.proposals.filter(function (p) { return p.status === "accepted"; }).length, "post moved by what results showed"], [V.rechecks.reduce(function (a, r) { return a + r.pulled.length; }, 0), "post pulled back by a rule change"]].map(function (k) {
      return '<div class="card kpi"><b>' + esc(k[0]) + "</b><span>" + esc(k[1]) + "</span></div>";
    }).join("") + "</div>";
    h += '<div class="card"><table class="t res"><tr><th>Post</th><th>Due</th><th>Sent</th><th class="r">Impressions</th><th>Engagement against forecast</th><th>Model learned</th></tr>' + V.sent.map(function (s) {
      var w = Math.min(100, s.ratio / 1.5 * 100), good = s.ratio >= 1;
      var sentNote = s.late ? '<div class="small ' + (s.late > 5 ? "warnc" : "muted") + '">' + (s.attempts > 1 ? "attempt " + s.attempts + ", " : "") + s.late + " min late" + (s.late > 5 ? ": token expired" : ": rate limit") + "</div>" : "";
      return '<tr><td><b>' + s.post + "</b> " + chip(s.channel) + '<div class="small muted">' + esc(s.angle) + '</div></td><td class="nw">' + esc(s.due) + '</td><td class="nw">' + esc(s.at.split(" ").pop()) + sentNote + '</td><td class="r">' + num(s.impressions) +
        '</td><td><div class="ratio"><div class="rb"><i style="width:' + w.toFixed(0) + "%;background:var(--" + (good ? "ok" : "bad") + ')"></i><s style="left:' + (100 / 1.5).toFixed(1) + '%"></s></div><b class="' + (good ? "okc" : "badc") + '">' + s.ratio.toFixed(2) + '×</b></div><div class="small muted">' + pct(s.rate) + " vs " + pct(s.forecast) + " forecast</div></td><td><span class=\"code\">" + esc(CH[s.channel]) + " " + esc(s.peak) + "</span> " + s.weight[0].toFixed(2) + " → <b>" + s.weight[1].toFixed(2) + "</b></td></tr>";
    }).join("") + '</table><p class="small muted" style="margin:0;padding:10px 18px 14px">Each result moves the weight of the audience peak the slot rode on halfway towards what was seen: one post is evidence, not proof.</p></div>';
    var pr = V.proposals[0], rc = V.rechecks[0];
    h += '<div class="two" style="margin-top:16px">';
    if (pr) h += '<div class="card p"><h3>Moved because of a result</h3><div class="small muted" style="margin-bottom:12px">' + esc(pr.at) + ": " + pr.because + " did " + V.sent.filter(function (s) { return s.post === pr.because; })[0].ratio.toFixed(2) + "× its forecast at X lunchtime. The model checked every post still waiting on X.</div>" +
      '<div class="mv"><div><span class="small muted">' + pr.post + " was due</span><b>" + esc(pr.from) + '</b><span class="small muted">score ' + pr.now.toFixed(2) + '</span></div><div class="arr">→</div><div><span class="small muted">best free slot now</span><b>' + esc(pr.to) + '</b><span class="small okc">score ' + pr.then.toFixed(2) + " (+" + Math.round((pr.then / pr.now - 1) * 100) + "%)</span></div></div>" +
      '<div class="small" style="margin-top:12px">' + tag("st-approved", pr.status) + " by " + esc(who(pr.by)) + ", " + esc(pr.decided) + '. Priya (Legal) tried first and was refused: only the brand lead moves posts. Nothing moves on its own.</div></div>';
    if (rc) h += '<div class="card p"><h3>A brand rule changed mid-week</h3><div class="small muted" style="margin-bottom:12px">' + esc(rc.at) + ": " + esc(who(rc.by)) + " banned <b>“" + esc(rc.word) + "”</b>. " + esc(rc.why) + "</div>" +
      rc.pulled.map(function (x) { return '<div class="jr"><b>' + x.post + "</b> " + chip("instagram") + " " + tag("st-changes_requested", "pulled back") + '<div class="small muted">Was ' + x.was + " for Sun 6 Dec 11:00, four days away. Its publish job stood down; Nora rewrote it (v" + V.held.version + "), Sam approved it again, and it went out on time.</div></div>"; }).join("") +
      '<div class="quote small"><b>After the rewrite:</b> ' + esc(V.held.text.split("\n\n").slice(0, 2).join(" ")) + "</div>" + '<div class="small muted" style="margin-top:8px">' + (rc.live.length ? "Already live: " + rc.live.join(", ") : "No live post used the phrase.") + " If a rule changes after the recheck, the publisher still checks again at send time.</div></div>";
    h += "</div>";
    var kp = Object.keys(R.key_points);
    h += '<div class="card" style="margin-top:16px"><div style="padding:16px 18px 4px"><h3>Weekly report</h3><div class="small muted">Sent ' + esc(V.report_at) + " to Slack and email, once: a second send was a duplicate. " + R.published + " posts out, best " + esc(R.best) + "; never fixed: " + esc(R.unpublished.join(", ")) + '. Which key points of the article reached each channel:</div></div><table class="t kp"><tr><th>Key point</th>' + Object.keys(CH).map(function (c) { return "<th>" + chip(c) + "</th>"; }).join("") + "</tr>" + kp.map(function (k) {
      var t = (D.key_points.filter(function (x) { return x.id === k; })[0] || {}).text;
      return "<tr><td><b>" + k + '</b> <span class="small">' + esc(t) + "</span></td>" + Object.keys(CH).map(function (c) { return "<td>" + (R.key_points[k].indexOf(c) >= 0 ? '<span class="okc">●</span>' : '<span class="muted">·</span>') + "</td>"; }).join("") + "</tr>";
    }).join("") + "</table></div></div></div>";
    return h;
  }

  function admin(D) {
    var V = D.svc, R = V.roles, U = V.users;
    var refusals = V.audit.filter(function (e) { return e.action === "refused"; }).length;
    var h = '<div class="scroll"><div class="wrap"><h1 class="h1">Admin</h1><p class="sub">Every publish, results pull, brand recheck, report and notice is a background job with an idempotency key. Failures retry with backoff; a job that can never succeed waits in the error queue for an admin. Every action, and every refusal, is in a hash-chained audit log.</p>';
    h += '<div class="kpis five">' + [[V.counts.done || 0, "jobs done"], [V.notable.length, "recovered after a failure"], [V.kinds.reduce(function (a, k) { return a + k.skipped; }, 0), "publish jobs stood down"], [refusals, "refused by role"], [V.verify.ok ? "intact" : "broken", "audit chain"]].map(function (k, i) {
      return '<div class="card kpi"><b' + (i === 4 ? ' class="' + (V.verify.ok ? "okc" : "badc") + '"' : "") + ">" + esc(k[0]) + "</b><span>" + esc(k[1]) + "</span></div>";
    }).join("") + "</div>";
    h += '<div class="two"><div class="card p"><h3>Jobs</h3><table class="t"><tr><th>Kind</th><th class="r">Done</th><th class="r">Retried</th><th class="r">Stood down</th></tr>' + V.kinds.map(function (k) {
      return '<tr><td class="code">' + esc(k.kind) + '</td><td class="r">' + k.done + '</td><td class="r">' + (k.retried || "·") + '</td><td class="r">' + (k.skipped || "·") + "</td></tr>";
    }).join("") + '</table><h3 style="margin-top:16px">Failures</h3>' + V.notable.map(function (j) {
      var dead = /401|403/.test(j.error);
      return '<div class="jr"><span class="code">#' + j.id + " " + esc(j.kind) + " " + esc(j.post) + "</span> " + tag("st-approved", dead ? "sent after reconnect" : "done on attempt " + j.attempts) + '<div class="small muted">' + esc(j.error) + (dead ? ". Waited in the error queue; Omar (Admin) reconnected Instagram, which retried it." : ". Retried after 60 s with the same idempotency key.") + "</div></div>";
    }).join("") + "</div>";
    h += '<div><div class="card p"><h3>Who may do what</h3><table class="t mx"><tr><th>Permission</th>' + R.roles.map(function (r) { return '<th class="c">' + esc(r) + "</th>"; }).join("") + "</tr>" + Object.keys(R.actions).map(function (p) {
      return '<tr><td class="code">' + esc(p) + "</td>" + R.actions[p].map(function (x) { return '<td class="c">' + (x ? '<span class="okc">●</span>' : '<span class="muted">·</span>') + "</td>"; }).join("") + "</tr>";
    }).join("") + '</table><p class="small muted" style="margin:8px 0 0">Approvals stay in the studio: brand on every post, legal on quotes and percentages, nobody on their own post.</p></div>';
    h += '<div class="card p" style="margin-top:16px"><h3>Integrations</h3><table class="t">' + V.integrations.map(function (a) {
      return "<tr><td><b>" + esc(a.name) + "</b></td><td>" + tag("st-in_review", a.mode) + '</td><td class="r">' + a.calls + '</td><td class="small muted code">' + esc(a.env.join(" ")) + "</td></tr>";
    }).join("") + "</table></div></div></div>";
    h += '<div class="card p" style="margin-top:16px"><h3>Audit log, newest first</h3><div class="audit">' + V.audit.slice(0, 14).map(function (e) {
      var d = e.detail || {}, extra = d.why || d.word || d.error || d.key || (d.to ? JSON.stringify(d.to) : "") || (d.posts ? d.posts.join(", ") : "");
      return '<div class="arow"><span class="code muted">' + esc(e.at) + '</span><span class="act' + (e.action === "refused" ? " badc" : "") + '">' + esc(e.action) + "</span><span>" + esc(U[e.actor] ? U[e.actor].name : e.actor) + (e.target ? ' <span class="muted">' + esc(e.target) + "</span>" : "") + (extra ? '<div class="small muted">' + esc(String(extra).slice(0, 110)) + "</div>" : "") + '</span><span class="code muted">' + esc(e.hash) + "</span></div>";
    }).join("") + "</div></div>";
    h += '<div class="card p" style="margin-top:16px"><h3>Structured logs</h3><pre class="code logs">' + V.logs.slice(-14).map(function (l) { return esc(JSON.stringify(l)); }).join("\n") + "</pre></div></div></div>";
    return h;
  }

  return { results: results, admin: admin };
})();
