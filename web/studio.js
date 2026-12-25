// Port of cadence/studio.py: the same operations, rules and refusals, for the page.
// tests/test_parity.py runs one scenario through both and compares the state after every step.
(function (root) {
  "use strict";
  var node = typeof module !== "undefined" && module.exports;
  var Brand = node ? require("./brand.js") : root.CadenceBrand, Planner = node ? require("./planner.js") : root.CadencePlanner, Story = node ? require("./story.js") : root.CadenceStory, of = Brand.of;
  var copy = function (x) { return JSON.parse(JSON.stringify(x)); };
  var name = function (s) { return s.replace("_", " "); };
  function Denied(msg) { this.message = msg; }
  Denied.prototype = Object.create(Error.prototype);
  function deny(msg) { throw new Denied(msg); }
  var SAVED = ["posts", "log", "outbox", "banned", "ledger", "pauses", "fixes", "learned", "passed"];
  var HOW = ["edited", "correction posted", "taken down"];

  // data: {brand, url, campaign, users, week, reviews, engagement: {channel: [168]}, peak: {channel: [168]}, suggestions, state}
  function Studio(data) {
    this.d = data; this.week = data.week; this.users = data.users; this.nowAt = null; // hours since Monday 00:00, may be fractional
    this.load(data.state);
  }
  var P = Studio.prototype;
  P.state = function () { var o = {}, s = this; SAVED.forEach(function (k) { o[k] = copy(s[k]); }); return o; };
  P.load = function (st) { var s = this; SAVED.forEach(function (k) { if (k in st) s[k] = copy(st[k]); }); };
  P.kit = function (p) { return this._kit(of(p || {})); }; // the brand's rules, plus the claims, link and people of the post's article
  P._kit = function (sid) {
    var base = this.d.brand, s = this.stories().filter(function (x) { return x.id === sid; })[0] || {}, kit = Object.assign({}, base, { banned: base.banned.concat(this.banned.filter(function (w) { return base.banned.indexOf(w) < 0; })), claims: this._claims(sid), url: s.url || this.d.url, campaign: s.slug || this.d.campaign });
    return s.units ? Object.assign(kit, { units: s.units, quoted_people: base.quoted_people.concat(s.people) }) : kit;
  };
  P._claims = function (sid) { return this.ledger.claims.filter(function (c) { return of(c) === sid; }); };
  P._used = function (p) { return Brand.used(p, this._claims(of(p))); };
  P.B = function (p) { var k = this.kit(p); return Brand.make(k, null, k.url, k.campaign); };
  P.ids = function () { return Object.keys(this.posts).sort(); };
  P.post = function (pid) { return this.posts[pid] || deny("no post " + pid); };
  P._log = function (who, what, kw) { this.log.push(Object.assign({ seq: (this.log.length ? this.log[this.log.length - 1].seq : 0) + 1, at: this._clock(), who: who, what: what }, kw || {})); if (this.log.length > 1000) this.log.shift(); };
  P._sending = function (p) { if (p.sending) deny(p.id + " is being sent right now"); };
  P._seen = function (p, version) { if (version !== undefined && version !== null && version !== p.version) deny(p.id + " changed since you opened it; it is now version " + p.version); };
  P.role = function (u) { return this.users[u] ? this.users[u].role : deny(u + " has no role in the studio"); };
  P.covers = function (p) { var low = p.text.toLowerCase(); return this.ledger.key_points.filter(function (k) { return of(k) === of(p) && k.anchors.some(function (a) { return low.indexOf(a.toLowerCase()) >= 0; }); }).map(function (k) { return k.id; }); };
  P.view = function (pid) { return this.look(this.post(pid)); };
  P.look = function (p) {
    var B = this.B(p), iss = B.check(p), out = Object.assign({}, p, { issues: iss, score: B.score(iss), requires: B.requires(p), blocked: iss.some(function (i) { return i.severity === "block"; }), covers: this.covers(p), claims: this._used(p) });
    if (p.channel === "x") out.thread = B.splitThread(p.text);
    return out;
  };
  P._nextId = function () { var n = Math.max.apply(null, [0].concat(this.ids().map(function (i) { return +i.slice(2); }))) + 1; return "P-" + (n < 10 ? "0" : "") + n; };
  P._new = function (pid, d, author, by, sid) {
    return Object.assign(sid ? { story: sid } : {}, { id: pid, channel: d.channel, angle: d.angle, text: d.text, image: d.image || null, alt: d.alt === undefined ? null : d.alt, status: "draft", version: 1, approvals: {}, comments: [], slot: null, hold: null, priority: false, author: author, drafted_by: by, claude_text: d.text, history: [{ version: 1, text: d.text, alt: d.alt === undefined ? null : d.alt, by: by, note: "First draft" }] });
  };

  // ---------- writing ----------
  P.create = function (user, channel, angle, text, image, alt, sid) {
    if (this.role(user) !== "writer") deny("only the writer adds posts");
    if (!this.d.brand.channels[channel]) deny("unknown channel " + channel);
    if (!angle.trim() || !text.trim()) deny("a post needs a title and a text");
    if (sid && sid !== "S1" && !(this.ledger.stories || []).some(function (s) { return s.id === sid; })) deny("no article " + sid);
    var pid = this._nextId();
    this.posts[pid] = this._new(pid, { channel: channel, angle: angle.trim(), text: text, image: image, alt: alt }, user, user, sid === "S1" ? null : sid);
    this._log(user, "created", { post: pid });
    return this.view(pid);
  };
  P.edit = function (pid, user, text, alt, note, version) {
    var p = this.post(pid);
    if (this.role(user) !== "writer") deny("only the writer edits posts; reviewers request changes");
    if (p.status !== "draft" && p.status !== "changes_requested") deny(pid + " is " + name(p.status) + "; move it back to draft to edit");
    this._seen(p, version);
    if (text !== null && text !== undefined) p.text = text;
    if (alt !== null && alt !== undefined) p.alt = alt;
    p.version++; p.approvals = {};
    p.history.push({ version: p.version, text: p.text, alt: p.alt, by: user, note: note || "" });
    if (p.history.length > 51) p.history.splice(1, p.history.length - 51);
    this._log(user, "edited", { post: pid, version: p.version });
    return this.view(pid);
  };
  P.fix = function (pid, user, rule) {
    var p = this.post(pid), B = this.B(p);
    if (!rule) return this.edit(pid, user, B.fixAll(p), null, "Fixed all");
    var i = B.check(p).filter(function (x) { return x.rule === rule && x.fix; })[0];
    if (!i) deny("no one-click fix for " + rule);
    return this.edit(pid, user, B.applyFix(p.text, i.fix), null, "Fixed " + rule.replace(/_/g, " "));
  };
  P._version = function (pid, v) { return this.post(pid).history.filter(function (h) { return h.version === v; })[0] || deny(pid + " has no version " + v); };
  P.restore = function (pid, user, v) { var h = this._version(pid, v); return this.edit(pid, user, h.text, h.alt, "Restored version " + v); };
  P.compare = function (pid, a, b) { return Brand.diff(this._version(pid, a).text, this._version(pid, b).text); };
  P.reopen = function (pid, user) {
    var p = this.post(pid);
    if (this.role(user) !== "writer") deny("only the writer takes a post back");
    if (["in_review", "approved", "scheduled"].indexOf(p.status) < 0) deny(pid + " is " + name(p.status));
    this._sending(p);
    p.status = "draft"; p.slot = null; p.hold = null; p.approvals = {};
    this._log(user, "took back", { post: pid });
    return this.view(pid);
  };

  // ---------- review ----------
  P.submit = function (pid, user) {
    var p = this.post(pid);
    if (this.role(user) !== "writer") deny("only the writer submits posts");
    if (p.status !== "draft" && p.status !== "changes_requested") deny(pid + " is already " + name(p.status));
    var v = this.view(pid);
    if (v.blocked) deny("fix the blocking issues first: " + v.issues.filter(function (i) { return i.severity === "block"; }).map(function (i) { return i.message; }).join("; "));
    p.status = "in_review"; p.approvals = {};
    this._log(user, "submitted", { post: pid, needs: v.requires });
    return this.view(pid);
  };
  P.approve = function (pid, user, version) {
    var p = this.post(pid), r = this.role(user), v = this.view(pid);
    if (p.status !== "in_review") deny(pid + " is " + name(p.status) + ", not in review");
    if (user === p.author) deny("nobody approves their own post");
    this._seen(p, version);
    if (v.requires.indexOf(r) < 0) deny("this post needs " + v.requires.join(" and ") + " approval; " + this.users[user].name + " is " + r);
    if (v.blocked) deny("the post has blocking issues");
    p.approvals[r] = { by: user, version: p.version };
    this._log(user, "approved as " + r, { post: pid });
    if (v.requires.every(function (n) { return p.approvals[n]; })) {
      p.status = "approved";
      if (p.hold) {
        var slot = p.hold; p.hold = null;
        var why = this.slotProblems(pid, slot[0], slot[1]);
        if (why.length) p.comments.push({ by: "calendar", text: "Approved, but its held slot is gone: " + why[0] + "." });
        else { p.slot = slot; p.status = "scheduled"; }
      }
    }
    return this.view(pid);
  };
  P._sendBack = function (p) { p.status = "changes_requested"; p.slot = null; p.hold = null; p.approvals = {}; };
  P.requestChanges = function (pid, user, note) {
    var p = this.post(pid), r = this.role(user);
    if (r === "writer") deny("writers edit; reviewers request changes");
    if (r !== "brand" && r !== "legal") deny("only reviewers request changes");
    if (["in_review", "approved", "scheduled"].indexOf(p.status) < 0) deny(pid + " is " + name(p.status));
    this._sending(p);
    if (!note.trim()) deny("say what needs to change");
    p.comments.push({ by: user, text: note.trim(), version: p.version });
    this._sendBack(p);
    this._log(user, "requested changes", { post: pid, note: note.trim() });
    return this.view(pid);
  };
  P.suggest = function (kp, user) {
    var rec = this.d.suggestions[kp], s = this, by = "claude", k = this.ledger.key_points.filter(function (x) { return x.id === kp; })[0] || {};
    if (this.role(user) !== "writer") deny("only the writer asks for drafts");
    if (!rec && k.sentence) { rec = Story.fromPoint(k, this._kit(of(k))); by = "article"; }
    if (!rec) deny("no suggestion for " + kp);
    var on = this.ids().filter(function (i) { return s.covers(s.posts[i]).indexOf(kp) >= 0; });
    if (on.length) deny(kp + " is already covered by " + on.join(", "));
    var pid = this._nextId();
    this.posts[pid] = this._new(pid, rec, "nora", by, k.story);
    this._log(by, "drafted", { post: pid, key_point: kp });
    return this.view(pid);
  };

  // ---------- articles ----------
  P.stories = function () { return [{ id: "S1", url: this.d.url, slug: this.d.campaign, source: this.ledger.source }].concat(this.ledger.stories || []); };
  P.addStory = function (user, title, url, text, author) {
    if (this.role(user) !== "writer") deny("only the writer adds articles");
    var art, L = this.ledger, s = this;
    try {
      art = Story.read(title, url, text, author);
      if (this.stories().some(function (x) { return x.url === art.url; })) throw new Error("this article is already here");
    } catch (e) { deny(e.message); }
    var made = Story.compose(art, "S" + ((L.stories || []).length + 2), L.claims.length, L.key_points.length), id = made.story.id;
    L.stories = (L.stories || []).concat([made.story]); L.claims = L.claims.concat(made.claims); L.key_points = L.key_points.concat(made.key_points);
    var posts = Story.drafts(made.story, made.key_points, this._kit(id)).map(function (d) { var pid = s._nextId(); s.posts[pid] = s._new(pid, d, user, "article", id); return pid; });
    this._log(user, "added an article", { title: art.title, posts: posts });
    return { id: id, claims: made.claims.length, key_points: made.key_points.length, posts: posts, by: "article" };
  };

  // ---------- rules learned from review ----------
  P.banHits = function (word) { var s = this, B = this.B(); return this.ids().filter(function (i) { return B.find(word, s.posts[i].text).length || B.find(word, s.posts[i].alt || "").length; }).map(function (i) { return { id: i, status: s.posts[i].status }; }); };
  P.learnedRules = function () {
    var s = this, gone = Object.create(null), kit = this.kit(), B = this.B(), kept = [], out = [];
    this.ids().forEach(function (pid) {
      var p = s.posts[pid], mine = [];
      p.comments.forEach(function (c) {
        var h = p.history.filter(function (x) { return x.version === c.version; })[0];
        if (!h || h.version >= p.version) return;
        var left = Story.phrases(p.text);
        Story.phrases(h.text).forEach(function (g) { if (left.indexOf(g) < 0 && mine.indexOf(g) < 0) mine.push(g); });
      });
      mine.forEach(function (g) { (gone[g] = gone[g] || []).push(pid); });
    });
    this.stories().forEach(function (x) { kept = kept.concat([x.source.title], x.source.paragraphs); });
    this.ids().forEach(function (i) { if (["approved", "scheduled", "published"].indexOf(s.posts[i].status) >= 0) kept.push(s.posts[i].text); });
    var known = kit.banned.concat(kit.absolute, this.passed);
    Object.keys(gone).filter(function (g) { return gone[g].length > 1; }).sort(function (a, b) { return gone[b].length - gone[a].length || b.split(" ").length - a.split(" ").length || (a < b ? -1 : 1); }).forEach(function (g) {
      if (known.indexOf(g) >= 0 || kept.some(function (t) { return B.find(g, t).length; })) return;
      if (out.some(function (o) { return (" " + o.word + " ").indexOf(" " + g + " ") >= 0 && gone[g].every(function (p) { return o.posts.indexOf(p) >= 0; }); })) return;
      out.push({ word: g, posts: gone[g], hits: s.banHits(g) });
    });
    return out.slice(0, 3);
  };
  P.passRule = function (user, word) {
    if (this.role(user) !== "brand") deny("the brand lead decides on rules");
    if (!this.learnedRules().some(function (r) { return r.word === word; })) deny("that rule isn't suggested");
    this.passed.push(word);
    this._log(user, "turned down a rule", { word: word });
    return { word: word };
  };

  // ---------- claims ----------
  P.claim = function (cid) { return this.ledger.claims.filter(function (c) { return c.id === cid; })[0] || deny("no claim " + cid); };
  P.correctClaim = function (cid, user, value, why, carry) {
    var r = this.role(user);
    if (r !== "brand" && r !== "legal") deny("brand or legal corrects claims");
    if (!why.trim()) deny("say why the claim changes");
    var old = this.claim(cid).value;
    try { this.ledger = Brand.correct(this.ledger, cid, value, user, why.trim()); } catch (e) { deny(e.message); }
    var now = this.claim(cid).value;
    this._log(user, "corrected a claim", { claim: cid, was: old, now: now });
    return this._spread(cid, old, now, old + " was corrected to " + now + ". " + why.trim(), carry);
  };
  P.withdrawClaim = function (cid, user, why) {
    var r = this.role(user);
    if (r !== "brand" && r !== "legal") deny("brand or legal withdraws claims");
    if (!why.trim()) deny("say why the claim is withdrawn");
    var c = this.claim(cid);
    try { this.ledger = Brand.withdraw(this.ledger, cid, user, why.trim()); } catch (e) { deny(e.message); }
    this._log(user, "withdrew a claim", { claim: cid, was: c.value });
    return this._spread(cid, c.value, null, (c.kind === "number" ? c.value : "The quote from " + (c.speaker || "the article")) + " was withdrawn. " + why.trim());
  };
  P._spread = function (cid, old, now, text, carry) {
    var s = this, pulled = [], live = [], carried = [];
    this.ids().forEach(function (pid) {
      var p = s.posts[pid], said = s._used(p).filter(function (u) { return u.id === cid; }), stale = said.filter(function (u) { return u.state !== "current"; });
      if (p.status === "published" && said.length) { if (s._liveFix(pid, cid, stale.length ? (s.claim(cid).kind === "number" ? stale[0].value : old) : now, now)) live.push(pid); }
      else if (stale.length && ["in_review", "approved", "scheduled"].indexOf(p.status) >= 0 && !p.sending) { p.comments.push({ by: "claims", text: text }); if (carry && s._carry(p, stale)) carried.push(pid); else { s._sendBack(p); pulled.push(pid); } }
    });
    return carry ? { pulled: pulled, live: live, carried: carried } : { pulled: pulled, live: live };
  };
  P._carry = function (p, stale) { // the new number as a new version, back in review with its slot held
    var c = this.claim(stale[0].id), text = p.text, alt = p.alt;
    stale.forEach(function (u) { text = Brand.putNumber(text, u.value, Brand.spelled(c)); if (alt) alt = Brand.putNumber(alt, u.value, Brand.spelled(c)); });
    if (this.B(p).check(Object.assign({}, p, { text: text, alt: alt })).some(function (i) { return i.severity === "block"; })) return false;
    p.text = text; p.alt = alt; p.version++;
    p.status = "in_review"; p.approvals = {}; p.hold = p.slot || p.hold; p.slot = null;
    p.history.push({ version: p.version, text: text, alt: alt, by: "claims", note: stale[0].value + " corrected to " + c.value });
    if (p.history.length > 51) p.history.splice(1, p.history.length - 51);
    this._log("claims", "corrected", { post: p.id, version: p.version });
    return true;
  };
  P.impact = function (cid, value) { // what a correction would do, worked out by making it and taking it back
    var s = this, before = this.state(), was = this.claim(cid).value, lead = Object.keys(this.users).filter(function (u) { return s.users[u].role === "brand"; })[0];
    try {
      var r = this.correctClaim(cid, lead, value, "preview", true), late = this.reviewForecast(), out = [];
      this.ids().forEach(function (pid) {
        var p = s.posts[pid], old = before.posts[pid], item = { id: pid, status: old.status, slot: old.slot || old.hold };
        if (r.carried.indexOf(pid) >= 0) out.push(Object.assign(item, { action: "carry", needs: s.B(p).requires(p), diff: Brand.diff(old.text, p.text), late: !!p.hold && late[pid][0] > Planner.ab(p.hold) }));
        else if (r.live.indexOf(pid) >= 0) out.push(Object.assign(item, { action: "live", reply: s.correction(s.fixes.filter(function (f) { return f.post === pid && f.claim === cid && f.status === "open"; })[0]) }));
        else if (r.pulled.indexOf(pid) >= 0) out.push(Object.assign(item, { action: "back" }));
        else if ((p.status === "draft" || p.status === "changes_requested") && s._used(p).some(function (u) { return u.id === cid && u.state !== "current"; })) out.push(Object.assign(item, { action: "draft" }));
      });
      return { claim: cid, from: was, to: this.claim(cid).value, posts: out };
    } finally { this.load(before); }
  };
  P.correction = function (f) { // the public note for a live post
    var c = this.claim(f.claim), num = c.kind === "number";
    return (num ? "Correction: this post said " + f.was + "." : "Correction: this post quotes a statement we have withdrawn.") + (f.now ? " The right number is " + Brand.spelled(c) + "." : num ? " We have withdrawn that number." : "") +
      " " + this.B(this.post(f.post)).utm(this.post(f.post).channel);
  };
  P._liveFix = function (pid, cid, says, now) { // at most one open fix per published post and claim
    var mine = this.fixes.filter(function (f) { return f.post === pid; });
    if (mine.some(function (f) { return f.how === "taken down"; })) return false;
    mine = mine.filter(function (f) { return f.claim === cid; });
    var done = mine.filter(function (f) { return f.how === "edited" || f.how === "correction posted"; }), open = mine.filter(function (f) { return f.status === "open"; })[0];
    if (done.length) says = done[done.length - 1].now; // someone changed the live post since
    if (says === now) { if (open) { open.status = "done"; open.how = "no longer needed"; } return false; }
    if (open) open.now = now;
    else this.fixes.push({ id: "F" + (this.fixes.length + 1), post: pid, claim: cid, was: says, now: now, status: "open", how: null, by: null });
    return true;
  };
  P.closeFix = function (fid, user, how) {
    var f = this.fixes.filter(function (x) { return x.id === fid; })[0] || deny("no fix " + fid);
    if (HOW.indexOf(how) < 0) deny("say how it was fixed: " + HOW.join(", "));
    if (f.status !== "open") deny("already closed");
    this.role(user);
    f.status = "done"; f.how = how; f.by = user;
    this._log(user, "fixed a live post", { post: f.post, how: how });
    return Object.assign({}, f);
  };

  // ---------- calendar ----------
  P.score = function (c, d, h) { var a = d * 24 + h; return Math.floor(this.d.engagement[c][a] * this.learned[c][this.d.peak[c][a]] * 1000 + 0.5); };
  P.scores = function () { var s = this, o = {}; Object.keys(this.d.brand.channels).forEach(function (c) { o[c] = []; for (var a = 0; a < s.week.days.length * 24; a++) o[c].push(s.score(c, Math.floor(a / 24), a % 24)); }); return o; };
  P._clock = function () { return this.nowAt === null ? null : Math.floor(this.nowAt); };
  P._gates = function (p, reviews) { var e = Brand.embargo(p, this._claims(of(p))), out = e ? [[Planner.ab(e.slot), e.why]] : []; if (reviews && reviews[p.id]) out.push(reviews[p.id]); return out; };
  P.reviewForecast = function () {
    var s = this, now = this._clock(), n = this.week.days.length, d0 = now === null ? 0 : Math.floor(now / 24) + (now - Math.floor(now / 24) * 24 >= 17 ? 1 : 0), open = [], queue = { brand: 0, legal: 0 }, out = {};
    for (var d = Math.max(d0, 0); d < n; d++) if (d < 5 && !this.week.blackout[String(d)]) open.push(d);
    this.ids().forEach(function (pid) {
      var p = s.posts[pid];
      if (p.status !== "in_review") return;
      s.B(p).requires(p).forEach(function (r) {
        if (p.approvals[r]) return;
        var k = Math.floor(queue[r]++ / s.d.reviews[r]), a = k < open.length ? open[k] * 24 + 17 : n * 24;
        if (!out[pid] || a > out[pid][0]) out[pid] = [a, r + " review isn't expected"];
      });
    });
    return out;
  };
  P.problem = function (movable, rules, reviews, start) {
    var s = this, week = Object.assign({}, this.week), now = this._clock(), names = {}, posts = [];
    ["max_per_day", "min_gap_hours"].forEach(function (k) { if (rules && rules[k] !== undefined) week[k] = rules[k]; });
    if (start !== null && start !== undefined) now = now === null ? start - 1 : Math.max(now, start - 1);
    Object.keys(this.d.brand.channels).forEach(function (c) { names[c] = s.d.brand.channels[c].name; });
    this.ids().forEach(function (pid) {
      var p = s.posts[pid], slot = p.slot || p.hold, mv = (movable || []).indexOf(pid) >= 0;
      if (!slot && !mv) return;
      posts.push({ id: pid, channel: p.channel, points: s.covers(p), priority: p.priority, slot: slot ? Planner.ab(slot) : null, movable: mv, gates: s._gates(p, reviews) });
    });
    return { week: week, now: now, names: names, scores: this.scores(), posts: posts };
  };
  function others(prob) { return prob.posts.filter(function (q) { return q.slot !== null; }).map(function (q) { return [q.id, q.channel, q.slot]; }); }
  function own(prob, pid) { return prob.posts.filter(function (q) { return q.id === pid; })[0]; }
  P.slotProblems = function (pid, d, h) {
    if (!Number.isInteger(d) || !Number.isInteger(h) || d < 0 || d >= this.week.days.length || h < 0 || h >= 24) return ["that isn't an hour of the campaign week"];
    var prob = this.problem([pid]);
    return Planner.whyNot(prob, own(prob, pid), d * 24 + h, others(prob));
  };
  P.slotMap = function (pid) { // every hour of the week at once, for dragging
    var prob = this.problem([pid]), p = own(prob, pid), o = others(prob), out = [];
    for (var a = 0; a < this.week.days.length * 24; a++) out.push(Planner.whyNot(prob, p, a, o));
    return out;
  };
  P._mayPlan = function (u) { var r = this.role(u); if (r !== "writer" && r !== "brand") deny(r === "legal" ? "legal approves; it doesn't schedule" : "the writer and the brand lead schedule"); };
  P.schedule = function (pid, user, d, h) {
    var p = this.post(pid);
    this._mayPlan(user);
    if (p.status !== "approved" && p.status !== "scheduled") deny(pid + " is " + name(p.status) + "; only approved posts can be scheduled");
    this._sending(p);
    var bad = this.slotProblems(pid, d, h);
    if (bad.length) deny("can't schedule there: " + bad.join("; "));
    p.slot = [d, h]; p.status = "scheduled";
    this._log(user, "scheduled", { post: pid, day: this.week.days[d], hour: h });
    return this.view(pid);
  };
  P.holdSlot = function (pid, user, d, h) {
    var p = this.post(pid);
    this._mayPlan(user);
    if (p.status !== "in_review") deny(pid + " is " + name(p.status) + "; a slot is held for posts in review");
    var bad = this.slotProblems(pid, d, h);
    if (bad.length) deny("can't hold that slot: " + bad.join("; "));
    p.hold = [d, h];
    this._log(user, "held a slot", { post: pid, day: this.week.days[d], hour: h });
    return this.view(pid);
  };
  P.unschedule = function (pid, user) {
    var p = this.post(pid);
    this._mayPlan(user); this._sending(p);
    if (p.status !== "scheduled" && !p.hold) deny(pid + " has no slot");
    if (p.status === "scheduled") p.status = "approved";
    p.slot = null; p.hold = null;
    this._log(user, "took off the calendar", { post: pid });
    return this.view(pid);
  };
  P.setPriority = function (pid, user, on) { this._mayPlan(user); this.post(pid).priority = !!on; this._log(user, on ? "marked as priority" : "no longer priority", { post: pid }); return this.view(pid); };
  P.bestSlots = function (pid, n) {
    var s = this, p = this.post(pid), map = this.slotMap(pid), out = [];
    map.forEach(function (bad, a) { if (!bad.length) out.push({ day: Math.floor(a / 24), hour: a % 24, engagement: s.score(p.channel, Math.floor(a / 24), a % 24) / 1000 }); });
    out.sort(function (a, b) { return b.engagement - a.engagement || a.day - b.day || a.hour - b.hour; });
    return out.slice(0, n || 3);
  };

  // ---------- plans ----------
  P._base = function (pid) { var p = this.posts[pid], s = p.slot || p.hold; return [p.status, p.version, s ? Planner.ab(s) : null]; };
  P.makePlan = function (user, kind, o) {
    var s = this, out, ids; o = o || {};
    this._mayPlan(user);
    if (kind === "shift") {
      ids = (o.posts || []).filter(function (i) { return s.posts[i] && (s.posts[i].status === "scheduled" || s.posts[i].hold); });
      if (!ids.length) deny("pick posts that have a slot");
      out = { moves: Planner.shift(this.problem(ids), ids, o.hours || 0, o.snap).map(function (m) { m.share = null; return m; }), optimal: null };
    } else if (kind === "plan" || kind === "resume") {
      var want = ["approved"].concat(o.rearrange ? ["scheduled"] : [], o.in_review ? ["in_review"] : []);
      ids = kind === "resume" ? this.displaced(o.start, o.channels) : this.ids().filter(function (i) { return want.indexOf(s.posts[i].status) >= 0 && !s.posts[i].sending && (!o.posts || o.posts.indexOf(i) >= 0); });
      var r = Planner.plan(this.problem(ids, o.rules, kind === "plan" && o.in_review ? this.reviewForecast() : null, o.start));
      out = { moves: r.moves.map(function (m) { m.ok = m.to !== null; return m; }), optimal: r.optimal };
    } else deny("unknown plan " + kind);
    out.moves.sort(function (a, b) { return (a.to === null) - (b.to === null) || (a.to || 0) - (b.to || 0) || (a.id < b.id ? -1 : 1); });
    out.moves.forEach(function (m) { m.base = s._base(m.id); });
    return Object.assign(out, { kind: kind, start: o.start === undefined ? null : o.start, channels: o.channels || null, rules: o.rules || {} });
  };
  P.displaced = function (start, channels) {
    var s = this, lim = this._clock();
    lim = Math.max(lim === null ? -1 : lim, start === null || start === undefined ? -1 : start - 1);
    return this.ids().filter(function (i) { var p = s.posts[i]; return p.status === "scheduled" && (!channels || channels.indexOf(p.channel) >= 0) && !p.sending && Planner.ab(p.slot) <= lim; });
  };
  P.applyPlan = function (user, plan, only) {
    var s = this;
    this._mayPlan(user);
    var moves = plan.moves.filter(function (m) { return m.ok && (!only || only.indexOf(m.id) >= 0); });
    var stale = moves.filter(function (m) { return !s.posts[m.id] || JSON.stringify(s._base(m.id)) !== JSON.stringify(m.base) || s.posts[m.id].sending; });
    if (stale.length) deny(stale.map(function (m) { return m.id; }).join(", ") + " changed since this plan was made; plan again");
    var before = this.state(), undo = moves.map(function (m) { return { id: m.id, from: m.to, to: m.base[2], status: m.base[0] }; });
    moves.forEach(function (m) { s.posts[m.id].slot = null; s.posts[m.id].hold = null; });
    try {
      moves.forEach(function (m) {
        var p = s.posts[m.id], prob = s.problem([m.id], plan.rules), bad = Planner.whyNot(prob, own(prob, m.id), m.to, others(prob));
        if (bad.length) deny(m.id + " doesn't fit any more: " + bad[0]);
        if (p.status === "in_review") p.hold = Planner.sl(m.to); else { p.slot = Planner.sl(m.to); p.status = "scheduled"; }
      });
    } catch (e) { this.load(before); throw e; }
    if (plan.kind === "resume") this.displaced(null, plan.channels).forEach(function (i) { s.posts[i].slot = null; s.posts[i].status = "approved"; });
    var moved = moves.filter(function (m) { return m.to !== m.base[2]; }).map(function (m) { return m.id; });
    this._log(user, { plan: "planned", shift: "moved", resume: "resumed" }[plan.kind], { posts: moved });
    return { moved: moved, undo: undo };
  };

  // ---------- pause ----------
  P.paused = function (c) { return this.pauses.filter(function (p) { return !p.ended && p.channels.indexOf(c) >= 0; })[0] || null; };
  P.pause = function (user, channels, why) {
    var s = this;
    this.role(user);
    channels = Object.keys(this.d.brand.channels).filter(function (c) { return channels.indexOf(c) >= 0; });
    if (!channels.length || !why.trim()) deny("pick channels and say why");
    channels = channels.filter(function (c) { return !s.paused(c); });
    if (!channels.length) deny("already paused");
    var p = { id: "H" + (this.pauses.length + 1), channels: channels, why: why.trim(), by: user, since: this._clock(), ended: false };
    this.pauses.push(p);
    this._log(user, "paused", { channels: channels, why: why.trim() });
    return Object.assign({}, p);
  };
  P.resume = function (user, id) {
    var r = this.role(user);
    if (r !== "brand" && r !== "admin") deny("the brand lead or an admin resumes sending");
    var p = this.pauses.filter(function (x) { return x.id === id && !x.ended; })[0] || deny("that pause has already ended");
    p.ended = true;
    this._log(user, "resumed", { channels: p.channels });
    return Object.assign({}, p);
  };

  var api = { Studio: Studio, Denied: Denied, HOW: HOW };
  if (node) module.exports = api; else root.CadenceStudio = api;
})(this);
