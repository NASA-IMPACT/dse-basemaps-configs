# /// script
# requires-python = ">=3.11"
# dependencies = ["requests>=2.31"]
# ///
import json
import sys

import build
import push
from common import ROOT, Fail, load_json, load_style, rel, step, style_path, write_atomic

STYLES = "https://api.mapbox.com/styles/v1"
STEPS = 3


def check_entry(name):
    entry = load_style(name)
    if "id" in entry:
        raise Fail(f"{name} already has id {entry['id']}; use scripts/push.py {name}")
    return None, f"{name} has no id"


def create_style(name):
    from mapbox import USERNAME, api, get_all

    style = load_json(ROOT / f"build/{name}.json")
    matches = [s for s in get_all(f"{STYLES}/{USERNAME}") if s.get("name") == name]
    if len(matches) > 1:
        ids = ", ".join(s.get("id", "?") for s in matches)
        raise Fail(f"{len(matches)} styles named {name} on Mapbox ({ids}); remove duplicates in Studio")
    if len(matches) == 1:
        style_id = matches[0]["id"]
        push.update(style_id, style, "/draft")
        _, message = push.update(style_id, style)
        return style_id, f"{style_id} (existing, updated), {message}"
    r = api("post", f"{STYLES}/{USERNAME}", json=style)
    if not r.get("id"):
        raise Fail(f"Mapbox returned no style id: {str(r)[:500]}")
    return r["id"], f"{r['id']}, {len(r.get('layers', []))} layers"


def record_id(name, style_id):
    entry = {"id": style_id, **load_style(name)}
    write_atomic(style_path(name), json.dumps(entry, indent=2, ensure_ascii=False) + "\n")
    return None, f"{rel(style_path(name))} id = {style_id}; commit it"


def create(name):
    step(f"{name} 1/{STEPS}", "check entry", check_entry, name)
    build.build(name)
    style_id = step(f"{name} 2/{STEPS}", "create", create_style, name)
    step(f"{name} 3/{STEPS}", "record id", record_id, name, style_id)


def main():
    if len(sys.argv) < 2:
        print("usage: uv run scripts/create.py <style> [style …]", file=sys.stderr)
        sys.exit(1)
    for name in sys.argv[1:]:
        create(name)


if __name__ == "__main__":
    main()
