import pytest

from cadence import service as S
from cadence.data import BRAND
from cadence.platform.adapters import Mock
from cadence.platform.auth import Forbidden
from cadence.platform.store import Store
from cadence.studio import Studio


@pytest.fixture(scope="module")
def run():
    return S.demo_run()


def make(start=(-1, 16)):
    clock = [float(S.slot_ts(*start))]
    store = Store(clock=lambda: clock[0])
    ins = lambda post, **kw: {"impressions": 1000, "engagements": 30}  # noqa: E731
    svc = S.Service(Studio(), store, {k: Mock(k, {"insights": ins}) for k in S.ENV})
    return svc, clock


def ready(svc, pid="P-08", day=6, hour=11):
    st = svc.studio
    st.submit(pid, "nora"); st.approve(pid, "sam"); st.schedule(pid, "sam", day, hour)


def drain(svc, clock, until):
    while clock[0] < until:
        svc.jobs.run_due()
        clock[0] += 60
    svc.jobs.run_due()


def test_demo_week_publishes_every_ready_post_once(run):
    sent = run.s.list("sent")
    assert sorted(r["post"] for r in sent) == ["P-01", "P-02", "P-03", "P-04", "P-05", "P-08", "P-09"]
    keys = [o["idempotency_key"] for o in run.studio.outbox if o["status"] == "sent"]
    assert len(keys) == len(set(keys))
    assert {r["post"]: r["attempts"] for r in sent}["P-05"] == 2  # the X rate limit retried


def test_rate_limit_keeps_the_idempotency_key(run):
    p5 = [o for o in run.studio.outbox if o["post"] == "P-05"]
    assert [o["status"] for o in p5] == ["error 429", "sent"]
    assert len({o["idempotency_key"] for o in p5}) == 1


def test_expired_token_waits_for_an_admin(run):
    retry = [e for e in run.audit.entries(limit=500) if e["action"] in ("job.dead", "channel.reconnected", "job.retry")]
    assert [e["action"] for e in reversed(retry)] == ["job.dead", "channel.reconnected", "job.retry"]
    p3 = run.s.get("sent", "P-03")
    assert p3["at"] - p3["due"] == 40 * 60


def test_results_compare_with_forecast_and_learn(run):
    res = {r["post"]: r for r in run.s.list("result")}
    assert len(res) == 7
    assert res["P-05"]["ratio"] < 0.5 and res["P-01"]["ratio"] > 1.2
    learned = run.s.setting("learned")
    assert learned["x"][1] < 1 and learned["linkedin"][0] > 1


def test_underperformance_proposes_a_move_and_only_the_brand_lead_decides(run):
    pr = run.s.get("proposal", "P-02")
    assert pr["_status"] == "accepted" and pr["decided_by"] == "sam" and pr["because"] == "P-05"
    assert pr["from"] == [4, 12] and run.s.get("sent", "P-02")["slot"] == pr["to"]
    assert any(e["action"] == "refused" and e["actor"] == "priya" and e["target"] == "proposal.decide" for e in run.audit.entries(limit=500))


def test_superseded_publish_jobs_stand_down(run):
    skipped = [j for j in run.jobs.list(limit=200) if j["kind"] == "post.publish" and "skipped" in (j["result"] or {})]
    assert sorted(j["payload"]["post"] for j in skipped) == ["P-02", "P-08"]


def test_brand_change_pulls_posts_back_days_early(run):
    rc = run.s.get("recheck", "no new tools")
    assert rc["pulled"] == [{"post": "P-08", "was": "scheduled"}]
    assert "no new tools" not in BRAND["banned"]  # the demo restores the shared brand kit
    assert "no new tools" not in run.studio.posts["P-08"]["text"].lower()


def test_weekly_report_once(run):
    reps = run.s.list("report")
    assert len(reps) == 1 and reps[0]["published"] == 7 and reps[0]["held"] == ["P-08"]
    assert len([j for j in run.jobs.list(limit=200) if j["kind"] == "report.weekly"]) == 1
    assert reps[0]["key_points"]["K1"] == ["instagram", "linkedin", "x"]


def test_audit_chain_and_jobs(run):
    assert run.audit.verify()["ok"]
    assert run.jobs.counts() == {"done": 22 + len([j for j in run.jobs.list() if j["kind"] == "event.send"])}  # the report is one message job per destination


def test_queue_twice_queues_nothing_new():
    svc, clock = make()
    ready(svc)
    assert svc.queue_week("sam")["queued"] == ["P-08"]
    assert svc.queue_week("nora") == {"queued": [], "already": ["P-08"]}


def test_publish_waits_for_the_slot():
    svc, clock = make()
    ready(svc)
    svc.queue_week("sam")
    drain(svc, clock, S.slot_ts(6, 10))
    assert svc.studio.posts["P-08"]["status"] == "scheduled"
    drain(svc, clock, S.slot_ts(6, 11))
    assert svc.studio.posts["P-08"]["status"] == "published"


def test_send_time_hold_when_rules_change_without_a_recheck():
    svc, clock = make()
    ready(svc)
    svc.queue_week("sam")
    BRAND["banned"].append("habits")
    try:
        drain(svc, clock, S.slot_ts(6, 11))
    finally:
        BRAND["banned"].remove("habits")
    p = svc.studio.posts["P-08"]
    assert p["status"] == "changes_requested" and "Held at send time" in p["comments"][-1]["text"]
    assert not svc.s.list("sent")


def test_edit_after_approval_resets_and_old_job_skips():
    svc, clock = make()
    ready(svc)
    svc.queue_week("sam")
    st = svc.studio
    st.request_changes("P-08", "sam", "Lead with the customer.")
    st.edit("P-08", "nora", text=st.posts["P-08"]["text"] + " ")
    drain(svc, clock, S.slot_ts(6, 12))
    assert st.posts["P-08"]["status"] == "changes_requested" and not svc.s.list("sent")


@pytest.mark.parametrize("user,fn,args", [
    ("nora", "add_banned", ("synergy-ish",)), ("priya", "queue_week", ()), ("sam", "reconnect", ("Instagram",)),
    ("nora", "error_action", (1, "retry")), ("sam", "update_setting", ("move_threshold", 2)), ("legal", "queue_week", ()),
])
def test_roles(user, fn, args):
    svc, _ = make()
    with pytest.raises(Forbidden):
        getattr(svc, fn)(user, *args)


def test_banned_word_validation():
    svc, _ = make()
    with pytest.raises(ValueError):
        svc.add_banned("sam", "synergy")


def test_api():
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from cadence.api import make_app
    svc, clock = make()
    c = TestClient(make_app(svc, dev=True))
    assert c.get("/api/posts", headers={"X-User": "nobody"}).status_code == 403
    assert len(c.get("/api/posts", headers={"X-User": "priya"}).json()) == 8
    assert c.post("/api/posts/P-08/submit", headers={"X-User": "nora"}).json()["status"] == "in_review"
    assert c.post("/api/posts/P-08/approve", headers={"X-User": "nora"}).status_code == 409
    assert c.post("/api/posts/P-08/approve", headers={"X-User": "sam"}).json()["status"] == "approved"
    assert c.post("/api/posts/P-08/schedule", json={"day": 3, "hour": 11}, headers={"X-User": "sam"}).status_code == 409  # offsite
    assert c.post("/api/posts/P-08/schedule", json={"day": 6, "hour": 11}, headers={"X-User": "sam"}).json()["status"] == "scheduled"
    assert c.post("/api/week/queue", headers={"X-User": "priya"}).status_code == 403
    assert c.post("/api/week/queue", headers={"X-User": "sam"}).json()["queued"] == ["P-08"]
    assert c.post("/api/brand/banned", json={"word": "synergy"}, headers={"X-User": "sam"}).status_code == 409
    assert c.post("/api/channels/X/reconnect", headers={"X-User": "omar"}).json() == {"retried": []}
    assert c.get("/api/health", headers={"X-User": "omar"}).json()["audit"]["ok"]
    assert c.get("/api/proposals", headers={"X-User": "sam"}).json() == []
