"""Plans, pauses, claims, versions and what results teach."""
import itertools
import random

import pytest

from cadence import brand, claims, model, planner, versions
from cadence import service as S
from cadence.studio import Denied, Studio

from .test_reliability import make

ALT = "A senior technician and a new hire loading tools into a van"
LINK = " https://fieldnote.example/blog/first-week?utm_source=x&utm_medium=social&utm_campaign=first-week"


def ready(svc, *pids):
    """Get these recorded posts approved."""
    for pid in pids:
        if pid == "P-03":
            svc.act("nora", "edit", pid, alt=ALT)
        svc.act("nora", "fix", pid)
        svc.act("nora", "submit", pid)
        svc.act("sam", "approve", pid)
        if svc.studio.posts[pid]["status"] == "in_review":
            svc.act("priya", "approve", pid)


# ---------------------------------------------------------------- planner

def little(seed):
    """A small random problem: 3 days of 5 hours, so every arrangement can be tried."""
    r = random.Random(seed)
    week = {"days": ["Mon 1", "Tue 2", "Wed 3"], "window": [9, 14], "blackout": {str(r.randrange(3)): "Offsite"} if r.random() < .4 else {}, "max_per_day": 2, "min_gap_hours": 2}
    scores = {c: [r.randrange(80, 1000) for _ in range(72)] for c in ("x", "linkedin")}
    posts = [{"id": f"P-{i}", "channel": r.choice(["x", "linkedin"]), "points": r.sample(["K1", "K2"], r.randrange(3)), "priority": r.random() < .3,
              "slot": r.choice([None, 10, 34]) if i < 3 else 58, "movable": i < 3, "gates": [[33, "embargo"]] if r.random() < .3 else []} for i in range(4)]
    return {"week": week, "now": r.choice([None, 10]), "names": {"x": "X", "linkedin": "LinkedIn"}, "scores": scores, "posts": posts}


@pytest.mark.parametrize("seed", range(25))
def test_the_plan_is_the_best_of_all_arrangements(seed):
    prob = little(seed)
    r = planner.plan(prob, limit=10 ** 6)
    assert r["optimal"]
    hours = [a for a in range(72) if 9 <= a % 24 < 14] + [None]
    todo = [p for p in prob["posts"] if p["movable"]]
    fixed = {p["id"]: p["slot"] for p in prob["posts"] if not p["movable"]}
    best = None
    for combo in itertools.product(hours, repeat=len(todo)):
        at = {**fixed, **{p["id"]: a for p, a in zip(todo, combo)}}
        where = [(p["id"], p["channel"], at[p["id"]]) for p in prob["posts"] if at[p["id"]] is not None]
        if all(at[p["id"]] is None or not planner.why_not(prob, p, at[p["id"]], where) for p in todo):
            v = planner.total(prob, at)
            best = v if best is None or v > best else best
    assert r["value"] == best - planner.total(prob, fixed)


def test_a_plan_that_runs_out_of_nodes_says_so_and_still_obeys_the_rules():
    svc, _, _ = make()
    ready(svc, "P-01", "P-03", "P-04", "P-05", "P-08")
    prob = svc.studio.problem(("P-01", "P-03", "P-04", "P-05", "P-08"))
    r = planner.plan(prob, limit=3)
    assert not r["optimal"] and all(m["to"] is not None for m in r["moves"])
    where = [(p["id"], p["channel"], r["slots"][p["id"]]) for p in prob["posts"]]
    assert not any(planner.why_not(prob, p, r["slots"][p["id"]], where) for p in prob["posts"])


def test_plan_apply_and_undo():
    svc, _, _ = make()
    ready(svc, "P-01", "P-04", "P-05")
    pl = svc.preview("sam", "plan")
    assert all(svc.studio.posts[p]["slot"] is None for p in ("P-01", "P-04", "P-05"))  # a preview moves nothing
    assert all(m["why"] for m in pl["moves"])
    svc.apply("sam", pl["id"])
    assert all(svc.studio.posts[p]["status"] == "scheduled" for p in ("P-01", "P-04", "P-05"))
    assert svc.queue_week("sam")["queued"] == []  # applying queued them already
    svc.undo("sam", pl["id"])
    assert all(svc.studio.posts[p]["status"] == "approved" and svc.studio.posts[p]["slot"] is None for p in ("P-01", "P-04", "P-05"))
    with pytest.raises(Denied, match="undone"):
        svc.undo("sam", pl["id"])


def test_part_of_a_plan_can_be_applied():
    svc, _, _ = make()
    ready(svc, "P-01", "P-05")
    pl = svc.preview("sam", "plan")
    svc.apply("sam", pl["id"], ["P-05"])
    assert svc.studio.posts["P-05"]["slot"] and svc.studio.posts["P-01"]["slot"] is None


def test_a_stale_plan_is_refused_whole():
    svc, _, _ = make()
    ready(svc, "P-01", "P-05")
    pl = svc.preview("sam", "plan")
    svc.act("sam", "request_changes", "P-05", "Shorter")
    with pytest.raises(Denied, match="P-05 changed"):
        svc.apply("sam", pl["id"])
    assert svc.studio.posts["P-01"]["slot"] is None


def test_undo_is_refused_when_a_post_moved_on():
    svc, _, _ = make()
    ready(svc, "P-08")
    pl = svc.preview("sam", "plan")
    svc.apply("sam", pl["id"])
    svc.act("sam", "schedule", "P-08", 2, 12)
    with pytest.raises(Denied, match="changed since"):
        svc.undo("sam", pl["id"])
    assert svc.studio.posts["P-08"]["slot"] == [2, 12]


def test_an_embargo_holds_the_post_not_the_number():
    s = Studio()
    text = "31% fewer callbacks when teams plan the first week." + LINK
    pid = s.create("nora", "x", "Callbacks", text)["id"]
    assert not s.view(pid)["blocked"]
    assert any("embargo" in w for w in s.slot_problems(pid, 0, 12))
    assert not s.slot_problems(pid, 1, 9)
    assert s.best_slots(pid, 80)[0] and all((b["day"], b["hour"]) >= (1, 9) for b in s.best_slots(pid, 80))


def test_moving_several_posts_lists_conflicts_and_can_snap():
    svc, _, _ = make()
    ready(svc, "P-01", "P-04")
    svc.act("sam", "schedule", "P-01", 1, 9)
    svc.act("sam", "schedule", "P-04", 0, 9)
    r = svc.studio.make_plan("sam", "shift", posts=["P-01", "P-04"], hours=48)
    by = {m["id"]: m for m in r["moves"]}
    assert by["P-04"]["ok"] and by["P-04"]["to"] == 2 * 24 + 9
    assert not by["P-01"]["ok"] and "offsite" in by["P-01"]["why"]
    r = svc.studio.make_plan("sam", "shift", posts=["P-01", "P-04"], hours=48, snap=True)
    m = next(m for m in r["moves"] if m["id"] == "P-01")
    assert m["ok"] and not svc.studio.slot_problems("P-01", *planner.sl(m["to"]))


def test_a_held_slot_becomes_the_schedule_on_the_last_approval():
    s = Studio()
    s.submit("P-04", "nora")
    s.approve("P-04", "sam")
    s.hold_slot("P-04", "sam", 1, 9)
    s.fix("P-01", "nora"); s.submit("P-01", "nora"); s.approve("P-01", "sam"); s.approve("P-01", "priya")
    with pytest.raises(Denied, match="P-04"):
        s.schedule("P-01", "sam", 1, 10)  # held slots count
    assert s.approve("P-04", "priya")["slot"] == [1, 9] and s.posts["P-04"]["status"] == "scheduled"


def test_planning_ahead_of_reviews_waits_for_the_reviewer():
    svc, _, _ = make()
    svc.act("nora", "submit", "P-04")  # a quote: brand and legal
    r = svc.studio.make_plan("sam", "plan", in_review=True)
    assert r["moves"][0]["id"] == "P-04" and r["moves"][0]["to"] >= 17
    svc.studio.apply_plan("sam", r)
    assert svc.studio.posts["P-04"]["status"] == "in_review" and svc.studio.posts["P-04"]["hold"]


# ---------------------------------------------------------------- pause

def test_a_pause_stops_sending_and_resuming_gives_new_slots():
    svc, clock, ads = make()
    ready(svc, "P-05", "P-08")
    svc.act("sam", "schedule", "P-05", 0, 12)
    svc.act("sam", "schedule", "P-08", 6, 11)
    svc.queue_week("sam")
    p = svc.act("priya", "pause", ["x", "linkedin"], "Outage at a customer")
    clock[0] = S.slot_ts(0, 15)
    svc.jobs.run_due()
    assert ads["X"].live == [] and svc.studio.posts["P-05"]["status"] == "scheduled"
    pl = svc.preview("sam", "resume")
    assert [m["id"] for m in pl["moves"]] == ["P-05"] and pl["moves"][0]["to"] > 15
    with pytest.raises(S.Forbidden):
        svc.resume("nora", p["id"], pl["id"])
    svc.resume("sam", p["id"], pl["id"])
    clock[0] = S.slot_ts(*planner.sl(pl["moves"][0]["to"]))
    svc.jobs.run_due()
    assert ads["X"].live == ["P-05-v2"] and svc.studio.posts["P-08"]["slot"] == [6, 11]


def test_resuming_without_a_plan_never_bursts():
    svc, clock, ads = make()
    ready(svc, "P-05")
    svc.act("sam", "schedule", "P-05", 0, 12)
    svc.queue_week("sam")
    p = svc.act("nora", "pause", ["x"], "Wrong link")
    clock[0] = S.slot_ts(0, 12) + 600
    svc.jobs.run_due()
    svc.resume("omar", p["id"])
    clock[0] += 3600
    svc.jobs.run_due()
    assert ads["X"].live == [] and svc.studio.posts["P-05"]["status"] == "approved"


def test_resuming_one_pause_leaves_what_another_pause_holds():
    svc, clock, _ = make()
    ready(svc, "P-05", "P-04")
    svc.act("sam", "schedule", "P-05", 0, 12); svc.act("sam", "schedule", "P-04", 0, 9)
    a = svc.act("sam", "pause", ["x"], "Wrong link")
    svc.act("sam", "pause", ["linkedin"], "Outage")
    clock[0] = S.slot_ts(0, 15)
    pl = svc.preview("sam", "resume", channels=["x"])
    assert [m["id"] for m in pl["moves"]] == ["P-05"]
    svc.resume("sam", a["id"], pl["id"])
    assert svc.studio.posts["P-04"]["slot"] == [0, 9] and svc.studio.paused("linkedin")


# ---------------------------------------------------------------- claims

def test_correcting_a_claim_reaches_every_post():
    svc, clock, ads = make()
    ready(svc, "P-01", "P-05")
    x = svc.act("nora", "create", "x", "Callbacks", "31% fewer callbacks when teams plan the first week." + LINK)["id"]
    svc.act("nora", "submit", x); svc.act("sam", "approve", x); svc.act("priya", "approve", x)
    svc.act("sam", "schedule", "P-01", 1, 9); svc.act("sam", "schedule", x, 2, 9)
    svc.queue_week("sam")
    clock[0] = S.slot_ts(1, 9)
    svc.jobs.run_due()
    cid = next(c["id"] for c in svc.studio.ledger["claims"] if c["value"] == "31%")
    with pytest.raises(Denied):
        svc.act("nora", "correct_claim", cid, "27%", "Recount")
    r = svc.act("priya", "correct_claim", cid, "27%", "Two teams were counted twice")
    assert r == {"pulled": [x], "live": ["P-01"]}
    assert svc.studio.fixes[0]["status"] == "open"
    assert "27% fewer callbacks" in svc.studio.ledger["source"]["paragraphs"][5]
    v = svc.studio.view(x)
    assert [i["rule"] for i in v["issues"]] == ["corrected"]
    assert "27% fewer" in svc.act("nora", "fix", x)["text"]
    assert "K5" in svc.studio.view(x)["covers"]
    clock[0] = S.slot_ts(2, 9)
    svc.jobs.run_due()
    assert ads["X"].live == []  # the old publish job stood down
    svc.act("nora", "close_fix", "F1", "edited")
    with pytest.raises(Denied):
        svc.act("nora", "close_fix", "F1", "edited")


@pytest.mark.parametrize("new", ["", "lots", "27", "31%", "-3%", "27%<script>", "2" * 40 + "%"])
def test_bad_corrections_are_refused(new):
    s = Studio()
    cid = next(c["id"] for c in s.ledger["claims"] if c["value"] == "31%")
    with pytest.raises(Denied):
        s.correct_claim(cid, "sam", new, "why")
    assert s.ledger["changes"] == []


def test_a_withdrawn_quote_blocks_and_sends_back():
    s = Studio()
    s.submit("P-04", "nora")
    cid = next(c["id"] for c in s.ledger["claims"] if c["kind"] == "quote")
    assert s.withdraw_claim(cid, "priya", "Rina left Northbank")["pulled"] == ["P-04"]
    assert {i["rule"] for i in s.view("P-04")["issues"]} == {"withdrawn"}


@pytest.mark.parametrize("text,rule", [
    ("25 teams planned the first week.", "unit"),                             # the article counts 25 jobs, 40 teams
    ("40 field service teams planned it.", None),
    ("“Our new hires are on their own by Friday” says one lead.", None),      # word for word, in part
    ("“Our new hires are fully on their own by Friday” says one lead.", "quote"),
    ("“This product changed my whole life and business” says one lead.", "quote"),
])
def test_numbers_keep_their_unit_and_quotes_their_words(text, rule):
    got = {i["rule"] for i in brand.check({"channel": "x", "text": text + LINK})}
    assert got == ({rule} if rule else set())


def test_a_quote_stays_on_the_channels_the_person_agreed_to():
    got = brand.check({"channel": "instagram", "text": "Rina Osei runs operations.", "image": "a.jpg", "alt": "Rina"})
    assert [i["rule"] for i in got] == ["consent"]


def test_numbers_in_alt_text_are_checked():
    assert any(i["rule"] == "claim" for i in brand.check({"channel": "instagram", "text": "Hi", "image": "a", "alt": "A sign that says 70%"}))


def test_correcting_a_number_leaves_lookalikes_alone():
    assert claims.put_number("9 days, 19 jobs, 9.5 and 9%, 0.9, then 9.", "9", "8") == "8 days, 19 jobs, 9.5 and 9%, 0.9, then 8."


# ---------------------------------------------------------------- versions

def test_versions_diff_and_restore():
    s = Studio()
    first = s.posts["P-06"]["text"]
    s.edit("P-06", "nora", text="Something else entirely")
    s.restore("P-06", "nora", 1)
    p = s.posts["P-06"]
    assert p["text"] == first and p["version"] == 3 and [h["version"] for h in p["history"]] == [1, 2, 3]
    with pytest.raises(Denied):
        s.restore("P-06", "nora", 9)


def test_a_diff_rebuilds_both_sides():
    a, b = "One two  three\nfour", "One 2 three four five"
    d = versions.diff(a, b)
    assert "".join(t for op, t in d if op != "+") == a and "".join(t for op, t in d if op != "-") == b


# ---------------------------------------------------------------- learning

def test_one_bad_post_is_weak_evidence_and_ten_are_strong():
    one, ten = model.posterior([0.4]), model.posterior([0.4] * 10)
    assert 0.6 < one["mult"] < 0.9 and one["hi"] > 1  # could still be a good hour
    assert ten["mult"] < one["mult"] and ten["hi"] < 0.7
    assert model.posterior([])["mult"] == 1.0


def test_chance_better():
    p = model.posterior([])
    assert model.chance_better(1, p, 1, p) == 50
    assert model.chance_better(0.9, p, 0.5, p) > 85
    assert model.chance_better(0.9, p, 0.5, p, same_peak=True) == 100


def test_a_proposal_says_how_likely_it_is_to_help():
    pr = S.demo_run().s.get("proposal", "P-02")
    assert 50 < pr["chance"] < 100


def test_the_api_plans_pauses_and_corrects():
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from cadence.api import make_app
    svc, _, _ = make()
    ready(svc, "P-01", "P-08")
    c = TestClient(make_app(svc, dev=True))
    h = {"X-User": "sam"}
    pl = c.post("/api/plans", json={"kind": "plan"}, headers=h).json()
    assert c.post("/api/plans", json={"kind": "plan"}, headers={"X-User": "priya"}).status_code == 403
    assert c.post("/api/plans", json={"kind": "explode"}, headers=h).status_code == 422
    assert c.post(f"/api/plans/{pl['id']}/apply", json={}, headers=h).json()["_status"] == "applied"
    assert c.post(f"/api/plans/{pl['id']}/apply", json={}, headers=h).status_code == 409
    assert c.post(f"/api/plans/{pl['id']}/undo", headers=h).json()["_status"] == "undone"
    p = c.post("/api/pauses", json={"channels": ["x"], "why": "Test"}, headers=h).json()
    assert c.post(f"/api/pauses/{p['id']}/resume", json={}, headers=h).status_code == 200
    got = c.get("/api/claims", headers=h).json()
    assert "P-01" in got["used_by"]["C5"]
    assert c.post("/api/claims/C5/correct", json={"value": "27%", "why": "Recount"}, headers=h).json()["pulled"] == ["P-01"]
    assert c.get("/api/posts/P-01/diff?a=1&b=2", headers=h).status_code == 200
    assert c.post("/api/claims/C99/correct", json={"value": "27%", "why": "x"}, headers=h).status_code == 404


def test_one_freak_result_counts_for_no_more_than_the_cap():
    assert model.posterior([40.0]) == model.posterior([3.0]) and model.posterior([0.001]) == model.posterior([1 / 3])
    assert model.posterior([40.0])["mult"] < 1.5
