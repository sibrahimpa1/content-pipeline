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
