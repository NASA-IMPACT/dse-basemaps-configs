# dse-basemaps-configs

Master copy of the team's Mapbox basemap styles and the boundary and
label data they share.  Git holds every part of every style once; `build.py`
combines them and `push.py` sends the full styles to Mapbox.

Apps load the built styles from Mapbox by URL (`mapbox://styles/teamimpact/<id>`);
nothing loads from this repository.  Only the styles in `styles.json` exist in
Mapbox; `bases/` are parts, not styles.

## Layout

| Path                  | Holds                                                                          |
|-----------------------|--------------------------------------------------------------------------------|
| `styles.json`         | Each live style: Mapbox style ID, basemap, theme                               |
| `overrides/`          | Optional `<style>.json` per style: layer changes for that style only           |
| `data/*.geojsonl`     | Border lines and label points from World Polygons and TIGER/Line (Git LFS)     |
| `data/recipes/`       | Mapbox Tiling Service recipe for each `data/*.geojsonl` tileset                |
| `shared/overlay.json` | Border and label layers, written once; colours are `$theme.<key>` placeholders |
| `shared/themes.json`  | Colours per look                                                               |
| `bases/`              | Basemap-only style JSON, one per look; the only copy, not a Mapbox style       |
| `scripts/`            | Install; extract and upload data; build, create and push styles                |

## Setup

1. Install `git-lfs`, `uv`, Node.js, `jq`, `curl` and `unzip`. On macOS:

   ```sh
   brew install git-lfs uv node jq
   ```

2. Set up Git LFS for this clone and install the Python packages and the style
   validator:

   ```sh
   ./scripts/bootstrap.sh
   ```

3. For the Mapbox scripts, create a token in the `teamimpact` account at
   [Access tokens](https://account.mapbox.com/access-tokens/) with the scopes
   below (it is shown only once), and put it in `.env` (gitignored):

   ```sh
   MAPBOX_TOKEN=<token>
   ```

   | Script                                    | Token scopes                                       |
   |-------------------------------------------|----------------------------------------------------|
   | `upload.py`                               | `tilesets:read`, `tilesets:write`, `tilesets:list` |
   | `push.py`, `create.py`                    | `styles:read`, `styles:write`                      |
   | `build.py`, `extract.py`, `extract_us.py` | none                                               |

Every script stops at the first error and exits with an error code.

## Styles

### Build

```sh
uv run scripts/build.py [style …]
```

Merges the base and `shared/overlay.json`, applies the style's overrides and
then the theme colours, validates, and writes `build/<style>.json`.  Fog comes
from the base; a `fog` in the theme replaces it.

### Push

```sh
uv run scripts/push.py <style> [style …]
```

Builds and validates the style first, so the push always matches the current
parts; if the build fails, nothing is sent.  Replaces both the Studio draft and
the published style, so Studio shows what is live.

### Create

1. Add the style to `styles.json` with a `base` and a `theme`, no `id`.
2. Run:

   ```sh
   uv run scripts/create.py <style>
   ```

3. Commit `styles.json`; `create.py` wrote the new `id` into it.

### Add a base

1. Write `bases/<base>.json`: basemap layers only, with country borders,
   country labels and state labels hidden.  Leave out `sprite`: no base layer
   shows an icon.
2. For a new look, add a theme to `shared/themes.json` with the same colour keys
   as `light`.
3. Commit `bases/<base>.json` and `shared/themes.json`.

### Change

| To change               | Edit                       | Then push              |
|-------------------------|----------------------------|------------------------|
| Borders or labels       | `shared/overlay.json`      | every style            |
| Colours                 | `shared/themes.json`       | styles with that theme |
| A style's base or theme | its entry in `styles.json` | that style             |
| A basemap               | `bases/<base>.json`        | styles on that base    |
| One style only          | `overrides/<style>.json`   | that style             |

Overrides are keyed by layer ID: `layout` and `paint` merge into the layer, any
other key (`filter`, `minzoom`, …) replaces it, and `$theme.<key>` colours work.
For example, `overrides/dse-test.json`:

```json
{
  "state-label": { "layout": { "visibility": "none" } }
}
```

Do not edit a live style in Studio; the next push overwrites it.

### Delete

1. Delete the style in Mapbox Studio.
2. Remove its entry from `styles.json` and commit.

## Data

| File                              | Made from              | Holds                                                         |
|-----------------------------------|------------------------|---------------------------------------------------------------|
| `data/lsib_borders.geojsonl`      | `DoS_LSIB_<ver>`       | Every border line, all fields                                 |
| `data/wp_labels.geojsonl`         | `DoS_WP_<ver>`         | One polylabel point per `Map_Label`, on its largest polygon   |
| `data/us_state_borders.geojsonl`  | `tl_<year>_us_state`   | One line per pair of US states that share an edge             |
| `data/us_county_borders.geojsonl` | `tl_<year>_us_county`  | One line per pair of counties in one state that share an edge |
| `data/us_state_labels.geojsonl`   | `tl_<year>_us_state`   | Census internal point per state and DC                        |
| `data/us_county_labels.geojsonl`  | `tl_<year>_us_county`  | Census internal point per county, territories included        |

Current data: World Polygons v11.4 BETA (24 Feb 2025); Census TIGER/Line 2026.
`<name>` is the same for the file, recipe `data/recipes/<name>.json`, tileset
source `teamimpact/<name>`, tileset `teamimpact.<name>` and `source-layer`.

### Get

```sh
git lfs pull
```

### Recreate from a new release

```sh
curl -L --create-dirs -o downloads/WorldPolygons.zip https://data.geodata.state.gov/WorldPolygons.zip
uv run scripts/extract.py
```

The download is 2.4 GB.

Only edges shared by two states, or by two counties in one state, are kept:
coastlines and the Canada and Mexico borders stay LSIB's.  Lines across lakes
and bays (Lake Michigan, Chesapeake Bay) are the boundaries Census records and
are kept.  Census boundaries are for statistics, not legal land descriptions.

Download the latest States (and equivalent) and Counties (and equivalent)
shapefiles from [TIGER/Line Shapefiles](https://www.census.gov/geographies/mapping-files/time-series/geo/tiger-line-file.html)
into `downloads/`, then run:

```sh
uv run scripts/extract_us.py
```

After either, update the "Current data" line above, then commit it with the
changed `data/*.geojsonl`.

### Upload

```sh
uv run scripts/upload.py <name> [name …]
```

Replaces tileset `teamimpact.<name>` in place and waits for the build.  Each
upload is billed.

Name only the datasets that changed, e.g. `uv run scripts/upload.py wp_labels`.
With no name it stops, so nothing in Mapbox is replaced by accident.

The source is uploaded before the recipe is validated: Mapbox's recipe check
also checks that the recipe's source exists, so on a first run it would reject
the recipe if it came first.  The live tileset changes only at publish.

## Borders and labels

Layer IDs follow `admin-<level>-<kind>`: level 0 is a country, 1 a state, 2 a
county; kind is `boundary` or `label`.  Apps toggle a level by its prefix
(`admin-1-`) and a kind by its suffix.

| Layer ID                        | Shows                                        |
|---------------------------------|----------------------------------------------|
| `admin-0-boundary-solid`        | International boundaries (LSIB Rank 1)       |
| `admin-0-boundary-dotted`       | Other lines of international separation (2)  |
| `admin-0-boundary-dotted-faint` | Special lines (3)                            |
| `admin-0-boundary-label`        | `LABEL` text along Rank 2 and 3 lines        |
| `admin-0-label`                 | Country and area names                       |
| `admin-1-boundary`              | US state borders                             |
| `admin-1-label`                 | US state names                               |
| `admin-2-boundary`              | US county borders                            |
| `admin-2-label`                 | US county names                              |

- Borders: solid line for `RANK` "1", dotted for `RANK` "2" and "3", with "3"
  in its own layer, thinner and fainter on every style: State's guide requires
  Rank 3 to be subordinate to Ranks 1 and 2.  `RANK` is text, so match `"2"`, not `2`.
- Labels use World Polygons `Map_Label` only (no `WP_Name` fallback), on one
  polylabel point per label (a label on several polygons goes on the largest),
  sized by `US_Recog`, from zoom 1 to 10.  Keep `Map_Label`'s case: capitals
  mark independent states, so do not add `text-transform`.
- Border labels: `LABEL` along `RANK` "2" and "3" lines from zoom 5, as State's
  LSIB guide requires where the scale allows.  Lines without `LABEL` stay
  unlabelled; never label from `NOTES`, `RANK` or the country codes.
- US borders: solid lines, state borders from zoom 3 and fainter county
  borders from zoom 7, both under the LSIB lines.
- US labels: TIGER `NAME` for states from zoom 3 and `NAMELSAD` for counties
  from zoom 7, so a county and a city with the same name stay apart
  ("Baltimore County", "Baltimore city").
- The basemap's own country borders, country names and state names are
  hidden; its major-city labels stay.
- Borders go under the basemap's labels; country labels go on top.
