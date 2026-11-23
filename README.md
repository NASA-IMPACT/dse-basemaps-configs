# dse-basemaps-configs

The team's Mapbox basemaps: light, dark and satellite maps with country
borders and names from the U.S. Department of State, and US state and county
borders and names from the Census Bureau.  This repository is the master copy;
apps load the maps from Mapbox, never from here.

- **Using a map in an app?**  Read [Using the maps](#using-the-maps).
- **Changing how a map looks?**  Read [Changing the maps](#changing-the-maps).

## Using the maps

### Styles

| Style                | Look      | Mapbox URL                                             |
|----------------------|-----------|--------------------------------------------------------|
| `dse-test`           | light     | `mapbox://styles/teamimpact/cmuvgrn66001801rw9agg0hue` |
| `dse-dark-test`      | dark      | `mapbox://styles/teamimpact/cmw9mdld4001r01s1cn4g5ko0` |
| `dse-satellite-test` | satellite | `mapbox://styles/teamimpact/cmw9mdlzj001s01s19nzzgmu9` |

```js
new mapboxgl.Map({
  container: "map",
  style: "mapbox://styles/teamimpact/cmuvgrn66001801rw9agg0hue",
  accessToken: "<a public token from the teamimpact account>",
});
```

The borders and names live in private tilesets in the `teamimpact` account,
so the map needs a public (`pk.`) token from that account.  A token from
another account loads the base map but not our borders.

### Layers you can turn on and off

Every border and name layer we add is named `admin-<level>-<kind>`: level 0
is countries, 1 is US states and 2 is US counties.  Match `admin-1-*` for
everything about states, or `admin-*-label` for all our names.

| Layer                           | Shows                                 | Zoom |
|---------------------------------|---------------------------------------|------|
| `admin-0-boundary-solid`        | International borders                 | all  |
| `admin-0-boundary-dotted`       | Other lines of separation             | all  |
| `admin-0-boundary-dotted-faint` | Special lines                         | all  |
| `admin-0-boundary-label`        | Names along those lines               | 5+   |
| `admin-0-label`                 | Country names                         | 1–10 |
| `admin-1-boundary`              | State borders                         | 3+   |
| `admin-1-label`                 | State names                           | 3+   |
| `admin-2-boundary`              | County borders                        | 7+   |
| `admin-2-label`                 | County names, e.g. "Baltimore County" | 7+   |

```js
map.setLayoutProperty("admin-2-boundary", "visibility", "none");
```

The base map's own city labels also end in `-label`, so match on the
`admin-` prefix rather than the suffix alone.

### Credits

Each source carries its own attribution, which Mapbox shows in the map's
attribution control: "U.S. Department of State, LSIB", "U.S. Department of
State, World Polygons" and "U.S. Census Bureau, TIGER/Line®".  Keep that
control visible.

### Current data

World Polygons v11.4 BETA (24 Feb 2025) and Census TIGER/Line 2026.

## Changing the maps

### How a map is made

A map has two halves, built and sent to Mapbox separately:

```mermaid
flowchart LR
  src["Data<br/>State Dept, Census"] -- "extract.py, upload.py" --> ts[("Mapbox tileset")]
  parts["Style parts<br/>base + overlay + theme + override"] -- "push.py" --> st[("Mapbox style")]
  ts -- "read by" --> st
  st --> apps["Apps"]
```

- The **data** is the border lines and place names.  It changes only when
  the State Department or the Census Bureau publish a new release.
- The **style** says how everything looks.  It is put together from four
  parts:

  | Part         | File                     | What it holds                                                         |
  |--------------|--------------------------|-----------------------------------------------------------------------|
  | **base**     | `bases/<base>.json`      | Land, water, roads and city names, exported from Mapbox Studio        |
  | **overlay**  | `shared/overlay.json`    | Our borders and names; the same in every style                        |
  | **theme**    | `shared/themes.json`     | The colours for one look (light, dark, satellite)                     |
  | **override** | `overrides/<style>.json` | Optional tweaks to layers in one style only                           |

  `styles.json` lists each style with the base and theme it uses.

The style points to the data by name, so the two halves never touch: pushing
a style doesn't upload data, and uploading data doesn't change a style.

### How a style is put together

`build.py` (which `push.py` and the preview run for you) does these steps in
order:

1. Copy the base.
2. Add the overlay.  Its line layers go just below the base's first label
   layer, so roads and borders sit under all names.  Its label layers go on
   top of everything, so our names win when labels collide.
3. Apply the style's override, if there is one.
4. Fill in the theme: every `"$theme.<key>"` string anywhere in the style is
   replaced by `colors.<key>` from the theme.  Then the theme's `base_paint`
   is merged into base layers (it wins over an override on the same
   property), and its `fog`, if any, replaces the base's.
5. Check the style against Mapbox's limits and its style-spec validator, and
   write it to `build/<style>.json`.

### Setup

1. Install `git-lfs`, `uv`, Node.js, `jq`, `curl` and `unzip`.  On macOS,
   `brew install git-lfs uv node jq` covers the ones that are missing.
2. Run `./scripts/bootstrap.sh` to set up Git LFS, the Python packages and the
   style validator, then run `git lfs pull` to fetch the data.
3. Create tokens in the `teamimpact` account at
   [Access tokens](https://account.mapbox.com/access-tokens/) and put them in
   `.env` (which Git ignores):

   | Variable              | Used by                | Token                                                       |
   |-----------------------|------------------------|-------------------------------------------------------------|
   | `MAPBOX_PUBLIC_TOKEN` | `preview.py`           | the account's default public token (`pk.`)                  |
   | `MAPBOX_TOKEN`        | `push.py`, `create.py` | secret, with `styles:read` and `styles:write`               |
   | `MAPBOX_TOKEN`        | `upload.py`            | secret, with `tilesets:read`, `tilesets:write`, `tilesets:list` |

   ```sh
   MAPBOX_PUBLIC_TOKEN=pk.…
   MAPBOX_TOKEN=sk.…
   ```

   To try changes locally you only need the public token.

Every script prints one line per step and stops at the first error.

### Previewing changes

```sh
uv run scripts/preview.py [style]
```

This opens the map in your browser at <http://127.0.0.1:8000>.  Edit any
style part and save: the map rebuilds and reloads within a second, keeping
where you were looking.  Pick another style from the menu at the top left.
If a part is broken, the error shows in red at the bottom and the map keeps
the last good build.

The preview skips the style-spec validator to stay fast; `push.py` runs it.

### Changing how a map looks

| To change                  | Edit                                 | Affects               |
|----------------------------|--------------------------------------|-----------------------|
| Borders or names           | `shared/overlay.json`                | every style           |
| Colours of a look          | `colors` in `shared/themes.json`     | styles on that theme  |
| A base layer, for one look | `base_paint` in `shared/themes.json` | styles on that theme  |
| The basemap                | `bases/<base>.json`                  | styles on that base   |
| One style only             | `overrides/<style>.json`             | that style            |
| A style's base or theme    | its entry in `styles.json`           | that style            |

To find a layer's ID, look it up in `shared/overlay.json` (our layers) or the
base file (everything else), or click the layer in Mapbox Studio.

### Overrides

An override file is keyed by layer ID.  `layout` and `paint` are merged into
the layer one property at a time; any other key, such as `filter` or
`minzoom`, replaces the layer's own.  Values can use `"$theme.<key>"`.

Hide a layer:

```json
{
  "settlement-minor-label": { "layout": { "visibility": "none" } }
}
```

Recolour a layer and make it thicker:

```json
{
  "admin-1-boundary": {
    "paint": {
      "line-color": "#d4a017",
      "line-width": ["interpolate", ["linear"], ["zoom"], 3, 1, 16, 4]
    }
  }
}
```

Show a layer from a later zoom:

```json
{
  "admin-1-label": { "minzoom": 5 }
}
```

Overrides can't add, remove or reorder layers; change the overlay or the base
for that.  Property names and values are in the
[Mapbox style spec](https://docs.mapbox.com/style-spec/reference/layers/).

### Pushing to Mapbox

```sh
uv run scripts/push.py <style> [style …]
```

Push to a test style first, check it, then push the live ones and commit.
**Never edit a style in Studio**; the next push overwrites it.

### Getting new data

```sh
# Country borders and names (2.4 GB)
curl -L --create-dirs -o downloads/WorldPolygons.zip https://data.geodata.state.gov/WorldPolygons.zip
uv run scripts/extract.py
uv run scripts/upload.py lsib_borders wp_labels

# US states and counties: save the latest States and Counties zips from
# https://www.census.gov/geographies/mapping-files/time-series/geo/tiger-line-file.html
# into downloads/ (one year at a time)
uv run scripts/extract_us.py
uv run scripts/upload.py us_state_borders us_county_borders us_state_labels us_county_labels
```

Then update [Current data](#current-data) and commit.  Styles pick up new
tilesets on their own.  Uploads are billed; upload only what changed.

### Adding things

- **A layer:** add it to `shared/overlay.json` on an existing source, named
  `admin-<level>-<kind>`.  The attributes it reads must be in the recipe's
  `allowed_output`, and its `minzoom` not below the recipe's.  Push every
  style.
- **A dataset:** write `data/<name>.geojsonl`, copy a recipe to
  `data/recipes/<name>.json`, run `upload.py <name>`, add the source (with
  `attribution`) and its layers to the overlay, push every style.  A
  dataset's `<name>` is the same everywhere: the data file, the recipe, the
  tileset `teamimpact.<name>`, and the overlay's source key and
  `source-layer`.
- **A style:** add `"<style>": {"base": …, "theme": …}` to `styles.json` and
  run `uv run scripts/create.py <style>`; it creates the style and writes its
  `id`.  Add it to [Styles](#styles) and commit.
- **A base:** export it from Studio to `bases/<base>.json` with
  `country-label` and `state-label` hidden and no `sprite`; add a theme with
  the same `colors` keys as `light`.

To delete a style, delete it in Studio and remove it from `styles.json` and
[Styles](#styles).

### What's in the repo

| Path                   | What it is                                                                   |
|------------------------|------------------------------------------------------------------------------|
| `styles.json`          | Each style's Mapbox `id`, `base` and `theme`                                 |
| `bases/`               | One base per look; a part, not a complete Mapbox style                       |
| `shared/overlay.json`  | Our border and label sources and layers                                      |
| `shared/themes.json`   | Each look's `colors`, plus optional `base_paint` and `fog`                   |
| `overrides/`           | Optional per-style tweaks                                                    |
| `data/*.geojsonl`      | The border lines and label points, stored in Git LFS                         |
| `data/recipes/`        | The Mapbox Tiling Service recipe for each dataset: its zooms and attributes  |
| `scripts/`             | The scripts below                                                            |
| `build/`, `downloads/` | Generated files, ignored by Git                                              |

| Script          | Does                                                           |
|-----------------|----------------------------------------------------------------|
| `preview.py`    | Serves the styles locally and reloads on every change          |
| `build.py`      | Builds and validates styles into `build/`                      |
| `push.py`       | Builds styles and sends them to Mapbox                         |
| `create.py`     | Creates a new style in Mapbox and records its `id`             |
| `extract.py`    | Turns World Polygons into `lsib_borders` and `wp_labels`       |
| `extract_us.py` | Turns TIGER/Line states and counties into the four `us_*` sets |
| `upload.py`     | Sends a dataset to Mapbox as a tileset                         |
| `bootstrap.sh`  | One-time setup                                                 |

### Glossary

- **Admin level:** how far down a border is: 0 countries, 1 US states, 2 US
  counties.
- **LSIB:** the State Department's Large Scale International Boundaries, the
  official US view of where international borders run.
- **World Polygons:** the State Department dataset that contains the LSIB
  lines and the country areas we take names from.
- **TIGER/Line:** the Census Bureau's boundary files for US states and
  counties.
- **Tileset:** data stored in Mapbox and cut into map tiles; ours are
  `teamimpact.<name>`.
- **Recipe:** the settings Mapbox uses to make a tileset: which zooms it
  covers and which attributes it keeps.
- **Style:** the JSON document that tells a Mapbox map what to draw and how.
- **Draft:** the copy of a style that Studio edits; `push.py` updates both
  the draft and the published style.
