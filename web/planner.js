// Port of cadence/planner.py and cadence/model.py. tests/test_parity.py requires the same plans, reasons and numbers.
(function (root) {
  "use strict";
  var MOVE_COST = 40, UNPLACED = -2000, NODES = 120000, BAD = -1000000;
  var div = function (a, b) { return Math.floor(a / b); };
  function ab(s) { return s[0] * 24 + s[1]; }
  function sl(a) { return [div(a, 24), a % 24]; }
  function hh(h) { return (h < 10 ? "0" : "") + h + ":00"; }
  function hhmm(days, s) { return days[s[0]].split(" ")[0] + " " + hh(s[1]); }
  function channelGap(g) { return g < 48 ? div(180 * (48 - g), 48) : 0; }
  function topicGap(g) { return g < 24 ? div(60 * (24 - g), 24) : 0; }
  function overlap(p, q) { return p.points.some(function (k) { return q.points.indexOf(k) >= 0; }); }
  function byId(a, b) { return a.id < b.id ? -1 : a.id > b.id ? 1 : 0; }

  function fixedProblems(prob, p, a) {
    var w = prob.week, d = div(a, 24), h = a - d * 24, out = [];
    if (prob.now !== null && a <= prob.now) out.push("that time has passed");
    if (w.blackout[String(d)]) out.push(w.blackout[String(d)]);
    if (!(w.window[0] <= h && h < w.window[1])) out.push("outside the " + w.window[0] + ":00 to " + w.window[1] + ":00 posting window");
    p.gates.forEach(function (g) { if (a < g[0]) out.push(g[0] < w.days.length * 24 ? g[1] + " until " + hhmm(w.days, sl(g[0])) : g[1] + " this week"); });
    return out;
  }
  function pairProblems(prob, p, a, others) {
    var w = prob.week, out = [], same = others.filter(function (o) { return o[1] === p.channel && o[0] !== p.id; });
    if (same.filter(function (o) { return div(o[2], 24) === div(a, 24); }).length >= w.max_per_day) out.push("already " + w.max_per_day + " " + prob.names[p.channel] + " post" + (w.max_per_day === 1 ? "" : "s") + " that day");
    same.forEach(function (o) { if (div(o[2], 24) === div(a, 24) && Math.abs(o[2] - a) < w.min_gap_hours) out.push("less than " + w.min_gap_hours + " hours after " + o[0] + " on the same channel"); });
    return out;
  }
  function whyNot(prob, p, a, others) { return fixedProblems(prob, p, a).concat(pairProblems(prob, p, a, others)); }
  function value(prob, p, a) { var s = prob.scores[p.channel][a]; return p.priority ? div(s * 3, 2) : s; }
  function crowding(p, a, q, b) { var g = Math.abs(a - b); return p.channel === q.channel ? channelGap(g) : overlap(p, q) ? topicGap(g) : 0; }
  function total(prob, at) {
    var ps = prob.posts.filter(function (p) { return p.id in at; }), t = 0;
    ps.forEach(function (p, i) {
      var a = at[p.id];
      if (a === null) { t += UNPLACED; return; }
      t += value(prob, p, a) - (p.movable && p.slot !== null && p.slot !== a ? MOVE_COST : 0);
      for (var j = i + 1; j < ps.length; j++) if (at[ps[j].id] !== null) t -= crowding(p, a, ps[j], at[ps[j].id]);
    });
    return t;
  }

  function plan(prob, limit) {
    if (limit === undefined) limit = NODES;
    var w = prob.week, hours = [], i;
    for (i = 0; i < w.days.length * 24; i++) if (w.window[0] <= i % 24 && i % 24 < w.window[1]) hours.push(i);
    var fixed = prob.posts.filter(function (p) { return !p.movable && p.slot !== null; }), todo = prob.posts.filter(function (p) { return p.movable; });
    function after(vals, p, q, b) {
      var same = p.channel === q.channel, topic = overlap(p, q);
      if (!same && !topic) return vals;
      return vals.map(function (v, i) {
        if (v <= BAD) return v;
        var a = hours[i], g = Math.abs(a - b);
        if (same) return div(a, 24) === div(b, 24) && g < w.min_gap_hours ? BAD : v - channelGap(g);
        return v - topicGap(g);
      });
    }
    function dayFull(vals, p, placed) {
      var n = {}, any = false;
      placed.forEach(function (o) { if (o[0].channel === p.channel) { var d = div(o[1], 24); n[d] = (n[d] || 0) + 1; if (n[d] >= w.max_per_day) any = true; } });
      return any ? vals.map(function (v, i) { return n[div(hours[i], 24)] >= w.max_per_day ? BAD : v; }) : vals;
    }
    var start = {}, placed0 = fixed.map(function (q) { return [q, q.slot]; });
    todo.forEach(function (p) {
      var vals = hours.map(function (a) { return fixedProblems(prob, p, a).length ? BAD : value(prob, p, a) - (p.slot !== null && p.slot !== a ? MOVE_COST : 0); });
      placed0.forEach(function (o) { vals = after(vals, p, o[0], o[1]); });
      start[p.id] = dayFull(vals, p, placed0);
    });
    function max(vals) { var m = -Infinity; for (var i = 0; i < vals.length; i++) if (vals[i] > m) m = vals[i]; return m; }
    function top(vals) { return Math.max(max(vals), UNPLACED); }
    var order = todo.slice().sort(function (a, b) { return top(start[b.id]) - top(start[a.id]) || byId(a, b); });
    function place(p, placed) {
      var vals = start[p.id];
      placed.forEach(function (o) { vals = after(vals, p, o[0], o[1]); });
      vals = dayFull(vals, p, placed0.concat(placed));
      var v = max(vals);
      return v > UNPLACED ? hours[vals.indexOf(v)] : null;
    }
    var at = {}, base = {};
    function placedNow(skip) { return order.filter(function (q) { return q !== skip && at[q.id] !== undefined && at[q.id] !== null; }).map(function (q) { return [q, at[q.id]]; }); }
    order.forEach(function (p) { at[p.id] = place(p, placedNow(p)); });
    fixed.forEach(function (q) { base[q.id] = q.slot; });
    var best = total(prob, Object.assign({}, base, at));
    for (var round = 0; round < 8; round++) {
      var changed = false;
      order.forEach(function (p) {
        var old = at[p.id];
        at[p.id] = place(p, placedNow(p));
        var v = total(prob, Object.assign({}, base, at));
        if (v > best) { best = v; changed = true; } else at[p.id] = old;
      });
      if (!changed) break;
    }
    var floor = total(prob, base), state = { best: best - floor, at: Object.assign({}, at), nodes: 0, cut: false };
    function search(k, got, chosen, vals) {
      if (k === order.length) { if (got > state.best) { state.best = got; state.at = Object.assign({}, chosen); } return; }
      var p = order[k], rest = order.slice(k + 1), mine = vals[p.id];
      var options = hours.map(function (_, i) { return i; }).sort(function (a, b) { return mine[b] - mine[a] || a - b; });
      var others = rest.reduce(function (s, q) { return s + top(vals[q.id]); }, 0);
      options.push(null);
      for (var x = 0; x < options.length; x++) {
        var i = options[x], v = i === null ? UNPLACED : mine[i];
        if (v <= BAD) continue;
        if (got + v + others <= state.best) { if (i === null) return; continue; }
        state.nodes++;
        if (state.nodes > limit) { state.cut = true; return; }
        var nxt = vals;
        if (i !== null) {
          var a = hours[i], now = placed0.concat(order.slice(0, k).filter(function (q) { return chosen[q.id] !== null; }).map(function (q) { return [q, chosen[q.id]]; }), [[p, a]]);
          nxt = {};
          rest.forEach(function (q) { nxt[q.id] = dayFull(after(vals[q.id], q, p, a), q, now); });
        }
        chosen[p.id] = i === null ? null : hours[i];
        search(k + 1, got + v, chosen, nxt);
        if (state.cut) return;
      }
    }
    search(0, 0, {}, start);
    var slots = {};
    todo.forEach(function (p) { slots[p.id] = state.at[p.id]; });
    return { slots: slots, value: state.best, optimal: !state.cut, nodes: state.nodes, moves: todo.map(function (p) { return explain(prob, p, slots); }) };
  }

  function explain(prob, p, slots) {
    var days = prob.week.days, w = prob.week, where = {}, by = {};
    prob.posts.forEach(function (q) { where[q.id] = q.id in slots ? slots[q.id] : q.slot; by[q.id] = q; });
    var others = prob.posts.filter(function (q) { return q.id !== p.id && where[q.id] !== null; }).map(function (q) { return [q.id, q.channel, where[q.id]]; });
    var to = slots[p.id], old = p.slot, out = { id: p.id, from: old, to: to, share: null, why: "" }, sc = prob.scores[p.channel], hours = [];
    for (var i = 0; i < sc.length; i++) if (w.window[0] <= i % 24 && i % 24 < w.window[1]) hours.push(i);
    var peak = Math.max.apply(null, hours.map(function (a) { return sc[a]; }));
    if (to === null) { out.why = "No free slot is left this week"; return out; }
    out.share = div(sc[to] * 200 + peak, 2 * peak);
    if (old !== null && old !== to) {
      var bad = whyNot(prob, p, old, others), gain = div((sc[to] - sc[old]) * 100, Math.max(1, sc[old]));
      if (bad.length) out.why = hhmm(days, sl(old)) + ": " + bad[0];
      else if (gain > 0) out.why = gain + "% more engagement expected";
      else { var n = others.slice().sort(function (a, b) { return Math.abs(a[2] - old) - Math.abs(b[2] - old) || (a[0] < b[0] ? -1 : 1); })[0]; out.why = "More room after " + n[0]; }
      return out;
    }
    var better = hours.filter(function (a) { return sc[a] > sc[to]; }).sort(function (a, b) { return sc[b] - sc[a] || a - b; });
    var ahead = better.filter(function (a) { return prob.now === null || a > prob.now; });
    if (!ahead.length) { out.why = "Best hour " + (better.length ? "left" : "of the week") + " on " + prob.names[p.channel]; return out; }
    var a = ahead[0], no = whyNot(prob, p, a, others);
    if (no.length) out.why = hhmm(days, sl(a)) + " is better, but " + no[0];
    else if (old === to) out.why = "Moving it gains too little";
    else {
      var near = others.slice().sort(function (x, y) { return crowding(p, a, by[y[0]], y[2]) - crowding(p, a, by[x[0]], x[2]) || (x[0] > y[0] ? -1 : 1); })[0];
      out.why = hhmm(days, sl(a)) + " is better, but close to " + near[0];
    }
    return out;
  }

  function shift(prob, ids, delta, snap) {
    var n = prob.week.days.length * 24, done = [], out = [];
    var todo = prob.posts.filter(function (p) { return ids.indexOf(p.id) >= 0 && p.slot !== null; }).sort(function (a, b) { return a.slot - b.slot || byId(a, b); });
    prob.posts.forEach(function (p) { if (ids.indexOf(p.id) < 0 && p.slot !== null) done.push([p.id, p.channel, p.slot]); });
    todo.forEach(function (p) {
      var want = p.slot + delta, bad = want >= 0 && want < n ? whyNot(prob, p, want, done) : ["outside the campaign week"], to = want;
      if (bad.length && snap) {
        to = null;
        for (var a = 0; a < n; a++) if (!whyNot(prob, p, a, done).length && (to === null || Math.abs(a - want) < Math.abs(to - want))) to = a;
      }
      out.push({ id: p.id, from: p.slot, to: to, why: bad.length ? bad[0] : "", ok: to !== null && (!!snap || !bad.length) });
      if (to !== null && to >= 0 && to < n) done.push([p.id, p.channel, to]);
    });
    return out;
  }

  // ---------- model ----------
  var PRIOR = 0.30, NOISE = 0.45, Z80 = 1.2816;
  function r2(x) { return Math.round(x * 100) / 100; }
  function posterior(ratios) {
    var prec = 1 / (PRIOR * PRIOR) + ratios.length / (NOISE * NOISE);
    var mean = ratios.reduce(function (s, r) { return s + Math.log(Math.min(Math.max(r, 1 / 3), 3)); }, 0) / (NOISE * NOISE) / prec, sd = Math.sqrt(1 / prec);
    return { n: ratios.length, mean: mean, sd: sd, mult: r2(Math.exp(mean)), lo: r2(Math.exp(mean - Z80 * sd)), hi: r2(Math.exp(mean + Z80 * sd)) };
  }
  function phi(z) {
    var t = 1 / (1 + 0.2316419 * Math.abs(z));
    var p = 1 - Math.exp(-z * z / 2) / Math.sqrt(2 * Math.PI) * t * (0.31938153 + t * (-0.356563782 + t * (1.781477937 + t * (-1.821255978 + t * 1.330274429))));
    return z >= 0 ? p : 1 - p;
  }
  function chanceBetter(baseA, a, baseB, b, samePeak) {
    var d = Math.log(baseA) - Math.log(baseB);
    if (samePeak) return d > 0 ? 100 : d < 0 ? 0 : 50;
    return Math.floor(100 * phi((d + a.mean - b.mean) / Math.hypot(a.sd, b.sd)) + 0.5);
  }
  function advice(peaks, posts) {
    var best = 0, test = null;
    posts.forEach(function (p, i) { if (peaks[i][2] * p.mult > peaks[best][2] * posts[best].mult) best = i; });
    posts.forEach(function (p, i) { if (i !== best && p.n < 4 && peaks[i][2] * p.hi > peaks[best][2] * posts[best].mult && (test === null || peaks[i][2] * p.hi > peaks[test][2] * posts[test].hi)) test = i; });
    return { best: best, test: test };
  }
  var api = { ab: ab, sl: sl, hh: hh, plan: plan, shift: shift, whyNot: whyNot, total: total, posterior: posterior, chanceBetter: chanceBetter, advice: advice };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.CadencePlanner = api;
})(this);
