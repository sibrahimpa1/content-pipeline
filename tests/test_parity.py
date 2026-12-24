"""The live editor checks posts with web/brand.js. It must agree with cadence/brand.py."""
import json
import subprocess
from pathlib import Path

from cadence import brand
from cadence.data import BRAND, CAMPAIGN, SOURCE, SOURCE_URL
from cadence.studio import RECORDED

ROOT = Path(__file__).resolve().parent.parent
EXTRA = [
    {"channel": "x", "text": "FIELDNOTE is a game changer!!! 100% of teams 🚀🚀 #a #b #c https://fieldnote.example/blog/first-week"},
    {"channel": "linkedin", "text": "We always ship 12 updates a week with Field note. Synergy. " + "word " * 300},
    {"channel": "instagram", "text": "No image here 😀😀😀😀😀😀😀 #one", "image": None},
    {"channel": "x", "text": "Thread test. " * 40},
    {"channel": "linkedin", "text": "1,200 teams, 2,500,000 jobs, 1,2345 and ٥٠% #Österreich #büro #新しい #d (https://fieldnote.example/blog/first-week). A game\nchanger, a gamé"},
    {"channel": "x", "text": "新しい技術者は最初の週に一人で仕事ができるようになります。" * 9 + " https://fieldnote.example/blog/first-week?utm_source=linkedin"},
    {"channel": "x", "text": "One. Two!\n\nThree?  " * 20 + "z" * 700},
    {"channel": "instagram", "text": "Nothing", "image": "a.jpg", "alt": "A Revolutionary Dispatchly van, always 31% off. “One two three four five six” Rina Osei"},
    {"channel": "x", "text": "https://fieldnote.example/blog/first-week?utm_source=x then https://fieldnote.example/blog/first-week, https://fieldnote.example/blog/first-week-2"},
    {"channel": "linkedin", "text": "Hire 40% faster, in 9% of the time, with 40 teams and 5,5 days. Even in C++!"},
]


def test_python_and_browser_agree():
    posts = [dict(v) for v in RECORDED.values()] + EXTRA
    script = """
const {make} = require(process.argv[1]);
const i = JSON.parse(require('fs').readFileSync(0, 'utf8'));
const B = make(i.brand, i.source, i.url, i.campaign);
process.stdout.write(JSON.stringify(i.posts.map(p => [B.check(p).map(x => [x.rule, x.severity, x.message, x.span]), B.fixAll(p), B.requires(p), p.channel === 'x' ? B.splitThread(p.text) : null])));
"""
    inp = {"brand": BRAND, "source": SOURCE, "url": SOURCE_URL, "campaign": CAMPAIGN, "posts": posts}
    out = subprocess.run(["node", "-e", script, str(ROOT / "web" / "brand.js")], input=json.dumps(inp), capture_output=True, text=True, check=True)
    js = json.loads(out.stdout)
    for p, got in zip(posts, js):
        want = [[[i["rule"], i["severity"], i["message"], i["span"]] for i in brand.check(p)], brand.fix_all(p), brand.requires(p),
                brand.split_thread(p["text"]) if p["channel"] == "x" else None]
        assert got == want, p["text"][:60]


# ---------------------------------------------------------------- plans, model, claims, the whole studio

def node(script, data):
    out = subprocess.run(["node", "-e", script, str(ROOT / "web")], input=json.dumps(data), capture_output=True, text=True)
    assert out.returncode == 0, out.stderr[-2000:]
    return json.loads(out.stdout)


def test_plans_agree():
    from cadence import planner

    from .test_planning import little
    probs = [little(s) for s in range(60)]
    js = node("""
const P = require(process.argv[1] + '/planner.js'), probs = JSON.parse(require('fs').readFileSync(0, 'utf8'));
process.stdout.write(JSON.stringify(probs.map(p => [P.plan(p), P.plan(p, 5), P.shift(p, ['P-1', 'P-3'], 25, false), P.shift(p, ['P-1', 'P-3'], -3, true)])));
""", probs)
    for p, got in zip(probs, js):
        assert got == [planner.plan(p), planner.plan(p, 5), planner.shift(p, ["P-1", "P-3"], 25), planner.shift(p, ["P-1", "P-3"], -3, True)]


def test_the_model_agrees():
    from cadence import model
    sets = [[], [0.41], [1.1, 0.9, 1.3], [0.01, 5], [1.0] * 12]
    js = node("""
const P = require(process.argv[1] + '/planner.js'), s = JSON.parse(require('fs').readFileSync(0, 'utf8')), post = s.map(P.posterior);
const peaks = s.map((_, i) => [[], 9, 1 - i / 10]);
process.stdout.write(JSON.stringify([post.map(p => [p.n, p.mult, p.lo, p.hi]), post.map(a => post.map(b => P.chanceBetter(.9, a, .8, b))), P.advice(peaks, post)]));
""", sets)
    post = [model.posterior(s) for s in sets]
    peaks = [[[], 9, 1 - i / 10] for i in range(len(sets))]
    assert js == [[[p["n"], p["mult"], p["lo"], p["hi"]] for p in post], [[model.chance_better(.9, a, .8, b) for b in post] for a in post], model.advice(peaks, post)]


def test_claims_and_diffs_agree():
    from cadence import claims, versions
    texts = ["9 days, 19 jobs, 9.5 and 9%, 0.9, then 9.", "“Our new hires are on their own by Friday” and 31% in 25 teams", "25 calls. Jobs 40", "5,5 days #40 1/2 https://a.b/40", "9 https://a.b/9/c #9 1/9 (9)", "1,200 teams 1200",
             "“Our new hires are fully on their own by Friday” Rina Osei"]
    js = node("""
const B = require(process.argv[1] + '/brand.js'), i = JSON.parse(require('fs').readFileSync(0, 'utf8'));
process.stdout.write(JSON.stringify(i.texts.map(t => [B.putNumber(t, '9', '8'), B.used({text: t}, i.claims), B.embargo({text: t}, i.claims), B.diff(i.texts[0], t)])));
""", {"texts": texts, "claims": BRAND["claims"]})
    for t, got in zip(texts, js):
        e = claims.embargo({"text": t}, BRAND["claims"])
        assert got == [claims.put_number(t, "9", "8"), claims.used({"text": t}, BRAND["claims"]), {"slot": e[0], "why": e[1]} if e else None, versions.diff(texts[0], t)]


STEPS = [
    ("nora", "submit", "P-02"), ("nora", "fix", "P-01"), ("nora", "submit", "P-01"), ("nora", "approve", "P-01"), ("sam", "approve", "P-01"), ("priya", "approve", "P-01"),
    ("nora", "submit", "P-04"), ("sam", "approve", "P-04"), ("sam", "hold_slot", "P-04", 1, 9), ("sam", "schedule", "P-01", 1, 10), ("priya", "schedule", "P-01", 1, 14),
    ("sam", "schedule", "P-01", 1, 14), ("priya", "approve", "P-04"), ("nora", "submit", "P-08"), ("sam", "approve", "P-08"), ("nora", "fix", "P-05"), ("nora", "submit", "P-05"), ("sam", "approve", "P-05"),
    ("nora", "suggest", "K4"), ("nora", "suggest", "K4"), ("nora", "submit", "P-09"),
    ("PLAN", "sam", "plan", {}), ("PLAN", "sam", "plan", {"rearrange": True, "in_review": True, "rules": {"max_per_day": 1}}),
    ("PLAN", "sam", "shift", {"posts": ["P-01", "P-04", "P-08"], "hours": 24}), ("PLAN", "sam", "shift", {"posts": ["P-01", "P-04", "P-08"], "hours": -20, "snap": True}),
    ("nora", "create", "x", " Callbacks ", "31% fewer callbacks. https://fieldnote.example/blog/first-week?utm_source=x"), ("sam", "create", "x", "a", "b"),
    ("sam", "set_priority", "P-08", True), ("sam", "pause", ["x"], "Outage"), ("priya", "pause", ["x"], "Again"),
    ("NOW", 40.5), ("PLAN", "sam", "resume", {"start": 48}), ("nora", "resume", "H1"), ("omar", "resume", "H1"),
    ("priya", "correct_claim", "C5", "27", "Recount"), ("priya", "correct_claim", "C5", "27%", "Recount"), ("nora", "fix", "P-10"), ("nora", "fix", "P-01", "corrected"),
    ("nora", "restore", "P-01", 1), ("nora", "restore", "P-01", 77), ("priya", "withdraw_claim", "C6", "Left the company"), ("sam", "request_changes", "P-09", " "),
    ("sam", "request_changes", "P-09", "Shorter"), ("nora", "reopen", "P-08"), ("nora", "close_fix", "F9", "edited"), ("sam", "unschedule", "P-05"), ("omar", "schedule", "P-05", 4, 9),
    ("nora", "submit", "P-05"), ("sam", "approve", "P-05", 99), ("LIVE", "P-01"), ("LIVE", "P-02"), ("sam", "correct_claim", "C2", "1,200", "The full sample"), ("sam", "correct_claim", "C2", "45", "Recount"),
    ("nora", "close_fix", "F1", "edited"), ("sam", "correct_claim", "C2", "40", "It was right"), ("sam", "correct_claim", "C2", "41", "Again"), ("nora", "close_fix", "F2", "taken down"),
    ("sam", "correct_claim", "C2", "42", "And again"), ("sam", "pause", ["x"], "Outage"), ("sam", "pause", ["x", "linkedin"], "Outage"),
    ("nora", "submit", "P-08"), ("IMPACT", "C4", "30"), ("IMPACT", "C1", "10"), ("IMPACT", "C4", "x"), ("sam", "correct_claim", "C1", "10", "Recount", True), ("sam", "correct_claim", "C4", "1,250", "Recount", True),
]


def test_the_studio_agrees_step_by_step():
    from cadence.sitebuild import engine
    from cadence.studio import Denied, Studio
    camel = {"hold_slot": "holdSlot", "set_priority": "setPriority", "correct_claim": "correctClaim", "withdraw_claim": "withdrawClaim", "request_changes": "requestChanges", "close_fix": "closeFix"}
    first = ("create", "pause", "resume")
    s, want, clock = Studio(), [], [None]
    data = dict(engine(s), state=s.state())
    for st in STEPS:
        res = None
        if st[0] == "NOW":
            clock[0] = st[1]
            s.now = lambda: (int(clock[0] // 24), clock[0] % 24)
        elif st[0] == "LIVE":
            s.posts[st[1]]["status"] = "published"
        else:
            try:
                if st[0] == "IMPACT":
                    res = s.impact(*st[1:])
                elif st[0] == "PLAN":
                    res = s.make_plan(st[1], st[2], **st[3])
                    try:
                        res = [res, s.apply_plan(st[1], res)]
                    except Denied as e:
                        res = [res, str(e)]
                else:
                    user, op, *args = st
                    out = getattr(s, op)(user, *args) if op in first else getattr(s, op)(args[0], user, *args[1:])
                    res = [i["rule"] for i in out["issues"]] if "issues" in out else out
            except Denied as e:
                res = "denied: " + str(e)
            except KeyError:
                res = "denied"
        want.append(json.loads(json.dumps([res, s.state()])))
    js = node("""
const {Studio, Denied} = require(process.argv[1] + '/studio.js'), i = JSON.parse(require('fs').readFileSync(0, 'utf8')), s = new Studio(i.data), out = [];
for (const st of i.steps) {
  let res = null;
  if (st[0] === 'NOW') s.nowAt = st[1]; else if (st[0] === 'LIVE') s.posts[st[1]].status = 'published';
  else try {
    if (st[0] === 'IMPACT') res = s.impact(st[1], st[2]);
    else if (st[0] === 'PLAN') { res = s.makePlan(st[1], st[2], st[3]); try { res = [res, s.applyPlan(st[1], res)]; } catch (e) { if (!(e instanceof Denied)) throw e; res = [res, e.message]; } }
    else { const [user, op, ...a] = st, f = i.camel[op] || op, r = i.first.includes(op) ? s[f](user, ...a) : s[f](a[0], user, ...a.slice(1)); res = r.issues ? r.issues.map(x => x.rule) : r; }
  } catch (e) { if (!(e instanceof Denied)) throw e; res = e.message.startsWith('no fix') ? 'denied' : 'denied: ' + e.message; }
  out.push([res, s.state()]);
}
process.stdout.write(JSON.stringify(out));
""", {"data": data, "steps": STEPS, "camel": camel, "first": first})
    for st, a, b in zip(STEPS, want, js):
        assert b[0] == a[0], st
        assert b[1] == a[1], st
    assert [(f["was"], f["now"], f["how"]) for f in s.fixes] == [("40", "45", "edited"), ("45", "41", "taken down")]
    assert sum(isinstance(w[0], str) and w[0].startswith("denied") for w in want) > 8 and s.posts["P-08"]["version"] >= 1


def test_exports_agree_and_cannot_run_as_formulas():
    from cadence import exports
    from cadence.studio import Studio
    s = Studio()
    s.posts["P-04"]["slot"], s.posts["P-01"]["hold"], s.posts["P-03"]["slot"] = [1, 9], [0, 8], [6, 11]
    names = {c: v["name"] for c, v in BRAND["channels"].items()}
    rows = [["=1+1", "+x", "-2", "@a", "\t=x"], ['a"b', "a,b", "a\nb", None, 5]]
    js = node("""
const X = require(process.argv[1] + '/exports.js'), i = JSON.parse(require('fs').readFileSync(0, 'utf8'));
process.stdout.write(JSON.stringify([X.ics(i.posts, i.week, i.names), X.csv(i.rows)]));
""", {"posts": list(s.posts.values()), "week": s.week, "names": names, "rows": rows})
    assert js == [exports.ics(s.posts.values(), s.week, names), exports.csv(rows)]
    assert js[1].startswith("'=1+1,'+x,'-2,'@a,'\t=x")
    assert js[0].count("BEGIN:VEVENT") == 3 and "DTSTART;TZID=Europe/Berlin:20261201T090000" in js[0] and "STATUS:TENTATIVE" in js[0]


def test_calendar_files_agree_when_the_clocks_change():
    from cadence import exports
    weeks = [{"start": d, "tz": tz, "days": [""] * 7} for d, tz in (("2026-10-19", "Europe/Berlin"), ("2027-03-22", "Europe/Berlin"), ("2026-11-30", "Asia/Kolkata"), ("2026-10-26", "America/New_York"))]
    posts = [{"id": "P-01", "channel": "x", "angle": "新しい 🚐", "text": "新しい技術者 🚐, " * 40, "slot": [6, 9], "hold": None}]
    js = node("""
const X = require(process.argv[1] + '/exports.js'), i = JSON.parse(require('fs').readFileSync(0, 'utf8'));
process.stdout.write(JSON.stringify(i.weeks.map(w => X.ics(i.posts, w, {x: 'X'}))));
""", {"posts": posts, "weeks": weeks})
    assert js == [exports.ics(posts, w, {"x": "X"}) for w in weeks]
    assert "BEGIN:STANDARD\r\nDTSTART:20261025T030000\r\nTZOFFSETFROM:+0200\r\nTZOFFSETTO:+0100" in js[0] and "BEGIN:DAYLIGHT\r\nDTSTART:20270328T020000" in js[1]


def test_the_demo_clock_sends_what_the_service_sends():
    """web/ui.js plays the rest of the week in the browser. The service, given the same week, must do the same."""
    from cadence.service import slot_ts
    from cadence.midweek import midweek
    from cadence.sitebuild import payload
    from cadence.planner import ab
    js = node("""
const fs = require('fs'), w = process.argv[1];
const el = { innerHTML: '', className: '' };
global.document = { querySelector: () => el, querySelectorAll: () => [] };
global.window = { CADENCE: JSON.parse(fs.readFileSync(0, 'utf8')), CadenceBrand: require(w + '/brand.js'), CadencePlanner: require(w + '/planner.js'),
  CadenceExports: require(w + '/exports.js'), CadenceStudio: require(w + '/studio.js') };
const run = new Function(fs.readFileSync(w + '/ui.js', 'utf8') + '; function render() {} advance(7 * 24 + 12); return [S.sim.sent, S.sim.results, S.sim.evidence, st.learned];');
process.stdout.write(JSON.stringify(run())); process.exit(0);
""", payload())
    svc = midweek()
    at = [slot_ts(1, 13)]
    svc.s.clock = lambda: at[0]
    while at[0] <= slot_ts(6, 11) + 25 * 3600:
        svc.jobs.run_due()
        at[0] += 1800
    order = lambda rows: sorted((ab(r["slot"]), r["post"]) for r in rows)  # noqa: E731
    assert order(js[0]) == order(svc.s.list("sent")) and len(js[0]) == 8
    assert order(js[1]) == order(svc.s.list("result"))
    assert js[2] == svc.s.setting("evidence")
    assert js[3] == svc.studio.learned
