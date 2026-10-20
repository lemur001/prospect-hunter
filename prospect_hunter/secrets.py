"""Secrets by name. First the keys entered on the app's Settings page (~/.config/prospect-hunter/keys.json, mode 600),
then environment variables, then a .env file (path from PROSPECT_HUNTER_ENV_FILE).
AgencyBrain replaces this module with its secrets provider. Values are never returned to the browser, only masked."""
import json
import os
import threading

KEYS_FILE = os.path.expanduser("~/.config/prospect-hunter/keys.json")
_lock = threading.Lock()
_loaded = False


def _app_keys():
    try:
        with open(KEYS_FILE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def set_key(name, value):
    """Save (or with an empty value, remove) a key entered on the Settings page."""
    with _lock:
        keys = _app_keys()
        if value:
            keys[name] = value
        else:
            keys.pop(name, None)
        os.makedirs(os.path.dirname(KEYS_FILE), exist_ok=True)
        tmp = KEYS_FILE + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(keys, f)
        os.replace(tmp, KEYS_FILE)


def status(name):
    """Where a key comes from and its last 4 characters, for the Settings page. Never the key itself."""
    v = _app_keys().get(name)
    if v:
        return {"set": True, "source": "app", "hint": v[-4:] if len(v) >= 8 else ""}
    _load_env_file()
    v = os.environ.get(name)
    return {"set": bool(v), "source": "server" if v else "", "hint": v[-4:] if v and len(v) >= 8 else ""}


def _load_env_file():
    global _loaded
    if _loaded:
        return
    _loaded = True
    path = os.environ.get("PROSPECT_HUNTER_ENV_FILE")
    if path and os.path.exists(path):
        for line in open(path):
            k, sep, v = line.strip().partition("=")
            if sep and not k.startswith("#"):
                os.environ.setdefault(k.strip(), v.strip().strip('"\''))


def get(name, required=True):
    _load_env_file()
    val = _app_keys().get(name) or os.environ.get(name)
    if required and not val:
        raise RuntimeError(f"secret {name} is not configured")
    return val
