# /// script
# requires-python = ">=3.11"
# ///
import copy
import json
import shutil
import subprocess
import sys
import tempfile

import checks
from common import ROOT, Fail, load_json, step, write_atomic

ACCOUNT_KEYS = ("created", "modified", "id", "owner", "draft", "visibility", "protected")
COLOR_PREFIX = "$color."
STYLE_KEYS = {"id", "look", "layer_overrides"}
MAX_SOURCES = 15
MAX_BYTES = 1_000_000
VALIDATOR = "@mapbox/mapbox-gl-style-spec@14.33.0"
VALIDATE_TIMEOUT = 300
STEPS = 8


def load_parts(name):
    styles = load_json(ROOT / "styles.json")
    if name not in styles:
        raise Fail(f"no style {name} in styles.json")
    entry = styles[name]
    if "look" not in entry:
        raise Fail(f"styles.json {name} has no look; set it to one of the folders in looks/")
    unknown = entry.keys() - STYLE_KEYS
    if unknown:
        raise Fail(f"styles.json {name} has unknown key(s) {sorted(unknown)}; allowed: {sorted(STYLE_KEYS)}")
    look = ROOT / "looks" / entry["look"]
    if not look.is_dir():
        raise Fail(f"no look {entry['look']}: looks/{entry['look']}/ does not exist")
    basemap = load_json(look / "basemap.json")
    colors = load_json(look / "admin-colors.json")
    admin_layers = load_json(ROOT / "admin-layers.json")
    parts = (entry["look"], basemap, admin_layers, colors, entry.get("layer_overrides", {}))
    return parts, f"look {entry['look']}, admin-layers.json"


def merge(name, basemap, admin_layers):
    style = {k: v for k, v in copy.deepcopy(basemap).items() if k not in ACCOUNT_KEYS}
    style["name"] = name
    sources = style.setdefault("sources", {})
    layers = style.setdefault("layers", [])
    for key, source in admin_layers.get("sources", {}).items():
        if key in sources:
            raise Fail(f"source {key} is in both the basemap and admin-layers.json")
        sources[key] = copy.deepcopy(source)
    ids = {layer["id"] for layer in layers}
    first_label = next((i for i, layer in enumerate(layers) if layer["type"] == "symbol"), len(layers))
    for layer in admin_layers.get("layers", []):
        if layer["id"] in ids:
            raise Fail(f"layer {layer['id']} is in both the basemap and admin-layers.json")
        if "source" in layer and layer["source"] not in sources:
            raise Fail(f"layer {layer['id']} uses source {layer['source']}, which no source defines")
        ids.add(layer["id"])
        if layer["type"] == "symbol":
            layers.append(copy.deepcopy(layer))
        else:
            layers.insert(first_label, copy.deepcopy(layer))
            first_label += 1
    n_admin = len(admin_layers.get("layers", []))
    return style, f"{len(layers) - n_admin} basemap + {n_admin} admin layers, {len(sources)} sources"


def apply_layer_overrides(style, overrides):
    layers = {layer["id"]: layer for layer in style["layers"]}
    for layer_id, override in overrides.items():
        if layer_id not in layers:
            raise Fail(f"layer_overrides names layer {layer_id}, which the style does not have")
        layer = layers[layer_id]
        for key, value in copy.deepcopy(override).items():
            if key in ("layout", "paint"):
                layer.setdefault(key, {}).update(value)
            else:
                layer[key] = value
    return style, f"{len(overrides)} layer(s)"


def fill_colors(style, colors):
    used = set()

    def fill(value):
        if isinstance(value, dict):
            return {k: fill(v) for k, v in value.items()}
        if isinstance(value, list):
            return [fill(v) for v in value]
        if isinstance(value, str) and value.startswith(COLOR_PREFIX):
            key = value[len(COLOR_PREFIX):]
            if key not in colors:
                raise Fail(f"{value} is not in the look's admin-colors.json")
            used.add(key)
            return colors[key]
        return value

    style["layers"] = fill(style["layers"])
    return style, f"{len(used)} colour(s)"


def check(style, admin_layers):
    n_recipes = checks.check_against_recipes(style, set(admin_layers.get("sources", {})))
    if style.get("version") != 8:
        raise Fail(f"style version is {style.get('version')}, not 8")
    if len(style["sources"]) > MAX_SOURCES:
        raise Fail(f"{len(style['sources'])} sources; Mapbox allows {MAX_SOURCES}")
    text = json.dumps(style, ensure_ascii=False, indent=2) + "\n"
    size = len(text.encode("utf-8"))
    if size > MAX_BYTES:
        raise Fail(f"{size} bytes; Mapbox allows {MAX_BYTES}")
    return text, f"{size // 1024} KB, {n_recipes} recipe(s)"


def validate(name, text):
    if shutil.which("npx") is None:
        raise Fail("npx not found; install Node.js")
    with tempfile.TemporaryDirectory() as tmp:
        path = f"{tmp}/{name}.json"
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        try:
            run = subprocess.run(
                ["npx", "--yes", "--package", VALIDATOR, "gl-style-validate", "--mapbox-api-supported", path],
                capture_output=True, text=True, timeout=VALIDATE_TIMEOUT,
            )
        except subprocess.TimeoutExpired:
            raise Fail(f"{VALIDATOR} did not finish in {VALIDATE_TIMEOUT} s")
    if run.returncode != 0:
        errors = (run.stdout + run.stderr).replace(path, f"{name}.json").strip()
        raise Fail(f"{VALIDATOR} rejected the style:\n{errors}")
    return None, VALIDATOR


def write(name, text):
    path = ROOT / f"build/{name}.json"
    write_atomic(path, text)
    return None, f"build/{name}.json"


def assemble(name):
    """Build the style quietly and without the validator; used by the preview."""
    (look, basemap, admin_layers, colors, overrides), _ = load_parts(name)
    checks.check_parts(look, basemap, admin_layers, colors)
    style, _ = merge(name, basemap, admin_layers)
    style, _ = apply_layer_overrides(style, overrides)
    style, _ = fill_colors(style, colors)
    text, _ = check(style, admin_layers)
    return text


def build(name):
    (ROOT / f"build/{name}.json").unlink(missing_ok=True)
    look, basemap, admin_layers, colors, overrides = step(f"{name} 1/{STEPS}", "load parts", load_parts, name)
    step(f"{name} 2/{STEPS}", "check parts", checks.check_parts, look, basemap, admin_layers, colors)
    style = step(f"{name} 3/{STEPS}", "merge", merge, name, basemap, admin_layers)
    style = step(f"{name} 4/{STEPS}", "layer overrides", apply_layer_overrides, style, overrides)
    style = step(f"{name} 5/{STEPS}", "fill colours", fill_colors, style, colors)
    text = step(f"{name} 6/{STEPS}", "check", check, style, admin_layers)
    step(f"{name} 7/{STEPS}", "validate", validate, name, text)
    step(f"{name} 8/{STEPS}", "write", write, name, text)


def main():
    names = sys.argv[1:] or list(load_json(ROOT / "styles.json"))
    for name in names:
        build(name)


if __name__ == "__main__":
    main()
