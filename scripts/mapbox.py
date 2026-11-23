import requests

from common import Fail, env

USERNAME = "teamimpact"
_token = None


def token():
    global _token
    if _token is None:
        _token = env("MAPBOX_TOKEN")
        if not _token:
            raise Fail("set MAPBOX_TOKEN in the environment or in .env")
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
