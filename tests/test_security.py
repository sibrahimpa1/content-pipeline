"""The API as an attacker or a broken client sees it."""
import json
import logging

import pytest

from cadence.platform.auth import Tokens
from cadence.platform.hooks import Limiter
from cadence.platform.logs import JsonFormatter

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from cadence.api import MAX_BODY, Worker, _service, make_app  # noqa: E402

from .test_reliability import make  # noqa: E402

TOK = {u: Tokens.make() for u in ("nora", "sam", "priya", "omar")}
SPEC = ",".join(f"{u}:{h}" for u, (_, h) in TOK.items())


@pytest.fixture
def api():
    svc, clock, _ = make()
    c = TestClient(make_app(svc, Tokens(SPEC), limiter=Limiter(10 ** 6)), raise_server_exceptions=False)
    c.svc = svc
    return c


def as_(u):
    return {"Authorization": f"Bearer {TOK[u][0]}"}


def test_every_api_route_needs_a_token(api):
    routes = [(m, r.path) for r in api.app.routes for m in getattr(r, "methods", ()) if r.path.startswith("/api") and m != "HEAD"]
    assert len(routes) > 15
    for m, path in routes:
        url = path.replace("{pid}", "P-08").replace("{what}", "accept").replace("{name}", "X").replace("{k}", "move_threshold").replace("{job_id}", "1")
        for h in ({}, {"X-User": "omar"}, {"Authorization": "Bearer nope"}, {"Authorization": f"Bearer {TOK['sam'][1]}"}, {"Authorization": f"Basic {TOK['sam'][0]}"}):
            assert api.request(m, url, headers=h, json={"text": "x", "day": 1, "hour": 9, "note": "x", "word": "xx", "value": 2}).status_code == 401, (m, path, h)


@pytest.mark.parametrize("path", ["jobs", "errors", "audit", "logs", "health"])
def test_operations_are_for_admins(api, path):
    assert api.get(f"/api/{path}", headers=as_("nora")).status_code == 403
    assert api.get(f"/api/{path}", headers=as_("omar")).status_code == 200


def test_the_worker_route_is_for_admins(api):
    assert api.post("/api/worker/run", headers=as_("sam")).status_code == 403


@pytest.mark.parametrize("body", [{}, {"day": "x", "hour": 1}, {"day": 1}, {"day": 1.5, "hour": 9}, {"day": True, "hour": 9}, []])
def test_malformed_slots_are_refused_not_crashed(api, body):
    assert api.post("/api/posts/P-08/schedule", json=body, headers=as_("sam")).status_code == 422


def test_unknown_things_are_404_without_details(api):
    r = api.post("/api/posts/P-99/submit", headers=as_("nora"))
    assert r.status_code == 404 and r.json() == {"detail": "Not found."}
    assert api.post("/api/channels/MySpace/reconnect", headers=as_("omar")).status_code == 404


def test_large_bodies_are_refused(api):
    big = json.dumps({"word": "a" * MAX_BODY})
    assert api.post("/api/brand/banned", content=big, headers=as_("sam")).status_code == 413
    assert api.post("/api/brand/banned", content=(c for c in [big.encode()]), headers=as_("sam")).status_code == 413  # chunked, no Content-Length


def test_approvals_through_the_api_are_audited(api):
    api.post("/api/posts/P-08/submit", headers=as_("nora"))
    api.post("/api/posts/P-08/approve", headers=as_("nora"))
    api.post("/api/posts/P-08/approve", headers=as_("sam"))
    log = [(e["actor"], e["action"], e["target"]) for e in reversed(api.get("/api/audit", headers=as_("omar")).json()["entries"])]
    assert log == [("nora", "post.submit", "post:P-08"), ("nora", "refused", "post.approve"), ("sam", "post.approve", "post:P-08")]


def test_security_headers_and_no_docs_outside_dev(api):
    r = api.get("/healthz")
    assert r.json() == {"ok": True} and r.headers["x-content-type-options"] == "nosniff" and "default-src 'none'" in r.headers["content-security-policy"]
    assert api.get("/docs").status_code == 404 and api.get("/openapi.json").status_code == 404


def test_the_service_refuses_to_start_without_a_way_to_sign_in(tmp_path):
    with pytest.raises(SystemExit):
        _service({"CADENCE_DB": str(tmp_path / "x.db")})
    with pytest.raises(ValueError):
        Tokens("sam:plaintext")


def test_the_worker_runs_with_the_server_and_stops_with_it():
    svc, clock, _ = make()
    w = Worker(svc, every=0.01)
    svc.notify("hello", "k")
    with TestClient(make_app(svc, Tokens(SPEC), worker=w)) as c:
        for _ in range(200):
            if svc.jobs.counts() == {"done": 1}:
                break
            w.halt.wait(0.01)
        assert c.get("/readyz").json() == {"ok": True}
    assert svc.jobs.counts() == {"done": 1} and not w.is_alive()


def test_secrets_stay_out_of_the_logs():
    r = logging.LogRecord("x", 20, "", 0, "failed: Authorization: Bearer abc.def-123 for access_token=s3cr3t", (), None)
    r.ctx = {"error": "xoxb-1234567890-abc api_key: zzz"}
    out = JsonFormatter().format(r)
    assert not any(s in out for s in ("abc.def", "s3cr3t", "xoxb-12", "zzz"))


def test_the_demo_page_runs_only_its_own_scripts(tmp_path):
    from cadence import sitebuild
    html = sitebuild.with_csp('<meta charset="utf-8"><script>a()</script>')
    assert "script-src 'sha256-" in html and "script-src 'unsafe-inline'" not in html
