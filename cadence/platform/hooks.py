"""Signed webhooks, both ways. The signature covers the timestamp and the exact bytes of the body, so
neither can be changed or replayed later. Also a rate limiter, since both guard the front door."""
import hashlib
import hmac
import json
import threading
import time
import urllib.error
import urllib.request

from .adapters import Live
from .jobs import Permanent

WINDOW = 300  # seconds a signed request stays valid


def sign(secret, timestamp, body):
    return "sha256=" + hmac.new(secret.encode(), str(timestamp).encode() + b"." + body, hashlib.sha256).hexdigest()


def verify(secret, timestamp, signature, body, now):
    """Whether a request was signed with the secret in the last five minutes."""
    ts = timestamp or ""
    if not secret or not (ts.isascii() and ts.isdigit() and len(ts) <= 12) or abs(now - int(ts)) > WINDOW:
        return False
    return hmac.compare_digest(sign(secret, ts, body).encode(), (signature or "").encode())


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **kw):
        return None


def post(url, body, headers=None, timeout=10):
    """POST JSON to an address from the environment. Busy servers are worth a retry; refusals aren't."""
    if not url.startswith(("https://", "http://localhost:", "http://127.0.0.1:")):
        raise Permanent("webhook addresses use https")
    req = urllib.request.Request(url, body, dict({"Content-Type": "application/json", "User-Agent": "cadence"}, **(headers or {})))
    try:
        with urllib.request.build_opener(NoRedirect).open(req, timeout=timeout) as r:
            return {"ok": True, "status": r.status}
    except urllib.error.HTTPError as e:
        if e.code in (408, 425, 429) or e.code >= 500:
            raise ConnectionError(f"{e.code} from the webhook") from None
        raise Permanent(f"{e.code} from the webhook") from None
    except OSError as e:
        raise ConnectionError(f"webhook unreachable: {type(e).__name__}") from None


class SlackHook(Live):
    def request(self, op, text, to=None, **kw):
        return post(self.get("SLACK_WEBHOOK_URL"), json.dumps({"text": text}).encode())


class Webhook(Live):
    """Tells another system what happened. The receiver drops repeats by X-Cadence-Delivery."""

    def request(self, op, id, type, at, data):
        body = json.dumps({"id": id, "type": type, "at": at, "data": data}, ensure_ascii=False).encode()
        ts = int(time.time())
        return post(self.get("CADENCE_WEBHOOK_URL"), body, {"X-Cadence-Delivery": id, "X-Cadence-Timestamp": str(ts), "X-Cadence-Signature": sign(self.get("CADENCE_WEBHOOK_SECRET"), ts, body)})


class Limiter:
    """A token bucket per caller: `rate` requests a minute, with a burst of a quarter of that."""

    def __init__(self, rate=240, clock=time.monotonic):
        self.rate, self.burst, self.clock, self.lock, self.b = rate, max(5, rate // 4), clock, threading.Lock(), {}

    def take(self, who):
        """0 when the request may go ahead, else the seconds to wait."""
        with self.lock:
            now = self.clock()
            if len(self.b) > 5000:  # full buckets say nothing
                self.b = {k: v for k, v in self.b.items() if v[0] + (now - v[1]) * self.rate / 60 < self.burst}
            left, at = self.b.get(who, (self.burst, now))
            left = min(self.burst, left + (now - at) * self.rate / 60)
            ok = left >= 1
            self.b[who] = (left - 1 if ok else left, now)
            return 0 if ok else max(1, int((1 - left) * 60 / self.rate + 0.999))
