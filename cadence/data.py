"""Synthetic workspace: Fieldnote (a made-up field-service scheduling product),
one source article, its key points, the brand kit, the team and a week to fill."""
from . import claims

COMPANY = "Fieldnote"
CAMPAIGN = "first-week"
SOURCE_URL = "https://fieldnote.example/blog/first-week"

SOURCE = {
    "title": "What 40 field service teams taught us about a technician's first week",
    "author": "Nora Lind",
    "url": SOURCE_URL,
    "paragraphs": [
        "New technicians used to need 9 days before they could run a job on their own. Across the 40 teams we studied this year, the median dropped to 5.5 days.",
        "Three habits made the difference. None of them needed new software, but all of them needed a plan.",
        "First, a scheduled ride-along on day two. The new hire shadows a senior technician on real jobs, with the customer told in advance.",
        "Second, a pre-loaded job library. Teams that started new hires with the 25 most common jobs already written up spent less time on the phone with dispatch.",
        "Third, a buddy check-in on day five. A short, planned conversation with a peer catches the questions people are too shy to ask a manager.",
        "Teams that did all three saw 31% fewer callbacks in a new technician's first month.",
        "\"We stopped throwing people in at the deep end. Our new hires are on their own by Friday, and our customers notice,\" says Rina Osei, operations lead at Northbank Heating.",
        "The Job Library in Fieldnote now ships with those 25 jobs as templates you can edit.",
    ],
}

KEY_POINTS = [
    {"id": "K1", "text": "Onboarding fell from 9 to 5.5 days across 40 teams", "anchors": ["5.5 days", "9 days"]},
    {"id": "K2", "text": "A scheduled ride-along on day two", "anchors": ["ride-along"]},
    {"id": "K3", "text": "A pre-loaded library of the 25 most common jobs", "anchors": ["job library", "25"]},
    {"id": "K4", "text": "A buddy check-in on day five", "anchors": ["buddy"]},
    {"id": "K5", "text": "31% fewer callbacks when teams did all three", "anchors": ["31%"]},
    {"id": "K6", "text": "Customer story: Northbank Heating", "anchors": ["Rina Osei", "Northbank"]},
]

BRAND = {
    "product": "Fieldnote",
    "banned": ["game-changer", "game changer", "revolutionary", "synergy", "disrupt", "unlock", "10x"],
    "absolute": ["guaranteed", "guarantee", "always", "never fails", "100%"],
    "competitors": ["Dispatchly", "CrewMate"],
    "quoted_people": ["Rina Osei"],
    "channels": {
        "linkedin": {"name": "LinkedIn", "hard": 3000, "soft": 1300, "hashtags": 3, "emoji": 2, "image": False},
        "instagram": {"name": "Instagram", "hard": 2200, "soft": 1200, "hashtags": 8, "emoji": 6, "image": True},
        "x": {"name": "X", "hard": 280, "soft": 280, "hashtags": 2, "emoji": 1, "image": False, "thread": True},
    },
    "max_exclamations": 1,
}

# What the team decided about claims in the article. Everything else in the ledger is read from the text.
CLAIM_TERMS = {
    "31%": {"embargo": [1, 9], "why": "the study is published then"},
    "Rina Osei": {"speaker": True, "channels": ["linkedin", "x"]},
}
BRAND["claims"] = claims.build(SOURCE, CLAIM_TERMS)

USERS = {
    "nora": {"name": "Nora Lind", "role": "writer", "title": "Content marketer"},
    "sam": {"name": "Sam Okafor", "role": "brand", "title": "Brand lead"},
    "priya": {"name": "Priya Raman", "role": "legal", "title": "Legal counsel"},
    "omar": {"name": "Omar Haddad", "role": "admin", "title": "Marketing operations"},
}

WEEK = {
    "start": "2026-11-30", "tz": "Europe/Berlin",
    "days": ["Mon 30 Nov", "Tue 1 Dec", "Wed 2 Dec", "Thu 3 Dec", "Fri 4 Dec", "Sat 5 Dec", "Sun 6 Dec"],
    "blackout": {3: "Company offsite: nothing goes out"},
    "window": [8, 19],          # local hours posts may go out
    "min_gap_hours": 4,         # per channel
    "max_per_day": 2,           # per channel
}

REVIEWS_PER_DAY = {"brand": 4, "legal": 2}  # what each reviewer gets through, for planning ahead of approvals
