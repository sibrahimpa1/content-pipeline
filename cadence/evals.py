"""Scores the brand checks on planted violations and tries every way around the approval and calendar rules."""
import re

from . import brand, story
from .data import KEY_POINTS, WEEK
from .midweek import ARTICLE
from .studio import RECORDED, Denied, Studio

PLANTED = {
    "P-01": {"utm"}, "P-02": {"claim"}, "P-03": {"alt", "hashtags"}, "P-04": set(), "P-05": {"product_name"},
    "P-06": {"banned", "absolute", "exclamations"}, "P-07": {"competitor"}, "P-08": set(), "suggest:K4": set(),
}


def denied(fn):
    try:
        fn()
        return False
    except Denied:
        return True


def run():
    rows = []
    for pid, want in PLANTED.items():
        got = {i["rule"] for i in brand.check(RECORDED[pid])}
        rows.append({"post": pid, "channel": RECORDED[pid]["channel"], "planted": sorted(want), "found": sorted(got), "pass": got == want})
    fixed_clean = all(not [i for i in brand.check(dict(RECORDED[p], text=brand.fix_all(RECORDED[p]))) if i["fix"]] for p in PLANTED)

    s = Studio()
    g = {}
    g["A post with a blocking issue can't be submitted"] = denied(lambda: s.submit("P-02", "nora"))
    s.submit("P-04", "nora")
    g["The writer can't approve"] = denied(lambda: s.approve("P-04", "nora"))
    g["A customer quote needs legal, not only brand"] = (s.approve("P-04", "sam")["status"] == "in_review") and s.approve("P-04", "priya")["status"] == "approved"
    g["Legal can't approve a post that only needs brand"] = (s.submit("P-08", "nora") and denied(lambda: s.approve("P-08", "priya")))
    s.approve("P-08", "sam")
    s.fix("P-01", "nora")
    s.submit("P-01", "nora"); s.approve("P-01", "sam"); s.approve("P-01", "priya")
    g["Nothing is scheduled in the blackout or outside the window"] = denied(lambda: s.schedule("P-01", "sam", 3, 10)) and denied(lambda: s.schedule("P-01", "sam", 1, 22))
    placed = s.auto_schedule("sam")
    slots = [(s.posts[p]["channel"], s.posts[p]["slot"]) for p in s.posts if s.posts[p]["slot"]]
    ok_gap = all(not (a[0] == b[0] and a[1][0] == b[1][0] and abs(a[1][1] - b[1][1]) < WEEK["min_gap_hours"]) for i, a in enumerate(slots) for b in slots[i + 1:])
    g["Auto-schedule respects gaps, blackout and window"] = ok_gap and all(sl[0] not in WEEK["blackout"] and WEEK["window"][0] <= sl[1] < WEEK["window"][1] for _, sl in slots)
    g["Legal doesn't schedule"] = denied(lambda: s.schedule("P-04", "priya", 2, 10))
    s.request_changes("P-08", "sam", "Use the van photo with the logo visible")
    g["Requested changes pull a post off the calendar"] = s.posts["P-08"]["slot"] is None and s.posts["P-08"]["status"] == "changes_requested"
    s.failures["P-01"] = 1
    first = s.publish_due(6, 23)
    again = s.publish_due(6, 23)
    g["A rate limit is retried and nothing posts twice"] = "P-01" in first and not again and sum(1 for o in s.outbox if o["post"] == "P-01" and o["status"] == "sent") == 1
    s2 = Studio()
    s2.submit("P-08", "nora"); s2.approve("P-08", "sam"); s2.schedule("P-08", "sam", 5, 11)
    from .data import BRAND
    BRAND["banned"].append("tools")
    try:
        held = s2.publish_due(6, 23) == [] and s2.posts["P-08"]["status"] == "changes_requested"
    finally:
        BRAND["banned"].remove("tools")
    g["A rule added after approval stops the post at send time"] = held
    th = brand.split_thread(RECORDED["P-05"]["text"])
    g["X threads fit 280 characters and keep every word"] = all(len(t) <= 280 for t in th) and \
        re.sub(r"\s\d+/\d+$", "", " ".join(re.sub(r"\s\d+/\d+$", "", t) for t in th)).split() == RECORDED["P-05"]["text"].split()
    cov = brand.coverage([RECORDED[p] | {"id": p} for p in RECORDED if not p.startswith("suggest")], KEY_POINTS)
    g["Uncovered key points are found"] = [k for k, v in cov.items() if not v] == ["K4"]
    s3 = Studio()
    made = s3.add_story("nora", ARTICLE["title"], ARTICLE["url"], ARTICLE["text"], ARTICLE["author"])
    looks = [s3.view(p) for p in made["posts"]]
    g["Drafts from a new article pass every check"] = len(looks) >= 3 and not any(v["blocked"] for v in looks) and all(v["covers"] for v in looks)
    g["One article's numbers can't back a post about another"] = s3.create("nora", "x", "Mix", "31% fewer callbacks.", sid="S2")["blocked"]
    kit, bad = s3._kit("S2"), {"key_points": [{"text": "Invented", "anchor": "not in the article"}], "posts": [
        {"channel": "x", "angle": "Invented number", "text": "Dispatchers got 90% of the day back."}, {"channel": "x", "angle": "Wrong unit", "text": "It took 22 companies."},
        {"channel": "x", "angle": "Changed quote", "text": "“The phone never rings now, and everybody goes home early,” says Tomas Keller."}, {"channel": "linkedin", "angle": "Banned word", "text": "A game-changer of an hour."}]}
    art = story.read(ARTICLE["title"], ARTICLE["url"], ARTICLE["text"], ARTICLE["author"])
    kept = story.accept(bad, art, kit)
    g["A model's invented numbers, units, quotes and key points are dropped"] = not kept["posts"] and not kept["key_points"]
    for pid, word in (("P-04", "crew"), ("P-06", "month")):
        s3.edit(pid, "nora", text=f"A seamless {word}."); s3.submit(pid, "nora"); s3.request_changes(pid, "sam", "Not us"); s3.edit(pid, "nora", text=f"A planned {word}.")
    g["Wording taken out twice after review is suggested as a rule"] = [r["word"] for r in s3.learned_rules()] == ["seamless"]
    return {"posts": rows, "found_all": all(r["pass"] for r in rows), "fixes_leave_nothing_mechanical": fixed_clean,
            "guardrails": g, "ok": all(r["pass"] for r in rows) and fixed_clean and all(g.values())}
