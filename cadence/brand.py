"""Brand rules in code. The model writes posts; this decides whether they can go out.

Every issue has a rule id, a severity (block stops the post from being submitted,
warn is shown to reviewers) and, when the fix is mechanical, a fix that code can
apply in one click. web/brand.js is a port of this file for live checks in the
editor; tests/test_parity.py keeps the two identical."""
import re

from .data import BRAND, CAMPAIGN, SOURCE, SOURCE_URL

NUM = re.compile(r"\d+(?:[.,]\d+)?%?")
EMOJI = re.compile("[\U0001F300-\U0001FAFF☀-➿]")


def source_numbers():
    text = " ".join(SOURCE["paragraphs"]) + " " + SOURCE["title"]
    return {n.replace(",", ".") for n in NUM.findall(text)}


def utm(channel):
    return f"{SOURCE_URL}?utm_source={channel}&utm_medium=social&utm_campaign={CAMPAIGN}"


def sentence_of(n):
    for p in SOURCE["paragraphs"]:
        if n.rstrip("%") in p:
            for s in re.split(r"(?<=[.!?])\s+", p):
                if n.rstrip("%") in s:
                    return s
    return None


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

    known = source_numbers()
    skip = [m.span() for m in re.finditer(r"https?://\S+|#\w+|\b\d+/\d+\b", text)]
    for m in NUM.finditer(text):
        n = m.group(0).replace(",", ".")
        if any(a <= m.start() < b for a, b in skip):
            continue
        if n not in known:  # 40% is not in an article that says 40 teams
            add("claim", "block", f"{n} isn't in the article. Every number has to come from the source.", span=[m.start(), m.end()])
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
    for _ in range(10):
        fixes = [i["fix"] for i in check(dict(post, text=text), kit) if i["fix"]]
        if not fixes:
            break
        text = apply_fix(text, fixes[0])
    return text


def requires(post, kit=None):
    """Who must approve, decided by what the post says."""
    kit = kit or BRAND
    need = ["brand"]
    if any(p.lower() in post["text"].lower() for p in kit["quoted_people"]) or re.search(r"\d+%", post["text"]):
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
