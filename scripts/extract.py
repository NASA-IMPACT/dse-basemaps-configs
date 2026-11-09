# /// script
# requires-python = ">=3.11"
# dependencies = ["shapely>=2.0"]
# ///
import hashlib
import json
import re
import shutil
import sqlite3
import subprocess
import sys
import zipfile
from contextlib import closing
from pathlib import Path

from shapely import from_wkb
from shapely.geometry import Polygon, mapping
from shapely.ops import polylabel

from common import ROOT, Fail, rel, step

DEFAULT_ZIP = ROOT / "downloads/WorldPolygons.zip"
DECIMALS = 6


def unzip_outer(zip_path):
    if not zip_path.exists():
        raise Fail(f"{zip_path} not found; download World Polygons first")
    n = unzip(zip_path, zip_path.parent)
    folder = one(zip_path.parent.glob("WorldPolygons"), "WorldPolygons/ folder", zip_path.parent)
    return folder, f"{n} new file(s) in {rel(folder)}"


def verify_hash(folder):
    inner = one(folder.glob("WorldPolygon*.zip"), "inner zip", folder)
    hash_file = one(folder.glob("*HASH*.txt"), "HASH .txt file", folder)
    found = re.findall(r"\b[0-9A-Fa-f]{64}\b", hash_file.read_text(errors="replace"))
    if len(found) != 1:
        raise Fail(f"expected one SHA256 hash in {hash_file.name}, found {len(found)}")
    sha = hashlib.sha256()
    with inner.open("rb") as f:
        while chunk := f.read(1 << 20):
            sha.update(chunk)
    if sha.hexdigest() != found[0].lower():
        raise Fail(f"{inner.name} SHA256 {sha.hexdigest()} does not match {hash_file.name} {found[0].lower()}")
    return inner, f"{inner.name} matches {hash_file.name}"


def unzip_inner(inner):
    n = unzip(inner, inner.parent)
    names = [m for m in zipfile.ZipFile(inner).namelist() if m.endswith(".gpkg")]
    if len(names) != 1:
        raise Fail(f"expected one .gpkg in {inner.name}, found {names}")
    gpkg = inner.parent / names[0]
    return gpkg, f"{n} new file(s), {rel(gpkg)}"


def find_tables(gpkg):
    src = sqlite3.connect(f"file:{gpkg}?mode=ro", uri=True)
    tables = {}
    for prefix in ("DoS_LSIB_", "DoS_WP_"):
        rows = src.execute(
            "select table_name from gpkg_contents where table_name glob ? and table_name not glob '*_G[0-9]*'",
            (prefix + "[0-9]*",),
        ).fetchall()
        if len(rows) != 1:
            raise Fail(f"expected one {prefix}<ver> table, found {[r[0] for r in rows]}")
        tables[prefix] = rows[0][0]
        geometry_column(src, rows[0][0])
    return (src, tables["DoS_LSIB_"], tables["DoS_WP_"]), f"{tables['DoS_LSIB_']}, {tables['DoS_WP_']}"


def write_lsib(src, table):
    geom_col = geometry_column(src, table)
    cur = src.execute(f'select * from "{table}"')
    cols = [d[0] for d in cur.description]

    def features():
        for row in cur:
            props = dict(zip(cols, row))
            fid, blob = props.pop("fid"), props.pop(geom_col)
            yield feature(gpkg_to_shape(blob, f"{table} fid {fid}"), props)

    path, n = write_geojsonl("lsib_borders", features())
    return None, f"{n} lines → {rel(path)}"


def write_labels(src, table):
    geom_col = geometry_column(src, table)
    rows = src.execute(
        f'select fid, Map_Label, WP_ID, US_Recog, "{geom_col}" from "{table}"'
        " where Map_Label is not null and trim(Map_Label) != ''"
    ).fetchall()
    biggest = {}
    for fid, label, wp_id, recog, blob in rows:
        shape = gpkg_to_shape(blob, f"{table} fid {fid}")
        if label not in biggest or shape.area > biggest[label][2].area:
            biggest[label] = (wp_id, recog, shape)

    def features():
        for label, (wp_id, recog, shape) in biggest.items():
            parts = list(shape.geoms) if shape.geom_type == "MultiPolygon" else [shape]
            largest = max(parts, key=lambda p: p.area)
            minx, miny, maxx, maxy = largest.bounds
            tolerance = max(min(maxx - minx, maxy - miny) / 1000, 1e-7)
            point = polylabel(Polygon(largest.exterior, largest.interiors), tolerance)
            yield feature(point, {
                "Map_Label": label,
                "WP_ID": wp_id,
                "US_Recog": recog or None,
            })

    path, n = write_geojsonl("wp_labels", features())
    skipped = src.execute(f'select count(*) from "{table}"').fetchone()[0] - len(rows)
    return None, f"{n} points → {rel(path)} ({skipped} polygons have no Map_Label, {len(rows) - n} share a label)"


def unzip(zip_path, dest):
    # system unzip: State's zips use Deflate64, which zipfile cannot decompress
    try:
        with zipfile.ZipFile(zip_path) as z:
            todo = [m.filename for m in z.infolist() if not m.is_dir()
                    and not ((dest / m.filename).exists() and (dest / m.filename).stat().st_size == m.file_size)]
    except zipfile.BadZipFile as e:
        raise Fail(f"{zip_path.name} is not a valid zip ({e}); download it again")
    if not todo:
        return 0
    if shutil.which("unzip") is None:
        raise Fail("the unzip command is not installed")
    run = subprocess.run(["unzip", "-o", "-q", str(zip_path), *todo, "-d", str(dest)], capture_output=True, text=True)
    if run.returncode != 0:
        raise Fail(f"unzip {zip_path.name} failed (exit {run.returncode}): {run.stderr.strip() or run.stdout.strip()}")
    return len(todo)


def one(paths, what, where):
    paths = sorted(paths)
    if len(paths) != 1:
        raise Fail(f"expected one {what} in {rel(where)}, found {[p.name for p in paths]}")
    return paths[0]


def geometry_column(src, table):
    row = src.execute(
        "select g.column_name, s.organization, s.organization_coordsys_id from gpkg_geometry_columns g"
        " join gpkg_spatial_ref_sys s using (srs_id) where g.table_name = ?",
        (table,),
    ).fetchone()
    if row is None:
        raise Fail(f"{table} has no geometry column")
    if (row[1].upper(), row[2]) != ("EPSG", 4326):
        raise Fail(f"{table} is in {row[1]}:{row[2]}, not EPSG:4326")
    return row[0]


def gpkg_to_shape(blob, where):
    if blob is None:
        raise Fail(f"{where} has no geometry")
    flags = blob[3]
    if flags & 0x10:
        raise Fail(f"{where} has an empty geometry")
    envelope = {0: 0, 1: 32, 2: 48, 3: 48, 4: 64}[(flags >> 1) & 7]
    return from_wkb(bytes(blob[8 + envelope:]))


def feature(shape, props):
    geom = mapping(shape)
    return {"type": "Feature", "properties": props,
            "geometry": {"type": geom["type"], "coordinates": rounded(geom["coordinates"])}}


def rounded(coords):
    if isinstance(coords[0], (list, tuple)):
        return [rounded(c) for c in coords]
    return [round(v, DECIMALS) for v in coords]


def write_geojsonl(name, features):
    path = ROOT / f"data/{name}.geojsonl"
    tmp = path.with_suffix(".geojsonl.tmp")
    n = 0
    try:
        with tmp.open("w", encoding="utf-8") as f:
            for feat in features:
                f.write(json.dumps(feat, ensure_ascii=False, separators=(",", ":")) + "\n")
                n += 1
        if n == 0:
            raise Fail(f"no features for {name}")
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)
    return path, n


STEPS = 6


def main():
    zip_path = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else DEFAULT_ZIP
    (ROOT / "data").mkdir(exist_ok=True)
    folder = step(f"1/{STEPS}", "unzip outer", unzip_outer, zip_path)
    inner = step(f"2/{STEPS}", "verify hash", verify_hash, folder)
    gpkg = step(f"3/{STEPS}", "unzip inner", unzip_inner, inner)
    src, lsib_table, wp_table = step(f"4/{STEPS}", "find tables", find_tables, gpkg)
    with closing(src):
        step(f"5/{STEPS}", "lsib_borders", write_lsib, src, lsib_table)
        step(f"6/{STEPS}", "wp_labels", write_labels, src, wp_table)


if __name__ == "__main__":
    main()
