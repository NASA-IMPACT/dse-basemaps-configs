# /// script
# requires-python = ">=3.11"
# dependencies = ["requests>=2.31"]
# ///
import sys
import time

from common import ROOT, Fail, load_json, rel, step
from mapbox import USERNAME, api

TILESETS = "https://api.mapbox.com/tilesets/v1"
JOB_TIMEOUT = 3600
POLL = 15
STEPS = 6


def check_files(name):
    data = ROOT / f"data/{name}.geojsonl"
    recipe = ROOT / f"data/recipes/{name}.json"
    if not data.exists():
        raise Fail(f"{rel(data)} not found")
    with data.open("rb") as f:
        if f.read(25) == b"version https://git-lfs.g":
            raise Fail(f"{rel(data)} is a Git LFS placeholder, not the data; run git lfs pull")
    recipe_json = load_json(recipe)
    if list(recipe_json.get("layers", {})) != [name]:
        raise Fail(f"{rel(recipe)} must have exactly one layer named {name}")
    return (data, recipe_json), f"{rel(data)}, {rel(recipe)}"


def validate_recipe(recipe_json):
    r = api("put", f"{TILESETS}/validateRecipe", json=recipe_json)
    if not r.get("valid"):
        raise Fail(f"recipe rejected: {r.get('errors')}")
    return None, "valid"


def upload_source(name, data):
    url = f"{TILESETS}/sources/{USERNAME}/{name}"
    exists = api("get", url, ok=(200, 404)) is not None
    with data.open("rb") as f:
        r = api("put" if exists else "post", url, files={"file": (data.name, f)})
    return None, f"{'replaced' if exists else 'created'} {r.get('id', name)}, {r.get('files', '?')} file(s)"


def set_recipe(name, recipe_json):
    tileset = f"{USERNAME}.{name}"
    if api("get", f"{TILESETS}/{tileset}/recipe", ok=(200, 404)) is None:
        api("post", f"{TILESETS}/{tileset}", json={"name": name, "recipe": recipe_json})
        return None, f"created {tileset}"
    api("patch", f"{TILESETS}/{tileset}/recipe", json=recipe_json)
    return None, f"updated recipe of {tileset}"


def publish(name):
    job_id = api("post", f"{TILESETS}/{USERNAME}.{name}/publish")["jobId"]
    return job_id, f"job {job_id}"


def wait(name, job_id):
    deadline = time.monotonic() + JOB_TIMEOUT
    while time.monotonic() < deadline:
        job = api("get", f"{TILESETS}/{USERNAME}.{name}/jobs/{job_id}")
        if job["stage"] == "success":
            warnings = job.get("warnings") or []
            note = f", {len(warnings)} warning(s): {warnings}" if warnings else ""
            return None, f"published mapbox://{USERNAME}.{name}{note}"
        if job["stage"] == "failed":
            raise Fail(f"job {job_id} failed: {job.get('errors')}")
        time.sleep(POLL)
    raise Fail(f"job {job_id} not finished after {JOB_TIMEOUT} s")


def upload(name):
    data, recipe_json = step(f"{name} 1/{STEPS}", "check files", check_files, name)
    step(f"{name} 2/{STEPS}", "upload source", upload_source, name, data)
    step(f"{name} 3/{STEPS}", "validate recipe", validate_recipe, recipe_json)
    step(f"{name} 4/{STEPS}", "set recipe", set_recipe, name, recipe_json)
    job_id = step(f"{name} 5/{STEPS}", "publish", publish, name)
    step(f"{name} 6/{STEPS}", "wait for job", wait, name, job_id)


def main():
    if len(sys.argv) < 2:
        print("usage: uv run scripts/upload.py <name> [name …]", file=sys.stderr)
        sys.exit(1)
    for name in sys.argv[1:]:
        upload(name)


if __name__ == "__main__":
    main()
