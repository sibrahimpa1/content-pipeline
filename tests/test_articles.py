"""Articles through the service: drafting with a model that gets things wrong, the signed webhook in,
the signed webhook out, repeats, limits and paging."""
import http.server
import json
import sys
import threading
import types

import pytest

from cadence.drafting import MODEL, SCHEMA, Claude, parse
from cadence.midweek import ARTICLE
from cadence.platform import hooks
from cadence.platform.adapters import Mock
from cadence.platform.auth import Forbidden, Tokens
from cadence.platform.jobs import Permanent
from cadence.platform.store import MIGRATIONS, Store
from cadence.service import ENV, connect
from cadence.studio import Denied

from .test_reliability import make

A = (ARTICLE["title"], ARTICLE["url"], ARTICLE["text"], ARTICLE["author"])
GOOD = {"channel": "x", "angle": "Windows", "text": "Customers with a 2 hour arrival window called 46% less often on the day."}
BAD = {"channel": "x", "angle": "Made up", "text": "Dispatchers saved 90% of their day."}


def drafted(answers):
    svc, clock, _ = make()
    said = list(answers)
    svc.adapters["Claude"] = Mock("Claude", {"draft": lambda **kw: said.pop(0)})
    svc.add_article("nora", *A)
    svc.jobs.run_due()
    return svc


def test_drafts_that_break_a_rule_go_back_once_and_only_clean_ones_stay():
    first = {"key_points": [{"text": "Fewer calls", "anchor": "46%"}, {"text": "Invented", "anchor": "zebra"}], "posts": [GOOD, BAD]}
    svc = drafted([first, dict(first, posts=[GOOD, BAD, dict(GOOD, angle="Again", text="It was 74 minutes a day. Now it is 22 minutes.")])])
    calls = svc.adapters["Claude"].calls
    assert len(calls) == 2 and calls[1]["previous"] == first
    assert any("90%" in p for p in calls[1]["problems"]) and any("zebra" in p for p in calls[1]["problems"])
    mine = [p for p in svc.studio.posts.values() if p.get("story")]
    assert [p["angle"] for p in mine] == ["Windows", "Again"] and all(p["drafted_by"] == "claude" and "utm_campaign=dispatch-hour" in p["text"] for p in mine)
    assert [k["text"] for k in svc.studio.ledger["key_points"] if k.get("story")] == ["Fewer calls"]


def test_without_a_usable_answer_the_article_speaks_for_itself():
    for answers in ([{}], [{"key_points": [], "posts": [BAD]}, {}], [{"key_points": [], "posts": [BAD]}, {"key_points": [], "posts": [BAD]}]):
        svc = drafted(answers)
        mine = [p for p in svc.studio.posts.values() if p.get("story")]
        assert len(mine) >= 3 and {p["drafted_by"] for p in mine} == {"article"}


def test_a_refused_key_does_not_cost_the_article():
    svc, _, _ = make()

    def refuse(**kw):
        raise Permanent("Claude answered 401")
    svc.adapters["Claude"] = Mock("Claude", {"draft": refuse})
    svc.add_article("nora", *A)
    svc.jobs.run_due()
    assert {p["drafted_by"] for p in svc.studio.posts.values() if p.get("story")} == {"article"}


def test_an_article_is_taken_in_once_even_when_the_model_is_down_first():
    svc, clock, _ = make()
    svc.adapters["Claude"].fail_next(2)
    first = svc.add_article("nora", *A)
    assert svc.add_article(None, *A, via="cms") == {"article": None, "job": first["job"], "duplicate": True}
    for _ in range(6):
        svc.jobs.run_due()
        clock[0] += 600
    assert svc.add_article("nora", ARTICLE["title"], ARTICLE["url"] + "/?utm_source=x", ARTICLE["text"])["article"] == "S2"
    assert len(svc.studio.ledger["stories"]) == 1 and svc.jobs.get(first["job"])["attempts"] == 3
    with pytest.raises(Forbidden):
        svc.add_article("sam", *A)
    assert svc.audit.verify()["ok"]


# ---------------------------------------------------------------- Claude, with a stand-in for the SDK

def fake_sdk(monkeypatch, reply):
    sdk, seen = types.ModuleType("anthropic"), []

    class APIConnectionError(Exception):
        pass

    class APIStatusError(Exception):
        status_code = 400

    class RateLimitError(APIStatusError):
        pass

    class InternalServerError(APIStatusError):
        pass

    def create(**kw):
        seen.append(kw)
        out = reply(sdk) if callable(reply) else reply
        if isinstance(out, Exception):
            raise out
        return out
    sdk.APIConnectionError, sdk.APIStatusError, sdk.RateLimitError, sdk.InternalServerError = APIConnectionError, APIStatusError, RateLimitError, InternalServerError
    sdk.Anthropic = lambda **kw: types.SimpleNamespace(beta=types.SimpleNamespace(messages=types.SimpleNamespace(create=create)))
    monkeypatch.setitem(sys.modules, "anthropic", sdk)
    return seen


def answer(text, stop="end_turn"):
    return types.SimpleNamespace(stop_reason=stop, content=[types.SimpleNamespace(type="thinking", thinking=""), types.SimpleNamespace(type="text", text=text)])


ASK = {"article": {"title": "T", "paragraphs": ["Body"]}, "rules": {"product": "Fieldnote", "channels": {"linkedin": {"soft": 1300, "hashtags": 3}}, "banned": ["x"], "absolute": [], "competitors": []}}


def test_the_live_client_asks_for_the_schema_and_reads_only_finished_answers(monkeypatch):
    good = json.dumps({"key_points": [{"text": "a", "anchor": "b"}], "posts": [GOOD]})
    seen = fake_sdk(monkeypatch, answer(good))
    c = Claude("Claude", ["K"], {"K": "set"})
    assert c.call("draft", **ASK)["posts"] == [GOOD]
    assert seen[0]["model"] == MODEL and seen[0]["output_config"]["format"]["schema"] is SCHEMA
    assert "<article>" in seen[0]["messages"][0]["content"]
    for stop in ("refusal", "max_tokens", "schema_enforcement_failed"):
        fake_sdk(monkeypatch, answer(good, stop))
        assert c.call("draft", **ASK) == {}
    assert parse("{") == parse("[]") == parse('{"posts": 1, "key_points": []}') == {}


def test_a_busy_model_is_retried_and_a_refused_key_is_not(monkeypatch):
    c = Claude("Claude", ["K"], {"K": "set"})
    fake_sdk(monkeypatch, lambda sdk: sdk.RateLimitError())
    with pytest.raises(ConnectionError):
        c.call("draft", **ASK)
    fake_sdk(monkeypatch, lambda sdk: sdk.APIStatusError())
    with pytest.raises(Permanent, match="400"):
        c.call("draft", **ASK)


def test_live_clients_need_the_switch_and_their_values():
    full = {"CADENCE_LIVE": "1", "ANTHROPIC_API_KEY": "k", "CADENCE_WEBHOOK_URL": "https://a.example", "CADENCE_WEBHOOK_SECRET": "s"}
    live = lambda env: {k for k, a in connect(env).items() if a.status()["mode"] == "live"}  # noqa: E731
    assert live(full) == {"Claude", "Webhook"} and live(dict(full, CADENCE_LIVE="0")) == set() == live({"CADENCE_LIVE": "1"})
    assert set(connect({})) == set(ENV)


# ---------------------------------------------------------------- webhooks

def test_outgoing_webhooks_are_signed_and_failures_are_sorted():
    got, status = [], [200]

    class H(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            got.append((dict(self.headers), self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(status[0])
            self.send_header("Location", "http://127.0.0.1:1/")
            self.end_headers()

        def log_message(self, *a):
            pass
    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        w = hooks.Webhook("Webhook", ENV["Webhook"], {"CADENCE_WEBHOOK_URL": f"http://127.0.0.1:{srv.server_port}/in", "CADENCE_WEBHOOK_SECRET": "s3"})
        ev = {"id": "post.published:P-01-v2", "type": "post.published", "at": 1, "data": {"post": "P-01"}}
        assert w.call("send", **ev)["ok"]
        head, body = got[0]
        ts = head["X-Cadence-Timestamp"]
        assert hooks.verify("s3", ts, head["X-Cadence-Signature"], body, int(ts)) and json.loads(body) == ev
        for code, exc in ((503, ConnectionError), (429, ConnectionError), (404, Permanent), (302, Permanent)):
            status[0] = code
            with pytest.raises(exc):
                w.call("send", **ev)
    finally:
        srv.shutdown()
        srv.server_close()
    with pytest.raises(Permanent, match="https"):
        hooks.post("http://a.example", b"{}")
    with pytest.raises(Permanent, match="https"):
        hooks.post("file:///etc/passwd", b"{}")


def test_signatures():
    s = hooks.sign("k", 1000, b"{}")
    assert hooks.verify("k", "1000", s, b"{}", 1299)
    for bad in (("k", "1000", s, b"{ }", 1000), ("k", "1000", s, b"{}", 1301), ("k", "1001", s, b"{}", 1000), ("", "1000", hooks.sign("", 1000, b"{}"), b"{}", 1000),
                (None, "1000", s, b"{}", 1000), ("k", None, s, b"{}", 1000), ("k", "1e3", s, b"{}", 1000), ("k", "1000", None, b"{}", 1000), ("k", "1000", "é", b"{}", 1000), ("k", "²", s, b"{}", 1000)):
        assert not hooks.verify(*bad)


def test_the_limiter_refills():
    t = [0.0]
    lim = hooks.Limiter(60, lambda: t[0])
    assert [lim.take("a") for _ in range(16)] == [0] * 15 + [1]
    assert lim.take("b") == 0
    t[0] = 1.0
    assert lim.take("a") == 0 and lim.take("a") == 1


# ---------------------------------------------------------------- the API

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from cadence.api import make_app  # noqa: E402

TOK = {u: Tokens.make() for u in ("nora", "sam", "omar")}


def client(**kw):
    svc, clock, _ = make()
    c = TestClient(make_app(svc, Tokens(",".join(f"{u}:{h}" for u, (_, h) in TOK.items())), hook_secret="hush", **kw), raise_server_exceptions=False)
    c.svc = svc
    return c


def as_(u, **h):
    return dict({"Authorization": f"Bearer {TOK[u][0]}"}, **h)


def hook(c, body, secret="hush", age=0):
    ts = int(c.svc.now()) - age
    return c.post("/hooks/article", content=body, headers={"X-Cadence-Timestamp": str(ts), "X-Cadence-Signature": hooks.sign(secret, ts, body)})


def test_a_cms_can_send_an_article_and_a_stranger_cannot():
    c = client()
    body = json.dumps(ARTICLE).encode()
    assert hook(c, body, "guess").status_code == hook(c, body, age=400).status_code == c.post("/hooks/article", content=body).status_code == 401
    assert hook(c, body[:-1]).status_code == 422 and hook(c, b'{"title": "x"}').status_code == 422
    assert hook(c, json.dumps(dict(ARTICLE, url="ftp://x")).encode()).status_code == 409
    r = hook(c, body)
    assert r.status_code == 202 and not r.json()["duplicate"]
    assert hook(c, body).json()["duplicate"]
    c.svc.jobs.run_due()
    arts = c.get("/api/articles", headers=as_("sam")).json()
    assert [a["id"] for a in arts] == ["S1", "S2"] and len(arts[1]["posts"]) == 4 and any(k["posts"] for k in arts[1]["key_points"])
    assert any(e["action"] == "article.received" and e["actor"] == "cms" for e in c.svc.audit.entries())
    assert {k["op"] for k in c.svc.adapters["Webhook"].calls} == {"send"}
    # no secret on the server: the hook is shut
    svc, _, _ = make()
    shut = TestClient(make_app(svc, Tokens()))
    shut.svc = svc
    assert hook(shut, body, "").status_code == 401


def test_a_long_article_fits_and_an_endless_one_does_not():
    c = client()
    long = dict(ARTICLE, text=(ARTICLE["text"] + "\n") * 25)
    assert len(long["text"]) < 40000 and c.post("/api/articles", json=long, headers=as_("nora")).status_code == 202
    assert c.post("/api/articles", json=dict(ARTICLE, text="x" * 300000), headers=as_("nora")).status_code == 413
    assert c.post("/api/articles", json=ARTICLE, headers=as_("sam")).status_code == 403


def test_a_repeated_create_makes_one_post():
    c = client()
    new, h = {"channel": "x", "angle": "Once", "text": "Hello"}, as_("nora", **{"Idempotency-Key": "k1"})
    a, b = c.post("/api/posts", json=new, headers=h), c.post("/api/posts", json=new, headers=h)
    assert a.status_code == b.status_code == 201 and a.json()["id"] == b.json()["id"]
    assert c.post("/api/posts", json=dict(new, text="Other"), headers=h).status_code == 409
    assert c.post("/api/posts", json=new, headers=as_("nora")).json()["id"] != a.json()["id"]
    assert c.post("/api/posts", json=new, headers=as_("sam", **{"Idempotency-Key": "k1"})).status_code == 409
    assert c.svc.audit.entries()[0]["action"] == "refused"


def test_posts_can_be_filtered_and_paged():
    c = client()
    c.post("/api/articles", json=ARTICLE, headers=as_("nora"))
    c.svc.jobs.run_due()
    get = lambda q: c.get("/api/posts" + q, headers=as_("sam"))  # noqa: E731
    every = [p["id"] for p in get("").json()]
    r = get("?limit=5&offset=5")
    assert [p["id"] for p in r.json()] == every[5:10] and r.headers["x-total-count"] == str(len(every))
    assert len(get("?article=S2").json()) == 4 and {p["channel"] for p in get("?article=S2&channel=x").json()} == {"x"}
    assert get("?q=TOMAS").headers["x-total-count"] == "1" and get("?status=published").json() == []
    assert get("?limit=0").status_code == get("?offset=-1").status_code == 422
    jobs = c.get("/api/jobs?limit=2", headers=as_("omar")).json()
    assert c.get(f"/api/jobs?before={jobs[-1]['id']}", headers=as_("omar")).json()[0]["id"] < jobs[-1]["id"]
    assert {e["actor"] for e in c.get("/api/audit?actor=nora&limit=3", headers=as_("omar")).json()["entries"]} == {"nora"}


def test_too_many_requests_wait_their_turn():
    c = client(limiter=hooks.Limiter(20))
    codes = [c.get("/api/posts", headers=as_("nora")).status_code for _ in range(6)]
    assert codes == [200] * 5 + [429]
    assert c.get("/api/posts", headers=as_("sam")).status_code == 200
    guesses = [c.get("/api/posts", headers={"Authorization": f"Bearer {i}"}) for i in range(6)]
    assert [g.status_code for g in guesses] == [401] * 5 + [429] and int(guesses[-1].headers["retry-after"]) > 0
    assert c.get("/healthz").status_code == 200


def test_learned_rules_through_the_api():
    c = client()
    for pid, w in (("P-04", "start"), ("P-06", "month")):
        for u, path, body in (("nora", "", {"text": f"A seamless {w}."}), ("nora", "/submit", None), ("sam", "/changes", {"note": "Salesy"}), ("nora", "", {"text": f"A planned {w}."})):
            assert c.request("PUT" if not path else "POST", f"/api/posts/{pid}{path}", json=body, headers=as_(u)).status_code == 200
    c.put("/api/posts/P-08", json={"text": "Seamless from day one."}, headers=as_("nora"))
    assert c.post("/api/posts/P-08/submit", headers=as_("nora")).status_code == 200
    rule = c.get("/api/brand/suggestions", headers=as_("sam")).json()
    assert [r["word"] for r in rule] == ["seamless"]
    assert c.get("/api/brand/banned/preview?word=seamless", headers=as_("sam")).json() == [{"id": "P-08", "status": "in_review"}]
    assert c.post("/api/brand/suggestions", json={"word": "seamless", "accept": True}, headers=as_("nora")).status_code == 403
    assert c.post("/api/brand/suggestions", json={"word": "other", "accept": True}, headers=as_("sam")).status_code == 404
    assert c.post("/api/brand/suggestions", json={"word": "seamless", "accept": True}, headers=as_("sam")).status_code == 200
    c.svc.jobs.run_due()
    assert c.svc.studio.posts["P-08"]["status"] == "changes_requested" and c.get("/api/brand/suggestions", headers=as_("sam")).json() == []


# ---------------------------------------------------------------- migrations

def test_an_old_database_is_brought_up_to_date_and_a_newer_one_refused(tmp_path):
    f = str(tmp_path / "a.db")
    s = Store(f)
    for t in ("audit_no_update", "audit_no_delete"):
        s.x(f"DROP TRIGGER {t}")
    s.x("ALTER TABLE jobs DROP COLUMN lease_until") if sys.version_info >= (3, 11) else None
    s.x("CREATE TABLE schema_version (version INTEGER)")
    s.x("PRAGMA user_version = 0")
    s.put("studio", "x", {"kept": 1})
    s.close()
    s = Store(f)
    assert s.get("studio", "x")["kept"] == 1 and s.x("PRAGMA user_version").fetchone()[0] == len(MIGRATIONS)
    assert "lease_until" in {r["name"] for r in s.x("PRAGMA table_info(jobs)")}
    s.close()
    s = Store(f)  # nothing left to do
    s.x("PRAGMA user_version = 99")
    s.close()
    with pytest.raises(RuntimeError, match="newer"):
        Store(f)


def test_a_refused_draft_leaves_no_article_behind():
    svc, _, _ = make()
    with pytest.raises((Denied, ValueError)):
        svc.add_article("nora", "Title here", "https://a.example/x", "short")
    assert svc.jobs.list() == [] and not svc.studio.ledger["stories"]
