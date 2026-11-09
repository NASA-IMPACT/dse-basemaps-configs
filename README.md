# dse-basemaps-configs

Master copy of the team's Mapbox basemap styles and the boundary and
label data they share.  Git holds every part of every style once; `build.py`
combines them and `push.py` sends the full styles to Mapbox.

## Layout

| Path                  | Holds                                                                          |
|-----------------------|--------------------------------------------------------------------------------|
| `styles.json`         | Each live style: Mapbox style ID, basemap, theme                               |
| `data/*.geojsonl`     | Border lines and label points from State's World Polygons (Git LFS)            |
| `data/recipes/`       | Mapbox Tiling Service recipes for the `lsib_borders` and `wp_labels` tilesets  |
| `shared/overlay.json` | Border and label layers, written once; colours are `$theme.<key>` placeholders |
| `shared/themes.json`  | Colours per look                                                               |
| `bases/`              | Basemap-only style JSON, one per look (pulled from Studio base styles)         |
| `scripts/`            | Install; extract and upload data; pull, build, create and push styles          |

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

   | Script                                 | Token scopes                                       |
   |----------------------------------------|----------------------------------------------------|
   | `upload.py`                            | `tilesets:read`, `tilesets:write`, `tilesets:list` |
   | `push.py`, `create.py`, `pull-base.sh` | `styles:read`, `styles:write`                      |
   | `build.py`, `extract.py`               | none                                               |

Every script stops at the first error and exits with an error code.

## Styles

### Build

```sh
uv run scripts/build.py [style …]
```

Merges the base, `shared/overlay.json` and the theme colours, validates, and
writes `build/<style>.json`.  Fog comes from the base; a `fog` in the theme
replaces it.

### Push

```sh
uv run scripts/push.py <style>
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

1. In Studio, make the basemap style, hide its country borders and country
   labels, and publish.
2. Add `"<base>": "<style id>"` to `bases.json`.
3. Run:

   ```sh
   ./scripts/pull-base.sh <base>
   ```

4. For a new look, add a theme to `shared/themes.json` with the same colour keys
   as `light`.
5. Commit `bases.json`, `bases/<base>.json` and `shared/themes.json`.

Never delete a base style in Studio: the styles built from it load its icons
(sprite), and deleting it deletes them.

### Change

| To change                   | Edit                                   | Then push         |
|-----------------------------|----------------------------------------|-------------------|
| Borders or labels           | `shared/overlay.json`                  | every style       |
| Colours                     | `shared/themes.json`                   | every style       |
| A style's base or theme     | its entry in `styles.json`             | that style        |
| A basemap                   | the base style in Studio, publish, then `./scripts/pull-base.sh <base>` | styles on that base |

Do not edit a live style in Studio; the next push overwrites it.

### Delete

1. Delete the style in Mapbox Studio.
2. Remove its entry from `styles.json` and commit.

## Data

| File                         | Made from        | Holds                                                       |
|------------------------------|------------------|-------------------------------------------------------------|
| `data/lsib_borders.geojsonl` | `DoS_LSIB_<ver>` | Every border line, all fields                               |
| `data/wp_labels.geojsonl`    | `DoS_WP_<ver>`   | One polylabel point per `Map_Label`, on its largest polygon |

Current data: World Polygons v11.4 BETA (24 Feb 2025).  `<name>` is the same for
the file, recipe `data/recipes/<name>.json`, tileset source `teamimpact/<name>`,
tileset `teamimpact.<name>` and `source-layer`.

### Get

```sh
git lfs pull
```

### Recreate from a new release

```sh
curl -L --create-dirs -o downloads/WorldPolygons.zip https://data.geodata.state.gov/WorldPolygons.zip
uv run scripts/extract.py
```

The download is 2.4 GB.  Update the "Current data" line above, then commit it
with the changed `data/*.geojsonl`.

### Upload

```sh
uv run scripts/upload.py [name …]
```

Replaces tileset `teamimpact.<name>` in place and waits for the build.  Each
upload is billed.

Name only the datasets that changed, e.g. `uv run scripts/upload.py wp_labels`.
With no name it rebuilds every dataset, changed or not, and each rebuild is
billed.

The source is uploaded before the recipe is validated: Mapbox's recipe check
also checks that the recipe's source exists, so on a first run it would reject
the recipe if it came first.  The live tileset changes only at publish.

## Borders and labels

- Borders: solid line for `RANK` "1", dotted for `RANK` "2" and "3". `RANK` is
  text, so match `"2"`, not `2`.
- Labels use World Polygons `Map_Label` only (no `WP_Name` fallback), on one
  polylabel point per label (a label on several polygons goes on the largest),
  sized by `US_Recog`, from zoom 1 to 10.  Keep `Map_Label`'s case: capitals
  mark independent states, so do not add `text-transform`.
- Border labels: `LABEL` along `RANK` "2" and "3" lines from zoom 5, as State's
  LSIB guide requires where the scale allows.  Lines without `LABEL` stay
  unlabelled; never label from `NOTES`, `RANK` or the country codes.
- The basemap's own country borders and country names are hidden; its
  major-city labels stay.
- Borders go under the basemap's labels; country labels go on top.
