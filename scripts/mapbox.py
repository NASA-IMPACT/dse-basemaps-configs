import os

import requests

from common import ROOT, Fail

USERNAME = "teamimpact"
_token = None


def token():
    global _token
    if _token is None:
        value = os.environ.get("MAPBOX_TOKEN")
        env = ROOT / ".env"
        if not value and env.exists():
            for line in env.read_text().splitlines():
                key, _, val = line.partition("=")
                if key.strip() == "MAPBOX_TOKEN":
                    value = val.strip().strip("'\"")
        if not value:
            raise Fail("set MAPBOX_TOKEN in the environment or in .env")
        _token = value
    return _token


def api(method, url, ok=(200, 201, 204), params=None, **kwargs):
    try:
        r = requests.request(method, url, params={**(params or {}), "access_token": token()}, timeout=600, **kwargs)
    except requests.RequestException as e:
        raise Fail(f"{method.upper()} {url}: {type(e).__name__}")
    if r.status_code not in ok:
        raise Fail(f"{method.upper()} {url}: HTTP {r.status_code} {r.text[:500]}")
    if r.status_code == 404:
        return None
    return r.json() if r.content else {}
