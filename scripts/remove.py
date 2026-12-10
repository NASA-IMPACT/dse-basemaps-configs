# /// script
# requires-python = ">=3.11"
# dependencies = ["requests>=2.31"]
# ///
"""Delete Mapbox styles whose style files a merge removed."""
import json
import re
import subprocess
import sys

from common import STYLES_DIR, Fail, load_json, step

STYLES = "https://api.mapbox.com/styles/v1"
NAME = r"[a-z0-9][a-z0-9-]*"


def real_ids():
    return {load_json(p).get("id") for p in STYLES_DIR.glob("*.json")} - {None, ""}


def remove(name, at):
    if not re.fullmatch(NAME, name):
        raise Fail(f"bad style name {name}")
    result = subprocess.run(["git", "show", f"{at}:styles/{name}.json"], capture_output=True, text=True)
    if result.returncode != 0:
        raise Fail(f"no styles/{name}.json at {at}")
    try:
        entry = json.loads(result.stdout)
    except json.JSONDecodeError as e:
        raise Fail(f"styles/{name}.json at {at} is not valid JSON: {e}")
    style_id = entry.get("id")
    if not style_id:
        return None, "skipped: no id"
    if style_id in real_ids():
        return None, "kept: id still in styles/"
    from mapbox import USERNAME, api

    reply = api("delete", f"{STYLES}/{USERNAME}/{style_id}", ok=(200, 201, 204, 404))
    return None, f"{style_id} (already gone)" if reply is None else style_id


def main():
    args = sys.argv[1:]
    if len(args) < 3 or args[0] != "--at" or not args[1]:
        print("usage: uv run scripts/remove.py --at <sha> <style> [style …]", file=sys.stderr)
        sys.exit(1)
    at = args[1]
    for name in args[2:]:
        step(f"{name} 1/1", "delete", remove, name, at)


if __name__ == "__main__":
    main()
