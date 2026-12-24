"""Brand rules in code. The model writes posts; this decides whether they can go out.

Every issue has a rule id, a severity (block stops the post from being submitted,
warn is shown to reviewers) and, when the fix is mechanical, a fix that code can
apply in one click. web/brand.js is a port of this file for live checks in the
editor; tests/test_parity.py keeps the two identical."""
import re

from . import claims as ledger
from .data import BRAND, CAMPAIGN, SOURCE_URL

EMOJI = re.compile("[\U0001F300-\U0001FAFF☀-➿]")


def utm(channel):
    return f"{SOURCE_URL}?utm_source={channel}&utm_medium=social&utm_campaign={CAMPAIGN}"


def term(w):
    """A banned word on its own, whatever it starts or ends with: \\b would never match c++ or 100%."""
    return r"(?<![\w%])" + re.escape(w.lower()) + r"(?!\w)"


def check(post, kit=None):
    """post: {channel, text, image?, alt?}. Returns a list of issues."""
    kit = kit or BRAND
    ch = kit["channels"][post["channel"]]
    text = post["text"]
    low = text.lower()
    out = []

    def add(rule, sev, msg, fix=None, span=None):
        out.append({"rule": rule, "severity": sev, "message": msg, "fix": fix, "span": span})

    claims = kit["claims"]
    skip = [m.span() for m in ledger.SKIP.finditer(text)]
    for where, found in (("", ledger.numbers(text)), (" in the alt text", ledger.numbers(post.get("alt") or ""))):
        for n, a, b, unit in found:
            c, state = ledger.lookup(claims, n)
            span = None if where else [a, b]
            if c is None:
                add("claim", "block", f"{n}{where} isn't in the article. Every number has to come from the source.", span=span)
            elif state == "corrected":
                add("corrected", "block", f"{n}{where} was corrected to {c['value']}.", fix=None if where else {"kind": "number", "from": n, "to": c["value"]}, span=span)
            elif state == "withdrawn":
                add("withdrawn", "block", f"{n}{where} was withdrawn from the article.", span=span)
            elif unit and c["units"] and unit not in c["units"] and unit in {u for x in claims for u in x["units"]}:
                add("unit", "block", f"In the article {n} counts {' and '.join(u + 's' for u in c['units'])}, not {unit}s.", span=span)
    said = [c for c in claims if c["kind"] == "quote"]
    for q, a, b in ledger.quotes(text):
        c = next((c for c in said if ledger.norm(q) in ledger.norm(c["value"])), None)
        if c is None:
            words = set(ledger.norm(q).split())
            near = [c for c in said if c["status"] == "current" and len(words & set(ledger.norm(c["value"]).split())) * 5 >= len(words) * 3]
            add("quote", "block", "The quote isn't word for word what the article says." if near else "This quote isn't in the article.",
                fix={"kind": "replace", "from": q, "to": near[0]["value"]} if near else None, span=[a, b])
    for u in ledger.used(post, claims):
        c = next(c for c in claims if c["id"] == u["id"])
        if c["kind"] == "quote" and c["status"] == "withdrawn":
            add("withdrawn", "block", f"The quote from {c['speaker'] or 'the article'} was withdrawn.")
        elif c["kind"] == "quote" and c["channels"] and post["channel"] not in c["channels"]:
            add("consent", "block", f"{c['speaker']} agreed to be quoted on {' and '.join(kit['channels'][x]['name'] for x in c['channels'])}, not {ch['name']}.")
    for w in kit["banned"]:
        for m in re.finditer(term(w), low):
            add("banned", "block", f"“{text[m.start():m.end()]}” is on the banned-words list.", span=[m.start(), m.end()])
    for w in kit["absolute"]:
        for m in re.finditer(term(w), low):
            add("absolute", "block", f"“{text[m.start():m.end()]}” is an absolute claim we can't back.", span=[m.start(), m.end()])
    for c in kit["competitors"]:
        for m in re.finditer(term(c), low):
            add("competitor", "block", f"Mentions {c}. We don't name competitors in social posts.", span=[m.start(), m.end()])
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
    links = re.findall(r"https?://\S+", text)
    for l in links:
        if l.startswith(SOURCE_URL) and "utm_source=" not in l:
            add("utm", "warn", "The article link has no tracking, so this post won't show up in campaign reports.",
                fix={"kind": "replace", "from": l, "to": utm(post["channel"])})
    if not links and post["channel"] != "instagram":
        add("link", "warn", "No link to the article.", fix={"kind": "append", "text": " " + utm(post["channel"])})
    body = re.sub(r"https?://\S+", "x" * 23, text)  # links count as 23 characters, as on X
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
    need = ["brand"]
    if any(p.lower() in post["text"].lower() for p in kit["quoted_people"]) or re.search(r"\d+%", post["text"]) \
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
    """Split a long X post at sentence boundaries into numbered posts that each fit."""
    body = re.sub(r"\s+", " ", text).strip()
    if len(body) <= limit:
        return [body]
    sents = re.split(r"(?<=[.!?])\s+", body)
    parts, cur = [], ""
    room = limit - 6  # " 10/10"
    for s in sents:
        if len(s) > room:  # a single very long sentence: split on words
            for w in s.split():
                if len(cur) + len(w) + 1 > room:
                    parts.append(cur.strip())
                    cur = ""
                cur += " " + w
            continue
        if len(cur) + len(s) + 1 > room:
            parts.append(cur.strip())
            cur = ""
        cur += " " + s
    if cur.strip():
        parts.append(cur.strip())
    n = len(parts)
    return [f"{p} {i}/{n}" for i, p in enumerate(parts, 1)]
