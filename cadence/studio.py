"""The content studio: posts, approvals, scheduling and publishing.

Claude drafts posts from the article (recorded.json offline). Code checks every
post against the brand kit, decides who must approve it, plans time slots
within the calendar rules (planner.py), keeps every version, and hands approved posts to a publisher that
retries safely. Nothing publishes without the approvals its content requires.
"""
import copy
import json
import math
from pathlib import Path

from . import brand, claims, planner, story, versions
from .claims import of
from .data import BRAND, CAMPAIGN, KEY_POINTS, REVIEWS_PER_DAY, SOURCE, SOURCE_URL, USERS, WEEK

RECORDED = json.loads((Path(__file__).parent / "recorded.json").read_text())


class Denied(Exception):
    pass


# ---------------------------------------------------------------- engagement history

PEAKS = {  # (weekday set, hour, weight): when each channel's audience has engaged most, from 26 weeks of history
    "linkedin": [((0, 1, 2, 3), 8.5, 1.0), ((1, 2), 12, .7), ((0, 1, 2, 3, 4), 17, .45)],
    "instagram": [((0, 1, 2, 3, 4), 19, .9), ((5, 6), 11, 1.0), ((2,), 12.5, .5)],
    "x": [((0, 1, 2, 3, 4), 9, .8), ((0, 1, 2, 3, 4), 12.5, 1.0), ((0, 1, 2, 3), 17.5, .6)],
}


def engagement(channel, day, hour):
    s = 0.08
    for days, h, w in PEAKS[channel]:
        if day in days:
            s += w * math.exp(-((hour - h) ** 2) / 2.2)
    return round(min(1.0, s), 3)


def peak_of(channel, day, hour):
    """Which of the channel's audience peaks a slot rides on (the strongest one at that hour)."""
    best, idx = 0, 0
    for i, (days, h, w) in enumerate(PEAKS[channel]):
        v = w * math.exp(-((hour - h) ** 2) / 2.2) if day in days else 0
        if v > best:
            best, idx = v, i
    return idx


def name(status):
    return status.replace("_", " ")


# ---------------------------------------------------------------- the studio

class Studio:
    def __init__(self, recorded=None, week=None):
        self.week = copy.deepcopy(week or WEEK)
        self.week["blackout"] = {str(k): v for k, v in self.week["blackout"].items()}
        rec = recorded or RECORDED
        self.posts = {}
        for pid, d in rec.items():
            if pid.startswith("suggest:"):
                continue
            self.posts[pid] = self._new(pid, d)
        self.recorded = rec
        self.log = []
        self.outbox = []
        self.failures = {}  # post id -> number of times the API should fail first
        self.banned = []    # words the brand lead added to the kit
        self.ledger = {"claims": copy.deepcopy(BRAND["claims"]), "source": copy.deepcopy(SOURCE), "key_points": copy.deepcopy(KEY_POINTS), "changes": [], "stories": []}
        self.passed = []    # suggested rules the brand lead turned down
        self.pauses = []    # [{id, channels, why, by, since, ended}]
        self.fixes = []     # published posts that state something since corrected: [{id, post, claim, was, now, status, how, by}]
        self.learned = {c: [1.0] * len(PEAKS[c]) for c in PEAKS}  # what results say about each audience peak (model.py)
        self.now = None     # callable returning (day, hour) in the campaign week; None: no clock

    SAVED = ("posts", "log", "outbox", "banned", "ledger", "pauses", "fixes", "learned", "passed")

    def state(self):
        """Everything a restart must bring back, as plain JSON data."""
        return copy.deepcopy({k: getattr(self, k) for k in self.SAVED})

    def load(self, state):
        for k in self.SAVED:
            if k in state:
                setattr(self, k, copy.deepcopy(state[k]))

    def kit(self, p=None):
        """The rules for a post: the brand's, plus the claims, link and people of the article it comes from."""
        return self._kit(of(p or {}))

    def _kit(self, sid):
        kit = dict(BRAND, banned=BRAND["banned"] + [w for w in self.banned if w not in BRAND["banned"]], claims=self._claims(sid))
        s = next((s for s in self.ledger.get("stories", []) if s["id"] == sid), None)
        return dict(kit, url=s["url"], campaign=s["slug"], units=s["units"], quoted_people=BRAND["quoted_people"] + s["people"]) if s else kit

    def _claims(self, sid):
        return [c for c in self.ledger["claims"] if of(c) == sid]

    def _used(self, p):
        return claims.used(p, self._claims(of(p)))

    def _new(self, pid, d, author="nora", by="claude", sid=None):
        text = d["text"]
        return {**({"story": sid} if sid else {}), "id": pid, "channel": d["channel"], "angle": d["angle"], "text": text, "image": d.get("image"), "alt": d.get("alt"),
                "status": "draft", "version": 1, "approvals": {}, "comments": [], "slot": None, "hold": None, "priority": False, "author": author,
                "drafted_by": by, "claude_text": text, "history": [{"version": 1, "text": text, "alt": d.get("alt"), "by": by, "note": "First draft"}]}

    def _log(self, who, what, **kw):
        self.log.append({"seq": (self.log[-1]["seq"] if self.log else 0) + 1, "at": self._clock(), "who": who, "what": what, **kw})
        del self.log[:-1000]  # the audit log keeps everything

    def _not_sending(self, p):
        if p.get("sending"):
            raise Denied(f"{p['id']} is being sent right now")

    def _seen(self, p, version):
        """Two people, or two tabs: a decision made on an older version doesn't count for the current one."""
        if version is not None and version != p["version"]:
            raise Denied(f"{p['id']} changed since you opened it; it is now version {p['version']}")

    def role(self, user):
        if user not in USERS:
            raise Denied(f"{user} has no role in the studio")
        return USERS[user]["role"]

    def view(self, pid):
        """A post with everything code knows about it."""
        p = self.posts[pid]
        issues = brand.check(p, self.kit(p))
        out = dict(p, issues=issues, score=brand.score(issues), requires=brand.requires(p, self.kit(p)),
                   blocked=any(i["severity"] == "block" for i in issues), covers=self.covers(p), claims=self._used(p))
        if p["channel"] == "x":
            out["thread"] = brand.split_thread(p["text"])
        return out

    def covers(self, p):
        return [k["id"] for k in self.ledger["key_points"] if of(k) == of(p) and any(a.lower() in p["text"].lower() for a in k["anchors"])]

    # ------------------------------------------------------------ writing
    def _next_id(self):
        return f"P-{max([int(p[2:]) for p in self.posts] or [0]) + 1:02d}"

    def create(self, user, channel, angle, text, image=None, alt=None, sid=None):
        if self.role(user) != "writer":
            raise Denied("only the writer adds posts")
        if channel not in BRAND["channels"]:
            raise Denied(f"unknown channel {channel}")
        if not angle.strip() or not text.strip():
            raise Denied("a post needs a title and a text")
        if sid not in (None, "S1") and not any(s["id"] == sid for s in self.ledger.get("stories", [])):
            raise Denied(f"no article {sid}")
        pid = self._next_id()
        self.posts[pid] = self._new(pid, {"channel": channel, "angle": angle.strip(), "text": text, "image": image, "alt": alt}, user, user, None if sid == "S1" else sid)
        self._log(user, "created", post=pid)
        return self.view(pid)

    def edit(self, pid, user, text=None, alt=None, note="", version=None):
        p = self.posts[pid]
        if self.role(user) != "writer":
            raise Denied("only the writer edits posts; reviewers request changes")
        if p["status"] not in ("draft", "changes_requested"):
            raise Denied(f"{pid} is {name(p['status'])}; move it back to draft to edit")
        self._seen(p, version)
        if text is not None:
            p["text"] = text
        if alt is not None:
            p["alt"] = alt
        p["version"] += 1
        p["approvals"] = {}
        p["history"].append({"version": p["version"], "text": p["text"], "alt": p["alt"], "by": user, "note": note})
        del p["history"][1:-50]  # the first draft and the last 50 versions
        self._log(user, "edited", post=pid, version=p["version"])
        return self.view(pid)

    def fix(self, pid, user, rule=None):
        """Apply the mechanical fix for one rule (or all of them)."""
        p = self.posts[pid]
        if rule is None:
            return self.edit(pid, user, text=brand.fix_all(p, self.kit(p)), note="Fixed all")
        issue = next((i for i in brand.check(p, self.kit(p)) if i["rule"] == rule and i["fix"]), None)
        if not issue:
            raise Denied(f"no one-click fix for {rule}")
        return self.edit(pid, user, text=brand.apply_fix(p["text"], issue["fix"]), note=f"Fixed {rule.replace('_', ' ')}")

    def _version(self, pid, version):
        h = next((h for h in self.posts[pid]["history"] if h["version"] == version), None)
        if h is None:
            raise Denied(f"{pid} has no version {version}")
        return h

    def restore(self, pid, user, version):
        """Bring an old version back as a new one, so nothing is lost and approvals start over."""
        h = self._version(pid, version)
        return self.edit(pid, user, text=h["text"], alt=h["alt"], note=f"Restored version {version}")

    def compare(self, pid, a, b):
        return versions.diff(self._version(pid, a)["text"], self._version(pid, b)["text"])

    def reopen(self, pid, user):
        """The writer takes a post back to change it. Approvals and the slot go."""
        p = self.posts[pid]
        if self.role(user) != "writer":
            raise Denied("only the writer takes a post back")
        if p["status"] not in ("in_review", "approved", "scheduled"):
            raise Denied(f"{pid} is {name(p['status'])}")
        self._not_sending(p)
        p["status"], p["slot"], p["hold"], p["approvals"] = "draft", None, None, {}
        self._log(user, "took back", post=pid)
        return self.view(pid)

    # ------------------------------------------------------------ review
    def submit(self, pid, user):
        p = self.posts[pid]
        if self.role(user) != "writer":
            raise Denied("only the writer submits posts")
        if p["status"] not in ("draft", "changes_requested"):
            raise Denied(f"{pid} is already {name(p['status'])}")
        v = self.view(pid)
        if v["blocked"]:
            raise Denied("fix the blocking issues first: " + "; ".join(i["message"] for i in v["issues"] if i["severity"] == "block"))
        p["status"] = "in_review"
        p["approvals"] = {}
        self._log(user, "submitted", post=pid, needs=v["requires"])
        return self.view(pid)

    def approve(self, pid, user, version=None):
        p = self.posts[pid]
        r = self.role(user)
        if p["status"] != "in_review":
            raise Denied(f"{pid} is {name(p['status'])}, not in review")
        if user == p["author"]:
            raise Denied("nobody approves their own post")
        self._seen(p, version)
        need = brand.requires(p, self.kit(p))
        if r not in need:
            raise Denied(f"this post needs {' and '.join(need)} approval; {USERS[user]['name']} is {r}")
        if any(i["severity"] == "block" for i in brand.check(p, self.kit(p))):
            raise Denied("the post has blocking issues")
        p["approvals"][r] = {"by": user, "version": p["version"]}
        self._log(user, f"approved as {r}", post=pid)
        if all(n in p["approvals"] for n in need):
            p["status"] = "approved"
            if p["hold"]:
                slot, p["hold"] = p["hold"], None
                why = self.slot_problems(pid, *slot)
                if why:
                    p["comments"].append({"by": "calendar", "text": f"Approved, but its held slot is gone: {why[0]}."})
                else:
                    p["slot"], p["status"] = slot, "scheduled"
        return self.view(pid)

    def request_changes(self, pid, user, note):
        p = self.posts[pid]
        if self.role(user) == "writer":
            raise Denied("writers edit; reviewers request changes")
        if self.role(user) not in ("brand", "legal"):
            raise Denied("only reviewers request changes")
        if p["status"] not in ("in_review", "approved", "scheduled"):
            raise Denied(f"{pid} is {name(p['status'])}")
        self._not_sending(p)
        if not note.strip():
            raise Denied("say what needs to change")
        p["comments"].append({"by": user, "text": note.strip(), "version": p["version"]})
        self._send_back(p)
        self._log(user, "requested changes", post=pid, note=note.strip())
        return self.view(pid)

    def _send_back(self, p):
        p["status"], p["slot"], p["hold"], p["approvals"] = "changes_requested", None, None, {}

    def suggest(self, kp_id, user="nora"):
        """Claude drafts a post for a key point no post covers yet."""
        k = next((k for k in self.ledger["key_points"] if k["id"] == kp_id), {})
        if self.role(user) != "writer":
            raise Denied("only the writer asks for drafts")
        rec, by = self.recorded.get(f"suggest:{kp_id}"), "claude"
        if not rec and k.get("sentence"):  # an added article: the sentence the point was read from
            rec, by = story.from_point(k, self._kit(of(k))), "article"
        if not rec:
            raise Denied(f"no suggestion for {kp_id}")
        on = [p for p in sorted(self.posts) if kp_id in self.covers(self.posts[p])]
        if on:
            raise Denied(f"{kp_id} is already covered by {', '.join(on)}")
        pid = self._next_id()
        self.posts[pid] = self._new(pid, rec, by=by, sid=k.get("story"))
        self._log(by, "drafted", post=pid, key_point=kp_id)
        return self.view(pid)

    # ------------------------------------------------------------ articles
    def stories(self):
        """Every article posts are made from, the first one included."""
        return [{"id": "S1", "url": SOURCE_URL, "slug": CAMPAIGN, "source": self.ledger["source"]}] + self.ledger.get("stories", [])

    def add_story(self, user, title, url, text, author=""):
        if self.role(user) != "writer":
            raise Denied("only the writer adds articles")
        try:
            return self.take_story(user, story.read(title, url, text, author))
        except ValueError as e:
            raise Denied(str(e))

    def new_story(self, article):
        """What code reads from an article, numbered to follow the ledger: nothing is saved yet."""
        if any(s["url"] == article["url"] for s in self.stories()):
            raise ValueError("this article is already here")
        L = self.ledger
        return story.compose(article, f"S{len(L.get('stories', [])) + 2}", len(L["claims"]), len(L["key_points"]))

    def take_story(self, who, article, written=None):
        """Add an article: its claims and key points join the ledger and its first posts become drafts.
        written: {key_points, posts} from Claude, already checked by story.accept."""
        new = self.new_story(article)
        s, points = new["story"], new["key_points"]
        if written and written["key_points"]:
            points = [dict(k, id=f"K{len(self.ledger['key_points']) + i}", story=s["id"]) for i, k in enumerate(written["key_points"], 1)]
        self.ledger.setdefault("stories", []).append(s)
        self.ledger["claims"] += new["claims"]
        self.ledger["key_points"] += points
        kit, made = self._kit(s["id"]), []
        by = "claude" if written and written["posts"] else "article"
        writer = who if who in USERS else next(u for u in USERS if USERS[u]["role"] == "writer")
        for d in written["posts"] if by == "claude" else story.drafts(s, new["key_points"], kit):
            pid = self._next_id()
            self.posts[pid] = self._new(pid, d, writer, by, s["id"])
            made.append(pid)
        self._log(who, "added an article", title=s["source"]["title"], posts=made)
        return {"id": s["id"], "claims": len(new["claims"]), "key_points": len(points), "posts": made, "by": by}

    # ------------------------------------------------------------ rules learned from review
    def ban_hits(self, word):
        """The posts a banned word would touch, and where each one stands."""
        return [{"id": pid, "status": self.posts[pid]["status"]} for pid in sorted(self.posts)
                if brand.find(word, self.posts[pid]["text"]) or brand.find(word, self.posts[pid]["alt"] or "")]

    def learned_rules(self):
        """Wording that left two or more posts after a reviewer asked for changes, and that no approved
        post or article uses. The brand lead decides; nothing is banned on its own."""
        gone, kit = {}, self.kit()
        for pid in sorted(self.posts):
            p, mine = self.posts[pid], []
            for c in p["comments"]:
                h = next((h for h in p["history"] if h["version"] == c.get("version")), None)
                if h and h["version"] < p["version"]:
                    left = set(story.phrases(p["text"]))
                    mine += [g for g in story.phrases(h["text"]) if g not in left and g not in mine]
            for g in mine:
                gone.setdefault(g, []).append(pid)
        kept = [t for s in self.stories() for t in [s["source"]["title"], *s["source"]["paragraphs"]]] + \
               [self.posts[p]["text"] for p in sorted(self.posts) if self.posts[p]["status"] in ("approved", "scheduled", "published")]
        known = kit["banned"] + kit["absolute"] + self.passed
        out = []
        for g in sorted((g for g in gone if len(gone[g]) > 1), key=lambda g: (-len(gone[g]), -len(g.split()), g)):
            if g in known or any(set(gone[g]) <= set(o["posts"]) and f" {g} " in f" {o['word']} " for o in out) or any(brand.find(g, t) for t in kept):
                continue
            out.append({"word": g, "posts": gone[g], "hits": self.ban_hits(g)})
        return out[:3]

    def pass_rule(self, user, word):
        if self.role(user) != "brand":
            raise Denied("the brand lead decides on rules")
        if word not in [r["word"] for r in self.learned_rules()]:
            raise Denied("that rule isn't suggested")
        self.passed.append(word)
        self._log(user, "turned down a rule", word=word)
        return {"word": word}

    # ------------------------------------------------------------ claims
    def correct_claim(self, cid, user, new, why, carry=False):
        """Correct a number in the article. Posts in flight that state the old one go back to the
        writer; published ones become fixes that someone has to close.

        carry: put the new number into the posts in flight instead, as a new version that goes back to
        review and keeps its slot. A post that breaks another rule still goes to the writer."""
        if self.role(user) not in ("brand", "legal"):
            raise Denied("brand or legal corrects claims")
        if not why.strip():
            raise Denied("say why the claim changes")
        old = next((c["value"] for c in self.ledger["claims"] if c["id"] == cid), None)
        if old is None:
            raise KeyError(cid)
        try:
            self.ledger = claims.correct(self.ledger, cid, new, user, why.strip())
        except ValueError as e:
            raise Denied(str(e))
        now = next(c["value"] for c in self.ledger["claims"] if c["id"] == cid)
        self._log(user, "corrected a claim", claim=cid, was=old, now=now)
        return self._spread(cid, old, now, f"{old} was corrected to {now}. {why.strip()}", carry)

    def withdraw_claim(self, cid, user, why):
        if self.role(user) not in ("brand", "legal"):
            raise Denied("brand or legal withdraws claims")
        if not why.strip():
            raise Denied("say why the claim is withdrawn")
        c = next((c for c in self.ledger["claims"] if c["id"] == cid), None)
        if c is None:
            raise KeyError(cid)
        try:
            self.ledger = claims.withdraw(self.ledger, cid, user, why.strip())
        except ValueError as e:
            raise Denied(str(e))
        label = c["value"] if c["kind"] == "number" else f"The quote from {c['speaker'] or 'the article'}"
        self._log(user, "withdrew a claim", claim=cid, was=c["value"])
        return self._spread(cid, c["value"], None, f"{label} was withdrawn. {why.strip()}")

    def _spread(self, cid, old, now, text, carry=False):
        pulled, live, carried = [], [], []
        for pid in sorted(self.posts):
            p = self.posts[pid]
            said = [u for u in self._used(p) if u["id"] == cid]
            stale = [u for u in said if u["state"] != "current"]
            if p["status"] == "published" and said:
                if self._live_fix(pid, cid, stale[0]["value"] if stale and self._claim(cid)["kind"] == "number" else old if stale else now, now):
                    live.append(pid)
            elif stale and p["status"] in ("in_review", "approved", "scheduled") and not p.get("sending"):
                p["comments"].append({"by": "claims", "text": text})
                if carry and self._carry(p, stale):
                    carried.append(pid)
                else:
                    self._send_back(p)
                    pulled.append(pid)
        return dict({"pulled": pulled, "live": live}, **({"carried": carried} if carry else {}))

    def _carry(self, p, stale):
        c = self._claim(stale[0]["id"])
        text, alt = p["text"], p["alt"]
        for u in stale:
            text = claims.put_number(text, u["value"], claims.spelled(c))
            alt = claims.put_number(alt, u["value"], claims.spelled(c)) if alt else alt
        if any(i["severity"] == "block" for i in brand.check(dict(p, text=text, alt=alt), self.kit(p))):
            return False
        p["text"], p["alt"], p["version"] = text, alt, p["version"] + 1
        p["status"], p["approvals"], p["hold"], p["slot"] = "in_review", {}, p["slot"] or p["hold"], None
        p["history"].append({"version": p["version"], "text": text, "alt": alt, "by": "claims", "note": f"{stale[0]['value']} corrected to {c['value']}"})
        del p["history"][1:-50]
        self._log("claims", "corrected", post=p["id"], version=p["version"])
        return True

    def impact(self, cid, new):
        """What a correction would do to every post, worked out by making it and taking it back."""
        if not any(c["id"] == cid for c in self.ledger["claims"]):
            raise KeyError(cid)
        before, was = self.state(), self._claim(cid)["value"]
        try:
            r = self.correct_claim(cid, next(u for u in USERS if USERS[u]["role"] == "brand"), new, "preview", carry=True)
            late, out = self.review_forecast(), []
            for pid in sorted(self.posts):
                p, old = self.posts[pid], before["posts"][pid]
                item = {"id": pid, "status": old["status"], "slot": old["slot"] or old["hold"]}
                if pid in r["carried"]:
                    held = p["hold"] and planner.ab(p["hold"])
                    out.append(dict(item, action="carry", needs=brand.requires(p, self.kit(p)), diff=versions.diff(old["text"], p["text"]), late=held is not None and late[pid][0] > held))
                elif pid in r["live"]:
                    f = next(f for f in self.fixes if f["post"] == pid and f["claim"] == cid and f["status"] == "open")
                    out.append(dict(item, action="live", reply=self.correction(f)))
                elif pid in r["pulled"]:
                    out.append(dict(item, action="back"))
                elif p["status"] in ("draft", "changes_requested") and any(u["id"] == cid and u["state"] != "current" for u in self._used(p)):
                    out.append(dict(item, action="draft"))
            return {"claim": cid, "from": was, "to": self._claim(cid)["value"], "posts": out}
        finally:
            self.load(before)

    def correction(self, f):
        """The public note for a live post: what it said and what is right."""
        said = f"Correction: this post said {f['was']}." if self._claim(f["claim"])["kind"] == "number" else "Correction: this post quotes a statement we have withdrawn."
        c = self._claim(f["claim"])
        right = f" The right number is {claims.spelled(c)}." if f["now"] else " We have withdrawn that number." if c["kind"] == "number" else ""
        return said + right + " " + brand.utm(self.posts[f["post"]]["channel"], self.kit(self.posts[f["post"]]))

    def _claim(self, cid):
        return next(c for c in self.ledger["claims"] if c["id"] == cid)

    def _live_fix(self, pid, cid, says, now):
        """Keep at most one open fix per published post and claim, naming what the post says and should say."""
        mine = [f for f in self.fixes if f["post"] == pid]
        if any(f["how"] == "taken down" for f in mine):
            return False
        mine = [f for f in mine if f["claim"] == cid]
        done = [f for f in mine if f["how"] in ("edited", "correction posted")]
        if done:  # someone changed the live post since: it says what they were told to write
            says = done[-1]["now"]
        opened = next((f for f in mine if f["status"] == "open"), None)
        if says == now:
            if opened:
                opened.update(status="done", how="no longer needed")
            return False
        if opened:
            opened["now"] = now
        else:
            self.fixes.append({"id": f"F{len(self.fixes) + 1}", "post": pid, "claim": cid, "was": says, "now": now, "status": "open", "how": None, "by": None})
        return True

    def went_live(self, pid):
        """A claim can change while the post is on its way out; then it is live with the old value."""
        for u in self._used(self.posts[pid]):
            if u["state"] != "current":
                c = self._claim(u["id"])
                self._live_fix(pid, c["id"], u["value"] if c["kind"] == "number" else c["value"], c["value"] if c["status"] == "current" else None)

    HOW = ("edited", "correction posted", "taken down")

    def close_fix(self, fid, user, how):
        f = next((f for f in self.fixes if f["id"] == fid), None)
        if f is None:
            raise KeyError(fid)
        if how not in self.HOW:
            raise Denied("say how it was fixed: " + ", ".join(self.HOW))
        if f["status"] != "open":
            raise Denied("already closed")
        self.role(user)
        f.update(status="done", how=how, by=user)
        self._log(user, "fixed a live post", post=f["post"], how=how)
        return dict(f)

    # ------------------------------------------------------------ calendar
    def score(self, channel, day, hour):
        """Expected engagement in a slot, 0 to about 1000: the channel's pattern times what results have shown."""
        return int(engagement(channel, day, hour) * self.learned[channel][peak_of(channel, day, hour)] * 1000 + 0.5)

    def scores(self):
        return {c: [self.score(c, a // 24, a % 24) for a in range(len(self.week["days"]) * 24)] for c in BRAND["channels"]}

    def _clock(self):
        """Now as whole hours since Monday 00:00; a slot must be later than this."""
        if not self.now:
            return None
        d, h = self.now()
        return int(math.floor(d * 24 + h))

    def _gates(self, p, reviews=None):
        """Times a post may not go out before: [[abs hour, why]]."""
        out = []
        e = claims.embargo(p, self._claims(of(p)))
        if e:
            out.append([planner.ab(e[0]), e[1]])
        return out + ([reviews[p["id"]]] if reviews and p["id"] in reviews else [])

    def review_forecast(self):
        """When each post in review should have its last approval, from how many posts each reviewer
        gets through a day. Working days only, done by 17:00: {post: [abs hour, why]}."""
        now = self._clock()
        d0 = 0 if now is None else (now // 24 + (1 if now % 24 >= 17 else 0))
        open_days = [d for d in range(max(d0, 0), len(self.week["days"])) if d < 5 and str(d) not in self.week["blackout"]]
        queue, out = {"brand": 0, "legal": 0}, {}
        for pid in sorted(self.posts):
            p = self.posts[pid]
            if p["status"] != "in_review":
                continue
            for r in brand.requires(p, self.kit(p)):
                if r in p["approvals"]:
                    continue
                k = queue[r] // REVIEWS_PER_DAY[r]
                queue[r] += 1
                a = open_days[k] * 24 + 17 if k < len(open_days) else len(self.week["days"]) * 24
                if pid not in out or a > out[pid][0]:
                    out[pid] = [a, f"{r} review isn't expected"]
        return out

    def problem(self, movable=(), rules=None, reviews=None, start=None):
        """The planner's input: every post that has a slot, plus the ones to place."""
        week = dict(self.week, **{k: v for k, v in (rules or {}).items() if k in ("max_per_day", "min_gap_hours")})
        now = self._clock()
        if start is not None:
            now = start - 1 if now is None else max(now, start - 1)
        posts = []
        for pid in sorted(self.posts):
            p = self.posts[pid]
            slot = p["slot"] or p["hold"]
            if slot is None and pid not in movable:
                continue
            posts.append({"id": pid, "channel": p["channel"], "points": self.covers(p), "priority": p["priority"], "slot": planner.ab(slot) if slot else None,
                          "movable": pid in movable, "gates": self._gates(p, reviews)})
        return {"week": week, "now": now, "names": {c: v["name"] for c, v in BRAND["channels"].items()}, "scores": self.scores(), "posts": posts}

    def slot_problems(self, pid, day, hour):
        if type(day) is not int or type(hour) is not int or not (0 <= day < len(self.week["days"]) and 0 <= hour < 24):
            return ["that isn't an hour of the campaign week"]
        prob = self.problem((pid,))
        p = next(q for q in prob["posts"] if q["id"] == pid)
        return planner.why_not(prob, p, day * 24 + hour, [(q["id"], q["channel"], q["slot"]) for q in prob["posts"] if q["slot"] is not None])

    def _may_plan(self, user):
        if self.role(user) not in ("writer", "brand"):
            raise Denied("legal approves; it doesn't schedule" if self.role(user) == "legal" else "the writer and the brand lead schedule")

    def schedule(self, pid, user, day, hour):
        p = self.posts[pid]
        self._may_plan(user)
        if p["status"] not in ("approved", "scheduled"):
            raise Denied(f"{pid} is {name(p['status'])}; only approved posts can be scheduled")
        self._not_sending(p)
        probs = self.slot_problems(pid, day, hour)
        if probs:
            raise Denied("can't schedule there: " + "; ".join(probs))
        p["slot"], p["status"] = [day, hour], "scheduled"
        self._log(user, "scheduled", post=pid, day=self.week["days"][day], hour=hour)
        return self.view(pid)

    def hold_slot(self, pid, user, day, hour):
        """Pencil in a post that is still in review. It is scheduled there when the last approval comes."""
        p = self.posts[pid]
        self._may_plan(user)
        if p["status"] != "in_review":
            raise Denied(f"{pid} is {name(p['status'])}; a slot is held for posts in review")
        probs = self.slot_problems(pid, day, hour)
        if probs:
            raise Denied("can't hold that slot: " + "; ".join(probs))
        p["hold"] = [day, hour]
        self._log(user, "held a slot", post=pid, day=self.week["days"][day], hour=hour)
        return self.view(pid)

    def unschedule(self, pid, user):
        p = self.posts[pid]
        self._may_plan(user)
        self._not_sending(p)
        if p["status"] != "scheduled" and not p["hold"]:
            raise Denied(f"{pid} has no slot")
        if p["status"] == "scheduled":
            p["status"] = "approved"
        p["slot"], p["hold"] = None, None
        self._log(user, "took off the calendar", post=pid)
        return self.view(pid)

    def set_priority(self, pid, user, on):
        self._may_plan(user)
        self.posts[pid]["priority"] = bool(on)
        self._log(user, "marked as priority" if on else "no longer priority", post=pid)
        return self.view(pid)

    def best_slots(self, pid, n=3):
        p = self.posts[pid]
        cands = []
        prob = self.problem((pid,))
        q = next(q for q in prob["posts"] if q["id"] == pid)
        others = [(o["id"], o["channel"], o["slot"]) for o in prob["posts"] if o["slot"] is not None]
        for d in range(7):
            for h in range(self.week["window"][0], self.week["window"][1]):
                if not planner.why_not(prob, q, d * 24 + h, others):
                    cands.append((self.score(p["channel"], d, h), -d, -h, d, h))
        cands.sort(reverse=True)
        return [{"day": c[3], "hour": c[4], "engagement": c[0] / 1000} for c in cands[:n]]

    # ------------------------------------------------------------ plans: many moves at once
    def make_plan(self, user, kind, posts=None, hours=0, snap=False, rearrange=False, in_review=False, rules=None, start=None, channels=None):
        """Work out a set of moves without making any. kind: plan (place posts well), shift (move the
        given posts by hours), resume (new slots for what a pause held back)."""
        self._may_plan(user)
        if kind == "shift":
            ids = [p for p in posts or [] if p in self.posts and (self.posts[p]["status"] == "scheduled" or self.posts[p]["hold"])]
            if not ids:
                raise Denied("pick posts that have a slot")
            moves = planner.shift(self.problem(tuple(ids)), ids, hours, snap)
            out = {"moves": [dict(m, share=None) for m in moves], "optimal": None}
        elif kind in ("plan", "resume"):
            if kind == "resume":
                ids, reviews = self.displaced(start, channels), None
            else:
                want = ["approved"] + (["scheduled"] if rearrange else []) + (["in_review"] if in_review else [])
                ids = [i for i in sorted(self.posts) if self.posts[i]["status"] in want and not self.posts[i].get("sending") and (posts is None or i in posts)]
                reviews = self.review_forecast() if in_review else None
            r = planner.plan(self.problem(tuple(ids), rules, reviews, start))
            out = {"moves": [dict(m, ok=m["to"] is not None) for m in r["moves"]], "optimal": r["optimal"]}
        else:
            raise Denied(f"unknown plan {kind}")
        out["moves"].sort(key=lambda m: (m["to"] is None, m["to"] or 0, m["id"]))
        for m in out["moves"]:
            p = self.posts[m["id"]]
            m["base"] = [p["status"], p["version"], planner.ab(p["slot"] or p["hold"]) if p["slot"] or p["hold"] else None]
        return dict(out, kind=kind, start=start, channels=channels, rules=rules or {})

    def displaced(self, start=None, channels=None):
        """Scheduled posts whose time has passed, or comes before the given hour."""
        lim = self._clock()
        lim = max(-1 if lim is None else lim, -1 if start is None else start - 1)
        return [i for i in sorted(self.posts) if self.posts[i]["status"] == "scheduled" and (channels is None or self.posts[i]["channel"] in channels) and not self.posts[i].get("sending") and planner.ab(self.posts[i]["slot"]) <= lim]

    def apply_plan(self, user, plan, only=None):
        """Make the moves of a plan, all or none. Refused when a post changed since the plan was made."""
        self._may_plan(user)
        moves = [m for m in plan["moves"] if m["ok"] and (only is None or m["id"] in only)]
        stale = [m["id"] for m in moves if m["id"] not in self.posts or self._base(m["id"]) != m["base"] or self.posts[m["id"]].get("sending")]
        if stale:
            raise Denied(f"{', '.join(stale)} changed since this plan was made; plan again")
        before = self.state()
        undo = [{"id": m["id"], "from": m["to"], "to": m["base"][2], "status": m["base"][0]} for m in moves]
        for m in moves:
            self.posts[m["id"]]["slot"] = self.posts[m["id"]]["hold"] = None
        try:
            for m in moves:
                p, slot = self.posts[m["id"]], planner.sl(m["to"])
                bad = self._breaks(m["id"], m["to"], plan.get("rules"))
                if bad:
                    raise Denied(f"{m['id']} doesn't fit any more: {bad[0]}")
                if p["status"] == "in_review":
                    p["hold"] = slot
                else:
                    p["slot"], p["status"] = slot, "scheduled"
        except Denied:
            self.load(before)
            raise
        if plan["kind"] == "resume":  # whatever got no new slot must not stay on the calendar in the past
            for i in self.displaced(channels=plan.get("channels")):
                self.posts[i]["slot"], self.posts[i]["status"] = None, "approved"
        moved = [m["id"] for m in moves if m["to"] != m["base"][2]]
        self._log(user, {"plan": "planned", "shift": "moved", "resume": "resumed"}[plan["kind"]], posts=moved)
        return {"moved": moved, "undo": undo}

    def _base(self, pid):
        p = self.posts[pid]
        slot = p["slot"] or p["hold"]
        return [p["status"], p["version"], planner.ab(slot) if slot else None]

    def _breaks(self, pid, a, rules):
        prob = self.problem((pid,), rules)
        p = next(q for q in prob["posts"] if q["id"] == pid)
        return planner.why_not(prob, p, a, [(q["id"], q["channel"], q["slot"]) for q in prob["posts"] if q["slot"] is not None])

    def undo_plan(self, user, undo):
        """Put posts back where a plan took them from. Refused if any of them moved on since."""
        self._may_plan(user)
        now = self._clock()
        for u in undo:
            p = self.posts[u["id"]]
            slot = p["slot"] or p["hold"]
            if p["status"] not in ("scheduled", "in_review") or p.get("sending") or slot is None or planner.ab(slot) != u["from"]:
                raise Denied(f"{u['id']} changed since; undo it by hand")
            if u["to"] is not None and now is not None and u["to"] <= now and u["to"] != u["from"]:
                raise Denied(f"the old slot of {u['id']} has passed")
        before = self.state()
        for u in undo:
            self.posts[u["id"]]["slot"] = self.posts[u["id"]]["hold"] = None
        for u in undo:
            p = self.posts[u["id"]]
            slot = None if u["to"] is None else planner.sl(u["to"])
            bad = [] if slot is None or u["to"] == u["from"] else self._breaks(u["id"], u["to"], {"max_per_day": 99, "min_gap_hours": 1})
            if bad:
                self.load(before)
                raise Denied(f"the old slot of {u['id']} is no longer free: {bad[0]}")
            if p["status"] == "in_review":  # it may have been approved since the plan
                p["hold"] = slot
            else:
                p["slot"], p["status"] = slot, "scheduled" if slot else "approved"
        self._log(user, "undid a plan", posts=[u["id"] for u in undo])
        return [u["id"] for u in undo]

    def auto_schedule(self, user):
        """Plan every approved, unscheduled post and put it in its slot."""
        r = self.make_plan(user, "plan")
        self.apply_plan(user, r)
        placed = [(m["id"], planner.sl(m["to"])) for m in r["moves"] if m["to"] is not None]
        self._log(user, "auto-scheduled", posts=[x[0] for x in placed])
        return [(pid, {"day": s[0], "hour": s[1], "engagement": self.score(self.posts[pid]["channel"], *s) / 1000}) for pid, s in placed]

    # ------------------------------------------------------------ pause
    def paused(self, channel):
        return next((p for p in self.pauses if not p["ended"] and channel in p["channels"]), None)

    def pause(self, user, channels, why):
        """Stop sending on these channels at once. Anyone on the team may; resuming takes a plan."""
        self.role(user)
        channels = [c for c in BRAND["channels"] if c in channels]
        if not channels or not why.strip():
            raise Denied("pick channels and say why")
        channels = [c for c in channels if not self.paused(c)]  # stopping everything must work when one is stopped already
        if not channels:
            raise Denied("already paused")
        a = self._clock()
        p = {"id": f"H{len(self.pauses) + 1}", "channels": channels, "why": why.strip(), "by": user, "since": a, "ended": False}
        self.pauses.append(p)
        self._log(user, "paused", channels=channels, why=why.strip())
        return dict(p)

    def resume(self, user, pause_id):
        if self.role(user) not in ("brand", "admin"):
            raise Denied("the brand lead or an admin resumes sending")
        p = next((p for p in self.pauses if p["id"] == pause_id and not p["ended"]), None)
        if p is None:
            raise Denied("that pause has already ended")
        p["ended"] = True
        self._log(user, "resumed", channels=p["channels"])
        return dict(p)

    # ------------------------------------------------------------ publishing
    def publish_due(self, day, hour):
        """Publish every scheduled post whose time has come. Retries rate limits; never posts twice."""
        done = []
        for p in sorted(self.posts.values(), key=lambda p: (p["slot"] or [9, 99], p["id"])):
            if p["status"] != "scheduled" or tuple(p["slot"]) > (day, hour):
                continue
            if self.paused(p["channel"]):
                continue
            need = brand.requires(p, self.kit(p))
            if not all(r in p["approvals"] and p["approvals"][r]["version"] == p["version"] for r in need):
                p["status"] = "changes_requested"
                self._log("publisher", "held: approvals don't match the current version", post=p["id"])
                continue
            if any(i["severity"] == "block" for i in brand.check(p, self.kit(p))):
                p["status"], p["slot"] = "changes_requested", None
                p["comments"].append({"by": "publisher", "text": "Held at send time: the post breaks a brand rule added after it was approved."})
                self._log("publisher", "held: breaks a brand rule added after approval", post=p["id"])
                continue
            key = f"{p['id']}-v{p['version']}"
            if any(o["idempotency_key"] == key and o["status"] == "sent" for o in self.outbox):
                continue
            parts = self.view(p["id"]).get("thread") or [p["text"]]
            attempts = 0
            while True:
                attempts += 1
                if self.failures.get(p["id"], 0) > 0:
                    self.failures[p["id"]] -= 1
                    self.outbox.append({"idempotency_key": key, "post": p["id"], "status": "rate_limited", "attempt": attempts})
                    if attempts < 3:
                        continue
                    p["status"] = "failed"
                    self._log("publisher", "failed after 3 attempts", post=p["id"])
                    break
                self.outbox.append({"idempotency_key": key, "post": p["id"], "status": "sent", "attempt": attempts,
                                    "channel": p["channel"], "parts": parts, "image": p.get("image"), "alt": p.get("alt")})
                p["status"] = "published"
                self._log("publisher", "published", post=p["id"], attempts=attempts)
                done.append(p["id"])
                break
        return done
