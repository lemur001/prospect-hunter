"""Secrets by name. Local development: environment variables, then a .env file (path from
PROSPECT_HUNTER_ENV_FILE). AgencyBrain replaces this module with its secrets provider."""
import os

_loaded = False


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
    val = os.environ.get(name)
    if required and not val:
        raise RuntimeError(f"secret {name} is not configured")
    return val
