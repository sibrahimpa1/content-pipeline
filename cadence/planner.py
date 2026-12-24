"""Puts posts into slots. Hard rules are never broken; within them the plan with the best total wins.

Value of a post in a slot: the forecast for that hour (0 to about 1000, from what the channel's results
have shown), half as much again for a priority post. Minus crowding: posts close together on one
channel tire the same audience, and one key point on several channels within a day repeats itself.
Moving a post that already has a slot must gain more than MOVE_COST, so a plan never shuffles for crumbs.

Integers only and a fixed order everywhere: web/planner.js gives the same plan, and tests/test_parity.py
checks that. The search is branch and bound from a good first plan; when it finishes, the plan is
proven best (optimal: true), and when it hits the node limit it says so."""

MOVE_COST = 40
UNPLACED = -2000
NODES = 120000
BAD = -10 ** 6


def ab(slot):
    return slot[0] * 24 + slot[1]


def sl(a):
    return [a // 24, a % 24]


def hhmm(days, slot):
    return f"{days[slot[0]].split(' ')[0]} {slot[1]:02d}:00"


def channel_gap(g):
    """Crowding cost of two posts g hours apart on one channel: gone after two days."""
    return 180 * (48 - g) // 48 if g < 48 else 0


def topic_gap(g):
    """Cost of the same key point on two channels g hours apart: gone after a day."""
    return 60 * (24 - g) // 24 if g < 24 else 0


def fixed_problems(prob, p, a):
    """Rules that depend only on the slot. Returns reasons."""
    w, (d, h), out = prob["week"], sl(a), []
    if prob["now"] is not None and a <= prob["now"]:
        out.append("that time has passed")
    if str(d) in w["blackout"]:
        out.append(w["blackout"][str(d)])
    if not (w["window"][0] <= h < w["window"][1]):
        out.append(f"outside the {w['window'][0]}:00 to {w['window'][1]}:00 posting window")
    for until, why in p["gates"]:
        if a < until:
            out.append(f"{why} until {hhmm(w['days'], sl(until))}" if until < len(w["days"]) * 24 else f"{why} this week")
    return out


def pair_problems(prob, p, a, others):
    """Rules between posts. others: [(id, channel, abs slot)]."""
    w, out = prob["week"], []
    same = [(q, b) for q, c, b in others if c == p["channel"] and q != p["id"]]
    if sum(1 for _, b in same if b // 24 == a // 24) >= w["max_per_day"]:
        out.append(f"already {w['max_per_day']} {prob['names'][p['channel']]} post{'' if w['max_per_day'] == 1 else 's'} that day")
    for q, b in same:
        if b // 24 == a // 24 and abs(b - a) < w["min_gap_hours"]:
            out.append(f"less than {w['min_gap_hours']} hours after {q} on the same channel")
    return out


def why_not(prob, p, a, others):
    return fixed_problems(prob, p, a) + pair_problems(prob, p, a, others)


def value(prob, p, a):
    s = prob["scores"][p["channel"]][a]
    return s * 3 // 2 if p["priority"] else s


def crowding(p, a, q, b):
    g = abs(a - b)
    if p["channel"] == q["channel"]:
        return channel_gap(g)
    return topic_gap(g) if any(k in q["points"] for k in p["points"]) else 0


def total(prob, at):
    """The objective: at = {id: abs slot or None}."""
    ps = [p for p in prob["posts"] if p["id"] in at]
    t = 0
    for i, p in enumerate(ps):
        a = at[p["id"]]
        if a is None:
            t += UNPLACED
            continue
        t += value(prob, p, a) - (MOVE_COST if p["movable"] and p["slot"] is not None and p["slot"] != a else 0)
        t -= sum(crowding(p, a, q, at[q["id"]]) for q in ps[i + 1:] if at[q["id"]] is not None)
    return t


def plan(prob, limit=NODES):
    """prob: {week, now, names, scores, posts: [{id, channel, points, priority, slot, movable, gates}]} with
    slots as hours from Monday 00:00. Returns {slots, value, optimal, nodes, moves}."""
    w = prob["week"]
    hours = [a for a in range(len(w["days"]) * 24) if w["window"][0] <= a % 24 < w["window"][1]]
    fixed = [p for p in prob["posts"] if not p["movable"] and p["slot"] is not None]
    todo = [p for p in prob["posts"] if p["movable"]]

    def after(vals, p, q, b):
        """Values of p's hours once q sits at b."""
        same, topic = p["channel"] == q["channel"], any(k in q["points"] for k in p["points"])
        if not same and not topic:
            return vals
        out = list(vals)
        for i, a in enumerate(hours):
            if out[i] <= BAD:
                continue
            g = a - b if a > b else b - a
            if same:
                if a // 24 == b // 24 and g < w["min_gap_hours"]:
                    out[i] = BAD
                elif g < 48:
                    out[i] -= 180 * (48 - g) // 48
            elif g < 24:
                out[i] -= 60 * (24 - g) // 24
        return out

    def day_full(vals, p, placed):
        """Rule out days where the channel already has its maximum."""
        n = {}
        for q, b in placed:
            if q["channel"] == p["channel"]:
                n[b // 24] = n.get(b // 24, 0) + 1
        full = {d for d, c in n.items() if c >= w["max_per_day"]}
        return [BAD if a // 24 in full else v for a, v in zip(hours, vals)] if full else vals

    start, placed0 = {}, [(q, q["slot"]) for q in fixed]
    for p in todo:
        vals = [BAD if fixed_problems(prob, p, a) else value(prob, p, a) - (MOVE_COST if p["slot"] is not None and p["slot"] != a else 0) for a in hours]
        for q, b in placed0:
            vals = after(vals, p, q, b)
        start[p["id"]] = day_full(vals, p, placed0)

    def top(vals):
        return max(max(vals), UNPLACED)
    order = sorted(todo, key=lambda p: (-top(start[p["id"]]), p["id"]))

    # a good first plan: best slot in turn, then move one post at a time while that helps
    def place(p, placed):
        vals = start[p["id"]]
        for q, b in placed:
            vals = after(vals, p, q, b)
        vals = day_full(vals, p, placed0 + placed)
        v = max(vals)
        return (v, hours[vals.index(v)]) if v > UNPLACED else (UNPLACED, None)
    at = {}
    for p in order:
        at[p["id"]] = place(p, [(q, at[q["id"]]) for q in order if at.get(q["id"]) is not None])[1]
    base = {q["id"]: q["slot"] for q in fixed}
    best = total(prob, {**base, **at})
    for _ in range(8):
        changed = False
        for p in order:
            old = at[p["id"]]
            at[p["id"]] = place(p, [(q, at[q["id"]]) for q in order if q is not p and at[q["id"]] is not None])[1]
            v = total(prob, {**base, **at})
            if v > best:
                best, changed = v, True
            else:
                at[p["id"]] = old
        if not changed:
            break
    floor = total(prob, base)
    state = {"best": best - floor, "at": dict(at), "nodes": 0, "cut": False}

    def search(k, got, chosen, vals):
        if k == len(order):
            if got > state["best"]:
                state["best"], state["at"] = got, dict(chosen)
            return
        p = order[k]
        rest = order[k + 1:]
        mine = vals[p["id"]]
        options = sorted(range(len(hours)), key=lambda i: (-mine[i], i))
        others = sum(top(vals[q["id"]]) for q in rest)
        for i in options + [None]:
            v = UNPLACED if i is None else mine[i]
            if v <= BAD:
                continue
            if got + v + others <= state["best"]:
                if i is None:
                    return
                continue
            state["nodes"] += 1
            if state["nodes"] > limit:
                state["cut"] = True
                return
            nxt = vals
            if i is not None:
                a = hours[i]
                now = placed0 + [(q, chosen[q["id"]]) for q in order[:k] if chosen[q["id"]] is not None] + [(p, a)]
                nxt = {q["id"]: day_full(after(vals[q["id"]], q, p, a), q, now) for q in rest}
            chosen[p["id"]] = None if i is None else hours[i]
            search(k + 1, got + v, chosen, nxt)
            if state["cut"]:
                return
    search(0, 0, {}, start)
    slots = {p["id"]: state["at"][p["id"]] for p in todo}
    return {"slots": slots, "value": state["best"], "optimal": not state["cut"], "nodes": state["nodes"],
            "moves": [explain(prob, p, slots) for p in todo]}


def explain(prob, p, slots):
    """Why a post sits where the plan puts it, in one line a person can check."""
    days = prob["week"]["days"]
    where = {q["id"]: slots.get(q["id"], q["slot"]) for q in prob["posts"]}
    others = [(q["id"], q["channel"], where[q["id"]]) for q in prob["posts"] if q["id"] != p["id"] and where[q["id"]] is not None]
    to, old = slots[p["id"]], p["slot"]
    out = {"id": p["id"], "from": old, "to": to, "share": None, "why": ""}
    sc = prob["scores"][p["channel"]]
    hours = [a for a in range(len(sc)) if prob["week"]["window"][0] <= a % 24 < prob["week"]["window"][1]]
    peak = max(sc[a] for a in hours)
    if to is None:
        out["why"] = "No free slot is left this week"
        return out
    out["share"] = (sc[to] * 200 + peak) // (2 * peak)
    if old is not None and old != to:
        bad = why_not(prob, p, old, others)
        gain = (sc[to] - sc[old]) * 100 // max(1, sc[old])
        if bad:
            out["why"] = f"{hhmm(days, sl(old))}: {bad[0]}"
        elif gain > 0:
            out["why"] = f"{gain}% more engagement expected"
        else:
            near = min((abs(b - old), q) for q, _, b in others)
            out["why"] = f"More room after {near[1]}"
        return out
    better = sorted((a for a in hours if sc[a] > sc[to]), key=lambda a: (-sc[a], a))
    ahead = [a for a in better if prob["now"] is None or a > prob["now"]]
    if not ahead:
        out["why"] = f"Best hour {'left' if better else 'of the week'} on {prob['names'][p['channel']]}"
        return out
    better = ahead
    a = better[0]
    bad = why_not(prob, p, a, others)
    if bad:
        out["why"] = f"{hhmm(days, sl(a))} is better, but {bad[0]}"
    elif old == to:
        out["why"] = "Moving it gains too little"
    else:
        by = {q["id"]: q for q in prob["posts"]}
        near = max(others, key=lambda o: (crowding(p, a, by[o[0]], o[2]), o[0]))
        out["why"] = f"{hhmm(days, sl(a))} is better, but close to {near[0]}"
    return out


def shift(prob, ids, delta, snap=False):
    """Move several posts by the same number of hours. Conflicts are listed; with snap, a post that
    doesn't fit goes to the nearest hour that does."""
    n = len(prob["week"]["days"]) * 24
    todo = sorted((p for p in prob["posts"] if p["id"] in ids and p["slot"] is not None), key=lambda p: (p["slot"], p["id"]))
    done = [(p["id"], p["channel"], p["slot"]) for p in prob["posts"] if p["id"] not in ids and p["slot"] is not None]
    out = []
    for p in todo:
        want = p["slot"] + delta
        bad = why_not(prob, p, want, done) if 0 <= want < n else ["outside the campaign week"]
        to = want
        if bad and snap:
            free = [a for a in range(n) if not why_not(prob, p, a, done)]
            to = min(free, key=lambda a: (abs(a - want), a)) if free else None
        out.append({"id": p["id"], "from": p["slot"], "to": to, "why": bad[0] if bad else "", "ok": to is not None and (snap or not bad)})
        if 0 <= (to if to is not None else -1) < n:
            done.append((p["id"], p["channel"], to))
    return out
