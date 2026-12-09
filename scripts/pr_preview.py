# /// script
# requires-python = ">=3.11"
# dependencies = ["requests>=2.31"]
# ///
"""Create and report Mapbox preview styles for a pull request."""
import os
import re
import sys
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import build
from common import Fail, STYLES_DIR, load_json


def studio_url(style_id):
    return f"https://console.mapbox.com/studio/styles/teamimpact/{style_id}/edit/"


def compare_url(live_id, preview_id, token):
    query = urlencode({"access_token": token, "before": f"teamimpact/{live_id}", "after": f"teamimpact/{preview_id}"}, safe="/")
    return f"https://agent.mapbox.com/tools/style-compare?{query}#4/39/-96"


def render(pr, previews, live, compare_token):
    lines = ["### Mapbox previews for this PR"]
    for name, preview_id in sorted(previews.items()):
        links = []
        live_id = live.get(name)
        if live_id and compare_token:
            links.append(f"[compare]({compare_url(live_id, preview_id, compare_token)})")
        links.append(f"[preview]({studio_url(preview_id)})")
        if live_id:
            links.append(f"[live]({studio_url(live_id)})")
        lines.append(f"- `{name}`: " + " | ".join(links))
    if not previews:
        lines.append("No styles change; no previews.")
    return "\n".join(lines) + "\n"


def find_previews(pr):
    import mapbox
    import requests

    base = f"https://api.mapbox.com/styles/v1/{mapbox.USERNAME}"
    url = base
    found = {}
    pattern = re.compile(rf"([a-z0-9][a-z0-9-]*)-pr-{pr}")
    while url:
        parts = urlsplit(url)
        if (parts.scheme, parts.netloc, parts.path) != ("https", "api.mapbox.com", f"/styles/v1/{mapbox.USERNAME}"):
            raise Fail("GET styles: invalid pagination URL")
        query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k != "access_token"]
        url = urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), ""))
        token = mapbox.token()
        try:
            response = requests.get(url, params={"access_token": token}, timeout=600)
        except requests.RequestException as e:
            raise Fail(f"GET {url}: {type(e).__name__}")
        if response.status_code != 200:
            raise Fail(f"GET {url}: HTTP {response.status_code} {response.text[:500].replace(token, '[redacted]')}")
        for style in response.json():
            match = pattern.fullmatch(style.get("name", ""))
            if match:
                found[match.group(1)] = style["id"]
        url = response.links.get("next", {}).get("url")
    return found


def real_ids():
    return {load_json(path).get("id") for path in STYLES_DIR.glob("*.json")}


def check_id(style_id, ids):
    if style_id in ids:
        raise Fail(f"{style_id} is a real style")


def update(pr, build_dir, existing=None):
    from mapbox import api, USERNAME

    base = f"https://api.mapbox.com/styles/v1/{USERNAME}"
    existing = dict(find_previews(pr) if existing is None else existing)
    ids = real_ids()
    result = {}
    for path in sorted(Path(build_dir).glob("*.json")):
        name = path.stem
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", name):
            raise Fail(f"bad style name {name}")
        style = {k: v for k, v in load_json(path).items() if k not in build.ACCOUNT_KEYS}
        style["name"] = f"{name}-pr-{pr}"
        style_id = existing.pop(name, None)
        if style_id:
            check_id(style_id, ids)
            reply = api("patch", f"{base}/{style_id}/draft", json=style, ok=(200, 201, 204, 404))
            if reply is not None:
                reply = api("patch", f"{base}/{style_id}", json=style, ok=(200, 201, 204, 404))
            if reply is None:
                style_id = None
        if not style_id:
            style_id = api("post", base, json=style)["id"]
        result[name] = style_id
    for style_id in existing.values():
        check_id(style_id, ids)
        api("delete", f"{base}/{style_id}", ok=(200, 201, 204, 404))
    return result


def delete_all(pr, existing=None):
    from mapbox import api, USERNAME

    ids = real_ids()
    for style_id in (find_previews(pr) if existing is None else existing).values():
        check_id(style_id, ids)
        api("delete", f"https://api.mapbox.com/styles/v1/{USERNAME}/{style_id}", ok=(200, 201, 204, 404))
    return {}


def main():
    args = sys.argv[1:]
    if not ((len(args) == 4 and args[0] == "update") or (len(args) == 3 and args[0] == "delete")) or not args[1].isdigit() or int(args[1]) < 1:
        print("usage: pr_preview.py update <pr> <build_dir> <comment_out> | delete <pr> <comment_out>", file=sys.stderr)
        sys.exit(1)
    try:
        pr = int(args[1])
        existing = find_previews(pr)
        if args[0] == "update":
            previews = update(pr, Path(args[2]), existing)
        else:
            previews = delete_all(pr, existing)
        if previews or existing:
            live = {}
            for name in previews:
                path = STYLES_DIR / f"{name}.json"
                if path.exists():
                    live_id = load_json(path).get("id")
                    if live_id:
                        live[name] = live_id
            Path(args[-1]).write_text(render(pr, previews, live, os.environ.get("MAPBOX_COMPARE_TOKEN")), encoding="utf-8")
    except Fail as e:
        print(f"pr_preview.py: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
