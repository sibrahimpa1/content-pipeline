"""Builds site/index.html: the studio, seeded with a realistic mid-week state
produced by the same Python workflow the tests run."""
import base64
import hashlib
import json
import re
from pathlib import Path

from . import evals
from .data import BRAND, CAMPAIGN, KEY_POINTS, SOURCE, SOURCE_URL, USERS, WEEK
from .studio import PEAKS, RECORDED, Studio, engagement

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"


def seeded():
    s = Studio()
    s.fix("P-01", "nora"); s.submit("P-01", "nora"); s.approve("P-01", "sam"); s.approve("P-01", "priya")
    s.submit("P-08", "nora"); s.approve("P-08", "sam"); s.schedule("P-08", "sam", 6, 11)
    s.submit("P-04", "nora"); s.approve("P-04", "sam")
    s.fix("P-05", "nora"); s.submit("P-05", "nora")
    return s


def svc_payload():
    """The campaign week run on the service (cadence/service.py demo_run), for the Results and Admin pages."""
    from .platform import logs
    from .service import CHANNEL, USERS as SUSERS, demo_run, fmt, slot_ts
    logs.RECENT.clear()
    svc = demo_run()
    st, days = svc.studio, WEEK["days"]
    slot = lambda d, h: f"{days[d]} {h:02d}:00"  # noqa: E731
    res = {r["post"]: r for r in svc.s.list("result")}
    jobs = sorted(svc.jobs.list(limit=500), key=lambda j: j["id"])
    errs = {}
    for l in logs.RECENT:
        if l.get("msg") == "job failed" and l.get("job") not in errs:
            errs[l["job"]] = l.get("error")
    sent = []
    for r in sorted(svc.s.list("sent"), key=lambda r: (r["due"], r["post"])):
        p = st.posts[r["post"]]
        x = res.get(r["post"], {})
        sent.append({"post": r["post"], "channel": r["channel"], "angle": p["angle"], "due": fmt(r["due"]), "at": fmt(r["at"]), "late": int(r["at"] - r["due"]) // 60,
                     "attempts": r["attempts"], "key": r["key"], "impressions": x.get("impressions"), "rate": x.get("rate"), "forecast": x.get("forecast"),
                     "ratio": x.get("ratio"), "peak": x.get("peak"), "weight": x.get("weight")})
    props = [{"post": pr["post"], "channel": pr["channel"], "from": slot(*pr["from"]), "to": slot(*pr["to"]), "now": pr["now"], "then": pr["then"], "because": pr["because"],
              "at": fmt(pr["at"]), "status": pr["_status"], "by": pr.get("decided_by"), "decided": pr.get("decided_at") and fmt(pr["decided_at"])} for pr in svc.s.list("proposal")]
    rc = [{"word": r["word"], "by": r["by"], "why": r["why"], "at": fmt(r["at"]), "pulled": r["pulled"], "live": r["live"]} for r in svc.s.list("recheck")]
    p8 = st.posts["P-08"]
    held_story = {"post": "P-08", "comment": p8["comments"][0]["text"] if p8["comments"] else "", "text": p8["text"], "version": p8["version"]}
    rep = svc.s.list("report")[0]
    kinds = {}
    for j in jobs:
        k = kinds.setdefault(j["kind"], {"kind": j["kind"], "done": 0, "retried": 0, "skipped": 0})
        k["done"] += j["status"] == "done"
        k["retried"] += j["attempts"] > 1 or j["id"] in errs
        k["skipped"] += bool(j["result"] and "skipped" in j["result"])
    notable = [{"id": j["id"], "kind": j["kind"], "post": j["payload"].get("post"), "attempts": j["attempts"], "status": j["status"], "error": errs[j["id"]],
                "at": fmt(j["created_at"])} for j in jobs if j["id"] in errs]
    audit = [{"at": fmt(e["at"]), "actor": e["actor"], "action": e["action"], "target": e.get("target"), "detail": e.get("detail"), "hash": e["hash"][:10]}
             for e in svc.audit.entries(limit=500)]
    return {"users": SUSERS, "sent": sent, "learned": svc.s.setting("learned"), "proposals": props, "rechecks": rc, "held": held_story,
            "report": {k: rep[k] for k in ("week", "published", "reach", "vs_forecast", "best", "held", "key_points", "unpublished")}, "report_at": fmt(rep["at"]),
            "counts": svc.jobs.counts(), "kinds": list(kinds.values()), "notable": notable, "roles": svc.roles.matrix(), "integrations": svc.integrations(),
            "audit": audit, "verify": svc.audit.verify(), "logs": [{k: v for k, v in l.items() if k != "ts"} for l in list(logs.RECENT)],
            "channels": CHANNEL, "peaks": {c: [[list(d), h, w] for d, h, w in v] for c, v in __import__("cadence.studio", fromlist=["PEAKS"]).PEAKS.items()}}


def engine(st):
    """What web/studio.js needs besides the studio's state."""
    from .data import REVIEWS_PER_DAY
    from .studio import peak_of
    hours = [(a // 24, a % 24) for a in range(len(st.week["days"]) * 24)]
    return {"brand": BRAND, "url": SOURCE_URL, "campaign": CAMPAIGN, "users": USERS, "week": st.week, "reviews": REVIEWS_PER_DAY,
            "engagement": {c: [engagement(c, d, h) for d, h in hours] for c in PEAKS}, "peak": {c: [peak_of(c, d, h) for d, h in hours] for c in PEAKS},
            "suggestions": {k.split(":")[1]: v for k, v in st.recorded.items() if k.startswith("suggest:")}}


def payload():
    s = seeded()
    week = dict(WEEK, blackout={str(k): v for k, v in WEEK["blackout"].items()})
    return {"brand": BRAND, "source": SOURCE, "url": SOURCE_URL, "campaign": CAMPAIGN, "key_points": KEY_POINTS, "users": {k: v for k, v in USERS.items() if v["role"] != "admin"}, "week": week,
            "posts": s.posts, "log": s.log, "suggestions": {k.split(":")[1]: v for k, v in RECORDED.items() if k.startswith("suggest:")},
            "evals": evals.run(), "svc": svc_payload()}


def with_csp(html):
    """Only the scripts built into the page may run: no injected script, no outside request."""
    hashes = " ".join("'sha256-" + base64.b64encode(hashlib.sha256(s.encode()).digest()).decode() + "'" for s in re.findall(r"<script>(.*?)</script>", html, re.S))
    csp = f"default-src 'none'; script-src {hashes}; style-src 'unsafe-inline'; img-src data:; base-uri 'none'; form-action 'none'"
    return html.replace('<meta charset="utf-8">', f'<meta charset="utf-8">\n<meta http-equiv="Content-Security-Policy" content="{csp}">', 1)


def build(out=ROOT / "site" / "index.html"):
    html = (WEB / "index.html").read_text()
    data = json.dumps(payload(), separators=(",", ":"), ensure_ascii=False).replace("<", "\\u003c")
    html = (html.replace("/*CSS*/", (WEB / "style.css").read_text())
                .replace("/*DATA*/", "window.CADENCE = " + data + ";")
                .replace("/*BRAND*/", (WEB / "brand.js").read_text())
                .replace("/*APP*/", (WEB / "ops.js").read_text() + "\n" + (WEB / "app.js").read_text()))
    Path(out).write_text(with_csp(html))
    return str(Path(out).relative_to(ROOT))
