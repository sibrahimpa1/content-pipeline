"""Any article in, checked posts out: cadence/story.py, the learned rules, and their browser ports."""
import random

import pytest

from cadence import brand, story
from cadence.midweek import ARTICLE
from cadence.studio import Denied, Studio

from .test_parity import node

MESSY = {
    "title": "Zašto 12 timova u Šibeniku plaća manje", "url": "https://blog.example/a/zasto-12-timova?utm_source=mail#top", "author": "Ana\tŠarić",
    "text": "# Uvod\r\n\r\nIn 2025 the 12 crews we followed closed 1,840 repairs, up 14% on the year before.\r\n- First, crews that planned routes the evening before drove 22% fewer miles. Dr. Horvat agrees.\n"
            "* **Second**, vans stocked from last week's repairs needed 3 fewer supplier runs.\n\nŽeljka Šimić, head of service at Adria Klima, says: \"We used to guess. Now the van is ready before the crew is, and that is the whole trick!\"\n"
            "3) None of this is magic. Is it hard? It takes 5,5 hours a week.\u2028Finally, dispatch calls dropped from 61 to 38 per week in the busiest office of the group.\x07",
}
QUOTELESS = {"title": "Notes on winter boilers", "url": "http://x.example", "author": "", "text": "Cold snaps arrive early in the mountain villages. " * 3 + "\nBoiler inspections before October prevent emergency visits in January.\nCustomers remember a technician who explains the invoice."}


def add(s, a):
    return s.add_story("nora", a["title"], a["url"], a["text"], a["author"])


def test_an_article_becomes_claims_points_and_clean_drafts():
    s = Studio()
    r = add(s, MESSY)
    assert r["id"] == "S2" and len(r["posts"]) == 4
    st = s.ledger["stories"][0]
    assert st["url"] == "https://blog.example/a/zasto-12-timova" and st["slug"] == "zasto-12-timova"
    assert st["people"] == ["Željka Šimić"] and "crew" in st["units"]
    values = {c["value"] for c in s.ledger["claims"] if c.get("story") == "S2"}
    assert {"12", "1840", "14%", "22%", "5.5", "61", "38"} <= values
    for pid in r["posts"]:
        v = s.view(pid)
        assert not v["blocked"] and not [i for i in v["issues"] if i["fix"]] and v["covers"], v["issues"]
        assert "utm_campaign=zasto-12-timova" in v["text"]
        assert v["drafted_by"] == "article"
    covered = {k for pid in r["posts"] for k in s.view(pid)["covers"]}
    assert len(covered) >= 4


def test_articles_do_not_share_claims():
    s = Studio()
    add(s, ARTICLE)
    a = s.create("nora", "x", "Wrong article", "31% fewer callbacks. https://fieldnote.example/blog/first-week", sid="S2")
    assert "claim" in {i["rule"] for i in a["issues"]}
    b = s.create("nora", "x", "Right article", "31% fewer callbacks.")
    assert "claim" not in {i["rule"] for i in b["issues"]}
    with pytest.raises(Denied, match="no article S9"):
        s.create("nora", "x", "None", "Text", sid="S9")


def test_correcting_a_claim_touches_only_its_article():
    s = Studio()
    add(s, dict(MESSY, text=MESSY["text"] + "\nCrews with 31% more stock finished earlier than the rest of the group."))
    first, c = dict(s.ledger["source"]), next(c for c in s.ledger["claims"] if c.get("story") == "S2" and c["value"] == "31%")
    s.correct_claim(c["id"], "sam", "33%", "Recount")
    assert s.ledger["source"] == first and any("33%" in p for p in s.ledger["stories"][0]["source"]["paragraphs"])
    assert all("33%" not in k["text"] for k in s.ledger["key_points"] if not k.get("story"))
    assert "corrected" not in {i["rule"] for i in s.view("P-01")["issues"]}


def test_a_new_quote_needs_legal_and_an_uncovered_point_can_be_drafted():
    s = Studio()
    r = add(s, ARTICLE)
    quote = next(p for p in r["posts"] if "words" in s.posts[p]["angle"])
    assert s.view(quote)["requires"] == ["brand", "legal"]
    for p in r["posts"]:
        del s.posts[p]
    k = next(k for k in s.ledger["key_points"] if k.get("story") and k.get("sentence"))
    v = s.suggest(k["id"])
    assert v["story"] == "S2" and k["id"] in v["covers"] and not v["blocked"]


@pytest.mark.parametrize("change,why", [({"title": "Hi"}, "title"), ({"url": "javascript:alert(1)"}, "web address"), ({"url": "https://a.example/<b>"}, "web address"),
                                        ({"text": "Too short."}, "too short"), ({"text": "x" * 40001}, "over 40,000"), ({"text": "line\n" * 300}, "paragraphs"),
                                        ({"url": "https://fieldnote.example/blog/first-week/?a=1"}, "already here")])
def test_bad_articles_are_refused_and_leave_nothing(change, why):
    s = Studio()
    before = s.state()
    with pytest.raises(Denied, match=why):
        add(s, dict(ARTICLE, **change))
    assert s.state() == before
    with pytest.raises(Denied, match="only the writer"):
        s.add_story("sam", "A title", "https://a.example/b", ARTICLE["text"])


def test_state_saved_before_articles_existed_still_loads():
    s = Studio()
    old = s.state()
    del old["ledger"]["stories"], old["passed"]
    s = Studio()
    s.load(old)
    assert add(s, ARTICLE)["id"] == "S2"


# ---------------------------------------------------------------- learned rules

def reviewed(s, pid, before, after, note="Too salesy"):
    s.edit(pid, "nora", text=before); s.submit(pid, "nora"); s.request_changes(pid, "sam", note); s.edit(pid, "nora", text=after)


def test_wording_removed_twice_after_review_becomes_a_suggested_rule():
    s = Studio()
    reviewed(s, "P-04", "A seamless rollout for every new hire this month.", "A planned start for every new hire this month.")
    assert s.learned_rules() == []
    reviewed(s, "P-06", "Our seamless rollout helps dispatch too.", "Our plan helps dispatch too.")
    s.edit("P-07", "nora", text="Another seamless rollout.")
    got = s.learned_rules()
    assert [r["word"] for r in got] == ["seamless rollout"] and got[0]["posts"] == ["P-04", "P-06"]
    assert got[0]["hits"] == [{"id": "P-07", "status": "draft"}]
    with pytest.raises(Denied):
        s.pass_rule("nora", "seamless rollout")
    s.pass_rule("sam", "seamless rollout")
    assert "seamless rollout" not in [r["word"] for r in s.learned_rules()]


def test_words_the_article_or_an_approved_post_uses_are_never_suggested():
    s = Studio()
    for pid in ("P-04", "P-06"):
        reviewed(s, pid, "A seamless ride-along for technicians.", "Something planned instead.")
    s.edit("P-08", "nora", text="Seamless and planned."); s.submit("P-08", "nora"); s.approve("P-08", "sam")
    assert not [r for r in s.learned_rules() if "ride-along" == r["word"] or "seamless" == r["word"] or "technicians" == r["word"]]


# ---------------------------------------------------------------- the browser agrees

WORDS = "The Crew crews 12 31% 1,200 4.5 days, First, Second, says Ana Horvat “We plan the whole week ahead of time” . . ! ? planned routes repairs across less Šibenik é 中 it's re-check — #tag https://a.b/9 9/10 \n \n none It This ( ) \u00a0 \t".split(" ")


LINES = [x for a in (ARTICLE, MESSY, QUOTELESS) for p in a["text"].split("\n") for x in ([p] if '"' in p else p.split(". ")) if x]


def test_the_browser_reads_articles_the_same_way():
    rnd, arts = random.Random(4), [ARTICLE, MESSY, QUOTELESS]
    for i in range(250):
        arts.append({"title": " ".join(rnd.choices(WORDS, k=6)) + " title", "url": f"https://a.example/{i}/Some_Slug{i}", "author": "", "text": "".join(rnd.choice(LINES) + rnd.choice((" ", "\n", "\n\n")) if rnd.random() < .6 else " ".join(rnd.choices(WORDS, k=9)) + rnd.choice((" ", ". ", "\n")) for _ in range(rnd.randint(8, 24)))})
    from cadence.sitebuild import engine
    s = Studio()
    js = node("""
const S = require(process.argv[1] + '/studio.js'), T = require(process.argv[1] + '/story.js'), i = JSON.parse(require('fs').readFileSync(0, 'utf8'));
process.stdout.write(JSON.stringify(i.arts.map(a => {
  const s = new S.Studio(JSON.parse(JSON.stringify(i.data)));
  let r; try { r = s.addStory('nora', a.title, a.url, a.text, a.author); } catch (e) { r = e.message; }
  return [r, s.state(), T.phrases(a.text), s.ids().map(p => s.view(p).issues.map(x => [x.rule, x.message]))];
})));
""", {"arts": arts, "data": dict(engine(s), state=s.state())})
    made = 0
    for a, got in zip(arts, js):
        s = Studio()
        try:
            r = add(s, a)
            made += len(r["posts"])
        except Denied as e:
            r = str(e)
        assert got[0] == r, a
        assert got[1] == s.state(), a
        assert got[2] == story.phrases(a["text"]), a
        assert got[3] == [[[i["rule"], i["message"]] for i in s.view(p)["issues"]] for p in sorted(s.posts)], a
        assert all(not any(i["severity"] == "block" for i in brand.check(p, s.kit(p))) for p in s.posts.values() if p.get("story"))
    assert made > 200


def test_the_browser_learns_the_same_rules():
    from cadence.sitebuild import engine
    s = Studio()
    data = dict(engine(s), state=s.state())
    texts = [("P-04", "An effortless, truly seamless start.\nNo stress", "A planned start."), ("P-06", "The effortless van. Truly seamless!", "The van."), ("P-07", "Truly it's effortless", "It works")]
    js = node("""
const S = require(process.argv[1] + '/studio.js'), i = JSON.parse(require('fs').readFileSync(0, 'utf8')), s = new S.Studio(i.data), out = [];
for (const [p, a, b] of i.texts) { s.edit(p, 'nora', a); s.submit(p, 'nora'); s.requestChanges(p, 'sam', 'x'); s.edit(p, 'nora', b); out.push(s.learnedRules()); }
s.passRule('sam', s.learnedRules()[0].word); out.push(s.learnedRules());
process.stdout.write(JSON.stringify(out));
""", {"data": data, "texts": texts})
    want = []
    for p, a, b in texts:
        reviewed(s, p, a, b)
        want.append(s.learned_rules())
    s.pass_rule("sam", s.learned_rules()[0]["word"])
    want.append(s.learned_rules())
    assert js == want and want[1]
