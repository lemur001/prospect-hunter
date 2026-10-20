"""Email check, MillionVerifier adapter (single-address API, prepaid credits; the key is set on the Settings page).
ok -> Deliverable, catch_all -> Catch-all (the server accepts everything, so it can't be confirmed),
invalid / disposable -> Undeliverable, unknown -> Unknown."""
import json
import time
import urllib.parse
import urllib.request

from .. import secrets
from ..util import config

URL = "https://api.millionverifier.com/api/v3/"
KEY = "MILLIONVERIFIER_API_KEY"
LABEL = {"ok": "Deliverable", "catch_all": "Catch-all", "invalid": "Undeliverable", "disposable": "Undeliverable",
         "unknown": "Unknown"}


def rate():
    return config().get("rates_usd", {}).get("email_check", 0.004)


def ready():
    return bool(secrets.get(KEY, required=False))


def check(email):
    q = urllib.parse.urlencode({"api": secrets.get(KEY), "email": email, "timeout": 20})
    for attempt in range(3):
        try:
            d = json.load(urllib.request.urlopen(URL + "?" + q, timeout=60))
            if d.get("error"):
                raise RuntimeError(d["error"])
            return {"email": email, "result": LABEL.get(d.get("result"), "Unknown"), "raw": d.get("result") or "",
                    "role": bool(d.get("role")), "free": bool(d.get("free"))}
        except RuntimeError:
            raise
        except Exception:
            time.sleep(3 * (attempt + 1))
    return {"email": email, "result": "Unknown", "raw": "no answer"}
