"""The service API (FastAPI).

    pip install "fastapi<0.130" "uvicorn<0.40"
    python -m cadence token sam                  # prints a token, and the hash that goes in CADENCE_TOKENS
    CADENCE_SERVICE=1 CADENCE_TOKENS=sam:<hash> uvicorn cadence.api:app --port 8000

Requests carry `Authorization: Bearer <token>`. CADENCE_DEV=1 accepts an X-User header instead, for
local use only. A worker thread runs due jobs; stop the server and it finishes the job in hand.

    GET  /healthz, /readyz                       alive; database and worker fine
    GET  /api/posts?status&channel&article&q&limit&offset   posts with their checks, approvals and slot; X-Total-Count
    POST /api/posts {channel, angle, text}       a new post (writer); an Idempotency-Key header makes a repeat safe
    GET  /api/articles; POST /api/articles {title, url, text}   take in an article; a job makes the drafts
    POST /hooks/article {title, url, text}       the same from a CMS, signed (platform/hooks.py), no token
    PUT  /api/posts/{id} {text, alt, version}    edit (writer); refused if version is no longer the current one
    POST /api/posts/{id}/restore {version}; GET /api/posts/{id}/diff?a=1&b=3
    POST /api/posts/{id}/submit|approve          the review flow; approve takes the {version} that was read
    POST /api/posts/{id}/changes {note}
    POST /api/posts/{id}/schedule {day, hour}    within the calendar rules
    POST /api/posts/{id}/hold {day, hour}        keep a slot for a post still in review
    POST /api/posts/{id}/unschedule|reopen
    POST /api/plans {kind, ...}                  preview a plan, a shift or a resume; nothing moves
    POST /api/plans/{id}/apply {only}, /undo     all or none
    POST /api/pauses {channels, why}; POST /api/pauses/{id}/resume {plan, only}
    GET  /api/claims; POST /api/claims/{id}/correct {value, why, carry}, /withdraw {why}
    GET  /api/claims/{id}/impact?value=30        what that correction would do to every post; nothing changes
    POST /api/live-fixes/{id} {how}              close a published post that stated a corrected claim
    POST /api/week/queue                         queue a publish job per scheduled post, held to its slot
    POST /api/brand/banned {word, why}           ban a word; every post in flight is rechecked
    GET  /api/brand/banned/preview?word=x        the posts that ban would touch; nothing changes
    GET  /api/brand/suggestions; POST {word, accept}   wording reviewers keep having removed
    GET  /api/results, /api/proposals, /api/reports
    POST /api/proposals/{id}/accept|decline
    POST /api/channels/{name}/reconnect          after a channel token expired; retries its dead jobs
    GET  /api/week.ics, /api/audit.csv           the week for a calendar app; the audit log (admin)
    GET  /api/jobs, /api/errors, /api/audit, /api/logs, /api/health   (admin)
    POST /api/errors/{job}/retry|drop, PUT /api/settings/{key}, POST /api/worker/run
"""
import contextlib
import logging
import os
import threading
from typing import Any, List, Literal, Optional

try:
    from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
    from fastapi.responses import JSONResponse, Response
    from pydantic import BaseModel, Field, StrictInt, ValidationError
except ImportError:  # pragma: no cover
    FastAPI = None

from . import exports
from .claims import of
from .data import BRAND
from .platform import hooks
from .platform.auth import Forbidden, Tokens
from .platform.store import Conflict
from .service import Service, connect
from .studio import Denied

log = logging.getLogger("cadence.api")
MAX_BODY = 64 * 1024
MAX_ARTICLE = 256 * 1024
ARTICLE_PATHS = ("/api/articles", "/hooks/article")
HEADERS = {"X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer", "Cache-Control": "no-store",
           "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'"}

if FastAPI:
    class Edit(BaseModel):
        text: Optional[str] = Field(None, min_length=1, max_length=5000)
        alt: Optional[str] = Field(None, max_length=1000)
        version: Optional[StrictInt] = None  # the version it was written on; refused when there is a newer one

    class Note(BaseModel):
        note: str = Field(min_length=1, max_length=1000)

    class Slot(BaseModel):
        day: StrictInt
        hour: StrictInt

    class Word(BaseModel):
        word: str = Field(max_length=200)
        why: str = Field("", max_length=300)

    class New(BaseModel):
        channel: str = Field(max_length=20)
        angle: str = Field(min_length=1, max_length=120)
        text: str = Field(min_length=1, max_length=5000)
        image: Optional[str] = Field(None, max_length=200, pattern=r"^[\w.-]+$")
        article: Optional[str] = Field(None, max_length=20)
        alt: Optional[str] = Field(None, max_length=1000)

    class Article(BaseModel):
        title: str = Field(min_length=1, max_length=400)
        url: str = Field(min_length=1, max_length=400)
        text: str = Field(min_length=1, max_length=60000)
        author: str = Field("", max_length=200)

    class Rule(BaseModel):
        word: str = Field(min_length=1, max_length=200)
        accept: bool

    class Seen(BaseModel):
        version: Optional[StrictInt] = None  # the version the reviewer read

    class Version(BaseModel):
        version: StrictInt

    class Plan(BaseModel):
        kind: Literal["plan", "shift", "resume"]
        posts: Optional[List[str]] = Field(None, max_length=200)
        hours: int = Field(0, ge=-168, le=168)
        snap: bool = False
        rearrange: bool = False
        in_review: bool = False
        max_per_day: Optional[int] = Field(None, ge=1, le=10)
        min_gap_hours: Optional[int] = Field(None, ge=0, le=24)
        start: Optional[int] = Field(None, ge=0, le=168)
        channels: Optional[List[str]] = Field(None, max_length=10)

    class Only(BaseModel):
        only: Optional[List[str]] = Field(None, max_length=200)
        plan: Optional[str] = Field(None, max_length=20)

    class Pause(BaseModel):
        channels: List[str] = Field(min_length=1, max_length=10)
        why: str = Field(min_length=1, max_length=300)

    class Correct(BaseModel):
        value: str = Field(min_length=1, max_length=20)
        why: str = Field(min_length=1, max_length=300)
        carry: bool = False  # put the new number into the posts in flight and keep their slots

    class Why(BaseModel):
        why: str = Field(min_length=1, max_length=300)

    class How(BaseModel):
        how: Literal["edited", "correction posted", "taken down"]

    class Setting(BaseModel):
        value: Any = None


class Worker(threading.Thread):
    """Runs due jobs until told to stop. A failure in the loop is logged and the loop goes on."""

    def __init__(self, svc, every=2.0):
        super().__init__(name="cadence-worker", daemon=True)
        self.svc, self.every, self.halt = svc, every, threading.Event()

    def run(self):
        while not self.halt.is_set():
            try:
                self.svc.jobs.run_due(limit=20)
            except Exception:  # noqa: BLE001
                log.exception("worker loop")
            self.halt.wait(self.every)

    def stop(self):
        self.halt.set()
        self.join(timeout=20)


class BodyLimit:
    """Refuses a request body over the limit while it streams in, with or without a Content-Length."""

    def __init__(self, app, limit=MAX_BODY):
        self.app, self.limit = app, limit

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        body, more, limit = b"", True, MAX_ARTICLE if scope["path"] in ARTICLE_PATHS else self.limit
        while more:
            m = await receive()
            if m["type"] == "http.disconnect":
                return
            body += m.get("body", b"")
            more = m.get("more_body", False)
            if len(body) > limit:
                return await JSONResponse({"detail": "The request is too large."}, 413, HEADERS)(scope, receive, send)
        sent = False

        async def replay():
            nonlocal sent
            if sent:
                return await receive()
            sent = True
            return {"type": "http.request", "body": body, "more_body": False}
        await self.app(scope, replay, send)


def make_app(svc, tokens=None, dev=False, worker=None, hook_secret=None, limiter=None):
    from .platform.logs import RECENT
    limiter = limiter or hooks.Limiter()

    @contextlib.asynccontextmanager
    async def life(_app):
        if worker:
            worker.start()
        yield
        if worker:
            worker.stop()

    app = FastAPI(title="Cadence", version="3.0", lifespan=life, docs_url="/docs" if dev else None, redoc_url=None, openapi_url="/openapi.json" if dev else None)
    app.add_middleware(BodyLimit)

    @app.middleware("http")
    async def headers(request, call_next):
        r = await call_next(request)
        for k, v in HEADERS.items():
            if k != "Content-Security-Policy" or request.url.path != "/docs":
                r.headers[k] = v
        return r

    def answer(status):
        async def handle(_request, exc):
            return JSONResponse({"detail": str(exc)}, status)
        return handle

    for exc, status in ((Forbidden, 403), (Denied, 409), (ValueError, 409), (Conflict, 409)):
        app.add_exception_handler(exc, answer(status))

    @app.exception_handler(KeyError)
    async def missing(request, exc):
        log.info("not found", extra={"ctx": {"path": request.url.path, "key": str(exc)}})
        return JSONResponse({"detail": "Not found."}, 404)

    def pace(who):
        wait = limiter.take(who)
        if wait:
            raise HTTPException(429, "Too many requests.", {"Retry-After": str(wait)})

    def address(request):
        return f"ip:{request.client.host if request.client else ''}"

    def caller(request: Request):
        user = (tokens.user(request.headers.get("authorization")) if tokens else None) or (request.headers.get("x-user") if dev else None)
        pace(user or address(request))
        if not user:
            raise HTTPException(401, "Send a valid bearer token.", {"WWW-Authenticate": "Bearer"})
        svc.roles.require(user, "read")
        return user

    def admin(user: str = Depends(caller)):
        svc.roles.require(user, "admin.read")
        return user

    @app.get("/healthz")
    def alive():
        return {"ok": True}

    @app.get("/readyz")
    def ready():
        ok = worker is None or worker.is_alive()
        try:
            svc.s.x("SELECT 1").fetchone()
        except Exception:  # noqa: BLE001
            ok = False
        return JSONResponse({"ok": ok}, 200 if ok else 503)

    @app.get("/api/posts")
    def posts(response: Response, status: Optional[str] = None, channel: Optional[str] = None, article: Optional[str] = None, q: str = Query("", max_length=200),
              limit: int = Query(200, ge=1, le=200), offset: int = Query(0, ge=0), user: str = Depends(caller)):
        find = q.strip().lower()
        with svc.look() as st:
            ids = [i for i in sorted(st.posts) for p in [st.posts[i]] if status in (None, p["status"]) and channel in (None, p["channel"]) and article in (None, of(p))
                   and find in f"{p['angle']} {p['text']}".lower()]
            response.headers["X-Total-Count"] = str(len(ids))
            return [st.view(i) for i in ids[offset:offset + limit]]

    @app.get("/api/articles")
    def articles(user: str = Depends(caller)):
        with svc.look() as st:
            return [{"id": s["id"], "title": s["source"]["title"], "url": s["url"], "campaign": s["slug"], "claims": sum(of(c) == s["id"] for c in st.ledger["claims"]),
                     "key_points": [dict(k, posts=[p for p in sorted(st.posts) if k["id"] in st.covers(st.posts[p])]) for k in st.ledger["key_points"] if of(k) == s["id"]],
                     "posts": [p for p in sorted(st.posts) if of(st.posts[p]) == s["id"]]} for s in st.stories()]

    @app.post("/api/articles", status_code=202)
    def add_article(body: Article, user: str = Depends(caller)):
        return svc.add_article(user, body.title, body.url, body.text, body.author)

    async def signed(request: Request):
        """The body of a webhook whose signature holds. A bad one learns nothing about why."""
        pace(address(request))
        body = await request.body()
        if not hooks.verify(hook_secret, request.headers.get("x-cadence-timestamp"), request.headers.get("x-cadence-signature"), body, svc.now()):
            raise HTTPException(401, "The signature doesn't match.")
        return body

    @app.post("/hooks/article", status_code=202)
    def hook(body: bytes = Depends(signed)):
        try:
            a = Article.model_validate_json(body)
        except ValidationError as e:
            raise HTTPException(422, [{"loc": list(x["loc"]), "msg": x["msg"]} for x in e.errors()])
        return svc.add_article(None, a.title, a.url, a.text, a.author, via="cms")

    @app.post("/api/posts", status_code=201)
    def create(body: New, user: str = Depends(caller), idempotency_key: Optional[str] = Header(None, max_length=100)):
        return svc.create_once(user, idempotency_key, body.channel, body.angle, body.text, body.image, body.alt, body.article)

    @app.get("/api/posts/{pid}/diff")
    def diff(pid: str, a: int, b: int, user: str = Depends(caller)):
        with svc.look() as st:
            return st.compare(pid, a, b)

    @app.post("/api/posts/{pid}/restore")
    def restore(pid: str, body: Version, user: str = Depends(caller)):
        return svc.act(user, "restore", pid, body.version)

    @app.post("/api/posts/{pid}/hold")
    def hold(pid: str, body: Slot, user: str = Depends(caller)):
        return svc.act(user, "hold_slot", pid, body.day, body.hour)

    @app.post("/api/posts/{pid}/unschedule")
    def unschedule(pid: str, user: str = Depends(caller)):
        return svc.act(user, "unschedule", pid)

    @app.post("/api/posts/{pid}/reopen")
    def reopen(pid: str, user: str = Depends(caller)):
        return svc.act(user, "reopen", pid)

    @app.post("/api/plans", status_code=201)
    def preview(body: Plan, user: str = Depends(caller)):
        rules = {k: v for k, v in (("max_per_day", body.max_per_day), ("min_gap_hours", body.min_gap_hours)) if v is not None}
        return svc.preview(user, body.kind, posts=body.posts, hours=body.hours, snap=body.snap, rearrange=body.rearrange, in_review=body.in_review,
                           rules=rules or None, start=body.start, channels=body.channels)

    @app.post("/api/plans/{plan_id}/apply")
    def apply(plan_id: str, body: Only, user: str = Depends(caller)):
        return svc.apply(user, plan_id, body.only)

    @app.post("/api/plans/{plan_id}/undo")
    def undo(plan_id: str, user: str = Depends(caller)):
        return svc.undo(user, plan_id)

    @app.post("/api/pauses", status_code=201)
    def pause(body: Pause, user: str = Depends(caller)):
        return svc.act(user, "pause", body.channels, body.why)

    @app.post("/api/pauses/{pause_id}/resume")
    def resume(pause_id: str, body: Only, user: str = Depends(caller)):
        return svc.resume(user, pause_id, body.plan, body.only)

    @app.get("/api/claims")
    def claims(user: str = Depends(caller)):
        with svc.look() as st:
            return {"claims": st.ledger["claims"], "changes": st.ledger["changes"], "live_fixes": [dict(f, correction=st.correction(f)) for f in st.fixes],
                    "used_by": {c["id"]: [p for p in sorted(st.posts) if any(u["id"] == c["id"] for u in st.view(p)["claims"])] for c in st.ledger["claims"]}}

    @app.get("/api/claims/{cid}/impact")
    def impact(cid: str, value: str, user: str = Depends(caller)):
        with svc.look() as st:
            return st.impact(cid, value[:20])

    @app.post("/api/claims/{cid}/correct")
    def correct(cid: str, body: Correct, user: str = Depends(caller)):
        return svc.act(user, "correct_claim", cid, body.value, body.why, **({"carry": True} if body.carry else {}))

    @app.post("/api/claims/{cid}/withdraw")
    def withdraw(cid: str, body: Why, user: str = Depends(caller)):
        return svc.act(user, "withdraw_claim", cid, body.why)

    @app.post("/api/live-fixes/{fid}")
    def close_fix(fid: str, body: How, user: str = Depends(caller)):
        return svc.act(user, "close_fix", fid, body.how)

    @app.put("/api/posts/{pid}")
    def edit(pid: str, body: Edit, user: str = Depends(caller)):
        return svc.act(user, "edit", pid, text=body.text, alt=body.alt, version=body.version)

    @app.post("/api/posts/{pid}/schedule")
    def schedule(pid: str, body: Slot, user: str = Depends(caller)):
        return svc.act(user, "schedule", pid, body.day, body.hour)

    @app.post("/api/posts/{pid}/changes")
    def changes(pid: str, body: Note, user: str = Depends(caller)):
        return svc.act(user, "request_changes", pid, body.note)

    @app.post("/api/posts/{pid}/submit")
    def submit(pid: str, user: str = Depends(caller)):
        return svc.act(user, "submit", pid)

    @app.post("/api/posts/{pid}/approve")
    def approve(pid: str, body: Optional[Seen] = None, user: str = Depends(caller)):
        return svc.act(user, "approve", pid, version=body.version if body else None)

    @app.post("/api/week/queue", status_code=202)
    def queue(user: str = Depends(caller)):
        return svc.queue_week(user)

    @app.post("/api/brand/banned", status_code=202)
    def banned(body: Word, user: str = Depends(caller)):
        return svc.add_banned(user, body.word, body.why)

    @app.get("/api/brand/banned/preview")
    def ban_preview(word: str = Query(min_length=2, max_length=60), user: str = Depends(caller)):
        with svc.look() as st:
            return st.ban_hits(word)

    @app.get("/api/brand/suggestions")
    def suggestions(user: str = Depends(caller)):
        with svc.look() as st:
            return st.learned_rules()

    @app.post("/api/brand/suggestions")
    def decide_rule(body: Rule, user: str = Depends(caller)):
        return svc.decide_rule(user, body.word, body.accept)

    @app.get("/api/week.ics")
    def week_ics(user: str = Depends(caller)):
        with svc.look() as st:
            body = exports.ics(st.posts.values(), st.week, {c: v["name"] for c, v in BRAND["channels"].items()})
        return Response(body, media_type="text/calendar", headers={"Content-Disposition": 'attachment; filename="cadence-week.ics"'})

    @app.get("/api/audit.csv")
    def audit_csv(user: str = Depends(admin)):
        rows = [["seq", "at", "actor", "role", "action", "target", "detail", "hash"]]
        rows += [[e[k] for k in rows[0]] for e in svc.audit.entries(limit=-1)]
        return Response(exports.csv(rows), media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="cadence-audit.csv"'})

    @app.get("/api/results")
    def results(user: str = Depends(caller)):
        return {"results": svc.s.list("result"), "learned": svc.s.setting("learned"), "rechecks": svc.s.list("recheck")}

    @app.get("/api/proposals")
    def proposals(user: str = Depends(caller)):
        return svc.s.list("proposal")

    @app.post("/api/proposals/{pid}/{what}")
    def decide(pid: str, what: str, user: str = Depends(caller)):
        if what not in ("accept", "decline"):
            raise HTTPException(404, "Use accept or decline.")
        svc.decide_proposal(user, pid, what == "accept")
        return svc.s.get("proposal", pid)

    @app.get("/api/reports")
    def reports(user: str = Depends(caller)):
        return svc.s.list("report")

    @app.post("/api/channels/{name}/reconnect")
    def reconnect(name: str, user: str = Depends(caller)):
        return svc.reconnect(user, name)

    @app.post("/api/worker/run")
    def run_worker(user: str = Depends(admin)):
        return svc.jobs.run_due()

    @app.get("/api/jobs")
    def jobs(status: Optional[str] = None, before: Optional[int] = None, limit: int = Query(200, ge=1, le=200), user: str = Depends(admin)):
        return svc.jobs.list(status, limit, before)

    @app.get("/api/errors")
    def errors(user: str = Depends(admin)):
        return svc.jobs.list("dead")

    @app.post("/api/errors/{job_id}/{what}")
    def error_action(job_id: int, what: str, user: str = Depends(caller)):
        if what not in ("retry", "drop"):
            raise HTTPException(404, "Use retry or drop.")
        svc.error_action(user, job_id, what)
        return svc.jobs.get(job_id)

    @app.put("/api/settings/{k}")
    def setting(k: str, body: Setting, user: str = Depends(caller)):
        svc.update_setting(user, k, body.value)
        return {"key": k, "value": svc.s.setting(k)}

    @app.get("/api/audit")
    def audit(actor: Optional[str] = None, target: Optional[str] = None, before: Optional[int] = None, limit: int = Query(200, ge=1, le=200), user: str = Depends(admin)):
        return {"entries": svc.audit.entries(target, limit, actor, before), "verify": svc.audit.verify()}

    @app.get("/api/logs")
    def logs(user: str = Depends(admin)):
        return list(RECENT)

    @app.get("/api/health")
    def health(user: str = Depends(admin)):
        return {"ok": True, "jobs": svc.jobs.counts(), "audit": svc.audit.verify(), "integrations": svc.integrations()}

    return app


def _service(env=os.environ):
    import sys

    from .platform.logs import setup
    from .platform.store import Store
    tokens, dev = Tokens(env.get("CADENCE_TOKENS")), env.get("CADENCE_DEV") == "1"
    if not tokens.hashes and not dev:
        raise SystemExit("Set CADENCE_TOKENS (python -m cadence token <user>), or CADENCE_DEV=1 on your own machine.")
    setup(stream=sys.stderr)
    svc = Service(store=Store(env.get("CADENCE_DB", "var/service.db")), adapters=connect(env))
    return make_app(svc, tokens, dev, Worker(svc), env.get("CADENCE_HOOK_SECRET"), hooks.Limiter(int(env.get("CADENCE_RATE") or 240)))


app = _service() if FastAPI and os.environ.get("CADENCE_SERVICE") == "1" else None
