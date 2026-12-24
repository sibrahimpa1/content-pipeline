"""What happens when things go wrong: crashes, restarts, outages, repeats, bad input."""
import threading

import pytest

from cadence import brand
from cadence import service as S
from cadence.platform.adapters import Mock
from cadence.platform.audit import Audit
from cadence.platform.jobs import Jobs
from cadence.platform.store import Store
from cadence.studio import Denied, Studio


class Crash(BaseException):
    """The process dies: nothing after this line runs."""


class Channel(Mock):
    """A channel that remembers what it posted, and can die or time out right after posting."""

    def __init__(self, name):
        super().__init__(name)
        self.live, self.after = [], None

    def call(self, op, **kw):
        if op == "lookup":
            return {"found": kw["idempotency_key"] in self.live}
        if op == "publish":
            super().call(op, **kw)
            self.live.append(kw["idempotency_key"])
            if self.after:
                e, self.after = self.after, None
                raise e
            return {"ok": True}
        return {"impressions": 1000, "engagements": 30} if op == "insights" else super().call(op, **kw)


def make(path=":memory:", clock=None):
    clock = clock or [float(S.slot_ts(-1, 16))]
    ads = {k: Channel(k) if k in S.CHANNEL.values() else Mock(k) for k in S.ENV}
    return S.Service(Studio(), Store(path, clock=lambda: clock[0]), ads), clock, ads


def ready(svc, pid="P-08", day=6, hour=11):
    svc.act("nora", "submit", pid)
    svc.act("sam", "approve", pid)
    svc.act("sam", "schedule", pid, day, hour)
    svc.queue_week("sam")


def test_a_restart_brings_everything_back(tmp_path):
    db = str(tmp_path / "c.db")
    svc, clock, _ = make(db)
    ready(svc)
    svc.add_banned("sam", "deep end")
    svc.s.close()
    again, _, ads = make(db, clock)
    p = again.studio.posts["P-08"]
    assert p["status"] == "scheduled" and p["slot"] == [6, 11]
    assert "deep end" in again.studio.kit()["banned"]
    assert any(i["rule"] == "banned" for i in again.studio.view("P-04")["issues"])
    clock[0] = S.slot_ts(6, 11)
    again.jobs.run_due()
    assert ads["Instagram"].live == ["P-08-v1"]


def test_two_processes_see_each_others_changes(tmp_path):
    db = str(tmp_path / "c.db")
    a, clock, _ = make(db)
    b, _, _ = make(db, clock)
    a.act("nora", "submit", "P-08")
    assert b.act("sam", "approve", "P-08")["status"] == "approved"
    with a.look() as st:
        assert st.posts["P-08"]["status"] == "approved"


@pytest.mark.parametrize("how", [Crash(), TimeoutError("no answer")])
def test_dying_or_timing_out_after_the_channel_posted_never_posts_twice(how):
    svc, clock, ads = make()
    ready(svc)
    clock[0] = S.slot_ts(6, 11)
    ads["Instagram"].after = how
    try:
        svc.jobs.run_due()
    except Crash:
        pass
    assert svc.studio.posts["P-08"]["status"] == "scheduled"
    with pytest.raises(Denied, match="being sent"):
        svc.act("sam", "request_changes", "P-08", "wait")
    clock[0] += svc.jobs.lease + 60
    svc.jobs.run_due()
    assert ads["Instagram"].live == ["P-08-v1"] and svc.studio.posts["P-08"]["status"] == "published"


def test_a_failed_save_leaves_no_half_change():
    svc, _, _ = make()
    svc.act("nora", "submit", "P-08")
    record, n = svc.audit.record, len(svc.audit.entries())

    def broken(*a, **k):
        raise RuntimeError("disk full")
    svc.audit.record = broken
    with pytest.raises(RuntimeError):
        svc.act("sam", "approve", "P-08")
    svc.audit.record = record
    assert svc.studio.posts["P-08"]["status"] == "in_review" and svc.studio.posts["P-08"]["approvals"] == {}
    assert len(svc.audit.entries()) == n


def test_after_an_outage_late_posts_wait_for_a_new_slot():
    svc, clock, ads = make()
    ready(svc, day=5, hour=11)
    clock[0] = S.slot_ts(6, 3)  # the worker was down until the middle of the next night
    svc.jobs.run_due()
    p = svc.studio.posts["P-08"]
    assert ads["Instagram"].live == [] and p["status"] == "approved" and p["slot"] is None
    assert p["approvals"]["brand"]["version"] == p["version"]  # still approved, only the slot is gone


def test_dropping_a_publish_job_frees_the_post():
    svc, _, _ = make()
    ready(svc)
    job = svc.jobs.list("queued")[0]
    svc.error_action("omar", job["id"], "drop")
    assert svc.studio.posts["P-08"]["status"] == "approved"
    svc.act("sam", "schedule", "P-08", 6, 11)
    assert svc.queue_week("sam")["queued"] == ["P-08"]
    with pytest.raises(KeyError):
        svc.error_action("omar", 999, "retry")


def test_a_failed_email_does_not_repeat_the_slack_report():
    svc, clock, ads = make()
    ads["Email"].fail_next(1)
    svc.send_report("sam", "2026-W49")
    for _ in range(4):
        svc.jobs.run_due()
        clock[0] += 120
    assert len(ads["Slack"].calls) == 1 and len(ads["Email"].calls) == 2


def test_results_teach_the_model_once():
    svc, clock, _ = make()
    ready(svc)
    clock[0] = S.slot_ts(6, 11)
    svc.jobs.run_due()
    svc._metrics({"post": "P-08"})
    learned = svc.s.setting("learned")
    svc._metrics({"post": "P-08"})
    assert svc.s.setting("learned") == learned


def test_two_workers_never_run_the_same_job(tmp_path):
    path, ran = str(tmp_path / "j.db"), []
    first = Store(path)
    for i in range(40):
        Jobs(first).enqueue("n", {"i": i})

    def work():
        j = Jobs(Store(path))
        j.handler("n")(lambda p, job: ran.append(p["i"]))
        j.run_due(limit=100)
    ts = [threading.Thread(target=work) for _ in range(4)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sorted(ran) == list(range(40))


def test_a_worker_that_lost_its_lease_cannot_overwrite_the_result():
    clock = [1000.0]
    s = Store(clock=lambda: clock[0])
    j = Jobs(s, Audit(s))

    @j.handler("slow")
    def slow(p, job):
        if job["attempts"] == 1:
            clock[0] += j.lease + 1
            j.run_due()  # another worker takes over while this one hangs
            return "first"
        return "second"
    k = j.enqueue("slow", {})
    j.run_due()
    assert j.get(k["id"])["result"] == "second"


@pytest.mark.parametrize("day,hour", [(-1, 9), (7, 9), (99, 9), (1, 24), (1, 9.5), ("1", 9)])
def test_only_real_hours_of_the_week_can_be_scheduled(day, hour):
    s = Studio()
    s.submit("P-08", "nora"); s.approve("P-08", "sam")
    with pytest.raises(Denied):
        s.schedule("P-08", "sam", day, hour)
    assert s.posts["P-08"]["slot"] is None and s.posts["P-08"]["status"] == "approved"


def test_the_past_cannot_be_scheduled():
    svc, clock, _ = make()
    clock[0] = S.slot_ts(2, 12)
    svc.act("nora", "submit", "P-08"); svc.act("sam", "approve", "P-08")
    with pytest.raises(Denied, match="passed"):
        svc.act("sam", "schedule", "P-08", 1, 11)
    assert all((b["day"], b["hour"]) > (2, 12) for b in svc.studio.best_slots("P-08", 20))


@pytest.mark.parametrize("k,v", [("move_threshold", "high"), ("move_threshold", 0), ("metrics_after_hours", None), ("metrics_after_hours", True), ("report_channel", ""), ("max_late_hours", 1e9)])
def test_settings_that_would_break_a_job_are_refused(k, v):
    svc, _, _ = make()
    with pytest.raises(ValueError):
        svc.update_setting("omar", k, v)


def test_a_percentage_is_not_backed_by_a_plain_number():
    link = " https://fieldnote.example/blog/first-week?utm_source=linkedin"
    for text, bad in (("Hire 40% faster.", True), ("9% fewer calls.", True), ("31% fewer callbacks.", False), ("40 teams, 9 days.", False)):
        got = [i for i in brand.check({"channel": "linkedin", "text": text + link}) if i["rule"] == "claim"]
        assert bool(got) is bad, text


def test_banned_words_that_end_in_punctuation_are_found():
    kit = dict(brand.BRAND, banned=["c++", "#1", "no. 1"])
    got = [i["message"] for i in brand.check({"channel": "instagram", "text": "We're #1 and no. 1 in C++, not #12", "image": "a", "alt": "b"}, kit)]
    assert len([m for m in got if "banned" in m]) == 3
