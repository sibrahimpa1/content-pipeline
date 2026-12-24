"""The content studio: posts, approvals, scheduling and publishing.

Claude drafts posts from the article (recorded.json offline). Code checks every
post against the brand kit, decides who must approve it, picks time slots that
respect the calendar rules, and hands approved posts to a publisher that
retries safely. Nothing publishes without the approvals its content requires.
"""
import copy
import json
import math
from pathlib import Path

from . import brand
from .data import BRAND, KEY_POINTS, USERS, WEEK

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


# ---------------------------------------------------------------- the studio

class Studio:
    def __init__(self, recorded=None, week=None):
        self.week = copy.deepcopy(week or WEEK)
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
        self.now = None     # callable returning (day, hour) in the campaign week; None: no clock

    SAVED = ("posts", "log", "outbox", "banned")

    def state(self):
        """Everything a restart must bring back, as plain JSON data."""
        return copy.deepcopy({k: getattr(self, k) for k in self.SAVED})

    def load(self, state):
        for k in self.SAVED:
            if k in state:
                setattr(self, k, copy.deepcopy(state[k]))

    def kit(self):
        return dict(BRAND, banned=BRAND["banned"] + [w for w in self.banned if w not in BRAND["banned"]])

    def _new(self, pid, d):
        p = {"id": pid, "channel": d["channel"], "angle": d["angle"], "text": d["text"], "image": d.get("image"), "alt": d.get("alt"),
             "status": "draft", "version": 1, "approvals": {}, "comments": [], "slot": None, "author": "nora", "drafted_by": "claude",
             "claude_text": d["text"]}
        return p

    def _log(self, who, what, **kw):
        self.log.append({"seq": (self.log[-1]["seq"] if self.log else 0) + 1, "who": who, "what": what, **kw})
        del self.log[:-1000]  # the audit log keeps everything

    def _not_sending(self, p):
        if p.get("sending"):
            raise Denied(f"{p['id']} is being sent right now")

    def role(self, user):
        if user not in USERS:
            raise Denied(f"{user} has no role in the studio")
        return USERS[user]["role"]

    def view(self, pid):
        """A post with everything code knows about it."""
        p = self.posts[pid]
        issues = brand.check(p, self.kit())
        out = dict(p, issues=issues, score=brand.score(issues), requires=brand.requires(p, self.kit()),
                   blocked=any(i["severity"] == "block" for i in issues),
                   covers=[k["id"] for k in KEY_POINTS if any(a.lower() in p["text"].lower() for a in k["anchors"])])
        if p["channel"] == "x":
            out["thread"] = brand.split_thread(p["text"])
        return out

    # ------------------------------------------------------------ editing
    def edit(self, pid, user, text=None, alt=None):
        p = self.posts[pid]
        if self.role(user) != "writer":
            raise Denied("only the writer edits posts; reviewers request changes")
        if p["status"] not in ("draft", "changes_requested"):
            raise Denied(f"{pid} is {p['status']}; move it back to draft to edit")
        if text is not None:
            p["text"] = text
        if alt is not None:
            p["alt"] = alt
        p["version"] += 1
        p["approvals"] = {}
        self._log(user, "edited", post=pid, version=p["version"])
        return self.view(pid)

    def fix(self, pid, user, rule=None):
        """Apply the mechanical fix for one rule (or all of them)."""
        p = self.posts[pid]
        if rule is None:
            return self.edit(pid, user, text=brand.fix_all(p, self.kit()))
        issue = next((i for i in brand.check(p, self.kit()) if i["rule"] == rule and i["fix"]), None)
        if not issue:
            raise Denied(f"no one-click fix for {rule}")
        return self.edit(pid, user, text=brand.apply_fix(p["text"], issue["fix"]))

    # ------------------------------------------------------------ review
    def submit(self, pid, user):
        p = self.posts[pid]
        if self.role(user) != "writer":
            raise Denied("only the writer submits posts")
        if p["status"] not in ("draft", "changes_requested"):
            raise Denied(f"{pid} is already {p['status']}")
        v = self.view(pid)
        if v["blocked"]:
            raise Denied("fix the blocking issues first: " + "; ".join(i["message"] for i in v["issues"] if i["severity"] == "block"))
        p["status"] = "in_review"
        p["approvals"] = {}
        self._log(user, "submitted", post=pid, needs=v["requires"])
        return self.view(pid)

    def approve(self, pid, user):
        p = self.posts[pid]
        r = self.role(user)
        if p["status"] != "in_review":
            raise Denied(f"{pid} is {p['status']}, not in review")
        if user == p["author"]:
            raise Denied("nobody approves their own post")
        need = brand.requires(p, self.kit())
        if r not in need:
            raise Denied(f"this post needs {' and '.join(need)} approval; {USERS[user]['name']} is {r}")
        if any(i["severity"] == "block" for i in brand.check(p, self.kit())):
            raise Denied("the post has blocking issues")
        p["approvals"][r] = {"by": user, "version": p["version"]}
        self._log(user, f"approved as {r}", post=pid)
        if all(n in p["approvals"] for n in need):
            p["status"] = "approved"
        return self.view(pid)

    def request_changes(self, pid, user, note):
        p = self.posts[pid]
        if self.role(user) == "writer":
            raise Denied("writers edit; reviewers request changes")
        if p["status"] not in ("in_review", "approved", "scheduled"):
            raise Denied(f"{pid} is {p['status']}")
        self._not_sending(p)
        if not note.strip():
            raise Denied("say what needs to change")
        p["status"], p["slot"], p["approvals"] = "changes_requested", None, {}
        p["comments"].append({"by": user, "text": note.strip()})
        self._log(user, "requested changes", post=pid, note=note.strip())
        return self.view(pid)

    def suggest(self, kp_id, user="nora"):
        """Claude drafts a post for a key point no post covers yet."""
        key = f"suggest:{kp_id}"
        if key not in self.recorded:
            raise Denied(f"no suggestion for {kp_id}")
        cov = brand.coverage([self.posts[p] for p in self.posts], KEY_POINTS)
        if cov[kp_id]:
            raise Denied(f"{kp_id} is already covered by {', '.join(cov[kp_id])}")
        pid = f"P-{len(self.posts) + 1:02d}"
        self.posts[pid] = self._new(pid, self.recorded[key])
        self._log("claude", "drafted", post=pid, key_point=kp_id)
        return self.view(pid)

    # ------------------------------------------------------------ calendar
    def slot_problems(self, pid, day, hour, ignore=None):
        p = self.posts[pid]
        w = self.week
        out = []
        if not (isinstance(day, int) and isinstance(hour, int) and 0 <= day < len(w["days"]) and 0 <= hour < 24):
            return ["that isn't an hour of the campaign week"]
        if self.now and (day, hour) <= tuple(self.now()):
            out.append("that time has passed")
        if day in w["blackout"] or str(day) in w["blackout"]:
            out.append(w["blackout"].get(day) or w["blackout"].get(str(day)))
        if not (w["window"][0] <= hour < w["window"][1]):
            out.append(f"outside the {w['window'][0]}:00 to {w['window'][1]}:00 posting window")
        same = [q for q in self.posts.values() if q["id"] != pid and q["id"] != ignore and q["slot"] and q["channel"] == p["channel"]]
        if sum(1 for q in same if q["slot"][0] == day) >= w["max_per_day"]:
            out.append(f"already {w['max_per_day']} {BRAND['channels'][p['channel']]['name']} posts that day")
        for q in same:
            if q["slot"][0] == day and abs(q["slot"][1] - hour) < w["min_gap_hours"]:
                out.append(f"less than {w['min_gap_hours']} hours after {q['id']} on the same channel")
        return out

    def schedule(self, pid, user, day, hour):
        p = self.posts[pid]
        if self.role(user) not in ("writer", "brand"):
            raise Denied("legal approves; it doesn't schedule")
        if p["status"] not in ("approved", "scheduled"):
            raise Denied(f"{pid} is {p['status']}; only approved posts can be scheduled")
        self._not_sending(p)
        probs = self.slot_problems(pid, day, hour)
        if probs:
            raise Denied("can't schedule there: " + "; ".join(probs))
        p["slot"], p["status"] = [day, hour], "scheduled"
        self._log(user, "scheduled", post=pid, day=self.week["days"][day], hour=hour)
        return self.view(pid)

    def best_slots(self, pid, n=3):
        p = self.posts[pid]
        cands = []
        for d in range(7):
            for h in range(self.week["window"][0], self.week["window"][1]):
                if not self.slot_problems(pid, d, h):
                    cands.append((engagement(p["channel"], d, h), -d, -h, d, h))
        cands.sort(reverse=True)
        return [{"day": c[3], "hour": c[4], "engagement": c[0]} for c in cands[:n]]

    def auto_schedule(self, user):
        """Put every approved, unscheduled post in its best free slot, headline posts first."""
        order = sorted([p for p in self.posts.values() if p["status"] == "approved"],
                       key=lambda p: (0 if "K1" in self.view(p["id"])["covers"] else 1, -self.view(p["id"])["score"], p["id"]))
        placed = []
        for p in order:
            best = self.best_slots(p["id"], 1)
            if best:
                self.schedule(p["id"], user, best[0]["day"], best[0]["hour"])
                placed.append((p["id"], best[0]))
        self._log(user, "auto-scheduled", posts=[x[0] for x in placed])
        return placed

    # ------------------------------------------------------------ publishing
    def publish_due(self, day, hour):
        """Publish every scheduled post whose time has come. Retries rate limits; never posts twice."""
        done = []
        for p in sorted(self.posts.values(), key=lambda p: (p["slot"] or [9, 99], p["id"])):
            if p["status"] != "scheduled" or tuple(p["slot"]) > (day, hour):
                continue
            need = brand.requires(p, self.kit())
            if not all(r in p["approvals"] and p["approvals"][r]["version"] == p["version"] for r in need):
                p["status"] = "changes_requested"
                self._log("publisher", "held: approvals don't match the current version", post=p["id"])
                continue
            if any(i["severity"] == "block" for i in brand.check(p, self.kit())):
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
