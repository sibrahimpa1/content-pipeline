import pytest

from cadence import brand, evals
from cadence.data import WEEK
from cadence.studio import RECORDED, Denied, Studio, engagement


@pytest.mark.parametrize("pid", list(evals.PLANTED))
def test_every_planted_violation_is_found_and_nothing_else(pid):
    assert {i["rule"] for i in brand.check(RECORDED[pid])} == evals.PLANTED[pid]


def test_numbers_must_come_from_the_article():
    assert brand.check({"channel": "linkedin", "text": "31% fewer callbacks, 5.5 days, 40 teams. https://fieldnote.example/blog/first-week?utm_source=linkedin"}) == []
    bad = brand.check({"channel": "linkedin", "text": "Onboarding in 3 days for 200 teams. https://fieldnote.example/blog/first-week?utm_source=linkedin"})
    assert sorted(i["message"].split()[0] for i in bad if i["rule"] == "claim") == ["200", "3"]


def test_one_click_fixes_are_safe_and_complete():
    for pid, post in RECORDED.items():
        fixed = brand.fix_all(post)
        left = brand.check(dict(post, text=fixed))
        assert not [i for i in left if i["fix"]]
        assert {i["rule"] for i in left} <= {i["rule"] for i in brand.check(post)}  # never introduces a new problem


def test_hashtag_and_emoji_trimming():
    t = brand.apply_fix("Hi 😀😀😀 #a #b #c #d", {"kind": "hashtags", "keep": 2})
    assert t == "Hi 😀😀😀 #a #b"
    assert brand.apply_fix(t, {"kind": "emoji", "keep": 1}) == "Hi 😀 #a #b"


def test_threads():
    parts = brand.split_thread(RECORDED["P-05"]["text"])
    assert len(parts) == 2 and all(len(p) <= 280 for p in parts) and parts[0].endswith("1/2")
    assert brand.split_thread("short") == ["short"]


def test_required_approvers():
    assert brand.requires(RECORDED["P-08"]) == ["brand"]
    assert brand.requires(RECORDED["P-04"]) == ["brand", "legal"]  # customer quote
    assert brand.requires(RECORDED["P-06"]) == ["brand", "legal"]  # a percentage claim


def test_full_flow_and_edit_resets_approval():
    s = Studio()
    s.fix("P-01", "nora")
    s.submit("P-01", "nora")
    s.approve("P-01", "sam")
    with pytest.raises(Denied):
        s.edit("P-01", "nora", text="x")  # in review: can't edit in place
    s.request_changes("P-01", "priya", "Say 'median', not 'average'")
    assert s.posts["P-01"]["status"] == "changes_requested" and s.posts["P-01"]["approvals"] == {}
    s.edit("P-01", "nora", text=s.posts["P-01"]["text"])
    s.submit("P-01", "nora"); s.approve("P-01", "sam"); s.approve("P-01", "priya")
    assert s.posts["P-01"]["status"] == "approved"
    s.schedule("P-01", "nora", 1, 9)
    assert s.publish_due(1, 8) == [] and s.publish_due(1, 9) == ["P-01"]
    assert s.outbox[-1]["idempotency_key"] == "P-01-v3"


def test_reviewer_roles():
    s = Studio()
    with pytest.raises(Denied):
        s.edit("P-03", "sam", text="x")
    with pytest.raises(Denied):
        s.request_changes("P-03", "nora", "x")
    s.submit("P-08", "nora")
    with pytest.raises(Denied, match="needs brand"):
        s.approve("P-08", "priya")
    with pytest.raises(Denied):
        s.request_changes("P-08", "sam", "   ")


def test_schedule_rules():
    s = Studio()
    s.submit("P-08", "nora"); s.approve("P-08", "sam")
    s.fix("P-03", "nora"); s.edit("P-03", "nora", alt="A senior technician and a new hire loading tools into a van")
    s.submit("P-03", "nora"); s.approve("P-03", "sam")
    s.schedule("P-08", "sam", 5, 11)
    with pytest.raises(Denied, match="less than 4 hours"):
        s.schedule("P-03", "sam", 5, 13)
    with pytest.raises(Denied, match="offsite"):
        s.schedule("P-03", "sam", 3, 12)
    with pytest.raises(Denied, match="window"):
        s.schedule("P-03", "sam", 2, 7)
    best = s.best_slots("P-03")
    assert best and all(not s.slot_problems("P-03", b["day"], b["hour"]) for b in best)
    assert best[0]["engagement"] >= best[-1]["engagement"]


def test_engagement_peaks_make_sense():
    assert engagement("instagram", 5, 11) > engagement("instagram", 1, 9)
    assert engagement("linkedin", 1, 9) > engagement("linkedin", 6, 21)


def test_suggestion_fills_the_gap_once():
    s = Studio()
    v = s.suggest("K4")
    assert "K4" in v["covers"] and v["score"] == 100
    with pytest.raises(Denied, match="already covered"):
        s.suggest("K4")


def test_stale_approval_is_held_at_publish():
    s = Studio()
    s.submit("P-08", "nora"); s.approve("P-08", "sam"); s.schedule("P-08", "sam", 5, 11)
    s.posts["P-08"]["version"] += 1  # changed behind the workflow's back
    assert s.publish_due(6, 23) == [] and s.posts["P-08"]["status"] == "changes_requested"


def test_publisher_gives_up_after_three_rate_limits():
    s = Studio()
    s.submit("P-08", "nora"); s.approve("P-08", "sam"); s.schedule("P-08", "sam", 5, 11)
    s.failures["P-08"] = 5
    assert s.publish_due(6, 23) == [] and s.posts["P-08"]["status"] == "failed"


def test_evals_pass():
    assert evals.run()["ok"]
