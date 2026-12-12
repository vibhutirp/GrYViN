"""Shared settings for the ground segment. Stdlib only.

The team token is read from the environment or the gitignored .env at the
repo root. Nothing in the ground segment prints, logs or stores it.
"""
import os

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
RUNS_DIR = os.path.join(ROOT, "runs")                 # gitignored
DEFAULT_DB = os.path.join(RUNS_DIR, "ground.db")      # *.db is gitignored too
USER_AGENT = "gryvin-ground/1"


def load_env(path=None):
    """Returns (api_url, token); either may be None if not configured."""
    env = {}
    path = path or os.path.join(ROOT, ".env")
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                k = k.strip()
                if k.startswith("export "):
                    k = k[len("export "):].strip()
                env[k] = v.strip().strip('"').strip("'")
    url = os.environ.get("SPACERACE_API_URL") or env.get("SPACERACE_API_URL")
    token = os.environ.get("SPACERACE_API_TOKEN") or env.get("SPACERACE_API_TOKEN")
    if url:
        url = url.rstrip("/")
    return url, token


def require_env():
    url, token = load_env()
    if not url or not token:
        raise SystemExit("No credentials: put SPACERACE_API_URL and "
                         "SPACERACE_API_TOKEN in .env at the repo root.")
    if not (url.startswith("https://") or url.startswith("http://127.0.0.1")
            or url.startswith("http://localhost")):
        raise SystemExit("SPACERACE_API_URL must be https:// (or a local test server).")
    return url, token


def ws_url(api_url):
    if api_url.startswith("https://"):
        return "wss://" + api_url[len("https://"):]
    return "ws://" + api_url[len("http://"):]
