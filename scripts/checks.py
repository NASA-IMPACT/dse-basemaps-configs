"""Rules about the style parts that Mapbox's validator cannot see.

The validator checks that a style is well formed.  These checks catch the
mistakes that produce a valid style which silently draws nothing: a layer
reading an attribute its tileset doesn't keep, a layer starting below the
zoom its tileset begins at, a look missing a colour, and so on.  Each failure
says which file to fix.
"""
import re

from common import ROOT, Fail, load_json

USERNAME = "teamimpact"
ADMIN_ID = re.compile(r"^admin-[0-9]-[a-z0-9]+(-[a-z0-9]+)*$")
REMOVED_BASEMAP_LAYERS = ("country-label", "state-label")
SPRITE_PREFIX = "mapbox://sprites/mapbox/"
COLOR_PREFIX = "$color."
TOKEN = re.compile(r"\{([^{}]+)\}")


def fail_all(problems, what):
    if problems:
        raise Fail(f"{len(problems)} problem(s) in {what}:\n" + "\n".join(f"  - {p}" for p in problems))


def check_basemap(look, basemap):
    where = f"looks/{look}/basemap.json"
    problems = []
    if "sprite" in basemap and not basemap["sprite"].startswith(SPRITE_PREFIX):
        problems.append(f"{where} has sprite {basemap['sprite']}; use a Mapbox sprite ({SPRITE_PREFIX}...), since a Studio sprite goes when its style is deleted")
    for layer in basemap.get("layers", []):
        layer_id = layer["id"]
        if layer_id.startswith("admin-"):
            problems.append(f"{where} has layer {layer_id}; the admin- prefix is for admin-layers.json, so delete or rename it")
        if layer_id in REMOVED_BASEMAP_LAYERS:
            problems.append(f"{where} has layer {layer_id}, which duplicates our admin labels; delete it")
    return problems


def check_admin_layers(admin_layers):
    problems = []
    sources = admin_layers.get("sources", {})
    for key, source in sources.items():
        url = f"mapbox://{USERNAME}.{key}"
        if source.get("url") != url:
            problems.append(f"source {key} has url {source.get('url')}; a source is named after its tileset, so use {url}")
        if not source.get("attribution"):
            problems.append(f"source {key} has no attribution")
        recipe_path = ROOT / f"data/recipes/{key}.json"
        if not recipe_path.exists():
            problems.append(f"source {key} has no recipe at data/recipes/{key}.json")
    for layer in admin_layers.get("layers", []):
        layer_id = layer["id"]
        if not ADMIN_ID.match(layer_id):
            problems.append(f"layer {layer_id} is not named admin-<level>-<kind>")
        source = layer.get("source")
        if source not in sources:
            problems.append(f"layer {layer_id} uses source {source}, which admin-layers.json does not define")
        elif layer.get("source-layer") != source:
            problems.append(f"layer {layer_id} has source-layer {layer.get('source-layer')}; use {source}, the same as its source")
    return problems


def check_colors(look, colors):
    """Every look must define the colours admin-layers.json uses, and the same keys as every other look."""
    wanted = {}
    for key in color_keys(load_json(ROOT / "admin-layers.json")):
        wanted.setdefault(key, set()).add("admin-layers.json")
    for path in sorted((ROOT / "looks").glob("*/admin-colors.json")):
        if path.parent.name != look:
            for key in load_json(path):
                wanted.setdefault(key, set()).add(f"looks/{path.parent.name}")
    return [
        f"looks/{look}/admin-colors.json is missing {key} (in {', '.join(sorted(wanted[key]))})"
        for key in sorted(wanted.keys() - colors.keys())
    ]


def check_parts(look, basemap, admin_layers, colors):
    problems = check_basemap(look, basemap) + check_admin_layers(admin_layers) + check_colors(look, colors)
    fail_all(problems, "the style parts")
    return None, f"look {look}, {len(admin_layers.get('layers', []))} admin layers"


def check_against_recipes(style, admin_sources):
    """Check each admin layer, after overrides, against the recipe of its tileset."""
    problems = []
    recipes = {}
    for layer in style["layers"]:
        source = layer.get("source")
        if source not in admin_sources:
            continue
        if source not in recipes:
            recipe = load_json(ROOT / f"data/recipes/{source}.json")
            recipes[source] = recipe.get("layers", {}).get(source)
            if recipes[source] is None:
                problems.append(f"data/recipes/{source}.json has no layer named {source}")
        recipe = recipes[source]
        if recipe is None:
            continue
        where = f"data/recipes/{source}.json"
        layer_min, recipe_min = layer.get("minzoom", 0), recipe.get("minzoom", 0)
        if layer_min < recipe_min:
            problems.append(
                f"layer {layer['id']} starts at zoom {layer_min}, but {where} starts at {recipe_min}, "
                f"so nothing draws below it; raise the layer's minzoom or lower the recipe's"
            )
        allowed = recipe.get("features", {}).get("attributes", {}).get("allowed_output")
        if allowed is not None:
            for attr in sorted(attributes_read(layer) - set(allowed)):
                problems.append(
                    f"layer {layer['id']} reads {attr}, which {where} does not keep; "
                    f"add it to allowed_output and run upload.py {source}"
                )
    fail_all(problems, "the admin layers")
    return len(recipes)


def attributes_read(layer):
    found = set()

    def walk(value):
        if isinstance(value, list):
            if len(value) == 2 and value[0] in ("get", "has", "!has") and isinstance(value[1], str):
                found.add(value[1])
            for item in value:
                walk(item)
        elif isinstance(value, dict):
            for item in value.values():
                walk(item)

    for key in ("filter", "layout", "paint"):
        walk(layer.get(key))
    for key in ("text-field", "icon-image"):
        value = layer.get("layout", {}).get(key)
        if isinstance(value, str):
            found.update(TOKEN.findall(value))
    return {name for name in found if not name.startswith("$")}


def color_keys(value):
    if isinstance(value, dict):
        for item in value.values():
            yield from color_keys(item)
    elif isinstance(value, list):
        for item in value:
            yield from color_keys(item)
    elif isinstance(value, str) and value.startswith(COLOR_PREFIX):
        yield value[len(COLOR_PREFIX):]
