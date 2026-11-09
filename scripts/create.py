# /// script
# requires-python = ">=3.11"
# dependencies = ["requests>=2.31"]
# ///
import json
import sys

import build
from common import ROOT, Fail, load_json, step, write_atomic
from mapbox import USERNAME, api

STYLES = "https://api.mapbox.com/styles/v1"
STEPS = 3


def check_entry(name):
    styles = load_json(ROOT / "styles.json")
    if name not in styles:
        raise Fail(f"no style {name} in styles.json; add it with a base and a theme")
    if "id" in styles[name]:
        raise Fail(f"{name} already has id {styles[name]['id']}; use scripts/push.py {name}")
    return None, f"{name} has no id"


def create_style(name):
    style = load_json(ROOT / f"build/{name}.json")
    r = api("post", f"{STYLES}/{USERNAME}", json=style)
    if not r.get("id"):
        raise Fail(f"Mapbox returned no style id: {str(r)[:500]}")
    return r["id"], f"{r['id']}, {len(r.get('layers', []))} layers"


def record_id(name, style_id):
    styles = load_json(ROOT / "styles.json")
    styles[name] = {"id": style_id, **styles[name]}
    lines = [f"  {json.dumps(k)}: {{ {json.dumps(v, ensure_ascii=False)[1:-1]} }}" for k, v in styles.items()]
    write_atomic(ROOT / "styles.json", "{\n" + ",\n".join(lines) + "\n}\n")
    return None, f"styles.json {name}.id = {style_id}; commit it"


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
