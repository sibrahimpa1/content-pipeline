"""The claim ledger: every number and quote in the source article, with what may be done with it.

Built from the article by code. A claim can be corrected (the old value then blocks every post that
still uses it, with a one-click fix), withdrawn, held until an embargo lifts, or limited to the
channels a quoted person agreed to. Pure functions on plain data; web/brand.js ports the reading side."""
import copy
import re

NUM = re.compile(r"\d{1,3}(?:,\d{3})+(?!\d)(?:\.\d+)?%?|\d+(?:[.,]\d+)?%?")  # 1,200 is a thousand and 5,5 a decimal
SKIP = re.compile(r"https?://\S+|#\w+|\b\d+/\d+\b")   # links, hashtags and thread counters
QUOTE = re.compile("[“\"]([^”\"]{12,})[”\"]")
UNITS = ("day", "team", "job", "callback")            # what the article counts


def norm(s):
    s = re.sub(r"\s+", " ", s.replace("’", "'").replace("‘", "'")).strip().lower()
    return s.rstrip(".,!?;: ")


def canon(n):
    """One spelling per number: 1,200 is 1200 and 5,5 is 5.5."""
    return n.replace(",", "") if re.match(r"\d{1,3}(?:,\d{3})+(?!\d)", n) else n.replace(",", ".")


def unit_after(text, end, units=UNITS):
    """The first thing the article counts within five words after a number, in the same sentence."""
    rest = re.split(r"[.!?;:\n]|\d", text[end:end + 80])[0]
    for w in re.findall(r"[a-z]+", rest.lower())[:5]:
        if w in units or w.rstrip("s") in units:
            return w if w in units else w.rstrip("s")
    return None


def numbers(text, units=None):
    """[(value, start, end, unit)] for every number that makes a claim."""
    skip = [m.span() for m in SKIP.finditer(text)]
    return [(canon(m.group(0)), m.start(), m.end(), unit_after(text, m.end(), UNITS if units is None else units))
            for m in NUM.finditer(text) if not any(a <= m.start() < b for a, b in skip)]


def quotes(text):
    return [(m.group(1), m.start(1), m.end(1)) for m in QUOTE.finditer(text) if len(m.group(1).split()) >= 4]


def sentence_at(text, i):
    at = 0
    for s in re.split(r"(?<=[.!?])\s+", text):
        k = text.index(s, at)
        at = k + len(s)
        if k <= i < at:
            return s
    return text


def of(x):
    """The article a post, claim or key point belongs to. Records from before there were several belong to the first."""
    return x.get("story") or "S1"


def build(source, terms=None, units=None, start=0, story=None):
    """terms: {value or speaker: {embargo, embargo_why, channels, speaker}} set by the team.
    start: how many claims the ledger already has; story: the article these belong to, for all but the first."""
    terms, out = terms or {}, []

    def claim(kind, value, where, sentence):
        c = next((c for c in out if c["kind"] == kind and c["value"] == value), None)
        if c is None:
            t = terms.get(value, {})
            c = {"id": f"C{start + len(out) + 1}", "kind": kind, "value": value, "units": [], "where": [], "sentence": sentence, "status": "current", "was": [],
                 "speaker": None, "channels": None, "embargo": t.get("embargo"), "embargo_why": t.get("why")}
            if story:
                c["story"] = story
            out.append(c)
        if where not in c["where"]:
            c["where"].append(where)
        return c

    for i, p in enumerate(source["paragraphs"] + [source["title"]]):
        where = i if i < len(source["paragraphs"]) else "title"
        for n, a, _, unit in numbers(p, units):
            c = claim("number", n, where, sentence_at(p, a))
            if unit and unit not in c["units"]:
                c["units"].append(unit)
        for q, _, b in quotes(p):
            c = claim("quote", q.rstrip(","), where, p)
            for who, t in terms.items():
                if t.get("speaker") and who in p[b:]:
                    c["speaker"], c["channels"] = who, t.get("channels")
    return out


def put_number(text, old, new):
    """Replace a number where it stands alone: correcting 9 leaves 19, 9.5, 9%, links and hashtags as they are."""
    whole, _, rest = old.partition(".")
    whole = re.sub(r"(?<=\d)(?=(?:\d{3})+(?!\d))", ",?", whole)
    skip = [m.span() for m in SKIP.finditer(text)]
    return re.sub(r"(?<![\d.,])" + whole + ("[.,]" + rest if rest else "") + r"(?![\d%]|[.,]\d)",
                  lambda m: m.group(0) if any(a <= m.start() < b for a, b in skip) else new, text)


def spelled(c):
    """The value of a number claim the way the article writes it, 1,200 and not 1200."""
    return next((c["sentence"][a:b] for n, a, b, _ in numbers(c["sentence"]) if n == c["value"]), c["value"])


def lookup(claims, value):
    """(claim, state) for a number: current, corrected, withdrawn, or (None, None) when the article never said it."""
    now = [c for c in claims if c["kind"] == "number" and c["value"] == value]
    for c in now:
        if c["status"] == "current":
            return c, "current"
    if now:
        return now[0], "withdrawn"
    for c in claims:
        if value in c["was"]:
            return c, "withdrawn" if c["status"] == "withdrawn" else "corrected"
    return None, None


def used(post, claims):
    """The claims a post makes: [{id, value, state}]. A post that quotes someone uses the quote."""
    out = {}
    for n, *_ in numbers(post["text"]) + numbers(post.get("alt") or ""):
        c, state = lookup(claims, n)
        if c:
            out.setdefault((c["id"], n), {"id": c["id"], "value": n, "state": state})
    alt = post.get("alt") or ""
    low, said = norm(post["text"] + "\n" + alt), quotes(post["text"]) + quotes(alt)
    for c in claims:
        if c["kind"] == "quote" and ((c["speaker"] or "\0").lower() in low or any(norm(q) in norm(c["value"]) for q, *_ in said)):
            out[(c["id"], "")] = {"id": c["id"], "value": c["speaker"] or "quote", "state": c["status"]}
    return list(out.values())


def embargo(post, claims):
    """The latest embargo among the claims a post makes: (slot, why) or None."""
    by = {c["id"]: c for c in claims}
    held = [by[u["id"]] for u in used(post, claims) if by[u["id"]]["embargo"]]
    if not held:
        return None
    c = max(held, key=lambda c: tuple(c["embargo"]))
    return c["embargo"], f"{c['value']} is under embargo" + (f" ({c['embargo_why']})" if c["embargo_why"] else "")


def correct(ledger, cid, new, by, why):
    """A new ledger with the claim corrected everywhere the article and key points state it."""
    L = copy.deepcopy(ledger)
    c = next(c for c in L["claims"] if c["id"] == cid)
    shown, new = new.strip(), canon(new.strip())
    if shown.replace(",", ".") == new:  # a decimal comma becomes a point; 1,200 stays as typed
        shown = new
    if c["kind"] != "number" or c["status"] != "current":
        raise ValueError("only a current number can be corrected")
    if not re.fullmatch(r"\d{1,9}(\.\d{1,4})?%?", new):
        raise ValueError("write the new value as a number, like 27%")
    if new.endswith("%") != c["value"].endswith("%"):
        raise ValueError("a percentage stays a percentage" if c["value"].endswith("%") else "this claim isn't a percentage")
    if new == c["value"]:
        raise ValueError("that is already the value")
    old, src = c["value"], next((s["source"] for s in L.get("stories", []) if s["id"] == of(c)), L["source"])
    for w in c["where"]:
        if w == "title":
            src["title"] = put_number(src["title"], old, shown)
        else:
            src["paragraphs"][w] = put_number(src["paragraphs"][w], old, shown)
    for k in [k for k in L["key_points"] if of(k) == of(c)]:
        if k.get("sentence"):
            k["sentence"] = put_number(k["sentence"], old, shown)
        k["text"] = put_number(k["text"], old, shown)
        k["anchors"] = [put_number(a, old, shown) for a in k["anchors"]]
    c["sentence"] = put_number(c["sentence"], old, shown)
    c["was"] = [w for w in c["was"] if w != new] + [old]
    c["value"] = new
    L["changes"].append({"claim": cid, "from": old, "to": new, "by": by, "why": why})
    return L


def withdraw(ledger, cid, by, why):
    L = copy.deepcopy(ledger)
    c = next(c for c in L["claims"] if c["id"] == cid)
    if c["status"] != "current":
        raise ValueError("already withdrawn")
    c["status"] = "withdrawn"
    L["changes"].append({"claim": cid, "from": c["value"], "to": None, "by": by, "why": why})
    return L
