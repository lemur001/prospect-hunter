"""Small shared helpers."""
import json
import os
import re
from urllib.parse import urlparse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load(path, default=None):
    if not os.path.exists(path):
        return default
    with open(path) as f:
        return json.load(f)


def dump(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(obj, f, indent=1, ensure_ascii=False)


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-")[:60]


def host(u):
    h = urlparse(u or "").netloc.lower().split(":")[0]
    return h[4:] if h.startswith("www.") else h


def digits(p):
    d = re.sub(r"\D", "", p or "")
    return d[-10:] if len(d) >= 10 else ""


def us_phone(p):
    """'+1205-492-3325' -> '(205) 492-3325'. Excel reads a leading '+' as a formula."""
    d = re.sub(r"\D", "", p or "")
    ext = re.search(r"ext\.?\s*(\d+)", p or "", re.I)
    if ext:
        d = re.sub(r"\D", "", (p or "")[:ext.start()])
    if len(d) == 11 and d.startswith("1"):
        d = d[1:]
    base = f"({d[:3]}) {d[3:6]}-{d[6:]}" if len(d) == 10 else (p or "").lstrip("+=-@")
    return f"{base} ext. {ext.group(1)}" if ext and len(d) == 10 else base


def _merge(base, over):
    for k, v in over.items():
        base[k] = _merge(base.get(k) or {}, v) if isinstance(v, dict) and isinstance(base.get(k), dict) else v
    return base


def config():
    """config.json, with this machine's own settings from config.local.json (git-ignored) laid over it."""
    return _merge(load(os.path.join(ROOT, "config.json"), {}), load(os.path.join(ROOT, "config.local.json"), {}))


def jsonl_by(path, key="website"):
    out = {}
    if os.path.exists(path):
        for line in open(path):
            try:
                x = json.loads(line)
                out[x[key]] = x
            except (ValueError, KeyError):
                pass  # a line cut off by a stopped run is refetched
    return out
