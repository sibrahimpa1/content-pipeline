"""Builds site/index.html: one self-contained page, seeded with the campaign week as the service
left it on Tuesday (midweek.py)."""
import base64
import hashlib
import json
import re
from pathlib import Path

from . import evals
from .data import BRAND, CAMPAIGN, SOURCE_URL, USERS
from .studio import PEAKS, engagement

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"


def engine(st):
    """What web/studio.js needs besides the studio's state."""
    from .data import REVIEWS_PER_DAY
    from .studio import peak_of
    hours = [(a // 24, a % 24) for a in range(len(st.week["days"]) * 24)]
    return {"brand": BRAND, "url": SOURCE_URL, "campaign": CAMPAIGN, "users": USERS, "week": st.week, "reviews": REVIEWS_PER_DAY,
            "engagement": {c: [engagement(c, d, h) for d, h in hours] for c in PEAKS}, "peak": {c: [peak_of(c, d, h) for d, h in hours] for c in PEAKS},
            "suggestions": {k.split(":")[1]: v for k, v in st.recorded.items() if k.startswith("suggest:")}}


def payload():
    from .midweek import ACTUAL, NOW, midweek
    from .platform import logs
    from .service import BASE_RATE
    logs.setup()
    svc = midweek()
    st = svc.studio
    keep = lambda r: {k: v for k, v in r.items() if not k.startswith("_")}  # noqa: E731
    return dict(engine(st), state=st.state(), now=NOW[0] * 24 + NOW[1] + NOW[2] / 60, actual=ACTUAL, base_rate=BASE_RATE,
                peaks={c: [[list(d), h, w] for d, h, w in v] for c, v in PEAKS.items()}, evidence=svc.s.setting("evidence"),
                sent=[dict(keep(r), at=hours(r["at"]), due=hours(r["due"])) for r in svc.s.list("sent")], results=[dict(keep(r), at=hours(r["at"])) for r in svc.s.list("result")],
                proposals=[dict(keep(r), at=hours(r["at"]), status=r["_status"]) for r in svc.s.list("proposal")],
                outbox=[dict(o, at=hours(o["at"])) for o in st.outbox], threshold=svc.s.setting("move_threshold"), late=svc.s.setting("max_late_hours"),
                roles=svc.roles.matrix(), people=svc.roles.users, integrations=svc.integrations(), verify=svc.audit.verify(), evals=evals.run())


def hours(ts):
    from .service import T0
    return round((ts - T0) / 3600, 4)


def with_csp(html):
    """Only the scripts built into the page may run: no injected script, no outside request."""
    hashes = " ".join("'sha256-" + base64.b64encode(hashlib.sha256(s.encode()).digest()).decode() + "'" for s in re.findall(r"<script>(.*?)</script>", html, re.S))
    csp = f"default-src 'none'; script-src {hashes}; style-src 'unsafe-inline'; img-src data:; font-src data:; base-uri 'none'; form-action 'none'"
    return html.replace('<meta charset="utf-8">', f'<meta charset="utf-8">\n<meta http-equiv="Content-Security-Policy" content="{csp}">', 1)


SCRIPTS = ("brand.js", "story.js", "planner.js", "studio.js", "exports.js")   # ports of the Python rules, tested against it
PAGE = ("icons.js", "art.js", "ui.js", "calendar.js", "board.js", "pages.js", "main.js")   # the interface, one closure


def build(out=ROOT / "site" / "index.html"):
    html = (WEB / "index.html").read_text()
    src = "".join((WEB / f).read_text() for f in SCRIPTS + PAGE)
    data = payload()
    data["build"] = hashlib.sha256((src + json.dumps(data["state"], sort_keys=True)).encode()).hexdigest()[:12]
    data = json.dumps(data, separators=(",", ":"), ensure_ascii=False).replace("<", "\\u003c")
    font = base64.b64encode((WEB / "fonts" / "figtree.woff2").read_bytes()).decode()
    app = "(function () {\n\"use strict\";\n" + "\n".join((WEB / f).read_text() for f in PAGE) + "\n})();"
    html = (html.replace("/*CSS*/", (WEB / "style.css").read_text().replace("/*FONT*/", "data:font/woff2;base64," + font))
                .replace("/*DATA*/", "window.CADENCE = " + data + ";")
                .replace("/*RULES*/", "\n".join((WEB / f).read_text() for f in SCRIPTS))
                .replace("/*APP*/", app))
    Path(out).write_text(with_csp(html))
    return str(Path(out).relative_to(ROOT))
