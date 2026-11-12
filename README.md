# dse-basemaps-configs

This repository is the master copy of the team's Mapbox basemap styles and of
the border and label data they share.  Each style is assembled from parts kept
in Git and then pushed to the `teamimpact` Mapbox account.  Apps load the
styles from Mapbox (`mapbox://styles/teamimpact/<id>`), never from this
repository.

## How it fits together

```
 data/*.geojsonl ──upload.py──▶ Mapbox tilesets (teamimpact.<name>)
                                        ▲ referenced as sources by
 bases/<base>.json ─┐                   │
 shared/overlay.json ┼─ build.py ─▶ build/<style>.json ─push.py─▶ Mapbox style <id>
 overrides/<style>   │
 shared/themes.json ─┘   (which base + theme: styles.json)
```

The repository runs two independent pipelines:

- **Data** turns border and label geometry into Mapbox tilesets.  It changes
  rarely, usually when a source publishes a new release.
- **Styles** combine the JSON parts into a full style.  They change whenever
  the look of the map changes.

A style refers to its tilesets only by URL, so pushing a style never
re-uploads data, and uploading data never changes a style.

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

## Building a style

```sh
uv run scripts/build.py [style …]     # builds every style if none is named; writes build/<style>.json
uv run scripts/push.py <style> […]    # builds, then replaces the Studio draft and the published style
```

`build.py` works through these steps in order:

1. It **loads** the style's entry in `styles.json`, its base, the overlay, its
   theme and its overrides, if it has any.
2. It **merges** the base and the overlay.  Overlay line layers go just below
   the base's first label (symbol) layer, and overlay symbol layers go on top
   of everything.  A source or layer ID that appears in both is an error.
3. It **applies the overrides** by layer ID.  `layout` and `paint` are merged
   into the layer, and any other key (`filter`, `minzoom`, …) replaces it.
4. It **applies the theme**.  Every `"$theme.<key>"` string becomes that
   theme's colour, `base_paint` merges paint into base layers by ID, and a
   `fog` in the theme replaces the base's fog.
5. It **checks** that the style is version 8, has at most 15 sources and is no
   larger than 1 MB, which are Mapbox's limits.
6. It **validates** the style with `@mapbox/mapbox-gl-style-spec`.
7. It **writes** `build/<style>.json`.

The resulting layer order, from bottom to top, looks like this for `dse-test`:

```
base fills/lines  →  admin-2/1/0 boundaries  →  base labels  →  admin-2/1/0 labels
```

Push every change to the test styles (`dse-test`, `dse-dark-test` and
`dse-satellite-test`) first, check each one in Studio, and only then push the
live styles.  Never edit a live style in Studio, because the next push
overwrites it.

## Layers

Layer IDs follow the pattern `admin-<level>-<kind>`, where level 0 is a
country, 1 a US state and 2 a US county, and the kind is `boundary` or
`label`.  An app can toggle a whole level by its prefix (for example
`admin-1-`) and a kind by its suffix.

| Layer ID                        | Source              | Shows                                         | Zoom |
|---------------------------------|---------------------|-----------------------------------------------|------|
| `admin-0-boundary-solid`        | `lsib_borders`      | International boundaries (`RANK` "1")         | all  |
| `admin-0-boundary-dotted`       | `lsib_borders`      | Other lines of separation (`RANK` "2")        | all  |
| `admin-0-boundary-dotted-faint` | `lsib_borders`      | Special lines (`RANK` "3"), thinner and fainter | all |
| `admin-0-boundary-label`        | `lsib_borders`      | `LABEL` text along Rank 2 and 3 lines         | 5+   |
| `admin-0-label`                 | `wp_labels`         | Country and area names, sized by `US_Recog`   | 1–10 |
| `admin-1-boundary`              | `us_state_borders`  | US state borders                              | 3+   |
| `admin-1-label`                 | `us_state_labels`   | State `NAME`                                  | 3+   |
| `admin-2-boundary`              | `us_county_borders` | County borders, fainter than state borders    | 7+   |
| `admin-2-label`                 | `us_county_labels`  | County `NAMELSAD`, e.g. "Baltimore County"    | 7+   |

Each base hides its own `country-label` and `state-label` so that ours
replace them, while its city labels stay.  Every overlay source names its
provider in `attribution`, which Mapbox shows in the map's credits; Census
requires the "U.S. Census Bureau" credit for TIGER/Line data.

State's LSIB guidance sets a few rules, and edits should keep them:

- Rank 3 lines must stay visually subordinate to Ranks 1 and 2.  `RANK` is
  stored as text, so filters must match `"2"`, not `2`.
- Country labels use `Map_Label` only, with no `WP_Name` fallback, and keep
  its case: capitals mark independent states, so do not add `text-transform`.
- Border labels come only from `LABEL`, never from `NOTES`, `RANK` or the
  country codes.

## How do I…

| Want to                                | Edit                                 | Then                         |
|----------------------------------------|--------------------------------------|------------------------------|
| Restyle a border or label (all styles) | the layer in `shared/overlay.json`   | push every style             |
| Change colours for a look              | `colors` in `shared/themes.json`     | push styles using that theme |
| Recolour a basemap layer for a look    | `base_paint` in `shared/themes.json` | push styles using that theme |
| Change a basemap (water, roads, …)     | `bases/<base>.json`                  | push styles on that base     |
| Tweak one style only                   | `overrides/<style>.json`             | push that style              |
| Switch a style's base or theme         | its entry in `styles.json`           | push that style              |

In each case, push with `uv run scripts/push.py <style> […]` and then commit.

For example, `overrides/dse-test.json` hides the labels of small towns:

```json
{ "settlement-minor-label": { "layout": { "visibility": "none" } } }
```

### Add a layer from existing data

Add a layer object to `shared/overlay.json` that uses one of the existing
sources, name it following `admin-<level>-<kind>`, and use `"$theme.<key>"`
for its colours.  Any attribute the layer reads must be listed in the recipe's
`allowed_output`, and its `minzoom` should not be lower than the recipe's.  If
it needs an attribute the tileset drops, add the attribute to the recipe and
re-upload the dataset as described below.  Then build and push every style.

### Add a new dataset

1. Write `data/<name>.geojsonl`, with one GeoJSON feature per line in
   EPSG:4326.  Ideally it comes from a function in `extract.py` or
   `extract_us.py`, so that it can be regenerated.  Git LFS stores it
   automatically.
2. Write `data/recipes/<name>.json` by copying an existing recipe.  It needs
   one layer named `<name>`, the source
   `mapbox://tileset-source/teamimpact/<name>`, its zooms, and the attributes
   to keep in `allowed_output`.
3. Run `uv run scripts/upload.py <name>`.  Each upload is billed.
4. Add a source `<name>` to `shared/overlay.json`, with
   `"url": "mapbox://teamimpact.<name>"` and an `attribution`, and add its
   layers.  Keep in mind that a style may have at most 15 sources.
5. Build and push every style, then commit.

### Refresh data from a new release

Only the datasets that changed need to be re-uploaded, and the styles do not
need to be pushed again.

- **World Polygons and LSIB** come in one 2.4 GB download:

  ```sh
  curl -L --create-dirs -o downloads/WorldPolygons.zip https://data.geodata.state.gov/WorldPolygons.zip
  uv run scripts/extract.py
  uv run scripts/upload.py lsib_borders wp_labels
  ```

- **US states and counties** come from the latest States and Counties
  shapefiles on the
  [TIGER/Line](https://www.census.gov/geographies/mapping-files/time-series/geo/tiger-line-file.html)
  page.  Save `tl_<year>_us_state.zip` and `tl_<year>_us_county.zip` into
  `downloads/` under their own names.  The script expects exactly one zip of
  each kind, so delete an older year's zips first.  Then run:

  ```sh
  uv run scripts/extract_us.py
  uv run scripts/upload.py us_state_borders us_county_borders us_state_labels us_county_labels
  ```

Afterwards, update "Current data" below and commit it together with the
changed `data/*.geojsonl`.

`upload.py` replaces the tileset `teamimpact.<name>` in place and waits for it
to publish.  It refuses to run without a name, so nothing is replaced by
accident.

### Add a style

1. Add `"<style>": { "base": "...", "theme": "..." }` to `styles.json`, without
   an `id`.
2. Run `uv run scripts/create.py <style>`.  It builds the style, creates it in
   Mapbox and writes the new `id` into `styles.json`.
3. Commit `styles.json`, along with `overrides/<style>.json` if the style has
   one.

### Add a base for a new look

1. Export the basemap from Studio into `bases/<base>.json`.  Keep only the
   basemap layers, hide `country-label` and `state-label`, leave out `sprite`,
   and make sure no source or layer ID clashes with the overlay.
2. Add a theme to `shared/themes.json` with the same `colors` keys as `light`.
3. Add a style that uses it, as described above.

### Delete a style

Delete the style in Mapbox Studio, remove its entry from `styles.json`, and
commit.

## Data

| Dataset             | Made from             | Holds                                                         |
|---------------------|-----------------------|---------------------------------------------------------------|
| `lsib_borders`      | `DoS_LSIB_<ver>`      | Every LSIB border line                                        |
| `wp_labels`         | `DoS_WP_<ver>`        | One polylabel point per `Map_Label`, on its largest polygon   |
| `us_state_borders`  | `tl_<year>_us_state`  | One line per pair of states that share an edge                |
| `us_county_borders` | `tl_<year>_us_county` | One line per pair of counties in one state that share an edge |
| `us_state_labels`   | `tl_<year>_us_state`  | The Census internal point of each state and DC                |
| `us_county_labels`  | `tl_<year>_us_county` | The Census internal point of each county, territories included |

**Current data:** World Polygons v11.4 BETA (24 Feb 2025) and Census
TIGER/Line 2026.

The US border files keep only the edges shared by two states, or by two
counties in the same state, so coastlines and the Canada and Mexico borders
come from LSIB instead.  Lines across lakes and bays are kept, because they
are the boundaries Census records; Census boundaries serve statistics and are
not legal land descriptions.
