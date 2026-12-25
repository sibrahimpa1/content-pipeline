"""The demo workspace: Fieldnote's campaign week, run on the real service with a fake clock and
stopped on Tuesday at 13:20. What is on the page is what the service left behind."""
from .brand import utm
from .platform.adapters import Mock
from .platform.store import Store
from .service import CHANNEL, ENV, ChannelError, Service, slot_ts
from .studio import Studio

NOW = (1, 13, 20)  # Tuesday 13:20

# Earlier results as (channel, audience peak, engagement against forecast): what the model starts from.
HISTORY = [("linkedin", 0, r) for r in (1.12, .94, 1.21, 1.05, 1.18, .97)] + [("linkedin", 1, r) for r in (.88, 1.02, .93, .81)] + [("linkedin", 2, .71)] + \
          [("instagram", 0, r) for r in (.95, 1.04)] + [("instagram", 1, r) for r in (1.1, .98, 1.24, 1.06)] + [("instagram", 2, 1.35)] + \
          [("x", 0, r) for r in (1.08, 1.15, .92, 1.1)] + [("x", 1, r) for r in (.93, .71)] + [("x", 2, .97)]

WRITTEN = [  # (channel, title, text, image, alt)
    ("x", "Job library in one line", "The 25 most common jobs, written up before day one. That is most of what a calmer first week takes. " + utm("x"), None, None),
    ("linkedin", "Ride-along, step by step",
     "Put the ride-along in the calendar before the new hire starts.\n\nDay two works best. Pick real jobs, pair them with a senior technician, and tell the customer in advance so nobody is surprised by a second van.\n\n"
     "The full write-up: " + utm("linkedin") + "\n\n#FieldService", None, None),
    ("x", "Customer voice", "“Our new hires are on their own by Friday, and our customers notice.” Rina Osei, operations lead at Northbank Heating. " + utm("x"), None, None),
    ("x", "Callbacks", "Teams that planned a technician's first week saw 31% fewer callbacks in the first month. " + utm("x"), None, None),
    ("instagram", "The library in the van", "The 25 most common jobs, on a tablet, in the van, before the first call-out. Link in bio.\n\n#FieldService #Technicians #Training",
     "job-library.jpg", "A technician reading a job card on a tablet in the back of a van"),
    ("linkedin", "Fewer calls to dispatch",
     "Most first-week calls to dispatch ask the same question: how is this job done here?\n\nTeams that wrote up their 25 most common jobs before day one got fewer of those calls. Start with the ones your senior people explain every month.\n\n"
     + utm("linkedin") + "\n\n#FieldService #Operations", None, None),
    ("x", "Question for owners", "Owners: how long until a new technician runs a job alone? The 40 teams we studied went from 9 days to 5.5. " + utm("x"), None, None),
    ("instagram", "First Friday", "By the first Friday, new technicians in our study were running jobs on their own. That is what an effortless Friday looks like. Link in bio.\n\n#FieldService #Onboarding #Trades",
     "first-friday.jpg", "A new technician closing a job at a customer's door"),
]

# The second article of the week. The company's CMS sends it on Tuesday morning.
ARTICLE = {
    "title": "How dispatchers win back an hour a day",
    "url": "https://fieldnote.example/blog/dispatch-hour",
    "author": "Nora Lind",
    "text": """Dispatchers at the 18 companies we followed spent 74 minutes a day answering the same three questions. After a month of small changes it was 22 minutes.

The questions never change: where is the technician, what does this job need, and when will they arrive.

First, put arrival windows in the confirmation text. Customers who got a 2 hour window called 46% less often on the day of the visit.

Second, let technicians mark a job as started from the van. One tap replaced most of the calls between dispatch and the road.

Third, keep a parts list on every job card. Return visits for a missing part fell from 13 to 6 per month at the largest company in the group.

"The phone still rings, but now it rings for things that need a person. My team goes home on time," says Tomas Keller, dispatch manager at Alder Plumbing.

None of the companies hired anyone new to make this work.""",
}

REWORDED = [("P-10", "Put an effortless ride-along in the calendar", "Put the ride-along in the calendar"), ("P-13", "An effortless van day: the 25 most common jobs", "The 25 most common jobs")]

# What each channel's insights return a day after a post goes out: (impressions, engagements).
ACTUAL = {"P-01": (8410, 432), "P-04": (7020, 351), "P-05": (3120, 25), "P-08": (6110, 402), "P-09": (2960, 61), "P-10": (5930, 262), "P-12": (3340, 66), "P-13": (5720, 331)}


def midweek():
    clock = [float(slot_ts(-3, 10))]  # the Friday before
    ads = {k: Mock(k, {"insights": lambda post, **kw: dict(zip(("impressions", "engagements"), ACTUAL[post])), "lookup": {"found": False}}
                   if k in CHANNEL.values() else None) for k in ENV}
    svc = Service(Studio(), Store(clock=lambda: clock[0]), ads, HISTORY)

    def until(day, hour, minute=0):
        target = slot_ts(day, hour) + minute * 60
        while clock[0] < target:
            svc.jobs.run_due()
            clock[0] += 60
        svc.jobs.run_due()

    def approved(pid):
        svc.act("nora", "submit", pid)
        clock[0] += 420
        for user in ("sam", "priya"):
            if svc.studio.posts[pid]["status"] == "in_review":
                svc.act(user, "approve", pid)
                clock[0] += 300
    for w in WRITTEN:
        svc.act("nora", "create", *w)
        clock[0] += 900
    svc.act("nora", "fix", "P-01"); svc.act("nora", "fix", "P-05")
    for pid, before, after in REWORDED:  # Sam sends the same word back twice, so the brand kit suggests a rule
        final = svc.studio.posts[pid]["text"]
        svc.act("nora", "edit", pid, text=final.replace(after, before)); svc.act("nora", "submit", pid)
        clock[0] += 600
        svc.act("sam", "request_changes", pid, "“Effortless” isn't us. Say what happens instead.")
        svc.act("nora", "edit", pid, text=final)
        clock[0] += 300
    for pid in ("P-01", "P-04", "P-05", "P-08", "P-09", "P-10", "P-12", "P-13"):
        approved(pid)
    for pid, day, hour in (("P-04", 0, 9), ("P-05", 0, 12), ("P-01", 1, 9), ("P-10", 2, 9), ("P-09", 2, 12), ("P-12", 4, 12), ("P-13", 5, 11), ("P-08", 6, 11)):
        svc.act("sam", "schedule", pid, day, hour)
    svc.queue_week("sam")
    ads["X"].fail_next(1, ChannelError(429, "Too Many Requests, retry after 60s"))
    until(1, 10)
    svc.add_article(None, ARTICLE["title"], ARTICLE["url"], ARTICLE["text"], ARTICLE["author"], via="cms")
    until(1, 10, 5)
    approved("P-14"); approved("P-15")
    svc.act("nora", "submit", "P-11"); svc.act("sam", "approve", "P-11")
    svc.act("nora", "submit", "P-16")
    until(NOW[0], NOW[1], NOW[2])
    return svc
