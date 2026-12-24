"""Cases a busy team runs into: two people at once, corrections of corrections, long and non-Latin text, real time zones."""
import datetime

import pytest

from cadence import brand, claims, exports
from cadence import service as S
from cadence.data import BRAND, SOURCE_URL
from cadence.studio import RECORDED, Denied, Studio

from .test_planning import LINK, ready
from .test_reliability import make


def cid(svc, value):
    return next(c["id"] for c in svc.studio.ledger["claims"] if c["value"] == value)


def rules(text, channel="linkedin", **kw):
    return [i["rule"] for i in brand.check(dict({"channel": channel, "text": text}, **kw))]


# ---------------------------------------------------------------- sending

@pytest.mark.parametrize("status", [429, 503])
def test_a_channel_that_cannot_answer_the_lookup_is_not_a_reason_to_post_again(status):
    svc, clock, ads = make()
    ready(svc, "P-08")
    svc.act("sam", "schedule", "P-08", 6, 11); svc.queue_week("sam")
    clock[0] = S.slot_ts(6, 11)
    ads["Instagram"].after = TimeoutError("no answer")
    svc.jobs.run_due()  # posted, but the answer got lost
    call, busy = ads["Instagram"].call, [1]

    def lookup_busy(op, **kw):
        if op == "lookup" and busy:
            raise S.ChannelError(status, busy.pop() and "try later")
        return call(op, **kw)
    ads["Instagram"].call = lookup_busy
    for _ in range(3):
        clock[0] += 900
        svc.jobs.run_due()
    assert ads["Instagram"].live == ["P-08-v2"] and svc.studio.posts["P-08"]["status"] == "published"


def test_a_server_error_after_posting_does_not_post_twice():
    svc, clock, ads = make()
    ready(svc, "P-08")
    svc.act("sam", "schedule", "P-08", 6, 11); svc.queue_week("sam")
    clock[0] = S.slot_ts(6, 11)
    ads["Instagram"].after = S.ChannelError(502, "Bad Gateway")
    for _ in range(3):
        svc.jobs.run_due()
        clock[0] += 900
    assert ads["Instagram"].live == ["P-08-v2"]


def test_a_post_moved_after_the_week_was_queued_still_goes_out():
    svc, clock, ads = make()
    ready(svc, "P-08")
    svc.act("sam", "schedule", "P-08", 5, 11); svc.queue_week("sam")
    svc.act("sam", "schedule", "P-08", 6, 11)
    clock[0] = S.slot_ts(6, 11)
    svc.jobs.run_due()
    assert ads["Instagram"].live == ["P-08-v2"]


def test_the_last_approval_of_a_held_post_queues_it():
    svc, clock, ads = make()
    ready(svc, "P-08")
    svc.act("sam", "schedule", "P-08", 6, 11); svc.queue_week("sam")
    svc.act("nora", "submit", "P-04"); svc.act("sam", "approve", "P-04"); svc.act("sam", "hold_slot", "P-04", 1, 9)
    assert svc.act("priya", "approve", "P-04")["status"] == "scheduled"
    clock[0] = S.slot_ts(1, 9)
    svc.jobs.run_due()
    assert ads["LinkedIn"].live == ["P-04-v1"]


def test_slots_are_hours_in_the_campaign_time_zone():
    nine = datetime.datetime(2026, 11, 30, 9, tzinfo=datetime.timezone(datetime.timedelta(hours=1)))
    assert S.slot_ts(0, 9) == nine.timestamp()


def test_pausing_everything_works_when_one_channel_is_already_paused():
    s = Studio()
    s.pause("sam", ["x"], "Wrong link")
    assert s.pause("sam", ["linkedin", "instagram", "x"], "Outage")["channels"] == ["linkedin", "instagram"]
    with pytest.raises(Denied, match="already paused"):
        s.pause("sam", ["x"], "Again")


# ---------------------------------------------------------------- two people at once

def test_an_approval_counts_only_for_the_version_the_reviewer_saw():
    svc, _, _ = make()
    svc.act("nora", "submit", "P-08")
    seen = svc.studio.posts["P-08"]["version"]
    svc.act("nora", "reopen", "P-08"); svc.act("nora", "edit", "P-08", text="Something else."); svc.act("nora", "submit", "P-08")
    with pytest.raises(Denied, match="changed since you opened it"):
        svc.act("sam", "approve", "P-08", version=seen)
    assert svc.act("sam", "approve", "P-08", version=seen + 1)["status"] == "approved"


def test_an_old_tab_cannot_overwrite_a_newer_text():
    svc, _, _ = make()
    svc.act("nora", "edit", "P-08", text="First.", version=1)
    with pytest.raises(Denied, match="changed since you opened it"):
        svc.act("nora", "edit", "P-08", text="Second.", version=1)
    assert svc.studio.posts["P-08"]["text"] == "First."


def test_undoing_a_plan_cannot_put_two_posts_in_one_slot():
    svc, _, _ = make()
    ready(svc, "P-04", "P-01")
    svc.act("sam", "schedule", "P-04", 1, 9)
    pl = svc.preview("sam", "shift", posts=["P-04"], hours=24)
    svc.apply("sam", pl["id"])
    svc.act("nora", "schedule", "P-01", 1, 9)
    with pytest.raises(Denied, match="is no longer free"):
        svc.undo("sam", pl["id"])
    assert svc.studio.posts["P-04"]["slot"] == [2, 9]


def test_undoing_a_plan_after_the_last_approval_frees_the_slot():
    svc, _, _ = make()
    svc.act("nora", "submit", "P-08")
    pl = svc.preview("sam", "plan", in_review=True)
    svc.apply("sam", pl["id"])
    assert svc.act("sam", "approve", "P-08")["status"] == "scheduled"
    svc.undo("sam", pl["id"])
    p = svc.studio.posts["P-08"]
    assert (p["status"], p["slot"], p["hold"]) == ("approved", None, None)


# ---------------------------------------------------------------- claims

def live_31(svc, clock):
    ready(svc, "P-01")
    svc.act("sam", "schedule", "P-01", 1, 9); svc.queue_week("sam")
    clock[0] = S.slot_ts(1, 9)
    svc.jobs.run_due()
    return cid(svc, "31%")


def test_a_second_correction_replaces_the_open_fix():
    svc, clock, _ = make()
    c = live_31(svc, clock)
    svc.act("priya", "correct_claim", c, "27%", "Recount")
    svc.act("priya", "correct_claim", c, "28%", "Rounding")
    assert [(f["was"], f["now"]) for f in svc.studio.fixes if f["status"] == "open"] == [("31%", "28%")]


def test_correcting_back_closes_the_fix():
    svc, clock, _ = make()
    c = live_31(svc, clock)
    svc.act("priya", "correct_claim", c, "27%", "Typo")
    svc.act("priya", "correct_claim", c, "31%", "It was right")
    assert [f for f in svc.studio.fixes if f["status"] == "open"] == []


def test_a_correction_with_a_thousands_separator_keeps_its_size():
    svc, _, _ = make()
    c = cid(svc, "40")
    svc.act("sam", "correct_claim", c, "1,200", "The full sample")
    assert "Across the 1,200 teams" in svc.studio.ledger["source"]["paragraphs"][0]
    assert [n for n, *_ in claims.numbers("1,200 teams, 1200 teams, 5,5 days and 2,500,000 jobs")] == ["1200", "1200", "5.5", "2500000"]
    kit = svc.studio.kit()
    assert not [i for i in brand.check({"channel": "linkedin", "text": "We studied 1,200 teams." + LINK}, kit) if i["severity"] == "block"]


def test_a_correction_leaves_links_and_hashtags_alone():
    t = "9 days. https://a.example/9/x #9 1/9"
    assert claims.put_number(t, "9", "8") == "8 days. https://a.example/9/x #9 1/9"


def week_with_25(svc, clock):
    """One live post, one scheduled and one draft, all saying 25 jobs."""
    ids = []
    for title in ("live", "scheduled", "draft"):
        ids.append(svc.act("nora", "create", "x", title, f"The 25 most common jobs, {title}." + LINK)["id"])
    for pid, day in zip(ids[:2], (0, 2)):
        svc.act("nora", "submit", pid); svc.act("sam", "approve", pid); svc.act("sam", "schedule", pid, day, 12)
    svc.queue_week("sam")
    clock[0] = S.slot_ts(0, 12)
    svc.jobs.run_due()
    return ids


def test_a_correction_can_carry_posts_through_with_their_slots():
    svc, clock, ads = make()
    live, sched, draft = week_with_25(svc, clock)
    c, before = cid(svc, "25"), svc.studio.state()
    plan = {x["id"]: x for x in svc.studio.impact(c, "30")["posts"]}
    assert svc.studio.state() == before  # looking changes nothing
    assert [plan[p]["action"] for p in (live, sched, draft)] == ["live", "carry", "draft"]
    assert "said 25. The right number is 30." in plan[live]["reply"]
    r = svc.act("sam", "correct_claim", c, "30", "Five more made the list", carry=True)
    assert sched in r["carried"] and live in r["live"] and r["pulled"] == []
    p = svc.studio.posts[sched]
    assert (p["status"], p["approvals"], p["hold"], p["slot"]) == ("in_review", {}, [2, 12], None)
    assert p["text"].startswith("The 30 most") and "".join(t for op, t in plan[sched]["diff"] if op != "-") == p["text"]
    clock[0] = S.slot_ts(1, 10)
    svc.act("sam", "approve", sched)
    clock[0] = S.slot_ts(2, 12)
    svc.jobs.run_due()
    assert ads["X"].live == [f"{live}-v1", f"{sched}-v2"]  # the new text, in the old slot, once


def test_a_post_with_another_problem_goes_to_the_writer_instead():
    svc, _, _ = make()
    x = svc.act("nora", "create", "x", "Jobs", "The 25 most common jobs." + LINK)["id"]
    svc.act("nora", "submit", x); svc.act("sam", "approve", x)
    with svc.change() as st:
        st.banned.append("common jobs")
    assert [(p["id"], p["action"]) for p in svc.studio.impact(cid(svc, "25"), "30")["posts"] if p["id"] == x] == [(x, "back")]
    assert svc.act("sam", "correct_claim", cid(svc, "25"), "30", "Recount", carry=True)["pulled"] == [x]


def test_only_brand_and_legal_correct_and_the_api_shows_the_impact():
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from cadence.api import make_app
    svc, _, _ = make()
    ready(svc, "P-04")
    api, c = TestClient(make_app(svc, dev=True)), cid(svc, "25")
    r = api.get(f"/api/claims/{c}/impact", params={"value": "30"}, headers={"X-User": "nora"})
    assert r.status_code == 200 and r.json()["to"] == "30"
    assert api.get(f"/api/claims/{c}/impact", params={"value": "lots"}, headers={"X-User": "nora"}).status_code == 409
    assert api.get("/api/claims/C99/impact", params={"value": "3"}, headers={"X-User": "nora"}).status_code == 404
    assert api.post(f"/api/claims/{c}/correct", json={"value": "30", "why": "Recount", "carry": True}, headers={"X-User": "nora"}).status_code == 409
    assert "carried" in api.post(f"/api/claims/{c}/correct", json={"value": "30", "why": "Recount", "carry": True}, headers={"X-User": "sam"}).json()


# ---------------------------------------------------------------- text

def test_x_counts_links_as_23_and_wide_characters_as_two():
    text = "a" * 250 + " " + SOURCE_URL + "?utm_source=x&utm_medium=social&utm_campaign=first-week"
    assert brand.split_thread(text) == [text]
    parts = brand.split_thread("新しい技術者は最初の週に一人で仕事ができるようになります。" * 8)
    assert len(parts) > 1 and all(brand.xlen(p) <= 280 for p in parts)


def test_no_thread_has_an_empty_or_too_long_post():
    for text in ("w" * 700, "word " * 200, "Short one. " + "x" * 400 + " end."):
        parts = brand.split_thread(text)
        assert all(brand.xlen(p) <= 280 for p in parts) and all(p.rsplit(" ", 1)[0].strip() for p in parts)
        assert not parts[0].startswith("1/")
        assert "".join("".join(p.rsplit(" ", 1)[0] for p in parts).split()) == "".join(text.split())


def test_line_breaks_reach_x():
    assert brand.split_thread("One habit.\n\nTwo habits.") == ["One habit.\n\nTwo habits."]
    long = "\n\n".join(f"Paragraph {w} says something about the first week of a new technician." for w in ("a", "b", "c", "d", "e", "f"))
    assert "\n\n" in brand.split_thread(long)[0]


def test_a_banned_phrase_is_found_across_a_line_break():
    assert "banned" in rules("A game\nchanger." + LINK) and "banned" in rules("A game  changer." + LINK)


def test_what_the_alt_text_says_counts_too():
    img = {"channel": "instagram", "text": "New post", "image": "a.jpg"}
    assert "banned" in [i["rule"] for i in brand.check(dict(img, alt="A revolutionary van"))]
    assert "competitor" in [i["rule"] for i in brand.check(dict(img, alt="A Dispatchly van"))]
    assert "consent" in [i["rule"] for i in brand.check(dict(img, alt="Rina Osei next to a van"))]
    assert brand.requires(dict(img, alt="A chart: 31% fewer callbacks")) == ["brand", "legal"]


def test_the_tracking_fix_keeps_the_punctuation_and_notices_the_wrong_channel():
    t = brand.fix_all({"channel": "linkedin", "text": f"Read it ({SOURCE_URL})."})
    assert t.endswith("utm_campaign=first-week).")
    wrong = {"channel": "linkedin", "text": "Read it" + LINK}
    assert "utm" in [i["rule"] for i in brand.check(wrong)] and "utm_source=linkedin" in brand.fix_all(wrong)


def test_a_banned_word_is_not_reported_inside_another_word():
    svc, clock, _ = make()
    ready(svc, "P-08")
    svc.act("sam", "schedule", "P-08", 0, 11); svc.queue_week("sam")
    clock[0] = S.slot_ts(0, 11)
    svc.jobs.run_due()
    inside = next(w for w in ("tech", "techn", "abit") if w in svc.studio.posts["P-08"]["text"].lower())
    svc.add_banned("sam", inside)
    svc.jobs.run_due()
    assert svc.s.get("recheck", inside)["live"] == []


# ---------------------------------------------------------------- files and reports

def test_calendar_lines_stay_under_75_octets_and_carry_their_time_zone():
    s = Studio()
    s.posts["P-08"].update(slot=[6, 11], text="新しい技術者 🚐 " * 30)
    out = exports.ics(s.posts.values(), s.week, {c: v["name"] for c, v in BRAND["channels"].items()})
    assert max(len(line.encode()) for line in out.split("\r\n")) <= 75
    assert "新しい技術者 🚐" in out.replace("\r\n ", "")
    assert "BEGIN:VTIMEZONE\r\nTZID:Europe/Berlin" in out


def test_a_report_before_any_result_says_so():
    svc, _, _ = make()
    svc.send_report("sam", "2026-W49")
    svc.jobs.run_due(); svc.jobs.run_due()
    text = svc.adapters["Slack"].calls[-1]["text"]
    assert "None" not in text and "no results yet" in text


def test_recorded_posts_are_untouched_by_the_new_checks():
    assert all("utm" not in rules(p["text"], p["channel"]) or SOURCE_URL in p["text"] for p in RECORDED.values())
