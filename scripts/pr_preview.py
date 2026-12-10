# /// script
# requires-python = ">=3.11"
# dependencies = ["requests>=2.31"]
# ///
"""Create, update and delete a pull request's Mapbox preview styles, and keep
the PR's preview comment up to date.

  uv run scripts/pr_preview.py update <pr> <build_dir>
  uv run scripts/pr_preview.py delete <pr>
  uv run scripts/pr_preview.py cleanup <pr>   # delete, then delete the PR's preview artifacts
"""
import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote, urlencode

import build
from common import Fail, STYLES_DIR, load_json

STYLES = "https://api.mapbox.com/styles/v1"
HEADER = "### Mapbox previews for this PR"
NAME = r"[a-z0-9][a-z0-9-]*"


def studio_url(style_id):
    return f"https://console.mapbox.com/studio/styles/teamimpact/{style_id}/edit/"


def compare_url(live_id, preview_id, token):
    query = urlencode({"access_token": token, "before": f"teamimpact/{live_id}", "after": f"teamimpact/{preview_id}"}, safe="/")
    return f"https://agent.mapbox.com/tools/style-compare?{query}#4/39/-96"


def live_id(name):
    path = STYLES_DIR / f"{name}.json"
    return load_json(path).get("id") if path.exists() else None


def read_removed(build_dir):
    path = Path(build_dir) / "removed.txt"
    if not path.exists():
        return []
    names = [line.strip() for line in path.read_text().splitlines() if line.strip()]
    for name in names:
        if not re.fullmatch(NAME, name):
            raise Fail(f"bad style name {name}")
    return names


def render(previews, compare_token, removed=()):
    lines = [HEADER]
    for name, preview_id in sorted(previews.items()):
        links = []
        live = live_id(name)
        if live and compare_token:
            links.append(f"[compare]({compare_url(live, preview_id, compare_token)})")
        links.append(f"[preview]({studio_url(preview_id)})")
        if live:
            links.append(f"[live]({studio_url(live)})")
        lines.append(f"- `{name}`: " + " | ".join(links))
    if removed:
        if previews:
            lines.append("")
        lines.append("### To be deleted on merge")
        for name in sorted(removed):
            live = live_id(name)
            lines.append(f"- `{name}`: [live]({studio_url(live)})" if live else f"- `{name}`")
    if not previews and not removed:
        lines.append("No styles change; no previews.")
    return "\n".join(lines) + "\n"


def find_previews(pr):
    from mapbox import USERNAME, get_all

    pattern = re.compile(rf"({NAME})-pr-{pr}")
    found = {}
    for style in get_all(f"{STYLES}/{USERNAME}"):
        match = pattern.fullmatch(style.get("name", ""))
        if match:
            found[match.group(1)] = style["id"]
    return found


def real_ids():
    return {load_json(path).get("id") for path in STYLES_DIR.glob("*.json")}


def check_id(style_id, ids):
    if style_id in ids:
        raise Fail(f"{style_id} is a real style")


def update(pr, build_dir, existing):
    """Make the previews match build_dir; return {style name: preview id}."""
    from mapbox import USERNAME, api

    base = f"{STYLES}/{USERNAME}"
    stale = dict(existing)
    ids = real_ids()
    result = {}
    for path in sorted(Path(build_dir).glob("*.json")):
        name = path.stem
        if not re.fullmatch(NAME, name):
            raise Fail(f"bad style name {name}")
        style = {k: v for k, v in load_json(path).items() if k not in build.ACCOUNT_KEYS}
        style["name"] = f"{name}-pr-{pr}"
        style_id = stale.pop(name, None)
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
    delete_all(stale)
    return result


def delete_all(previews):
    from mapbox import USERNAME, api

    ids = real_ids()
    for style_id in previews.values():
        check_id(style_id, ids)
        api("delete", f"{STYLES}/{USERNAME}/{style_id}", ok=(200, 201, 204, 404))


def gh(*args):
    result = subprocess.run(["gh", *args], capture_output=True, text=True)
    if result.returncode != 0:
        raise Fail(f"gh {args[0]}: {result.stderr.strip()}")
    return result.stdout


def post_comment(pr, body, create=True):
    """Edit the PR's first preview comment, or add one when create is true."""
    repo = os.environ["GITHUB_REPOSITORY"]
    ids = gh("api", f"repos/{repo}/issues/{pr}/comments", "--paginate", "--jq",
             f'.[] | select(.user.login == "github-actions[bot]" and (.body | startswith("{HEADER}"))) | .id').split()
    if ids:
        gh("api", "-X", "PATCH", f"repos/{repo}/issues/comments/{ids[0]}", "-f", f"body={body}")
    elif create:
        gh("api", "-X", "POST", f"repos/{repo}/issues/{pr}/comments", "-f", f"body={body}")


def delete_artifacts(pr):
    """Delete the preview artifacts of the PR's Build runs; they are kept only to rerun a preview."""
    repo = os.environ["GITHUB_REPOSITORY"]
    branch = gh("api", f"repos/{repo}/pulls/{pr}", "--jq", ".head.ref").strip()
    shas = set(gh("api", f"repos/{repo}/pulls/{pr}/commits", "--paginate", "--jq", ".[].sha").split())
    runs = gh("api", f"repos/{repo}/actions/runs?event=pull_request&branch={quote(branch, safe='')}", "--paginate",
              "--jq", '.workflow_runs[] | select(.name == "Build") | "\\(.id) \\(.head_sha)"')
    for line in runs.splitlines():
        run_id, sha = line.split()
        if sha not in shas:
            continue
        artifacts = gh("api", f"repos/{repo}/actions/runs/{run_id}/artifacts", "--paginate",
                       "--jq", '.artifacts[] | select(.name == "preview" and .expired == false) | .id')
        for artifact in artifacts.split():
            gh("api", "-X", "DELETE", f"repos/{repo}/actions/artifacts/{artifact}")


def main():
    args = sys.argv[1:]
    shape = (len(args) == 3 and args[0] == "update") or (len(args) == 2 and args[0] in ("delete", "cleanup"))
    if not shape or not args[1].isdigit() or int(args[1]) < 1:
        print("usage: pr_preview.py update <pr> <build_dir> | delete <pr> | cleanup <pr>", file=sys.stderr)
        sys.exit(1)
    pr = int(args[1])
    try:
        existing = find_previews(pr)
        if args[0] == "update":
            build_dir = Path(args[2])
            previews = update(pr, build_dir, existing)
            removed = read_removed(build_dir)
            # A comment that already exists is always refreshed, so a rerun fixes stale links.
            post_comment(pr, render(previews, os.environ.get("MAPBOX_COMPARE_TOKEN"), removed), create=bool(previews or existing or removed))
        else:
            delete_all(existing)
            post_comment(pr, f"{HEADER}\nThe PR is closed; its previews are deleted.\n", create=bool(existing))
            if args[0] == "cleanup":
                delete_artifacts(pr)
    except Fail as e:
        print(f"pr_preview.py: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
