from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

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


def _send(method, url, ok, params=None, **kwargs):
    try:
        r = requests.request(method, url, params={**(params or {}), "access_token": token()}, timeout=600, **kwargs)
    except requests.RequestException as e:
        raise Fail(f"{method.upper()} {url}: {type(e).__name__}")
    if r.status_code not in ok:
        raise Fail(f"{method.upper()} {url}: HTTP {r.status_code} {r.text.replace(token(), '[redacted]')[:500]}")
    return r


def api(method, url, ok=(200, 201, 204), params=None, **kwargs):
    r = _send(method, url, ok, params, **kwargs)
    if r.status_code == 404:
        return None
    return r.json() if r.content else {}


def get_all(url):
    """GET every page of a Mapbox list, following its Link: next header."""
    origin = urlsplit(url)[:2]
    items = []
    while url:
        r = _send("get", url, (200,))
        items += r.json()
        url = r.links.get("next", {}).get("url")
        if url:
            # The next link repeats the token; _send adds it again, and errors print the URL.
            parts = urlsplit(url)
            query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k != "access_token"]
            url = urlunsplit(parts._replace(query=urlencode(query)))
            if parts[:2] != origin:
                raise Fail(f"GET {url}: next page is not on {origin[0]}://{origin[1]}")
    return items
