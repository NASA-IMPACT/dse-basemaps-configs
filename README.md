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
| `dse-light`          | light     | `mapbox://styles/teamimpact/cmufz9asp003u01qofj5nblco` |
| `dse-dark`           | dark      | `mapbox://styles/teamimpact/cmun6n9rh003901rzbejv0t2a` |
| `dse-satellite`      | satellite | `mapbox://styles/teamimpact/cmun3j3sm002e01rzb83jd0ol` |
| `dse-test`           | light     | `mapbox://styles/teamimpact/cmuvgrn66001801rw9agg0hue` |
| `dse-dark-test`      | dark      | `mapbox://styles/teamimpact/cmw9mdld4001r01s1cn4g5ko0` |
| `dse-satellite-test` | satellite | `mapbox://styles/teamimpact/cmw9mdlzj001s01s19nzzgmu9` |
| `air4us`             | dark      | `mapbox://styles/teamimpact/cmtkguotl00vu01s08are7fmi` |
| `disasters-tool`     | light     | `mapbox://styles/teamimpact/cmtkgxnfz007801s29xk147o5` |

```js
new mapboxgl.Map({
  container: "map",
  style: "mapbox://styles/teamimpact/cmuvgrn66001801rw9agg0hue",
  accessToken: "<a public token from the teamimpact account>",
});
```

The borders and names live in private tilesets in the `teamimpact` account,
so the map needs a public (`pk.`) token from that account.  A token from
another account loads the basemap but not our borders.

### Layers you can turn on and off

Every border and name layer we add is named `admin-<level>-<kind>`: level 0
is countries, 1 is US states and 2 is US counties.  Match `admin-1-*` for
everything about states, or `admin-*-label` for all our names.

| Layer                           | Shows                                 | Zoom |
|---------------------------------|---------------------------------------|------|
| `admin-0-boundary-bg`           | Glow under country borders (off)      | 4+   |
| `admin-0-boundary-solid`        | International borders                 | all  |
| `admin-0-boundary-dotted`       | Other lines of separation             | all  |
| `admin-0-boundary-dotted-faint` | Special lines                         | all  |
| `admin-0-boundary-label`        | Names along those lines               | 5+   |
| `admin-0-label`                 | Country names                         | 1–10 |
| `admin-1-boundary-bg`           | Glow under state borders (off)        | 8+   |
| `admin-1-boundary`              | State borders                         | 3+   |
| `admin-1-label`                 | State names                           | 3+   |
| `admin-2-boundary`              | County borders                        | 7+   |
| `admin-2-label`                 | County names, e.g. "Baltimore County" | 7+   |

```js
map.setLayoutProperty("admin-2-boundary", "visibility", "none");
```

The basemap's own city labels also end in `-label`, so match on the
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
  parts["Style parts<br/>look + admin layers + layer overrides"] -- "push.py" --> st[("Mapbox style")]
  ts -- "read by" --> st
  st --> apps["Apps"]
```

- The **data** is the border lines and place names.  It changes only when
  the State Department or the Census Bureau publish a new release.
- The **style** says how everything looks.  A style is **a look plus our
  admin layers, with optional changes for that one style**:

  | Part                | File                                       | What it holds                                                                      |
  |---------------------|--------------------------------------------|------------------------------------------------------------------------------------|
  | **basemap**         | `looks/<look>/basemap.json`                | Land, water, roads and city names, with their colours; exported from Mapbox Studio |
  | **admin colours**   | `looks/<look>/admin-colors.json`           | The colours of our borders and names in this look                                  |
  | **admin layers**    | `admin-layers.json`                        | Our borders and names; the same in every style                                     |
  | **layer overrides** | `layer_overrides` in `styles/<style>.json` | Optional changes to any layer, for one style only                                  |

  A **look** (light, dark, satellite) is a folder holding a basemap and its
  admin colours.  Each style is a file `styles/<style>.json` holding its
  Mapbox `id`, its `look` and any `layer_overrides`; the file name is the
  style name.

The style points to the data by name, so the two halves never touch: pushing
a style doesn't upload data, and uploading data doesn't change a style.

### Why the admin colours are separate

The admin layers are written once and shared by every look, so they can't
hold one fixed colour.  Instead they say `"$color.border"` or
`"$color.label"`, and each look's `admin-colors.json` supplies the value.
Keeping these colours out of `basemap.json` also means they survive when the
basemap is exported from Studio again.

`label` and `label_halo` are copied from the basemap's own label colours so
our names match its city names.  If you change the basemap's label colours,
change them in `admin-colors.json` too.

### How a style is put together

`build.py` (which `push.py` and the preview run for you) does these steps in
order:

1. Check the parts against the rules in [Adding things](#adding-things).
2. Copy the look's basemap and add the admin layers.  Their line layers go
   just below the basemap's first label layer, so roads and borders sit under
   all names.  Their label layers go on top of everything, so our names win
   when labels collide.
3. Apply the style's `layer_overrides`, if any.
4. Replace every `"$color.<key>"` with `<key>` from the look's
   `admin-colors.json`.
5. Check each admin layer against its tileset's recipe, check the style
   against Mapbox's limits and its style-spec validator, and write it to
   `build/<style>.json`.

A failed check lists every problem it found and the file to fix.

Because layer overrides come before step 4, a literal colour in a layer
override replaces the `$color.` placeholder for that layer, and a layer
override can also use `"$color.<key>"` itself.

### Setup

1. Install `git-lfs`, `uv`, Node.js, `jq`, `curl` and `unzip`.  On macOS,
   `brew install git-lfs uv node jq` covers the ones that are missing.
2. Run `./scripts/bootstrap.sh` to set up Git LFS, the Python packages and the
   style validator, then run `git lfs pull` to fetch the data.
3. Create tokens in the `teamimpact` account at
   [Access tokens](https://account.mapbox.com/access-tokens/) and put them in
   `.env` (which Git ignores):

   | Variable              | Used by                | Token                                                          |
   |-----------------------|------------------------|----------------------------------------------------------------|
   | `MAPBOX_PUBLIC_TOKEN` | `preview.py`           | the account's default public token (`pk.`)                     |
   | `MAPBOX_TOKEN`        | `push.py`, `create.py` | secret, with `styles:read`, `styles:write` and `styles:list`   |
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

This opens the map in your browser at <http://127.0.0.1:8000>.  Edit
anything in `styles/`, `admin-layers.json` or anything in `looks/` and save: the map
rebuilds and reloads within a second, keeping where you were looking.  Pick another style from the menu at the top left.
If a part is broken, the error shows in red at the bottom and the map keeps
the last good build.

The preview runs the same checks as `build.py` except the style-spec
validator, to stay fast; `push.py` runs it.

### Changing how a map looks

Pick where to edit by how many styles should change:

| Change applies to         | Edit                                              |
|---------------------------|---------------------------------------------------|
| Every style               | `admin-layers.json`                               |
| Every style with one look | `looks/<look>/basemap.json` or `admin-colors.json` |
| One style                 | `layer_overrides` in `styles/<style>.json`        |

To find a layer's ID, look it up in `admin-layers.json` (our layers) or the
look's `basemap.json` (everything else), or click the layer in Mapbox Studio.

### Layer overrides

`layer_overrides` is keyed by layer ID and can change any layer in the style,
from the basemap or the admin layers.  `layout` and `paint` are merged into
the layer one property at a time; any other key, such as `filter` or
`minzoom`, replaces the layer's own.

Hide a layer:

```json
"dse-test": {
  "id": "…",
  "look": "light",
  "layer_overrides": {
    "settlement-minor-label": { "layout": { "visibility": "none" } }
  }
}
```

Recolour a layer and make it thicker:

```json
"layer_overrides": {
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
"layer_overrides": {
  "admin-1-label": { "minzoom": 5 }
}
```

Layer overrides can't add, remove or reorder layers; change `admin-layers.json`
or the basemap for that.  Property names and values are in the
[Mapbox style spec](https://docs.mapbox.com/style-spec/reference/layers/).

### Publishing to Mapbox

Preview the change locally, open a pull request, and merge it once it is
reviewed.  The pull request's `build` check lists the styles whose built JSON
the merge changes (noting any new style to be created and any style to be
deleted); those are the styles it will publish.  A change to a shared
file (a look, `admin-layers.json`, the scripts) can list several styles.

For a PR from this repository into `main`, `preview.yml` creates a separate
preview style named `<style>-pr-<n>` for each changed style. A PR comment links
to the Mapbox compare page and to both styles in Studio (or only the preview
link for a new style), and lists any styles to be deleted on merge; each push
updates the previews. They are deleted when the PR closes or when the merge's
publish run ends, even if publishing fails. PRs from forks get no preview. Do
not name real styles `<x>-pr-<n>`: the workflow treats those names as previews.

After the merge, `Publish to Mapbox` (`.github/workflows/publish.yml`) builds
every style before and after the merge and sorts the styles into three lists
that never overlap, each handled by one step:

- **new**: the build changed and the file has no `id`.  *Create new styles*
  runs `create.py`, which creates the style on Mapbox (or, when
  reusing a single existing Mapbox style with the same name, sends the build
  to it) and writes the `id` into the file.
- **changed**: the build changed and the file has an `id`.  *Update changed
  styles* runs `push.py`, which sends the build to that style.
- **removed**: the merge deleted the file, and its `id` is in no file after the
  merge (so renaming a file deletes nothing).  *Delete removed styles* runs
  `remove.py`, which deletes that style from Mapbox.

The run waits until an approver of the `main` environment (for now
`slesaad` and `ram-sharan25`) opens the run and chooses to approve it; whoever
merged the PR cannot approve its run.  Publishing stops at the first error; the
styles before it stay published.  When the run creates new styles, it opens a
follow-up id PR that records their Mapbox ids in `styles/`.  Select **Approve
workflows to run** in this PR to start its build check; merging it publishes
nothing.

To publish by hand, for example after a failed publish or a style edited in
Studio, open `Publish to Mapbox` in the Actions tab, choose **Run workflow**
on `main`, and type the style names.  This too waits for approval.  The typed
names go into the changed list, so manual runs never create or delete styles.
Runs on any other branch publish nothing.

`uv run scripts/create.py <style> [style …]` and
`uv run scripts/push.py <style> [style …]` still work from your machine with a
`MAPBOX_TOKEN` in `.env`.
**Never edit a style in Studio**; the next publish overwrites it.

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

`build.py` checks every rule below and stops with a message naming the file
to fix, so you don't need to memorise them.  GitHub runs it, with the tests
in `tests/`, on every pull request.

- **A layer:** add it to `admin-layers.json` on an existing source, named
  `admin-<level>-<kind>`.  The attributes it reads must be in the recipe's
  `allowed_output`, and its `minzoom` not below the recipe's.  Merging it
  publishes every style it changes; the `build` check lists them.
- **A dataset:** write `data/<name>.geojsonl`, copy a recipe to
  `data/recipes/<name>.json`, run `upload.py <name>`, add the source (with
  `attribution`) and its layers to `admin-layers.json`, and merge it; that
  publishes every style it changes.  A
  dataset's `<name>` is the same everywhere: the data file, the recipe, the
  tileset `teamimpact.<name>`, and the source key and
  `source-layer`.
- **A style:** write `{"look": "<look>"}` to `styles/<style>.json`, add it
  to [Styles](#styles), and open a PR.  After merge and approval, the workflow
  creates the style on Mapbox and opens an id PR with its `id`; select
  **Approve workflows to run** in this PR to start its build check, then merge
  it (or run `uv run scripts/create.py <style>` locally to create it before
  committing).
- **A look:** make a folder `looks/<look>/`.  Export the basemap from Studio
  to `basemap.json`, delete `country-label` and `state-label`, and write
  `admin-colors.json` with the same keys as `looks/light/admin-colors.json`.
  A `sprite` must be a Mapbox one (`mapbox://sprites/mapbox/…`); a Studio
  sprite goes when its style is deleted.

To delete a style, delete `styles/<style>.json` and its [Styles](#styles) entry
in a PR; after merge and approval it is deleted from Mapbox.

### What's in the repo

| Path                   | What it is                                                                   |
|------------------------|------------------------------------------------------------------------------|
| `styles/<style>.json`  | One file per style: its Mapbox `id`, `look` and optional `layer_overrides`   |
| `looks/<look>/`        | One folder per look: `basemap.json` and `admin-colors.json`                  |
| `admin-layers.json`    | Our border and label sources and layers, shared by every style               |
| `data/*.geojsonl`      | The border lines and label points, stored in Git LFS                         |
| `data/recipes/`        | The Mapbox Tiling Service recipe for each dataset: its zooms and attributes  |
| `scripts/`             | The scripts below; `checks.py` holds the rules `build.py` enforces           |
| `tests/`               | Tests that break each rule and expect `build.py` to catch it                 |
| `build/`, `downloads/` | Generated files, ignored by Git                                              |

| Script          | Does                                                           |
|-----------------|----------------------------------------------------------------|
| `preview.py`    | Serves the styles locally and reloads on every change          |
| `pr_preview.py` | Creates and deletes PR preview styles and renders their links  |
| `build.py`      | Builds and validates styles into `build/`                      |
| `push.py`       | Builds styles and sends them to Mapbox                         |
| `changed.py`    | Lists the new, changed and removed styles, for the workflows   |
| `build_at.sh`   | Builds every style at another commit                           |
| `create.py`     | Creates a new style in Mapbox and records its `id`             |
| `remove.py`     | Deletes removed styles from Mapbox by their prior `id`         |
| `extract.py`    | Turns World Polygons into `lsib_borders` and `wp_labels`       |
| `extract_us.py` | Turns TIGER/Line states and counties into the four `us_*` sets |
| `upload.py`     | Sends a dataset to Mapbox as a tileset                         |
| `bootstrap.sh`  | One-time setup                                                 |

### Glossary

- **Look:** a basemap and the colours of our layers on it: light, dark or
  satellite.
- **Admin layers:** our border and name layers, named `admin-<level>-<kind>`.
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
