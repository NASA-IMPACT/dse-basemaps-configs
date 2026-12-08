# /// script
# requires-python = ">=3.11"
# ///
"""Find the styles to publish: those whose built JSON changed between two builds.

  uv run scripts/changed.py diff <before_dir> <after_dir>
  uv run scripts/changed.py names <text>

Both print a report and, inside GitHub Actions, write the step outputs
styles= and removed= and the job summary.
"""
import os
import re
import sys
from pathlib import Path

from common import Fail, load_json, style_names


def built(folder):
    return {p.stem: p for p in Path(folder).glob("*.json")} if Path(folder).is_dir() else {}


def compare(before, after):
    old, new = built(before), built(after)
    changed = sorted(n for n in new if n not in old or load_json(old[n]) != load_json(new[n]))
    removed = sorted(n for n in old if n not in new)
    return changed, removed


def parse_names(text):
    names = list(dict.fromkeys(n for n in re.split(r"[\s,]+", text) if n))
    if not names:
        raise Fail("type at least one style name")
    known = set(style_names())
    for name in names:
        if name not in known:
            raise Fail(f"no style {name}: styles/{name}.json does not exist")
    return names


def report(changed, removed):
    lines = ["### Styles to publish"]
    lines += [f"- `{name}`" for name in changed] or ["No styles change."]
    if removed:
        lines += ["", "### Removed styles"]
        lines += [f"- `{name}`" for name in removed]
        lines += ["", "Delete these in Mapbox Studio; the workflow does not delete styles."]
    return "\n".join(lines) + "\n"


def append(key, text):
    path = os.environ.get(key)
    if path:
        with open(path, "a", encoding="utf-8") as f:
            f.write(text)


def write_outputs(changed, removed):
    text = report(changed, removed)
    append("GITHUB_OUTPUT", f"styles={' '.join(changed)}\nremoved={' '.join(removed)}\n")
    append("GITHUB_STEP_SUMMARY", text)
    print(text, end="")
    print(f"::notice title=Styles to publish::{', '.join(changed) or 'none'}")
    if removed:
        print(f"::warning title=Removed styles::{', '.join(removed)} — delete them in Mapbox Studio")


def main():
    args = sys.argv[1:]
    try:
        if len(args) == 3 and args[0] == "diff":
            write_outputs(*compare(Path(args[1]), Path(args[2])))
        elif len(args) == 2 and args[0] == "names":
            write_outputs(parse_names(args[1]), [])
        else:
            print("usage: uv run scripts/changed.py diff <before_dir> <after_dir> | names <text>", file=sys.stderr)
            sys.exit(1)
    except Fail as e:
        print(f"changed.py: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
