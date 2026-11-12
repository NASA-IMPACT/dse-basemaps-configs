# /// script
# requires-python = ">=3.11"
# dependencies = ["shapely>=2.0", "pyshp>=2.3"]
# ///
from collections import defaultdict

import shapefile
from shapely.geometry import MultiLineString, Point, shape
from shapely.ops import linemerge

from common import ROOT, Fail, rel, step
from extract import feature, one, unzip, write_geojsonl

DOWNLOADS = ROOT / "downloads"
STATE_ZIP = "tl_*_us_state.zip"
COUNTY_ZIP = "tl_*_us_county.zip"
LAST_STATE_FP = "56"


def read_zip(pattern):
    zip_path = one(DOWNLOADS.glob(pattern), pattern, DOWNLOADS)
    dest = zip_path.with_suffix("")
    unzip(zip_path, dest)
    shp = one(dest.glob("*.shp"), ".shp file", dest)
    with shapefile.Reader(str(shp)) as r:
        rows = [(sr.record.as_dict(), shape(sr.shape.__geo_interface__)) for sr in r.iterShapeRecords()]
    invalid = [rec["GEOID"] for rec, geom in rows if not geom.is_valid]
    if invalid:
        raise Fail(f"invalid geometries in {shp.name}: {invalid}")
    return rows, f"{len(rows)} shapes in {rel(shp)}"


def shared_edges(rows):
    owners = defaultdict(set)
    for i, (_, geom) in enumerate(rows):
        for poly in getattr(geom, "geoms", [geom]):
            for ring in (poly.exterior, *poly.interiors):
                coords = ring.coords
                for a, b in zip(coords, coords[1:]):
                    owners[(a, b) if a < b else (b, a)].add(i)
    pairs = defaultdict(list)
    for seg, ids in owners.items():
        if len(ids) == 2:
            a, b = sorted(rows[i][0]["GEOID"] for i in ids)
            pairs[(a, b)].append(seg)
    return pairs


def write_state_borders(states):
    stusps = {rec["GEOID"]: rec["STUSPS"] for rec, _ in states}
    pairs = shared_edges(states)

    def features():
        for (a, b), segs in sorted(pairs.items()):
            yield feature(linemerge(MultiLineString(segs)), {"STUSPS": f"{stusps[a]}|{stusps[b]}"})

    path, n = write_geojsonl("us_state_borders", features())
    return None, f"{n} lines → {rel(path)}"


def write_county_borders(counties):
    pairs = {k: v for k, v in shared_edges(counties).items() if k[0][:2] == k[1][:2]}

    def features():
        for (a, b), segs in sorted(pairs.items()):
            yield feature(linemerge(MultiLineString(segs)), {"GEOID": f"{a}|{b}"})

    path, n = write_geojsonl("us_county_borders", features())
    return None, f"{n} lines → {rel(path)}"


def internal_point(rec):
    return Point(float(rec["INTPTLON"]), float(rec["INTPTLAT"]))


def write_state_labels(states):
    def features():
        for rec, _ in sorted(states, key=lambda s: s[0]["GEOID"]):
            if rec["STATEFP"] <= LAST_STATE_FP:
                yield feature(internal_point(rec), {"NAME": rec["NAME"], "STUSPS": rec["STUSPS"]})

    path, n = write_geojsonl("us_state_labels", features())
    return None, f"{n} points → {rel(path)}"


def write_county_labels(counties, states):
    stusps = {rec["STATEFP"]: rec["STUSPS"] for rec, _ in states}

    def features():
        for rec, _ in sorted(counties, key=lambda c: c[0]["GEOID"]):
            yield feature(internal_point(rec), {
                "NAME": rec["NAME"],
                "NAMELSAD": rec["NAMELSAD"],
                "STUSPS": stusps[rec["STATEFP"]],
                "GEOID": rec["GEOID"],
            })

    path, n = write_geojsonl("us_county_labels", features())
    return None, f"{n} points → {rel(path)}"


STEPS = 6


def main():
    (ROOT / "data").mkdir(exist_ok=True)
    states = step(f"1/{STEPS}", "read states", read_zip, STATE_ZIP)
    counties = step(f"2/{STEPS}", "read counties", read_zip, COUNTY_ZIP)
    step(f"3/{STEPS}", "state borders", write_state_borders, states)
    step(f"4/{STEPS}", "county borders", write_county_borders, counties)
    step(f"5/{STEPS}", "state labels", write_state_labels, states)
    step(f"6/{STEPS}", "county labels", write_county_labels, counties, states)


if __name__ == "__main__":
    main()
