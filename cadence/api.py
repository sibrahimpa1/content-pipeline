"""The service API (FastAPI). X-User stands in for your SSO.

    pip install "fastapi<0.130" "uvicorn<0.40"
    CADENCE_SERVICE=1 CADENCE_DB=var/service.db uvicorn cadence.api:app --port 8000

    GET  /api/posts                              every post with its checks, approvals and slot
    POST /api/posts/{id}/submit|approve          the review flow (roles from the studio)
    POST /api/posts/{id}/schedule {day, hour}    within the calendar rules
    POST /api/week/queue                         queue a publish job per scheduled post, held to its slot
    POST /api/brand/banned {word, why}           ban a word; every post in flight is rechecked
    GET  /api/results, /api/proposals, /api/reports
    POST /api/proposals/{id}/accept|decline
    POST /api/channels/{name}/reconnect          after a channel token expired; retries its dead jobs
    GET  /api/jobs, /api/errors, /api/audit, /api/logs, /api/health
    POST /api/errors/{job}/retry|drop, PUT /api/settings/{key}, POST /api/worker/run
"""
from __future__ import annotations

import os

try:
    from fastapi import Body, FastAPI, Header, HTTPException
except ImportError:  # pragma: no cover
    FastAPI = None

from .platform.auth import Forbidden
from .service import Service
from .studio import Denied


def make_app(svc):
    from .platform.logs import RECENT

    app = FastAPI(title="Cadence", version="2.0")

    def guard(fn, *a):
        try:
            return fn(*a)
        except Forbidden as e:
            raise HTTPException(403, str(e))
        except Denied as e:
            raise HTTPException(409, str(e))
        except KeyError:
            raise HTTPException(404, "Not found.")
        except ValueError as e:
            raise HTTPException(409, str(e))

    def read(who):
        guard(svc.roles.require, who, "read")

    @app.get("/api/posts")
    def posts(x_user: str = Header(...)):
        read(x_user)
        return [svc.studio.view(p) for p in sorted(svc.studio.posts)]

    @app.post("/api/posts/{pid}/schedule")
    def schedule(pid: str, body: dict = Body(...), x_user: str = Header(...)):
        read(x_user)
        return guard(svc.studio.schedule, pid, x_user, int(body["day"]), int(body["hour"]))

    @app.post("/api/posts/{pid}/{what}")
    def review(pid: str, what: str, x_user: str = Header(...)):
        read(x_user)
        if what not in ("submit", "approve"):
            raise HTTPException(404, "Use submit or approve.")
        return guard(getattr(svc.studio, what), pid, x_user)

    @app.post("/api/week/queue", status_code=202)
    def queue(x_user: str = Header(...)):
        return guard(svc.queue_week, x_user)

    @app.post("/api/brand/banned", status_code=202)
    def banned(body: dict = Body(...), x_user: str = Header(...)):
        return guard(svc.add_banned, x_user, body.get("word", ""), body.get("why", ""))

    @app.get("/api/results")
    def results(x_user: str = Header(...)):
        read(x_user)
        return {"results": svc.s.list("result"), "learned": svc.s.setting("learned"), "rechecks": svc.s.list("recheck")}

    @app.get("/api/proposals")
    def proposals(x_user: str = Header(...)):
        read(x_user)
        return svc.s.list("proposal")

    @app.post("/api/proposals/{pid}/{what}")
    def decide(pid: str, what: str, x_user: str = Header(...)):
        if what not in ("accept", "decline"):
            raise HTTPException(404, "Use accept or decline.")
        guard(svc.decide_proposal, x_user, pid, what == "accept")
        return svc.s.get("proposal", pid)

    @app.get("/api/reports")
    def reports(x_user: str = Header(...)):
        read(x_user)
        return svc.s.list("report")

    @app.post("/api/channels/{name}/reconnect")
    def reconnect(name: str, x_user: str = Header(...)):
        return guard(svc.reconnect, x_user, name)

    @app.post("/api/worker/run")
    def worker(x_user: str = Header(...)):
        read(x_user)
        return svc.jobs.run_due()

    @app.get("/api/jobs")
    def jobs(x_user: str = Header(...)):
        read(x_user)
        return svc.jobs.list(limit=200)

    @app.get("/api/errors")
    def errors(x_user: str = Header(...)):
        read(x_user)
        return svc.jobs.list("dead")

    @app.post("/api/errors/{job_id}/{what}")
    def error_action(job_id: int, what: str, x_user: str = Header(...)):
        if what not in ("retry", "drop"):
            raise HTTPException(404, "Use retry or drop.")
        guard(svc.error_action, x_user, job_id, what)
        return svc.jobs.get(job_id)

    @app.put("/api/settings/{k}")
    def setting(k: str, body: dict = Body(...), x_user: str = Header(...)):
        guard(svc.update_setting, x_user, k, body.get("value"))
        return {"key": k, "value": svc.s.setting(k)}

    @app.get("/api/audit")
    def audit(x_user: str = Header(...)):
        read(x_user)
        return {"entries": svc.audit.entries(limit=200), "verify": svc.audit.verify()}

    @app.get("/api/logs")
    def logs(x_user: str = Header(...)):
        read(x_user)
        return list(RECENT)

    @app.get("/api/health")
    def health():
        return {"ok": True, "jobs": svc.jobs.counts(), "audit": svc.audit.verify(), "integrations": svc.integrations()}

    return app


def _service():
    from .platform.logs import setup
    from .platform.store import Store
    setup()
    os.makedirs("var", exist_ok=True)
    return make_app(Service(store=Store(os.environ.get("CADENCE_DB", "var/service.db"))))


app = _service() if FastAPI and os.environ.get("CADENCE_SERVICE") == "1" else None
