"""From any article to claims, key points and first drafts, by rule.

`read` cleans what a person pasted or a CMS sent. `compose` finds what the article counts, who it
quotes and which sentences carry its points. `drafts` makes the first posts out of the article's own
sentences, so they can't say anything it doesn't. When Claude writes the drafts instead (drafting.py),
`accept` keeps only what passes the same checks. web/story.js is a port; tests/test_story.py keeps
the two identical, so character classes are spelled out instead of relying on \\w and \\b."""
import re

from . import brand, claims

UP, LOW = "A-ZÀ-ÖØ-ÞČĆĐŠŽŁŚŻİŞĞ", "a-zA-ZÀ-ɏ'’-"
NAME = f"([{UP}][{LOW}]+(?: [{UP}][{LOW}]+){{1,2}})"
SAYS = "(?:says|said|explains|explained|adds|added)"
AFTER = re.compile(f"(?:^|[ ,]){SAYS} {NAME}")
BEFORE = re.compile(f"{NAME}(?:, [^.“”\"]{{1,80}},)? {SAYS}(?=[ ,:]|$)")
NOT_UNITS = {"this", "less", "across", "does", "plus", "minus", "times", "always", "perhaps", "versus", "thus", "various", "previous", "towards", "besides"}
STOP = set("""a about above after again all also an and any are as at back be because been before being between both but by can could did do does down each even every few for from
had has have he her here him his how i if in into is it its just last less like made make many may more most much must my new no none nor not now of off on once one only or other our out over
own per same she should so some such than that the their them then there these they this those through to too two under until up us use used very was we were what when where which while who whose
why will with would you your""".split())
LEAN = ("None", "It", "Its", "They", "Their", "That", "This", "These", "Those", "But", "And", "So", "Or", "He", "She", "Both", "However", "Also", "Then", "There", "Instead", "Yet")
ORDER = re.compile("^(?:First|Second|Third|Fourth|Fifth|Finally|Last|Next)(?:ly)?, ")
QUOTES = re.compile("[“”\"]")
MAX_TEXT, MAX_PARAGRAPHS = 40000, 200


def tidy(s):
    s = re.sub("[\x00-\x09\x0b-\x1f\x7f-\xa0\u1680\u2000-\u200b\u2028\u2029\u202f\u205f\u3000\ufeff]", " ", s.replace("\r\n", "\n").replace("\r", "\n"))
    return re.sub(" +", " ", s)


def read(title, url, text, author=""):
    """A clean article, or ValueError with what is wrong. Takes plain text or Markdown."""
    title, author, url = tidy(title).replace("\n", " ").strip(" "), tidy(author or "").replace("\n", " ").strip(" "), url.strip()
    if not 5 <= len(title) <= 200:
        raise ValueError("the title is 5 to 200 characters")
    if not re.fullmatch("https?://[a-zA-Z0-9.-]+(?::[0-9]{1,5})?(?:/[a-zA-Z0-9._~%/+-]*)?(?:[?#][^ <>\"']*)?", url) or len(url) > 300:
        raise ValueError("the link is a full web address, like https://example.com/article")
    if len(text) > MAX_TEXT:
        raise ValueError(f"the article is over {MAX_TEXT:,} characters")
    paras = [re.sub("^(?:#{1,6}|[-*>•]|[0-9]{1,2}[.)]) +", "", line.strip(" ")).replace("**", "") for line in tidy(text).split("\n")]
    paras = [p for p in paras if p]
    if len(paras) > MAX_PARAGRAPHS:
        raise ValueError(f"the article has over {MAX_PARAGRAPHS} paragraphs")
    if sum(len(p) for p in paras) < 200:
        raise ValueError("the article is too short to make posts from")
    url = re.split("[?#]", url)[0].rstrip("/")
    slug = re.sub("[^a-z0-9]+", "-", re.sub("^https?://[^/]*", "", url).split("/")[-1].lower()).strip("-") or re.sub("[^a-z0-9]+", "-", title.lower()).strip("-")
    return {"title": title, "url": url, "slug": slug[:40].strip("-") or "article", "author": author[:120], "paragraphs": paras}


def counted(paras):
    """What the article counts: the first plural within three words after a number."""
    out = []
    for p in paras:
        for _, _, b, _ in claims.numbers(p):
            for w in re.findall("[a-z]+", re.split(r"[.!?;:,\n]|\d", p[b:b + 60])[0].lower())[:3]:
                if len(w) >= 4 and w.endswith("s") and w[-2] != "s" and w not in NOT_UNITS:
                    if w[:-1] not in out:
                        out.append(w[:-1])
                    break
    return out[:12]


def speaker(p):
    """Who a paragraph with a quote credits it to."""
    rest = re.sub("[“\"][^”\"]*[”\"]", " ", p)
    m = AFTER.search(tidy(rest)) or BEFORE.search(tidy(rest))
    return m.group(1) if m else None


def standing(paras):
    """Sentences that make sense alone, in order."""
    out = []
    for p in paras:
        if QUOTES.search(p):
            continue
        for s in re.split("(?<=[.!?]) +", p):
            if 30 <= len(s) <= 240 and s[-1] in ".!" and re.match(f"[{UP}0-9]", s) and re.split("[ ,]", s)[0] not in LEAN:
                out.append(s)
    return out


def weight(s, title):
    """How much a sentence carries: a percentage, another number, a listed step, the title's own words."""
    found = claims.numbers(s)
    w = 4 if any(n.endswith("%") for n, *_ in found) else 3 if found else 0
    if ORDER.match(s):
        w += 2
    key = {x for x in re.findall("[a-z]+", title.lower()) if len(x) >= 5}
    if key & set(re.findall("[a-z]+", s.lower())):
        w += 1
    return w - (1 if len(s) > 160 else 0)


def plain(s):
    """A sentence without its "First," so it can stand anywhere."""
    s = ORDER.sub("", s)
    return s[:1].upper() + s[1:]


def clip(s, n):
    s = re.sub("[.!]+$", "", s)
    if len(s) <= n:
        return s
    return re.sub("[ ,;:]+$", "", s[:n - 1][:s[:n - 1].rfind(" ") if " " in s[:n - 1] else n - 1]) + "…"


def anchors(s, text):
    """Words that show a post carries this point: its numbers with what they count, else its rarest pair of words."""
    out = []
    for n, a, b, _ in claims.numbers(s):
        m = re.match(" [a-zA-Z-]+", s[b:])
        got = s[a:b] if n.endswith("%") else s[a:b] + m.group(0) if m else s[a:b] if b - a > 1 else None
        if got and got not in out:
            out.append(got)
    if out:
        return out
    ws = [(m.group(0), m.start()) for m in re.finditer("[a-zA-Z][a-zA-Z-]*[a-zA-Z]", s)]
    good = [(w, i) for w, i in ws if len(w) >= 4 and w.lower() not in STOP]
    low = text.lower()
    pairs = [f"{a} {b}" for (a, i), (b, j) in zip(good, good[1:]) if j == i + len(a) + 1]
    if pairs:
        return [min(enumerate(pairs), key=lambda x: (low.count(x[1].lower()), -len(x[1]), x[0]))[1]]
    return [min(enumerate(w for w, _ in good), key=lambda x: (-len(x[1]), x[0]))[1]] if good else []


def compose(article, sid, claims_so_far=0, points_so_far=0):
    """{story, claims, key_points}: everything code reads from an article."""
    paras = article["paragraphs"]
    src = {"title": article["title"], "author": article["author"], "url": article["url"], "paragraphs": paras}
    units = counted(paras + [src["title"]])
    found, people = claims.build(src, None, units, claims_so_far, sid), []
    for c in found:
        if c["kind"] == "quote":
            c["speaker"] = speaker(c["sentence"])
            if c["speaker"] and c["speaker"] not in people:
                people.append(c["speaker"])
    text = "\n".join(paras)
    ranked = sorted(enumerate(standing(paras)), key=lambda x: (-weight(x[1], src["title"]), x[0]))
    points, seen = [], set()
    for k, s in ranked:
        a = anchors(s, text)
        if a and s not in seen and weight(s, src["title"]) > 0:
            seen.add(s)
            points.append((k, {"text": clip(plain(s), 110), "anchors": a, "sentence": plain(s)}))
        if len(points) == 5:
            break
    points = [p for _, p in sorted(points, key=lambda x: x[0])]
    if people:
        points.append({"text": f"Quote from {people[0]}", "anchors": [people[0]]})
    points = [dict(p, id=f"K{points_so_far + i}", story=sid) for i, p in enumerate(points, 1)]
    return {"story": {"id": sid, "url": article["url"], "slug": article["slug"], "source": src, "people": people, "units": units}, "claims": found, "key_points": points}


# ---------------------------------------------------------------- drafts from the article's own sentences

def passes(post, kit):
    """The post with its mechanical fixes made, or None when a rule still blocks it."""
    post = dict(post, text=brand.fix_all(post, kit))
    return None if any(i["severity"] == "block" for i in brand.check(post, kit)) else post


def on_x(s, title, kit):
    post = {"channel": "x", "angle": title, "text": f"{s} {brand.utm('x', kit)}"}
    return passes(post, kit) if brand.xlen(post["text"]) <= 280 else None


def from_point(k, kit):
    return on_x(k["sentence"], clip(k["text"], 48), kit) or {"channel": "linkedin", "angle": clip(k["text"], 48), "text": f"{k['sentence']}\n\nThe full article: {brand.utm('linkedin', kit)}"}


def drafts(story, points, kit):
    """The first posts: a summary and one point in depth for LinkedIn, the strongest line and the quote for X."""
    title, paras = story["source"]["title"], story["source"]["paragraphs"]
    lines = [k for k in points if k.get("sentence")]
    best = [k for _, k in sorted(enumerate(lines), key=lambda x: (-weight(x[1]["sentence"], title), x[0]))]
    more = f"\n\nThe full article: {brand.utm('linkedin', kit)}"
    out = []
    if len(best) > 1:
        rest = [k["sentence"] for k in lines if k is not best[0]][:3]
        out.append(passes({"channel": "linkedin", "angle": clip(title, 60), "text": best[0]["sentence"] + "\n\n" + "\n".join("• " + s for s in rest) + more}, kit))
    short = next(((k, p) for k, p in ((k, on_x(k["sentence"], clip(k["text"], 48), kit)) for k in best[1:] + best[:1]) if p), (None, None))
    out.append(short[1])
    for c in kit["claims"]:
        if c["kind"] == "quote" and c["speaker"]:
            said = c["value"] if re.search("[.!?]$", c["value"]) else c["value"] + "."
            q = on_x(f"“{said}” {c['speaker']}", f"In {c['speaker']}'s words", kit)
            if q:
                out.append(q)
                break
    for k in [k for k in best[1:] if k is not short[0]]:
        p = next((p for p in paras if k["sentence"][1:] in p and not QUOTES.search(p) and len(p) > len(k["sentence"]) + 40), None)
        d = p and passes({"channel": "linkedin", "angle": clip(k["text"], 48), "text": p + more}, kit)
        if d:
            out.append(d)
            break
    return [p for p in out if p]


# ---------------------------------------------------------------- what Claude wrote

def problems(written, article, kit):
    """What is wrong with drafts from the model, in words it can act on."""
    out, text = [], "\n".join([article["title"], *article["paragraphs"]]).lower()
    for k in written.get("key_points", []):
        if len(k["anchor"]) < 3 or k["anchor"].lower() not in text:
            out.append(f"Key point “{clip(k['text'], 60)}”: the anchor “{k['anchor']}” isn't in the article.")
    for p in written.get("posts", []):
        post = dict(p, text=brand.fix_all(p, kit))
        out += [f"{p['channel']} post “{clip(p['angle'], 60)}”: {i['message']}" for i in brand.check(post, kit) if i["severity"] == "block"]
    return out


def accept(written, article, kit):
    """The part of the model's work that passes every check code makes. The rest is dropped, not repaired."""
    text = "\n".join([article["title"], *article["paragraphs"]]).lower()
    points = [{"text": clip(k["text"], 110), "anchors": [k["anchor"]]} for k in written.get("key_points", [])[:8] if len(k["anchor"]) >= 3 and k["anchor"].lower() in text and k["text"].strip()]
    posts = [passes({"channel": p["channel"], "angle": clip(p["angle"], 60), "text": p["text"]}, kit) for p in written.get("posts", [])[:8] if p["text"].strip() and p["angle"].strip()]
    return {"key_points": points, "posts": [p for p in posts if p]}


# ---------------------------------------------------------------- wording

def phrases(text):
    """Every one to three word phrase worth a rule, in the order it stands."""
    low = claims.SKIP.sub(".", tidy(text).replace("’", "'").lower())
    out = []
    for part in re.split("[^a-z' -]+", low):
        ws = [w.strip("'-") for w in part.split(" ")]
        ws = [w for w in ws if w]
        for i in range(len(ws)):
            for n in (3, 2, 1):
                g = ws[i:i + n]
                if len(g) == n and g[0] not in STOP and g[-1] not in STOP and (n > 1 or len(g[0]) >= 5) and " ".join(g) not in out:
                    out.append(" ".join(g))
    return out
