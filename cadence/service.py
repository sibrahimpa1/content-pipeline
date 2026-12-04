"""The service around the studio: publishing, results and the brand kit as background jobs, with
roles and a hash-chained audit log.

- Publishing is one job per scheduled post, keyed by post, version and slot, and held until the
  slot. At send time the job checks again that the approvals match the current version and that the
  post passes the current brand kit; if not, the post is held and the writer is told. A channel
  rate limit retries with backoff and the request keeps its idempotency key, so nothing posts twice.
  An expired channel token goes to the error queue until an admin reconnects the channel.
- A day after a post goes out, a metrics job pulls its results and compares them with the forecast
  the slot was chosen on. The best-time model learns from the gap, and posts still waiting are
  checked against what it learned: when a free slot now looks clearly better, the brand lead gets a
  proposal to move the post. Nothing moves on its own.
- When the brand lead changes the brand kit, a recheck job runs every post in review, approved or
  scheduled against the new rules at once. Posts that now break a rule go back to the writer with a
  note, and their queued publish jobs stand down, days before send time.
- A weekly report goes to Slack and email: what went out, what was held, results against forecast,
  which key points of the article reached each channel.
"""
from __future__ import annotations

import calendar
import logging
import time

from . import brand
from .data import BRAND, KEY_POINTS, WEEK
from .platform.adapters import Mock
from .platform.audit import Audit
from .platform.auth import Forbidden, Roles
from .platform.jobs import Jobs, Permanent
from .platform.store import Store
from .studio import PEAKS, Denied, Studio, engagement

log = logging.getLogger("cadence")

USERS = {"nora": {"name": "Nora Lind", "role": "Writer"}, "sam": {"name": "Sam Okafor", "role": "Brand lead"},
         "priya": {"name": "Priya Raman", "role": "Legal"}, "omar": {"name": "Omar Haddad", "role": "Admin"}}
PERMISSIONS = {
    "week.queue": ["Writer", "Brand lead"], "brand.edit": ["Brand lead"], "proposal.decide": ["Brand lead"],
    "report.send": ["Brand lead", "Admin"], "channel.reconnect": ["Admin"], "errors.manage": ["Admin"],
    "settings.edit": ["Admin"], "read": ["Writer", "Brand lead", "Legal", "Admin"],
}
DEFAULT_SETTINGS = {"metrics_after_hours": 24, "move_threshold": 1.15, "report_channel": "#marketing", "report_email": "marketing@fieldnote.example"}
ENV = {"LinkedIn": ["LINKEDIN_ORG_ID", "BUFFER_ACCESS_TOKEN"], "Instagram": ["INSTAGRAM_BUSINESS_ID", "BUFFER_ACCESS_TOKEN"],
       "X": ["X_API_KEY"], "Slack": ["SLACK_WEBHOOK_URL"], "Email": ["SMTP_URL"], "Claude": ["ANTHROPIC_API_KEY"]}
CHANNEL = {"linkedin": "LinkedIn", "instagram": "Instagram", "x": "X"}
BASE_RATE = {"linkedin": 0.045, "instagram": 0.06, "x": 0.02}  # engagement rate at a channel's best hour, 26-week average
T0 = calendar.timegm((2026, 11, 30, 0, 0, 0))                   # Monday of the campaign week, local time


class ChannelError(Exception):
    def __init__(self, status, message):
        super().__init__(f"{status} {message}")
        self.status = status


def slot_ts(day, hour):
    return T0 + day * 86400 + hour * 3600


def fmt(ts):
    t = time.gmtime(ts)
    return f"{time.strftime('%a', t)} {t.tm_mday} {time.strftime('%b', t)} {t.tm_hour:02d}:{t.tm_min:02d}"


def peak_of(channel, day, hour):
    """Which of the channel's audience peaks a slot rides on (the strongest one at that hour)."""
    best, idx = 0, 0
    for i, (days, h, w) in enumerate(PEAKS[channel]):
        if day in days:
            import math
            v = w * math.exp(-((hour - h) ** 2) / 2.2)
            if v > best:
                best, idx = v, i
    return idx


class Service:
    def __init__(self, studio=None, store=None, adapters=None):
        self.s = store or Store()
        self.audit = Audit(self.s)
        self.jobs = Jobs(self.s, self.audit, base_delay=60)
        self.roles = Roles(USERS, PERMISSIONS)
        self.studio = studio or Studio()
        self.adapters = adapters or {k: Mock(k) for k in ENV}
        for k, v in DEFAULT_SETTINGS.items():
            if self.s.setting(k) is None:
                self.s.set_setting(k, v)
        if self.s.setting("learned") is None:
            self.s.set_setting("learned", {c: [1.0] * len(PEAKS[c]) for c in PEAKS})
        self.jobs.handler("post.publish")(lambda p, j: self._publish(p, j))
        self.jobs.handler("metrics.pull")(lambda p, j: self._metrics(p))
        self.jobs.handler("brand.recheck")(lambda p, j: self._recheck(p))
        self.jobs.handler("report.weekly")(lambda p, j: self._report(p))
        self.jobs.handler("notify")(lambda p, j: self.adapters[p.get("via", "Slack")].call("send", to=p.get("to"), text=p["text"]))

    def _require(self, user, perm):
        try:
            return self.roles.require(user, perm)
        except Forbidden as e:
            self.audit.record(user, "refused", perm, {"why": str(e)}, USERS.get(user, {}).get("role"))
            raise

    def notify(self, text, key, via="Slack", to=None):
        self.jobs.enqueue("notify", {"text": text, "via": via, "to": to}, key=key)

    def now(self):
        return self.s.clock()

    # ---------------------------------------------------------------- publishing
    def queue_week(self, user):
        """Queue a publish job for every scheduled post, held until its slot. Safe to press twice."""
        self._require(user, "week.queue")
        out = {"queued": [], "already": []}
        for p in sorted(self.studio.posts.values(), key=lambda p: p["id"]):
            if p["status"] != "scheduled":
                continue
            d, h = p["slot"]
            r = self.jobs.enqueue("post.publish", {"post": p["id"], "version": p["version"], "slot": [d, h]},
                                  key=f"publish:{p['id']}-v{p['version']}@{d}-{h}", delay=max(0.0, slot_ts(d, h) - self.now()))
            out["already" if r["duplicate"] else "queued"].append(p["id"])
        if out["queued"]:
            self.audit.record(user, "week.queued", "campaign:first-week", {"posts": out["queued"]}, USERS[user]["role"])
        return out

    def _publish(self, pl, job):
        p = self.studio.posts[pl["post"]]
        if p["status"] != "scheduled" or p["version"] != pl["version"] or p["slot"] != pl["slot"]:
            return {"skipped": "superseded: the post changed or moved after this job was queued"}
        need = brand.requires(p)
        why = None
        if not all(r in p["approvals"] and p["approvals"][r]["version"] == p["version"] for r in need):
            why = "its approvals don't match the current version"
        elif any(i["severity"] == "block" for i in brand.check(p)):
            why = "it breaks a brand rule added after it was approved"
        if why:
            p["status"], p["slot"] = "changes_requested", None
            p["comments"].append({"by": "publisher", "text": f"Held at send time: {why}."})
            self.studio._log("publisher", "held", post=p["id"], why=why)
            self.audit.record("publisher", "post.held", f"post:{p['id']}", {"why": why})
            self.notify(f"{p['id']} was held at send time: {why}.", f"notify:held:{p['id']}-v{p['version']}")
            return {"held": why}
        key = f"{p['id']}-v{p['version']}"
        parts = self.studio.view(p["id"]).get("thread") or [p["text"]]
        try:
            self.adapters[CHANNEL[p["channel"]]].call("publish", post=p["id"], idempotency_key=key, parts=len(parts))
        except ChannelError as e:
            self.studio.outbox.append({"idempotency_key": key, "post": p["id"], "status": f"error {e.status}", "attempt": job["attempts"], "at": self.now()})
            if e.status in (401, 403):
                raise Permanent(f"{CHANNEL[p['channel']]} {e}")
            raise ConnectionError(f"{CHANNEL[p['channel']]} {e}")
        self.studio.outbox.append({"idempotency_key": key, "post": p["id"], "status": "sent", "attempt": job["attempts"], "at": self.now(),
                                   "channel": p["channel"], "parts": parts})
        p["status"] = "published"
        self.studio._log("publisher", "published", post=p["id"], attempts=job["attempts"])
        self.audit.record("publisher", "post.published", f"post:{p['id']}", {"key": key, "attempt": job["attempts"]})
        log.info("post published", extra={"ctx": {"post": p["id"], "channel": p["channel"], "attempt": job["attempts"]}})
        d, h = pl["slot"]
        self.s.put("sent", p["id"], {"post": p["id"], "channel": p["channel"], "slot": [d, h], "due": slot_ts(d, h), "at": self.now(),
                                     "attempts": job["attempts"], "key": key, "parts": len(parts)}, status="sent")
        self.jobs.enqueue("metrics.pull", {"post": p["id"]}, key=f"metrics:{p['id']}", delay=self.s.setting("metrics_after_hours") * 3600)
        return {"sent": key}

    def reconnect(self, user, channel):
        self._require(user, "channel.reconnect")
        self.audit.record(user, "channel.reconnected", f"channel:{channel}", None, USERS[user]["role"])
        dead = [j for j in self.jobs.list("dead") if j["kind"] == "post.publish" and CHANNEL[self.studio.posts[j["payload"]["post"]]["channel"]] == channel]
        for j in dead:
            self.jobs.retry(j["id"], user)
        return {"retried": [j["id"] for j in dead]}

    # ---------------------------------------------------------------- results and learning
    def learned(self, channel, day, hour):
        return round(engagement(channel, day, hour) * self.s.setting("learned")[channel][peak_of(channel, day, hour)], 3)

    def _metrics(self, pl):
        sent = self.s.get("sent", pl["post"])
        c, (d, h) = sent["channel"], sent["slot"]
        r = self.adapters[CHANNEL[c]].call("insights", post=pl["post"])
        rate = r["engagements"] / r["impressions"]
        forecast = BASE_RATE[c] * engagement(c, d, h)
        ratio = round(rate / forecast, 2)
        i = peak_of(c, d, h)
        L = self.s.setting("learned")
        old = L[c][i]
        L[c][i] = round(old * 0.5 + ratio * 0.5, 2)  # move halfway towards what we saw: one post is evidence, not proof
        self.s.set_setting("learned", L)
        days, ph, _ = PEAKS[c][i]
        self.s.put("result", pl["post"], {"post": pl["post"], "channel": c, "slot": [d, h], "impressions": r["impressions"], "engagements": r["engagements"],
                                          "rate": round(rate, 4), "forecast": round(forecast, 4), "ratio": ratio, "peak": f"{int(ph)}:{int(ph % 1 * 60):02d}",
                                          "weight": [old, L[c][i]], "at": self.now()}, status="in")
        log.info("results in", extra={"ctx": {"post": pl["post"], "ratio": ratio, "peak": i, "weight": L[c][i]}})
        self._propose(c, pl["post"])
        return {"ratio": ratio, "weight": L[c][i]}

    def _propose(self, channel, because):
        """Posts still waiting on this channel: is a free slot now clearly better than theirs?"""
        for p in self.studio.posts.values():
            if p["channel"] != channel or p["status"] != "scheduled" or slot_ts(*p["slot"]) <= self.now() + 3600:
                continue
            cur = self.learned(channel, *p["slot"])
            best = None
            for d in range(7):
                for h in range(WEEK["window"][0], WEEK["window"][1]):
                    if slot_ts(d, h) <= self.now() + 3600 or self.studio.slot_problems(p["id"], d, h):
                        continue
                    v = self.learned(channel, d, h)
                    if best is None or v > best[0]:
                        best = (v, d, h)
            if best and cur and best[0] >= cur * self.s.setting("move_threshold") and [best[1], best[2]] != p["slot"]:
                ex = self.s.get("proposal", p["id"])
                if ex and ex.get("_status") == "open":
                    continue
                self.s.put("proposal", p["id"], {"post": p["id"], "channel": channel, "from": p["slot"], "to": [best[1], best[2]], "now": cur, "then": best[0],
                                                 "because": because, "at": self.now()}, status="open")
                self.audit.record("system", "move.proposed", f"post:{p['id']}", {"to": [best[1], best[2]], "because": because})
                self.notify(f"Results from {because} suggest moving {p['id']} to {WEEK['days'][best[1]]} {best[2]}:00.", f"notify:move:{p['id']}:{best[1]}-{best[2]}")

    def decide_proposal(self, user, pid, accept):
        self._require(user, "proposal.decide")
        pr = self.s.get("proposal", pid)
        if not pr or pr["_status"] != "open":
            raise KeyError(pid)
        if accept:
            self.studio.schedule(pid, user, *pr["to"])
        data = {k: v for k, v in pr.items() if not k.startswith("_")}
        self.s.put("proposal", pid, dict(data, decided_by=user, decided_at=self.now()), status="accepted" if accept else "declined")
        self.audit.record(user, "move.accepted" if accept else "move.declined", f"post:{pid}", {"to": pr["to"]}, USERS[user]["role"])
        if accept:
            self.queue_week(user)

    # ---------------------------------------------------------------- brand kit
    def add_banned(self, user, word, why=""):
        self._require(user, "brand.edit")
        word = word.strip().lower()
        if not word or word in BRAND["banned"]:
            raise ValueError("empty or already banned")
        BRAND["banned"].append(word)
        self.s.set_setting("banned_added", (self.s.setting("banned_added") or []) + [word])
        self.audit.record(user, "brand.banned_added", "brand:banned", {"word": word, "why": why}, USERS[user]["role"])
        return self.jobs.enqueue("brand.recheck", {"word": word, "by": user, "why": why}, key=f"recheck:banned:{word}")

    def _recheck(self, pl):
        pulled, live = [], []
        for p in sorted(self.studio.posts.values(), key=lambda p: p["id"]):
            hit = any(i["severity"] == "block" for i in brand.check(p))
            if p["status"] == "published" and pl["word"] in p["text"].lower():
                live.append(p["id"])
            if p["status"] in ("in_review", "approved", "scheduled") and hit:
                was = p["status"]
                p["status"], p["slot"], p["approvals"] = "changes_requested", None, {}
                p["comments"].append({"by": "brand kit", "text": f"“{pl['word']}” was added to the banned words. {pl['why']}".strip()})
                self.studio._log("brand kit", "pulled back", post=p["id"], word=pl["word"])
                pulled.append({"post": p["id"], "was": was})
        self.s.put("recheck", pl["word"], {"word": pl["word"], "by": pl["by"], "why": pl["why"], "at": self.now(), "pulled": pulled, "live": live}, status="done")
        if pulled:
            self.notify(f"New banned word “{pl['word']}”: {', '.join(x['post'] for x in pulled)} went back to Nora.", f"notify:recheck:{pl['word']}")
        log.info("brand recheck", extra={"ctx": {"word": pl["word"], "pulled": len(pulled), "live": len(live)}})
        return {"pulled": [x["post"] for x in pulled], "already_live": live}

    # ---------------------------------------------------------------- weekly report
    def send_report(self, user, week):
        self._require(user, "report.send")
        return self.jobs.enqueue("report.weekly", {"week": week}, key=f"report:first-week:{week}")

    def _report(self, pl):
        sent = self.s.list("sent", limit=100)
        res = {r["post"]: r for r in self.s.list("result", limit=100)}
        posts = self.studio.posts
        reach = sum(r["impressions"] for r in res.values())
        rows = [r for r in res.values()]
        avg = round(sum(r["ratio"] for r in rows) / len(rows), 2) if rows else None
        best = max(rows, key=lambda r: r["ratio"]) if rows else None
        kp = {k["id"]: sorted({posts[s["post"]]["channel"] for s in sent if any(a.lower() in posts[s["post"]]["text"].lower() for a in k["anchors"])}) for k in KEY_POINTS}
        held = sorted(p["id"] for p in posts.values() if any(c["by"] in ("publisher", "brand kit") for c in p["comments"]))
        rep = {"week": pl["week"], "published": len(sent), "reach": reach, "vs_forecast": avg, "best": best and best["post"],
               "held": held, "key_points": kp, "unpublished": [p["id"] for p in posts.values() if p["status"] not in ("published",)], "at": self.now()}
        self.s.put("report", pl["week"], rep, status="sent")
        text = (f"First-week campaign, {pl['week']}: {len(sent)} posts out, {reach:,} impressions, {avg}x the forecast engagement; "
                f"best: {rep['best']}. Held before send: {', '.join(held) or 'none'}.")
        self.adapters["Slack"].call("send", to=self.s.setting("report_channel"), text=text)
        self.adapters["Email"].call("send", to=self.s.setting("report_email"), text=text)
        return {"sent_to": ["Slack", "Email"]}

    # ---------------------------------------------------------------- admin
    def error_action(self, user, job_id, what):
        self._require(user, "errors.manage")
        (self.jobs.retry if what == "retry" else self.jobs.drop)(job_id, user)

    def update_setting(self, user, k, v):
        self._require(user, "settings.edit")
        if k not in DEFAULT_SETTINGS:
            raise KeyError(k)
        old = self.s.setting(k)
        self.s.set_setting(k, v)
        self.audit.record(user, "setting.changed", f"setting:{k}", {"from": old, "to": v}, USERS[user]["role"])

    def integrations(self):
        return [dict(a.status(), env=ENV[k]) for k, a in self.adapters.items()]


# ---------------------------------------------------------------- the demo week
ACTUAL = {  # what each channel's insights API returns a day later (impressions, engagements)
    "P-05": (3120, 25), "P-01": (8410, 487), "P-09": (6230, 330), "P-04": (7020, 351), "P-02": (2890, 52), "P-03": (5480, 361), "P-08": (6110, 402),
}


def demo_run():
    """The campaign week, run on the service with a fake clock. The Friday before: drafts fixed,
    approved and queued. Monday: X rate-limits the first post, which retries. Tuesday: Monday's X lunchtime post
    underperforms its forecast, so the model proposes moving Friday's X lunchtime post to a morning
    slot and Sam accepts. Wednesday: Sam bans "no new tools", and the recheck pulls Sunday's Instagram post back
    four days early; Nora rewrites it and it is re-approved. Saturday: the Instagram token has
    expired, the post waits in the error queue, Omar reconnects and it goes out. Monday after: the
    weekly report. Roles are refused along the way."""
    from .platform import logs
    logs.setup()
    clock = [float(slot_ts(-3, 16))]                                  # Friday before the campaign week, 16:00
    tick = lambda sec: clock.__setitem__(0, clock[0] + sec)  # noqa: E731
    store = Store(clock=lambda: clock[0])
    insights = lambda post, **kw: {"impressions": ACTUAL[post][0], "engagements": ACTUAL[post][1]}  # noqa: E731
    adapters = {k: Mock(k, {"insights": insights} if k in CHANNEL.values() else None) for k in ENV}
    svc = Service(Studio(), store, adapters)
    st = svc.studio
    added = []

    def attempt(fn, *a):
        try:
            return fn(*a)
        except (Forbidden, Denied, ValueError, KeyError) as e:
            log.info("refused", extra={"ctx": {"action": fn.__name__, "why": str(e)}})

    def until(day, hour, minute=0):
        target = slot_ts(day, hour) + minute * 60
        while clock[0] < target:
            svc.jobs.run_due()
            tick(60)
        svc.jobs.run_due()

    try:
        # Friday before: Nora fixes and submits; Sam and Priya approve; Claude drafts the uncovered point.
        st.fix("P-01", "nora"); st.fix("P-05", "nora")
        st.edit("P-03", "nora", alt="A senior technician and a new hire loading tools into a van"); st.fix("P-03", "nora")
        st.edit("P-02", "nora", text="New field service technicians now run jobs alone after 5.5 days instead of 9. Three habits made the difference. "
                                     + brand.utm("x"))
        st.suggest("K4")
        for pid in ("P-01", "P-03", "P-04", "P-05", "P-08", "P-09"):
            st.submit(pid, "nora")
            st.approve(pid, "sam")
        st.approve("P-01", "priya"); st.approve("P-04", "priya")
        st.auto_schedule("sam")
        tick(30 * 60)
        st.submit("P-02", "nora"); st.approve("P-02", "sam")
        st.schedule("P-02", "sam", 4, 12)                                 # Friday lunch, dragged by Sam
        attempt(svc.queue_week, "priya")                                  # legal approves, it doesn't schedule
        svc.queue_week("sam")
        svc.queue_week("nora")                                            # pressed twice: nothing queued again
        adapters["X"].fail_next(1, ChannelError(429, "Too Many Requests: rate limit for this app, retry after 60s"))
        until(1, 12, 30)                                                  # Tue: P-05 metrics in, a move proposed for P-02
        attempt(svc.decide_proposal, "priya", "P-02", True)
        until(1, 15)
        svc.decide_proposal("sam", "P-02", True)
        until(2, 14)                                                      # Wed 14:00
        attempt(svc.add_banned, "nora", "no new tools")
        svc.add_banned("sam", "no new tools", "We sell software; the line undercuts the product.")
        added.append("no new tools")
        until(4, 10)                                                      # Fri: Nora rewrites P-08, Sam re-approves
        st.edit("P-08", "nora", text=st.posts["P-08"]["text"].replace("Three habits, no new tools.", "Three planned habits."))
        st.submit("P-08", "nora"); st.approve("P-08", "sam")
        st.auto_schedule("sam")
        svc.queue_week("sam")
        adapters["Instagram"].fail_next(1, ChannelError(401, "Unauthorized: the access token has expired"))
        until(5, 11, 30)
        attempt(svc.reconnect, "sam", "Instagram")
        attempt(svc.error_action, "nora", 1, "retry")
        tick(10 * 60)
        svc.reconnect("omar", "Instagram")
        until(7, 12, 5)                                                   # Monday after: every result is in
        svc.send_report("sam", "2026-W49")
        svc.send_report("omar", "2026-W49")                               # already sent this week
        until(7, 12, 10)
        attempt(svc.update_setting, "sam", "move_threshold", 1.1)
        svc.update_setting("omar", "move_threshold", 1.2)
    finally:
        for w in added:
            BRAND["banned"].remove(w)
    return svc
