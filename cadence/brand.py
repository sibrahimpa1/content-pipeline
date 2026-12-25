"""Brand rules in code. The model writes posts; this decides whether they can go out.

Every issue has a rule id, a severity (block stops the post from being submitted,
warn is shown to reviewers) and, when the fix is mechanical, a fix that code can
apply in one click. web/brand.js is a port of this file for live checks in the
editor; tests/test_parity.py keeps the two identical."""
import re

from . import claims as ledger
from .data import BRAND, CAMPAIGN, SOURCE_URL

EMOJI = re.compile("[\U0001F300-\U0001FAFF☀-➿]")


# A link ends before the punctuation of the sentence around it.
LINK = re.compile(r"https?://\S+?(?=[.,!?;:)\]”\"'’]*(?:\s|$))")


def utm(channel, kit=None):
    """The tracked article link. A kit made for another article carries that article's link and campaign."""
    kit = kit or {}
    return f"{kit.get('url', SOURCE_URL)}?utm_source={channel}&utm_medium=social&utm_campaign={kit.get('campaign', CAMPAIGN)}"


def term(w):
    """A banned word on its own, whatever it starts or ends with: \\b would never match c++ or 100%.
    A phrase also matches across a line break or a double space."""
    return r"(?<![\w%])" + r"\s+".join(re.escape(x) for x in w.lower().replace("’", "'").split()) + r"(?!\w)"


def find(w, text):
    """Where a word or phrase stands in a text."""
    return [m.span() for m in re.finditer(term(w), text.replace("’", "'"), re.I)]


def xlen(text):
    """Length as X counts it: a link is 23, most Latin text 1 a character, everything wider 2."""
    links = len(LINK.findall(text))
    return links * 23 + sum(1 if (o := ord(c)) <= 4351 or 8192 <= o <= 8205 or 8208 <= o <= 8223 or 8242 <= o <= 8247 else 2 for c in LINK.sub("", text))


def check(post, kit=None):
    """post: {channel, text, image?, alt?}. Returns a list of issues."""
    kit = kit or BRAND
    ch = kit["channels"][post["channel"]]
    text = post["text"]
    alt = post.get("alt") or ""
    out = []

    def add(rule, sev, msg, fix=None, span=None):
        out.append({"rule": rule, "severity": sev, "message": msg, "fix": fix, "span": span})

    claims = kit["claims"]
    skip = [m.span() for m in ledger.SKIP.finditer(text)]
    for where, found in (("", ledger.numbers(text, kit.get("units"))), (" in the alt text", ledger.numbers(alt, kit.get("units")))):
        for n, a, b, unit in found:
            c, state = ledger.lookup(claims, n)
            span = None if where else [a, b]
            if c is None:
                add("claim", "block", f"{n}{where} isn't in the article. Every number has to come from the source.", span=span)
            elif state == "corrected":
                add("corrected", "block", f"{n}{where} was corrected to {c['value']}.", fix=None if where else {"kind": "number", "from": n, "to": ledger.spelled(c)}, span=span)
            elif state == "withdrawn":
                add("withdrawn", "block", f"{n}{where} was withdrawn from the article.", span=span)
            elif unit and c["units"] and unit not in c["units"] and unit in {u for x in claims for u in x["units"]}:
                add("unit", "block", f"In the article {n} counts {' and '.join(u + 's' for u in c['units'])}, not {unit}s.", span=span)
    said = [c for c in claims if c["kind"] == "quote"]
    for q, a, b in ledger.quotes(text) + [(q, None, None) for q, *_ in ledger.quotes(alt)]:
        c = next((c for c in said if ledger.norm(q) in ledger.norm(c["value"])), None)
        if c is None:
            words = set(ledger.norm(q).split())
            near = [c for c in said if c["status"] == "current" and len(words & set(ledger.norm(c["value"]).split())) * 5 >= len(words) * 3]
            add("quote", "block", "The quote isn't word for word what the article says." if near else "This quote isn't in the article.",
                fix={"kind": "replace", "from": q, "to": near[0]["value"]} if near and a is not None else None, span=None if a is None else [a, b])
    for u in ledger.used(post, claims):
        c = next(c for c in claims if c["id"] == u["id"])
        if c["kind"] == "quote" and c["status"] == "withdrawn":
            add("withdrawn", "block", f"The quote from {c['speaker'] or 'the article'} was withdrawn.")
        elif c["kind"] == "quote" and c["channels"] and post["channel"] not in c["channels"]:
            add("consent", "block", f"{c['speaker']} agreed to be quoted on {' and '.join(kit['channels'][x]['name'] for x in c['channels'])}, not {ch['name']}.")
    for rule, listed in (("banned", kit["banned"]), ("absolute", kit["absolute"]), ("competitor", kit["competitors"])):
        for w in listed:
            for where, t in (("", text), (" in the alt text", alt)):
                for a, b in find(w, t):
                    add(rule, "block", f"Mentions {w}{where}. We don't name competitors in social posts." if rule == "competitor" else
                        f"“{t[a:b]}”{where} is " + ("on the banned-words list." if rule == "banned" else "an absolute claim we can't back."), span=None if where else [a, b])
    for m in re.finditer(r"\bfield ?note\b", text, re.I):
        if m.group(0) != kit["product"] and not any(a <= m.start() < b for a, b in skip):
            add("product_name", "warn", f"Write “{kit['product']}”, not “{m.group(0)}”.",
                fix={"kind": "replace", "from": m.group(0), "to": kit["product"]}, span=[m.start(), m.end()])
    bangs = text.count("!")
    if bangs > kit["max_exclamations"]:
        add("exclamations", "warn", f"{bangs} exclamation marks; the brand allows {kit['max_exclamations']}.", fix={"kind": "exclamations"})
    tags = re.findall(r"#\w+", text)
    if len(tags) > ch["hashtags"]:
        add("hashtags", "warn", f"{len(tags)} hashtags; {ch['name']} posts use at most {ch['hashtags']}.", fix={"kind": "hashtags", "keep": ch["hashtags"]})
    emojis = EMOJI.findall(text)
    if len(emojis) > ch["emoji"]:
        add("emoji", "warn", f"{len(emojis)} emoji; {ch['name']} posts use at most {ch['emoji']}.", fix={"kind": "emoji", "keep": ch["emoji"]})
    links = LINK.findall(text)
    for l in links:
        if not re.match(re.escape(kit.get("url", SOURCE_URL)) + r"(?:[/?#]|$)", l):
            continue
        src = re.search(r"[?&]utm_source=([^&#]*)", l)
        if not src or src.group(1) != post["channel"]:
            add("utm", "warn", f"The article link is tracked as {src.group(1) or 'nothing'}, so its clicks would count for the wrong channel." if src else
                "The article link has no tracking, so this post won't show up in campaign reports.", fix={"kind": "link", "from": l, "to": utm(post["channel"], kit)})
    if not links and post["channel"] != "instagram":
        add("link", "warn", "No link to the article.", fix={"kind": "append", "text": " " + utm(post["channel"], kit)})
    body = LINK.sub("x" * 23, text)  # links count as 23 characters, as on X
    if not ch.get("thread") and len(body) > ch["hard"]:
        add("length", "block", f"{len(body)} characters; {ch['name']} allows {ch['hard']}.")
    elif len(body) > ch["soft"] and not ch.get("thread"):
        add("length", "warn", f"{len(body)} characters; posts over {ch['soft']} get cut off behind “see more”.")
    if ch["image"] and not post.get("image"):
        add("image", "block", f"{ch['name']} posts need an image.")
    if ch["image"] and post.get("image") and not (post.get("alt") or "").strip():
        add("alt", "block", "The image has no alt text.")
    return out


def score(issues):
    return max(0, 100 - 25 * sum(i["severity"] == "block" for i in issues) - 8 * sum(i["severity"] == "warn" for i in issues))


def apply_fix(text, fix):
    k = fix["kind"]
    if k == "replace":
        return text.replace(fix["from"], fix["to"], 1)
    if k == "link":  # the whole link, not the start of a longer one
        return re.sub(re.escape(fix["from"]) + r"(?=[.,!?;:)\]”\"'’]*(?:\s|$))", lambda m: fix["to"], text, count=1)
    if k == "number":
        return ledger.put_number(text, fix["from"], fix["to"])
    if k == "append":
        return text.rstrip() + fix["text"]
    if k == "exclamations":
        n = text.count("!")
        out, seen = [], 0
        for ch in text:
            if ch == "!":
                seen += 1
                out.append("!" if seen == n else ".")
            else:
                out.append(ch)
        return "".join(out)
    if k == "hashtags":
        tags = re.findall(r"#\w+", text)
        for t in tags[fix["keep"]:]:
            text = re.sub(r"\s*" + re.escape(t) + r"\b", "", text, count=1)
        return text
    if k == "emoji":
        found = 0

        def keep(m):
            nonlocal found
            found += 1
            return m.group(0) if found <= fix["keep"] else ""
        return EMOJI.sub(keep, text)
    raise ValueError(k)


def fix_all(post, kit=None):
    """Apply every mechanical fix, re-checking after each one."""
    text = post["text"]
    for _ in range(30):
        fixes = [i["fix"] for i in check(dict(post, text=text), kit) if i["fix"]]
        if not fixes:
            break
        text = apply_fix(text, fixes[0])
    return text


def requires(post, kit=None):
    """Who must approve, decided by what the post says."""
    kit = kit or BRAND
    need, said = ["brand"], post["text"] + "\n" + (post.get("alt") or "")
    if any(p.lower() in said.lower() for p in kit["quoted_people"]) or re.search(r"\d+%", said) \
            or any(c["kind"] == "quote" and c["id"] in {u["id"] for u in ledger.used(post, kit["claims"])} for c in kit["claims"]):
        need.append("legal")
    return need


def coverage(posts, key_points):
    """Which key points each post actually carries (by anchor phrases, not by the model's say-so)."""
    out = {}
    for kp in key_points:
        out[kp["id"]] = [p["id"] for p in posts if any(a.lower() in p["text"].lower() for a in kp["anchors"])]
    return out


def split_thread(text, limit=280):
    """Split a long X post into numbered posts that each fit: at sentences, then words, then anywhere."""
    body = text.strip()
    if xlen(body) <= limit:
        return [body]
    room = limit - 6  # " 10/10"

    def pieces(s, sep):
        """(space before, text) in the biggest pieces that fit."""
        if xlen(s) <= room:
            return [(sep, s)]
        if re.search(r"\s", s):
            cut = re.split(r"(\s+)", s)
            return [x for i in range(0, len(cut), 2) for x in pieces(cut[i], cut[i - 1] if i else sep)]
        out, cur = [], ""
        for c in s:
            if xlen(cur + c) > room:
                out.append(cur)
                cur = ""
            cur += c
        return [(sep if i == 0 else "", c) for i, c in enumerate(out + [cur])]

    cut = re.split(r"(?<=[.!?])(\s+)", body)
    parts, cur = [], ""
    for i in range(0, len(cut), 2):
        for sep, s in pieces(cut[i], cut[i - 1] if i else ""):
            if cur and xlen(cur + sep + s) > room:
                parts.append(cur)
                cur = s
            else:
                cur = cur + sep + s if cur else s
    parts.append(cur)
    return [f"{p} {i}/{len(parts)}" for i, p in enumerate(parts, 1)]
