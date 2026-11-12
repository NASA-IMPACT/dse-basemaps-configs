# dse-basemaps-configs

This repository is the master copy of the team's Mapbox basemap styles and of
the border and label data they share.  Each style is assembled from parts kept
in Git and then pushed to the `teamimpact` Mapbox account.  Apps load the
styles from Mapbox (`mapbox://styles/teamimpact/<id>`), never from this
repository.

## How a map is made

A map has two halves: the **data** (border lines and place names) and the
**style** (how they look).  Each half is built here and sent to Mapbox on its
own.

```mermaid
flowchart LR
  src["Data<br/>State Dept, Census"] -- "extract.py, upload.py" --> ts[("Mapbox tileset")]
  parts["Style parts<br/>base + overlay + theme"] -- "push.py" --> st[("Mapbox style")]
  ts -- "read by" --> st
  st --> apps["Apps"]
```

- **Data** comes from the State Department (country borders and names) and
  the Census Bureau (US states and counties).  `upload.py` turns each file
  into a Mapbox tileset.  This happens only when a new release comes out.
- **Style** is put together from three parts: a **base** (land, water,
  roads), the **overlay** (our borders and names, `shared/overlay.json`) and a
  **theme** (light, dark or satellite colours).  `push.py` builds the style
  and sends it to Mapbox.  This happens whenever the look changes.

Because the style only points to the tilesets, the two halves never touch:
pushing a style doesn't upload data, and uploading data doesn't change a
style.

## What's in the repo

| Path                   | What it is                                                                                         |
|------------------------|----------------------------------------------------------------------------------------------------|
| `styles.json`          | The live styles, each with its Mapbox `id`, `base` and `theme`; only these exist in Mapbox         |
| `bases/<base>.json`    | The basemap layers (land, water, roads, city labels) for one look; a part, not a Mapbox style      |
| `shared/overlay.json`  | Our border and label sources and layers, written once and shared by every style                    |
| `shared/themes.json`   | For each look, the `colors` that fill `$theme.<key>`, plus optional `base_paint` and `fog`         |
| `overrides/`           | An optional `<style>.json` with layer changes for that one style                                   |
| `data/*.geojsonl`      | The border lines and label points, stored in Git LFS                                               |
| `data/recipes/`        | The Mapbox Tiling Service recipe for each dataset, which sets its zooms and the attributes it keeps |
| `scripts/`             | `bootstrap.sh` for setup, `extract.py` and `extract_us.py` for data, `upload.py`, `build.py`, `push.py` and `create.py` |
| `build/`, `downloads/` | Generated files, ignored by Git                                                                    |

A dataset's `<name>` is the same everywhere it appears: in
`data/<name>.geojsonl`, in `data/recipes/<name>.json`, in the tileset
`teamimpact.<name>`, and as the overlay's source key and `source-layer`.

## Setup

1. Install `git-lfs`, `uv`, Node.js, `jq`, `curl` and `unzip`.  On macOS,
   `brew install git-lfs uv node jq` covers the ones that are missing.
2. Run `./scripts/bootstrap.sh` to set up Git LFS, the Python packages and the
   style validator, then run `git lfs pull` to fetch the data.
3. The scripts that talk to Mapbox need a token.  Create one in the
   `teamimpact` account at
   [Access tokens](https://account.mapbox.com/access-tokens/) with the scopes
   below, and put it in `.env` (which Git ignores) as `MAPBOX_TOKEN=<token>`.

   | Script                 | Token scopes                                       |
   |------------------------|----------------------------------------------------|
   | `push.py`, `create.py` | `styles:read`, `styles:write`                      |
   | `upload.py`            | `tilesets:read`, `tilesets:write`, `tilesets:list` |
   | the others             | none                                               |

Every script prints one line per step and stops at the first error.

## Changing how a map looks

| To change                  | Edit                                 | Then push             |
|----------------------------|--------------------------------------|-----------------------|
| Borders or names           | `shared/overlay.json`                | every style           |
| Colours of a look          | `colors` in `shared/themes.json`     | styles on that theme  |
| A base layer's paint       | `base_paint` in `shared/themes.json` | styles on that theme  |
| The basemap                | `bases/<base>.json`                  | styles on that base   |
| One style only             | `overrides/<style>.json`             | that style            |
| A style's base or theme    | its entry in `styles.json`           | that style            |

```sh
uv run scripts/push.py <style> [style …]
```

Overrides are keyed by layer ID: `layout` and `paint` merge into the layer,
any other key replaces it.  A `fog` in a theme replaces the base's fog.

Push to a test style first, check it in Studio, then push the live ones and
commit.  Never edit a style in Studio; the next push overwrites it.

## Getting new data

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

Then update "Current data" and commit.  Styles pick up new tilesets on their
own.  Uploads are billed; upload only what changed.

## Adding things

- **A layer:** add it to `shared/overlay.json` on an existing source, named
  `admin-<level>-<kind>`.  The attributes it reads must be in the recipe's
  `allowed_output`, and its `minzoom` not below the recipe's.  Push every
  style.
- **A dataset:** write `data/<name>.geojsonl`, copy a recipe to
  `data/recipes/<name>.json`, run `upload.py <name>`, add the source (with
  `attribution`) and its layers to the overlay, push every style.
- **A style:** add `"<style>": {"base": …, "theme": …}` to `styles.json` and
  run `uv run scripts/create.py <style>`; it creates the style and writes its
  `id`.  Commit.
- **A base:** export it from Studio to `bases/<base>.json` with
  `country-label` and `state-label` hidden and no `sprite`; add a theme with
  the same `colors` keys as `light`.

To delete a style, delete it in Studio and remove it from `styles.json`.

## Layers apps can turn on and off

Every layer is named `admin-<level>-<kind>`: level 0 is countries, 1 is US
states, 2 is US counties.  Match `admin-1-*` for all of states, or
`admin-*-label` for all our names (the base's own labels also end in
`-label`).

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


## Current data

World Polygons v11.4 BETA (24 Feb 2025) and Census TIGER/Line 2026.
