"""Structured logs: one JSON object per line, so any log stack (CloudWatch, Datadog, Loki) can index
them. Context passed as extra={"ctx": {...}} becomes fields. A ring buffer keeps the latest lines
for the admin view."""
import collections
import json
import logging
import re
import time

RECENT = collections.deque(maxlen=300)
SECRET = re.compile(r"(?i)\b(bearer\s+|(?:access_?token|api_?key|secret|password)[=:]\s*)[^\s\"',&}]+|\b(?:sk-|xox[a-z]-)[\w-]{8,}")


def redact(v):
    if isinstance(v, str):
        return SECRET.sub(lambda m: (m.group(1) or "") + "[redacted]", v)
    return v


class JsonFormatter(logging.Formatter):
    def format(self, record):
        d = {"ts": round(getattr(record, "created", time.time()), 3), "level": record.levelname.lower(), "logger": record.name, "msg": record.getMessage()}
        d.update(getattr(record, "ctx", {}) or {})
        d = {k: redact(v) for k, v in d.items()}
        return json.dumps(d, ensure_ascii=False)


class _Ring(logging.Handler):
    def emit(self, record):
        RECENT.append(json.loads(JsonFormatter().format(record)))


def setup(level="INFO", stream=None):
    root = logging.getLogger()
    root.setLevel(level)
    if not any(isinstance(h, _Ring) for h in root.handlers):
        root.addHandler(_Ring())
    if stream is not None:
        h = logging.StreamHandler(stream)
        h.setFormatter(JsonFormatter())
        root.addHandler(h)
    return root
