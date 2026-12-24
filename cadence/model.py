"""What each result says about each channel's good hours, and how sure we can be.

Every post is compared with its forecast; the ratio is evidence about the audience peak its slot rode
on. Each peak has a multiplier with a prior of 1 (log-normal, sd 0.30) and single posts are noisy
(sd 0.45 on the log scale), so one bad post moves the estimate a little and ten move it a lot."""
import math

PRIOR_SD, NOISE_SD, Z80 = 0.30, 0.45, 1.2816
CAP = 3  # one post counts for at most three times better or worse than its forecast


def posterior(ratios):
    prec = 1 / PRIOR_SD ** 2 + len(ratios) / NOISE_SD ** 2
    mean = sum(math.log(min(max(r, 1 / CAP), CAP)) for r in ratios) / NOISE_SD ** 2 / prec
    sd = math.sqrt(1 / prec)
    return {"n": len(ratios), "mean": mean, "sd": sd, "mult": round(math.exp(mean), 2),
            "lo": round(math.exp(mean - Z80 * sd), 2), "hi": round(math.exp(mean + Z80 * sd), 2)}


def phi(z):
    """Normal CDF (Abramowitz and Stegun 26.2.17); the same formula runs in the browser."""
    t = 1 / (1 + 0.2316419 * abs(z))
    p = 1 - math.exp(-z * z / 2) / math.sqrt(2 * math.pi) * t * (0.31938153 + t * (-0.356563782 + t * (1.781477937 + t * (-1.821255978 + t * 1.330274429))))
    return p if z >= 0 else 1 - p


def chance_better(base_a, post_a, base_b, post_b, same_peak=False):
    """Percent chance that slot a beats slot b, given what each peak's results have shown."""
    d = math.log(base_a) - math.log(base_b)
    if same_peak:  # both ride the same peak, so what we don't know cancels out
        return 100 if d > 0 else 0 if d < 0 else 50
    return int(math.floor(100 * phi((d + post_a["mean"] - post_b["mean"]) / math.hypot(post_a["sd"], post_b["sd"])) + 0.5))


def advice(peaks, posts):
    """Per channel: the peak to rely on, and one worth a test because it could be better and has little evidence."""
    val = [w * p["mult"] for (_, _, w), p in zip(peaks, posts)]
    best = max(range(len(val)), key=lambda i: (val[i], -i))
    maybe = [i for i in range(len(val)) if i != best and posts[i]["n"] < 4 and peaks[i][2] * posts[i]["hi"] > val[best]]
    return {"best": best, "test": max(maybe, key=lambda i: (peaks[i][2] * posts[i]["hi"], -i)) if maybe else None}
