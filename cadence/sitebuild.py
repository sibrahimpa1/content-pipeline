"""Builds site/index.html: the studio, seeded with a realistic mid-week state
produced by the same Python workflow the tests run."""
import json
from pathlib import Path

from . import evals
from .data import BRAND, CAMPAIGN, KEY_POINTS, SOURCE, SOURCE_URL, USERS, WEEK
from .studio import RECORDED, Studio

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"


def seeded():
    s = Studio()
    s.fix("P-01", "nora"); s.submit("P-01", "nora"); s.approve("P-01", "sam"); s.approve("P-01", "priya")
    s.submit("P-08", "nora"); s.approve("P-08", "sam"); s.schedule("P-08", "sam", 6, 11)
    s.submit("P-04", "nora"); s.approve("P-04", "sam")
    s.fix("P-05", "nora"); s.submit("P-05", "nora")
    return s


def payload():
    s = seeded()
    week = dict(WEEK, blackout={str(k): v for k, v in WEEK["blackout"].items()})
    return {"brand": BRAND, "source": SOURCE, "url": SOURCE_URL, "campaign": CAMPAIGN, "key_points": KEY_POINTS, "users": USERS, "week": week,
            "posts": s.posts, "log": s.log, "suggestions": {k.split(":")[1]: v for k, v in RECORDED.items() if k.startswith("suggest:")},
            "evals": evals.run()}


def build(out=ROOT / "site" / "index.html"):
    html = (WEB / "index.html").read_text()
    data = json.dumps(payload(), separators=(",", ":"), ensure_ascii=False).replace("</", "<\\/")
    html = (html.replace("/*CSS*/", (WEB / "style.css").read_text())
                .replace("/*DATA*/", "window.CADENCE = " + data + ";")
                .replace("/*BRAND*/", (WEB / "brand.js").read_text())
                .replace("/*APP*/", (WEB / "app.js").read_text()))
    Path(out).write_text(html)
    return str(Path(out).relative_to(ROOT))
