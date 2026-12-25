"""The service around the studio: publishing, results and the brand kit as background jobs, with
roles and a hash-chained audit log.

- Publishing is one job per scheduled post, keyed by post, version and slot, and held until the
  slot. At send time the job checks again that the approvals match the current version and that the
  post passes the current brand kit; if not, the post is held and the writer is told. A channel
  rate limit retries with backoff and the request keeps its idempotency key, so nothing posts twice.
  An expired channel token goes to the error queue until an admin reconnects the channel.
- A day after a post goes out, a metrics job pulls its results and compares them with the forecast
  the slot was chosen on. The best-time model learns from the gap (model.py), and posts still waiting
  are checked against it: when a free slot now looks clearly better, the brand lead gets a proposal
  with the chance that it really is. Nothing moves on its own.
- Plans (place, shift, resume) are previewed, kept, applied all or none, and can be undone. A pause
  stops sending at once; resuming gives what it held back new slots instead of a late burst.
- When the brand lead changes the brand kit, a recheck job runs every post in review, approved or
  scheduled against the new rules at once. Posts that now break a rule go back to the writer with a
  note, and their queued publish jobs stand down, days before send time.
- A weekly report goes to Slack and email: what went out, what was held, results against forecast,
  which key points of the article reached each channel.
"""
from __future__ import annotations

import contextlib
import datetime
import hashlib
import json
import logging
from zoneinfo import ZoneInfo

from . import brand, drafting, model, story
from .data import BRAND, WEEK
from .platform import hooks
from .platform.adapters import Mock, pick
from .platform.audit import Audit
from .platform.auth import Forbidden, Roles
from .platform.jobs import Jobs, Permanent
from .platform.store import Store
from .claims import of
from .studio import PEAKS, Denied, Studio, engagement, peak_of

log = logging.getLogger("cadence")

USERS = {"nora": {"name": "Nora Lind", "role": "Writer"}, "sam": {"name": "Sam Okafor", "role": "Brand lead"},
         "priya": {"name": "Priya Raman", "role": "Legal"}, "omar": {"name": "Omar Haddad", "role": "Admin"}}
PERMISSIONS = {
    "week.queue": ["Writer", "Brand lead"], "article.add": ["Writer"], "brand.edit": ["Brand lead"], "proposal.decide": ["Brand lead"], "sending.resume": ["Brand lead", "Admin"],
    "report.send": ["Brand lead", "Admin"], "channel.reconnect": ["Admin"], "errors.manage": ["Admin"],
    "settings.edit": ["Admin"], "read": ["Writer", "Brand lead", "Legal", "Admin"], "admin.read": ["Admin"],
}
LIMITS = {"metrics_after_hours": (1, 168), "move_threshold": (1.0, 5.0), "max_late_hours": (0.25, 48)}  # number settings and their ranges
DEFAULT_SETTINGS = {"max_late_hours": 2, "metrics_after_hours": 24, "move_threshold": 1.15, "report_channel": "#marketing", "report_email": "marketing@fieldnote.example"}
ENV = {"LinkedIn": ["LINKEDIN_ORG_ID", "BUFFER_ACCESS_TOKEN"], "Instagram": ["INSTAGRAM_BUSINESS_ID", "BUFFER_ACCESS_TOKEN"],
       "X": ["X_API_KEY"], "Slack": ["SLACK_WEBHOOK_URL"], "Email": ["SMTP_URL"], "Claude": ["ANTHROPIC_API_KEY"],
       "Webhook": ["CADENCE_WEBHOOK_URL", "CADENCE_WEBHOOK_SECRET"]}
LIVE = {"Slack": hooks.SlackHook, "Claude": drafting.Claude, "Webhook": hooks.Webhook}  # the rest is simulated
CHANNEL = {"linkedin": "LinkedIn", "instagram": "Instagram", "x": "X"}
BASE_RATE = {"linkedin": 0.045, "instagram": 0.06, "x": 0.02}  # engagement rate at a channel's best hour, 26-week average
TZ, MONDAY = ZoneInfo(WEEK["tz"]), datetime.datetime.fromisoformat(WEEK["start"])  # slots are hours in the campaign's time zone


class ChannelError(Exception):
    def __init__(self, status, message):
        super().__init__(f"{status} {message}")
        self.status = status


def slot_ts(day, hour):
    return int((MONDAY + datetime.timedelta(days=day, hours=hour)).replace(tzinfo=TZ).timestamp())


T0 = slot_ts(0, 0)


def fmt(ts):
    t = datetime.datetime.fromtimestamp(ts, TZ)
    return f"{t:%a} {t.day} {t:%b} {t:%H:%M}"


def connect(env):
    """The adapters a server runs with: live where CADENCE_LIVE=1 and the credentials are there."""
    return {k: pick(k, ENV[k], Mock(k), LIVE.get(k), env) for k in ENV}


class Service:
    def __init__(self, studio=None, store=None, adapters=None, history=()):
        """history: earlier results as (channel, peak index, ratio to forecast), so the model starts with evidence."""
        self.s = store or Store()
        self.audit = Audit(self.s)
        self.jobs = Jobs(self.s, self.audit, base_delay=60)
        self.roles = Roles(USERS, PERMISSIONS)
        self.studio = studio or Studio()
        self.studio.now = self.slot_now
        self._rev = 0
        self._sync()
        self.adapters = adapters or {k: Mock(k) for k in ENV}
        for k, v in DEFAULT_SETTINGS.items():
            if self.s.setting(k) is None:
                self.s.set_setting(k, v)
        if self.s.setting("evidence") is None:
            ev = {c: [[] for _ in PEAKS[c]] for c in PEAKS}
            for c, i, ratio in history:
                ev[c][i].append(ratio)
            with self.change():
                self._teach(ev)
        self.jobs.handler("post.publish")(lambda p, j: self._publish(p, j))
        self.jobs.handler("metrics.pull")(lambda p, j: self._metrics(p))
        self.jobs.handler("brand.recheck")(lambda p, j: self._recheck(p))
        self.jobs.handler("report.weekly")(lambda p, j: self._report(p))
        self.jobs.handler("story.draft")(lambda p, j: self._draft_story(p))
        self.jobs.handler("event.send")(lambda p, j: self.adapters["Webhook"].call("send", **p))
        self.jobs.handler("notify")(lambda p, j: self.adapters[p.get("via", "Slack")].call("send", to=p.get("to"), text=p["text"]))

    def _require(self, user, perm):
        try:
            return self.roles.require(user, perm)
        except Forbidden as e:
            self.audit.record(user, "refused", perm, {"why": str(e)}, USERS.get(user, {}).get("role"))
            raise

    # ---------------------------------------------------------------- state
    def slot_now(self):
        """The current time as a (day, hour) of the campaign week; hours are fractional."""
        s = (datetime.datetime.fromtimestamp(self.now(), TZ).replace(tzinfo=None) - MONDAY).total_seconds()
        return int(s // 86400), (s % 86400) / 3600

    def _sync(self):
        """Pick up what another process (or an earlier run) saved."""
        saved = self.s.get("studio", "state")
        if saved and saved["_version"] != self._rev:
            self.studio.load(saved)
            self._rev = saved["_version"]

    @contextlib.contextmanager
    def look(self):
        """The studio for reading, up to date with what other processes saved."""
        with self.s.lock:
            self._sync()
            yield self.studio

    @contextlib.contextmanager
    def change(self):
        """One change to the studio: posts, jobs and audit entries are saved together or not at all."""
        with self.s.tx():
            self._sync()
            before, rev = self.studio.state(), self._rev
            try:
                yield self.studio
                self._rev = self.s.put("studio", "state", self.studio.state())
            except BaseException:
                self.studio.load(before)
                self._rev = rev
                raise

    ACTIONS = ("create", "edit", "fix", "restore", "reopen", "submit", "approve", "request_changes", "suggest", "schedule", "hold_slot", "unschedule",
               "set_priority", "auto_schedule", "correct_claim", "withdraw_claim", "close_fix", "pause")
    NO_TARGET = ("auto_schedule", "create", "pause")  # these take the user first

    def act(self, user, action, *args, **kw):
        """A studio action by a person: saved, and in the audit log whether it worked or was refused."""
        if action not in self.ACTIONS:
            raise KeyError(action)
        role = USERS.get(user, {}).get("role")
        bare = action in self.NO_TARGET
        verb = {"correct_claim": "claim.corrected", "withdraw_claim": "claim.withdrawn", "close_fix": "live.fixed", "pause": "sending.paused"}.get(action, f"post.{action}")
        target = "campaign:first-week" if bare else f"{ {'claim': 'claim', 'live': 'fix'}.get(verb.split('.')[0], 'post') }:{args[0]}"
        try:
            with self.change() as st:
                out = getattr(st, action)(user, *args, **kw) if bare else getattr(st, action)(args[0], user, *args[1:], **kw)
                self.audit.record(user, verb, f"post:{out['id']}" if action == "create" else target, self._what(action, args, kw), role)
                if self.s.setting("week_queued"):  # from then on a post that gets a slot, or moves, goes out without another press
                    self._queue("system", revive=False)  # but not one whose sending somebody dropped
                if action in ("correct_claim", "withdraw_claim") and (out["pulled"] or out["live"] or out.get("carried")):
                    ch = st.ledger["changes"]
                    self.notify(f"{args[0]} changed: {', '.join(out['pulled']) or 'nothing'} went back to the writer, "
                                + (f"{', '.join(out['carried'])} got the new number and needs approval again, " if out.get("carried") else "") + f"{', '.join(out['live']) or 'nothing'} is already live.", f"notify:claim:{args[0]}:{len(ch)}")
                    self.event("claim.changed", dict({"claim": args[0], "to": ch[-1]["to"]}, **out), f"{args[0]}:{len(ch)}")
                if action == "pause":
                    self.notify(f"{USERS[user]['name']} paused sending on {', '.join(CHANNEL[c] for c in out['channels'])}: {out['why']}", f"notify:pause:{out['id']}")
                return out
        except Denied as e:
            self.audit.record(user, "refused", f"post.{action}", {"post": args[0] if args else None, "why": str(e)}, role)
            raise

    def _what(self, action, args, kw):
        if action == "schedule":
            return {"slot": list(args[1:3])}
        if action in ("submit", "approve", "edit", "fix"):
            return {"version": self.studio.posts[args[0]]["version"]}
        if action == "correct_claim":
            return dict({"to": args[1], "why": args[2]}, **({"carry": True} if kw.get("carry") else {}))
        if action == "pause":
            return {"channels": list(args[0]), "why": args[1]}
        return {"note": args[1]} if action in ("request_changes", "withdraw_claim", "close_fix") else {}

    # ---------------------------------------------------------------- articles
    def add_article(self, user, title, url, text, author="", via=None):
        """Take in an article. A job reads it and makes the drafts, so a slow model holds nobody up.
        The same address is only ever taken in once. via: the system that sent it, instead of a person."""
        if via is None:
            self._require(user, "article.add")
        art, who = story.read(title, url, text, author), via or user
        with self.change() as st:
            here = next((s for s in st.stories() if s["url"] == art["url"]), None)
            if here:
                return {"article": here["id"], "job": None, "duplicate": True}
            r = self.jobs.enqueue("story.draft", {"article": art, "by": who}, key=f"story:{art['url']}")
            if not r["duplicate"]:
                self.audit.record(who, "article.received", f"article:{art['slug']}", {"title": art["title"]}, None if via else USERS[user]["role"])
        return {"article": None, "job": r["id"], "duplicate": r["duplicate"]}

    def _draft_story(self, pl):
        art = pl["article"]
        with self.look() as st:
            here = next((s for s in st.stories() if s["url"] == art["url"]), None)
            if here:  # a repeat after a crash
                return {"article": here["id"], "already": True}
            new = st.new_story(art)
            kit = dict(st.kit(), claims=new["claims"], url=art["url"], campaign=art["slug"], units=new["story"]["units"], quoted_people=BRAND["quoted_people"] + new["story"]["people"])
        ask = {"article": art, "rules": {k: kit[k] for k in ("product", "channels", "banned", "absolute", "competitors")}}
        out = self._ask_claude(**ask)  # outside the transaction: it takes a while
        found = story.problems(out, art, kit) if out.get("posts") else []
        if found:  # one more try, with what the checks said
            again = self._ask_claude(previous=out, problems=found, **ask)
            if again.get("posts") and len(story.accept(again, art, kit)["posts"]) >= len(story.accept(out, art, kit)["posts"]):
                out = again
        written = story.accept(out, art, kit) if out.get("posts") else None
        with self.change() as st:
            if any(s["url"] == art["url"] for s in st.stories()):
                return {"already": True}
            r = st.take_story(pl["by"], art, written)
            self.audit.record(pl["by"], "article.added", f"article:{r['id']}", {k: r[k] for k in ("claims", "key_points", "posts", "by")}, USERS.get(pl["by"], {}).get("role"))
            self.notify(f"New article “{art['title']}”: {len(r['posts'])} drafts are ready.", f"notify:article:{r['id']}")
            self.event("article.added", {"article": r["id"], "url": art["url"], "posts": r["posts"]}, r["id"])
        return r

    def _ask_claude(self, **ask):
        """An outage is retried by the job. A refusal that won't change (no package, a bad key) must not cost the article."""
        try:
            return self.adapters["Claude"].call("draft", **ask)
        except Permanent as e:
            log.warning("drafting without Claude: %s", e)
            return {}

    def create_once(self, user, key, *args):
        """Create a post, once per key: a client that repeats a request gets the post it already made."""
        if not key:
            return self.act(user, "create", *args)
        rid, want, refused = f"{user}:{key}", hashlib.sha256(json.dumps(args).encode()).hexdigest(), None
        with self.s.tx():
            seen = self.s.get("idempotency", rid)
            if seen:
                if seen["request"] != want:
                    raise ValueError("this Idempotency-Key was used for a different post")
                with self.look() as st:
                    return st.view(seen["post"])
            try:
                out = self.act(user, "create", *args)
                self.s.put("idempotency", rid, {"post": out["id"], "request": want})
                return out
            except Denied as e:  # let the refusal reach the audit log before it is raised
                refused = e
        raise refused

    def event(self, kind, data, ref):
        """Tell the client's other systems, through a signed webhook with retries."""
        if "Webhook" in self.adapters:
            self.jobs.enqueue("event.send", {"id": f"{kind}:{ref}", "type": kind, "at": self.now(), "data": data}, key=f"event:{kind}:{ref}")

    # ---------------------------------------------------------------- plans
    PLAN_PERMISSION = "week.queue"

    def preview(self, user, kind, **opts):
        """Work out a plan and keep it, so it can be looked at, applied in part, and undone."""
        self._require(user, self.PLAN_PERMISSION)
        with self.change() as st:
            plan = st.make_plan(user, kind, **opts)
            pid = f"L{len(self.s.list('plan')) + 1}"
            self.s.put("plan", pid, dict(plan, id=pid, by=user, at=self.now()), status="preview")
        return self.s.get("plan", pid)

    def _plan(self, plan_id, status):
        pl = self.s.get("plan", plan_id)
        if pl is None:
            raise KeyError(plan_id)
        if pl["_status"] != status:
            raise Denied(f"this plan is {pl['_status']}")
        return pl, {k: v for k, v in pl.items() if not k.startswith("_")}

    def apply(self, user, plan_id, only=None):
        self._require(user, self.PLAN_PERMISSION)
        with self.change() as st:
            pl, data = self._plan(plan_id, "preview")
            if pl["kind"] == "resume":
                raise Denied("resume sending to use this plan")
            done = st.apply_plan(user, data, only)
            self.s.put("plan", plan_id, dict(data, undo=done["undo"]), status="applied", expect_version=pl["_version"])
            self.audit.record(user, "plan.applied", f"plan:{plan_id}", {"kind": pl["kind"], "moved": done["moved"]}, USERS[user]["role"])
            self.queue_week(user)
        return self.s.get("plan", plan_id)

    def undo(self, user, plan_id):
        self._require(user, self.PLAN_PERMISSION)
        with self.change() as st:
            pl, data = self._plan(plan_id, "applied")
            back = st.undo_plan(user, data["undo"])
            self.s.put("plan", plan_id, data, status="undone", expect_version=pl["_version"])
            self.audit.record(user, "plan.undone", f"plan:{plan_id}", {"posts": back}, USERS[user]["role"])
            self.queue_week(user)
        return self.s.get("plan", plan_id)

    def resume(self, user, pause_id, plan_id=None, only=None):
        """Start sending again. Posts the pause held back take the slots of a resume plan; without one
        they go back to approved, so nothing fires late the moment sending starts."""
        self._require(user, "sending.resume")
        with self.change() as st:
            moved = []
            if plan_id:
                pl, data = self._plan(plan_id, "preview")
                if pl["kind"] != "resume":
                    raise Denied("that isn't a resume plan")
                moved = st.apply_plan(user, data, only)["moved"]
                self.s.put("plan", plan_id, data, status="applied", expect_version=pl["_version"])
            mine = next((p["channels"] for p in st.pauses if p["id"] == pause_id), None)
            for i in st.displaced(channels=mine):  # another pause keeps what it holds
                st.posts[i]["slot"], st.posts[i]["status"] = None, "approved"
            st.resume(user, pause_id)
            self.audit.record(user, "sending.resumed", f"pause:{pause_id}", {"moved": moved}, USERS[user]["role"])
            self._queue("system", revive=False)
        return {"moved": moved}

    def notify(self, text, key, via="Slack", to=None):
        self.jobs.enqueue("notify", {"text": text, "via": via, "to": to}, key=key)

    def now(self):
        return self.s.clock()

    # ---------------------------------------------------------------- publishing
    def queue_week(self, user):
        """Queue a publish job for every scheduled post, held until its slot. Safe to press twice."""
        self._require(user, "week.queue")
        self.s.set_setting("week_queued", True)
        return self._queue(user)

    def _queue(self, user, revive=True):
        out = {"queued": [], "already": []}
        with self.change():
            for p in sorted(self.studio.posts.values(), key=lambda p: p["id"]):
                if p["status"] != "scheduled":
                    continue
                d, h = p["slot"]
                r = self.jobs.enqueue("post.publish", {"post": p["id"], "version": p["version"], "slot": [d, h]},
                                      key=f"publish:{p['id']}-v{p['version']}@{d}-{h}", delay=max(0.0, slot_ts(d, h) - self.now()), revive=revive)
                out["already" if r["duplicate"] else "queued"].append(p["id"])
            if out["queued"]:
                self.audit.record(user, "week.queued", "campaign:first-week", {"posts": out["queued"]}, USERS.get(user, {}).get("role"))
        return out

    def _why_not(self, p, slot):
        """Why a post that is due may not go out after all, and the status it goes back to."""
        if not all(r in p["approvals"] and p["approvals"][r]["version"] == p["version"] for r in brand.requires(p, self.studio.kit(p))):
            return "its approvals don't match the current version", "changes_requested"
        if any(i["severity"] == "block" for i in brand.check(p, self.studio.kit(p))):
            return "it breaks a brand rule added after it was approved", "changes_requested"
        d, h = self.slot_now()
        early = next((why for until, why in self.studio._gates(p) if d * 24 + h < until), None)
        if early:
            return early, "approved"
        late = (self.now() - slot_ts(*slot)) / 3600
        if late > self.s.setting("max_late_hours"):  # after an outage, don't fire a day of posts at once
            return f"its slot passed {late:.0f} hours ago", "approved"
        return None, None

    def _publish(self, pl, job):
        """Three steps, so a crash between any two can't post twice or lose the post: write down that the
        post is being sent, call the channel outside the transaction, record the outcome. A repeat run that
        finds the first note asks the channel whether the post arrived before sending it again."""
        with self.change() as st:
            p = st.posts.get(pl["post"])
            if not p or p["status"] != "scheduled" or p["version"] != pl["version"] or p["slot"] != pl["slot"]:
                return {"skipped": "superseded: the post changed or moved after this job was queued"}
            unsure = bool(p.get("sending"))
            stop = st.paused(p["channel"])
            if stop and not unsure:
                return {"paused": stop["id"]}  # the post keeps its place until someone resumes with a plan
            why, back = (None, None) if unsure else self._why_not(p, pl["slot"])
            if why:
                p["status"], p["slot"] = back, None
                p["comments"].append({"by": "publisher", "text": f"Held at send time: {why}."})
                st._log("publisher", "held", post=p["id"], why=why)
                self.audit.record("publisher", "post.held", f"post:{p['id']}", {"why": why})
                self.notify(f"{p['id']} was held at send time: {why}.", f"notify:held:{p['id']}-v{p['version']}@{pl['slot'][0]}-{pl['slot'][1]}")
                self.event("post.held", {"post": p["id"], "why": why}, f"{p['id']}-v{p['version']}@{pl['slot'][0]}-{pl['slot'][1]}")
                return {"held": why}
            key = p["sending"] = f"{p['id']}-v{p['version']}"
            channel, parts = p["channel"], st.view(p["id"]).get("thread") or [p["text"]]
        api = self.adapters[CHANNEL[channel]]
        asked = found = False
        try:
            if unsure:
                asked = True
                found, asked = api.call("lookup", idempotency_key=key).get("found"), False
            if found:
                pass  # it arrived the first time
            elif stop:
                with self.change() as st:
                    st.posts[pl["post"]].pop("sending", None)
                return {"paused": stop["id"]}
            else:
                api.call("publish", post=pl["post"], idempotency_key=key, parts=len(parts))
        except ChannelError as e:
            with self.change() as st:
                if not asked and e.status < 500:  # refused: nothing was posted. Otherwise it may be there, so the next run asks first
                    st.posts[pl["post"]].pop("sending", None)
                st.outbox.append({"idempotency_key": key, "post": pl["post"], "status": f"error {e.status}", "attempt": job["attempts"], "at": self.now()})
            if e.status in (401, 403):
                raise Permanent(f"{CHANNEL[channel]} {e}")
            raise ConnectionError(f"{CHANNEL[channel]} {e}")
        with self.change() as st:
            p = st.posts[pl["post"]]
            p.pop("sending", None)
            p["status"] = "published"
            st.went_live(p["id"])
            st.outbox.append({"idempotency_key": key, "post": p["id"], "status": "sent", "attempt": job["attempts"], "at": self.now(), "channel": channel, "parts": parts})
            st._log("publisher", "published", post=p["id"], attempts=job["attempts"])
            self.audit.record("publisher", "post.published", f"post:{p['id']}", {"key": key, "attempt": job["attempts"]})
            self.event("post.published", {"post": p["id"], "article": of(p), "channel": channel, "key": key}, key)
            d, h = pl["slot"]
            self.s.put("sent", p["id"], {"post": p["id"], "channel": channel, "slot": [d, h], "due": slot_ts(d, h), "at": self.now(),
                                         "attempts": job["attempts"], "key": key, "parts": len(parts)}, status="sent")
            self.jobs.enqueue("metrics.pull", {"post": p["id"]}, key=f"metrics:{p['id']}", delay=self.s.setting("metrics_after_hours") * 3600)
        log.info("post published", extra={"ctx": {"post": pl["post"], "channel": channel, "attempt": job["attempts"]}})
        return {"sent": key}

    def reconnect(self, user, channel):
        self._require(user, "channel.reconnect")
        if channel not in CHANNEL.values():
            raise KeyError(channel)
        self.audit.record(user, "channel.reconnected", f"channel:{channel}", None, USERS[user]["role"])
        dead = [j for j in self.jobs.list("dead") if j["kind"] == "post.publish" and CHANNEL[self.studio.posts[j["payload"]["post"]]["channel"]] == channel]
        for j in dead:
            self.jobs.retry(j["id"], user)
        return {"retried": [j["id"] for j in dead]}

    # ---------------------------------------------------------------- results and learning
    def learned(self, channel, day, hour):
        return self.studio.score(channel, day, hour) / 1000

    def _teach(self, evidence):
        """Turn the evidence into the multipliers every forecast and plan uses."""
        self.s.set_setting("evidence", evidence)
        self.studio.learned = {c: [model.posterior(r)["mult"] for r in evidence[c]] for c in evidence}
        self.s.set_setting("learned", self.studio.learned)

    def chance(self, channel, a, b):
        """Percent chance that slot a does better than slot b on a channel."""
        ev, (i, j) = self.s.setting("evidence")[channel], (peak_of(channel, *a), peak_of(channel, *b))
        return model.chance_better(engagement(channel, *a), model.posterior(ev[i]), engagement(channel, *b), model.posterior(ev[j]), i == j)

    def _metrics(self, pl):
        sent = self.s.get("sent", pl["post"])
        c, (d, h) = sent["channel"], sent["slot"]
        done = self.s.get("result", pl["post"])
        if done:  # a repeat after a crash must not teach the model the same post twice
            return {"ratio": done["ratio"], "already": True}
        r = self.adapters[CHANNEL[c]].call("insights", post=pl["post"])
        if r["impressions"] <= 0:
            raise ConnectionError(f"{CHANNEL[c]} has no impressions yet")
        with self.change():
            return self._learn(pl, r, c, d, h)

    def _learn(self, pl, r, c, d, h):
        rate = r["engagements"] / r["impressions"]
        forecast = BASE_RATE[c] * engagement(c, d, h)
        ratio = round(rate / forecast, 2)
        i = peak_of(c, d, h)
        old, ev = self.studio.learned[c][i], self.s.setting("evidence")
        ev[c][i].append(ratio)
        self._teach(ev)
        L = self.studio.learned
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
                self.s.put("proposal", p["id"], {"post": p["id"], "channel": channel, "from": p["slot"], "to": [best[1], best[2]], "now": cur, "then": best[0], "chance": self.chance(channel, best[1:], p["slot"]),
                                                 "because": because, "at": self.now()}, status="open")
                self.audit.record("system", "move.proposed", f"post:{p['id']}", {"to": [best[1], best[2]], "because": because})
                self.notify(f"Results from {because} suggest moving {p['id']} to {WEEK['days'][best[1]]} {best[2]}:00.", f"notify:move:{p['id']}:{best[1]}-{best[2]}")

    def decide_proposal(self, user, pid, accept):
        self._require(user, "proposal.decide")
        pr = self.s.get("proposal", pid)
        if not pr or pr["_status"] != "open":
            raise KeyError(pid)
        with self.change() as st:
            if accept:
                st.schedule(pid, user, *pr["to"])
            data = {k: v for k, v in pr.items() if not k.startswith("_")}
            self.s.put("proposal", pid, dict(data, decided_by=user, decided_at=self.now()), status="accepted" if accept else "declined", expect_version=pr["_version"])
            self.audit.record(user, "move.accepted" if accept else "move.declined", f"post:{pid}", {"to": pr["to"]}, USERS[user]["role"])
        if accept:
            self.queue_week(user)

    # ---------------------------------------------------------------- brand kit
    def add_banned(self, user, word, why=""):
        self._require(user, "brand.edit")
        word = " ".join(word.split()).lower()
        if not 2 <= len(word) <= 60:
            raise ValueError("a banned word is 2 to 60 characters")
        with self.change() as st:
            if word in st.kit()["banned"]:
                raise ValueError("already banned")
            st.banned.append(word)
            self.audit.record(user, "brand.banned_added", "brand:banned", {"word": word, "why": why}, USERS[user]["role"])
            return self.jobs.enqueue("brand.recheck", {"word": word, "by": user, "why": why}, key=f"recheck:banned:{word}")

    def decide_rule(self, user, word, accept):
        """A rule learned from review: ban the wording, or never suggest it again."""
        self._require(user, "brand.edit")
        with self.change() as st:
            if word not in [r["word"] for r in st.learned_rules()]:
                raise KeyError(word)
            if accept:
                return self.add_banned(user, word, "Learned from review.")
            self.audit.record(user, "brand.rule_declined", "brand:banned", {"word": word}, USERS[user]["role"])
            return st.pass_rule(user, word)

    def _recheck(self, pl):
        with self.change():
            return self._pull_back(pl)

    def _pull_back(self, pl):
        pulled, live = [], []
        uses = lambda p: bool(brand.find(pl["word"], p["text"]) or brand.find(pl["word"], p.get("alt") or ""))  # noqa: E731
        for p in sorted(self.studio.posts.values(), key=lambda p: p["id"]):
            hit = uses(p)
            if p["status"] == "published" and hit:
                live.append(p["id"])
            if p["status"] in ("in_review", "approved", "scheduled") and hit and not p.get("sending"):
                was = p["status"]
                self.studio._send_back(p)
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
        kp = {k["id"]: sorted({posts[s["post"]]["channel"] for s in sent if k["id"] in self.studio.covers(posts[s["post"]])}) for k in self.studio.ledger["key_points"]}
        held = sorted(p["id"] for p in posts.values() if any(c["by"] in ("publisher", "brand kit", "claims") for c in p["comments"]))
        rep = {"week": pl["week"], "published": len(sent), "reach": reach, "vs_forecast": avg, "best": best and best["post"],
               "held": held, "key_points": kp, "unpublished": [p["id"] for p in posts.values() if p["status"] not in ("published",)], "at": self.now()}
        self.s.put("report", pl["week"], rep, status="sent")
        text = (f"First-week campaign, {pl['week']}: {len(sent)} posts out, {reach:,} impressions, "
                + (f"{avg}x the forecast engagement; best: {rep['best']}. " if rows else "no results yet. ") + f"Held before send: {', '.join(held) or 'none'}.")
        for via, to in (("Slack", self.s.setting("report_channel")), ("Email", self.s.setting("report_email"))):
            self.notify(text, f"notify:report:{pl['week']}:{via}", via, to)  # one job each: a failed email doesn't repeat the Slack message
        return {"sent_to": ["Slack", "Email"]}

    # ---------------------------------------------------------------- admin
    def error_action(self, user, job_id, what):
        self._require(user, "errors.manage")
        job = self.jobs.get(job_id)
        if job is None:
            raise KeyError(job_id)
        if what == "retry":
            return self.jobs.retry(job_id, user)
        with self.change() as st:
            self.jobs.drop(job_id, user)
            p = st.posts.get(job["payload"].get("post")) if job["kind"] == "post.publish" else None
            if p and p["status"] == "scheduled" and p["slot"] == job["payload"]["slot"]:
                # without this the post would sit on the calendar and silently never go out
                unsure = p.pop("sending", None)
                p["status"], p["slot"] = "approved", None
                p["comments"].append({"by": "publisher", "text": "Sending was dropped." + (" Check the channel first: it may already be there." if unsure else "")})

    def update_setting(self, user, k, v):
        self._require(user, "settings.edit")
        if k not in DEFAULT_SETTINGS:
            raise KeyError(k)
        if k in LIMITS:
            lo, hi = LIMITS[k]
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not lo <= v <= hi:
                raise ValueError(f"{k} is a number from {lo} to {hi}")
        elif not isinstance(v, str) or not 1 <= len(v.strip()) <= 200:
            raise ValueError(f"{k} is a short text")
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

    # Friday before: Nora fixes and submits; Sam and Priya approve; Claude drafts the uncovered point.
    svc.act("nora", "fix", "P-01"); svc.act("nora", "fix", "P-05")
    svc.act("nora", "edit", "P-03", alt="A senior technician and a new hire loading tools into a van"); svc.act("nora", "fix", "P-03")
    svc.act("nora", "edit", "P-02", text="New field service technicians now run jobs alone after 5.5 days instead of 9. Three habits made the difference. "
                                 + brand.utm("x"))
    svc.act("nora", "suggest", "K4")
    for pid in ("P-01", "P-03", "P-04", "P-05", "P-08", "P-09"):
        svc.act("nora", "submit", pid)
        svc.act("sam", "approve", pid)
    svc.act("priya", "approve", "P-01"); svc.act("priya", "approve", "P-04")
    svc.act("sam", "auto_schedule")
    tick(30 * 60)
    svc.act("nora", "submit", "P-02"); svc.act("sam", "approve", "P-02")
    svc.act("sam", "schedule", "P-02", 4, 12)                                 # Friday lunch, dragged by Sam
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
    until(4, 10)                                                      # Fri: Nora rewrites P-08, Sam re-approves
    svc.act("nora", "edit", "P-08", text=st.posts["P-08"]["text"].replace("Three habits, no new tools.", "Three planned habits."))
    svc.act("nora", "submit", "P-08"); svc.act("sam", "approve", "P-08")
    svc.act("sam", "auto_schedule")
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
    return svc
