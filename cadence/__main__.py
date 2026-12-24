"""python -m cadence demo | eval | site | token <user>"""
import json
import sys

from . import evals
from .data import WEEK
from .studio import Studio


def demo():
    s = Studio()
    print("Claude drafted these posts from the article:\n")
    for pid in s.posts:
        v = s.view(pid)
        flags = ", ".join(f"{i['severity']}: {i['rule']}" for i in v["issues"]) or "clean"
        print(f"  {pid} {v['channel']:<9} score {v['score']:>3}  needs {'+'.join(v['requires']):<12} {flags}")
    print("\nNora applies the one-click fixes and submits what can go:")
    s.fix("P-01", "nora"); s.fix("P-05", "nora")
    s.edit("P-03", "nora", alt="A senior technician and a new hire loading tools into a van"); s.fix("P-03", "nora")
    for pid in ("P-01", "P-03", "P-04", "P-05", "P-08"):
        s.submit(pid, "nora")
    for pid in ("P-01", "P-03", "P-04", "P-05", "P-08"):
        s.approve(pid, "sam")
    s.approve("P-01", "priya"); s.approve("P-04", "priya")
    print("  approved:", [p for p in s.posts if s.posts[p]["status"] == "approved"])
    v = s.suggest("K4")
    print(f"  Claude drafted {v['id']} for the uncovered point K4 (day-five buddy check-in)")
    for pid, slot in s.auto_schedule("sam"):
        print(f"  scheduled {pid} on {WEEK['days'][slot['day']]} at {slot['hour']}:00 (engagement {slot['engagement']})")
    s.failures["P-01"] = 1
    print("  published:", s.publish_due(6, 23))
    r = evals.run()
    print(f"\nEvals: planted violations {'all found' if r['found_all'] else 'MISSED'}; guardrails held: {sum(r['guardrails'].values())}/{len(r['guardrails'])}")
    return 0 if r["ok"] else 1


def main(argv):
    cmd = argv[0] if argv else "demo"
    if cmd == "demo":
        return demo()
    if cmd == "eval":
        r = evals.run()
        print(json.dumps(r, indent=1))
        return 0 if r["ok"] else 1
    if cmd == "site":
        from . import sitebuild
        print("wrote", sitebuild.build())
        return 0
    if cmd == "token" and len(argv) == 2:
        from .platform.auth import Tokens
        token, digest = Tokens.make()
        print(f"token (give it to {argv[1]}, it isn't stored):  {token}\nCADENCE_TOKENS entry:  {argv[1]}:{digest}")
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
