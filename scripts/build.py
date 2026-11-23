# /// script
# requires-python = ">=3.11"
# ///
import copy
import json
import shutil
import subprocess
import sys
import tempfile

from common import ROOT, Fail, load_json, step, write_atomic

ACCOUNT_KEYS = ("created", "modified", "id", "owner", "draft", "visibility", "protected")
THEME_PREFIX = "$theme."
MAX_SOURCES = 15
MAX_BYTES = 1_000_000
VALIDATOR = "@mapbox/mapbox-gl-style-spec@14.33.0"
VALIDATE_TIMEOUT = 300
STEPS = 7


def load_parts(name):
    styles = load_json(ROOT / "styles.json")
    if name not in styles:
        raise Fail(f"no style {name} in styles.json")
    entry = styles[name]
    missing = {"base", "theme"} - entry.keys()
    if missing:
        raise Fail(f"styles.json {name} is missing {sorted(missing)}")
    base = load_json(ROOT / f"bases/{entry['base']}.json")
    themes = load_json(ROOT / "shared/themes.json")
    if entry["theme"] not in themes:
        raise Fail(f"no theme {entry['theme']} in shared/themes.json")
    overlay = load_json(ROOT / "shared/overlay.json")
    overrides_path = ROOT / f"overrides/{name}.json"
    overrides = load_json(overrides_path) if overrides_path.exists() else {}
    parts = (base, overlay, themes[entry["theme"]], overrides)
    return parts, f"bases/{entry['base']}.json, shared/overlay.json, theme {entry['theme']}"


def merge(name, base, overlay):
    style = {k: v for k, v in copy.deepcopy(base).items() if k not in ACCOUNT_KEYS}
    style["name"] = name
    sources = style.setdefault("sources", {})
    layers = style.setdefault("layers", [])
    for key, source in overlay.get("sources", {}).items():
        if key in sources:
            raise Fail(f"source {key} is in both the base and the overlay")
        sources[key] = copy.deepcopy(source)
    ids = {layer["id"] for layer in layers}
    first_label = next((i for i, layer in enumerate(layers) if layer["type"] == "symbol"), len(layers))
    for layer in overlay.get("layers", []):
        if layer["id"] in ids:
            raise Fail(f"layer {layer['id']} is in both the base and the overlay")
        if "source" in layer and layer["source"] not in sources:
            raise Fail(f"layer {layer['id']} uses source {layer['source']}, which no source defines")
        ids.add(layer["id"])
        if layer["type"] == "symbol":
            layers.append(copy.deepcopy(layer))
        else:
            layers.insert(first_label, copy.deepcopy(layer))
            first_label += 1
    n_overlay = len(overlay.get("layers", []))
    return style, f"{len(layers) - n_overlay} base + {n_overlay} overlay layers, {len(sources)} sources"


def apply_overrides(style, overrides):
    layers = {layer["id"]: layer for layer in style["layers"]}
    for layer_id, override in overrides.items():
        if layer_id not in layers:
            raise Fail(f"overrides names layer {layer_id}, which the style does not have")
        layer = layers[layer_id]
        for key, value in copy.deepcopy(override).items():
            if key in ("layout", "paint"):
                layer.setdefault(key, {}).update(value)
            else:
                layer[key] = value
    return style, f"{len(overrides)} layer(s)"


def apply_theme(style, theme):
    colors = theme.get("colors", {})
    used = set()

    def fill(value):
        if isinstance(value, dict):
            return {k: fill(v) for k, v in value.items()}
        if isinstance(value, list):
            return [fill(v) for v in value]
        if isinstance(value, str) and value.startswith(THEME_PREFIX):
            key = value[len(THEME_PREFIX):]
            if key not in colors:
                raise Fail(f"{value} has no colour in the theme")
            used.add(key)
            return colors[key]
        return value

    style["layers"] = fill(style["layers"])
    layers = {layer["id"]: layer for layer in style["layers"]}
    base_paint = fill(theme.get("base_paint", {}))
    for layer_id, paint in base_paint.items():
        if layer_id not in layers:
            raise Fail(f"base_paint names layer {layer_id}, which the style does not have")
        layers[layer_id].setdefault("paint", {}).update(paint)
    if "fog" in theme:
        style["fog"] = copy.deepcopy(theme["fog"])
    return style, f"{len(used)} colour(s), {len(base_paint)} base_paint layer(s)"


def check(style):
    if style.get("version") != 8:
        raise Fail(f"style version is {style.get('version')}, not 8")
    if len(style["sources"]) > MAX_SOURCES:
        raise Fail(f"{len(style['sources'])} sources; Mapbox allows {MAX_SOURCES}")
    text = json.dumps(style, ensure_ascii=False, indent=2) + "\n"
    size = len(text.encode("utf-8"))
    if size > MAX_BYTES:
        raise Fail(f"{size} bytes; Mapbox allows {MAX_BYTES}")
    return text, f"{size // 1024} KB"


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
    (base, overlay, theme, overrides), _ = load_parts(name)
    style, _ = merge(name, base, overlay)
    style, _ = apply_overrides(style, overrides)
    style, _ = apply_theme(style, theme)
    text, _ = check(style)
    return text


def build(name):
    (ROOT / f"build/{name}.json").unlink(missing_ok=True)
    base, overlay, theme, overrides = step(f"{name} 1/{STEPS}", "load parts", load_parts, name)
    style = step(f"{name} 2/{STEPS}", "merge", merge, name, base, overlay)
    style = step(f"{name} 3/{STEPS}", "apply overrides", apply_overrides, style, overrides)
    style = step(f"{name} 4/{STEPS}", "apply theme", apply_theme, style, theme)
    text = step(f"{name} 5/{STEPS}", "check", check, style)
    step(f"{name} 6/{STEPS}", "validate", validate, name, text)
    step(f"{name} 7/{STEPS}", "write", write, name, text)


def main():
    names = sys.argv[1:] or list(load_json(ROOT / "styles.json"))
    for name in names:
        build(name)


if __name__ == "__main__":
    main()
