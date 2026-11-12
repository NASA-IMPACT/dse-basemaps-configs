# /// script
# requires-python = ">=3.11"
# dependencies = ["requests>=2.31"]
# ///
import sys

import build
from common import ROOT, Fail, load_json, step
from mapbox import USERNAME, api

STYLES = "https://api.mapbox.com/styles/v1"
STEPS = 3


def read_build(name):
    styles = load_json(ROOT / "styles.json")
    if name not in styles:
        raise Fail(f"no style {name} in styles.json")
    if "id" not in styles[name]:
        raise Fail(f"styles.json {name} has no id")
    path = ROOT / f"build/{name}.json"
    if not path.exists():
        raise Fail(f"build/{name}.json not found; run scripts/build.py {name}")
    style = load_json(path)
    if style.get("name") != name:
        raise Fail(f"build/{name}.json is named {style.get('name')}, not {name}")
    return (styles[name]["id"], style), f"build/{name}.json → {styles[name]['id']}"


def update(style_id, style, suffix=""):
    r = api("patch", f"{STYLES}/{USERNAME}/{style_id}{suffix}", json=style)
    if len(r.get("layers", [])) != len(style["layers"]):
        raise Fail(f"Mapbox returned {len(r.get('layers', []))} layers, sent {len(style['layers'])}")
    return None, f"{len(style['layers'])} layers, modified {r.get('modified')}"


def push(name):
    build.build(name)
    style_id, style = step(f"{name} 1/{STEPS}", "read build", read_build, name)
    step(f"{name} 2/{STEPS}", "update draft", update, style_id, style, "/draft")
    step(f"{name} 3/{STEPS}", "update", update, style_id, style)


def main():
    if len(sys.argv) < 2:
        print("usage: uv run scripts/push.py <style> [style …]", file=sys.stderr)
        sys.exit(1)
    for name in sys.argv[1:]:
        push(name)


if __name__ == "__main__":
    main()
