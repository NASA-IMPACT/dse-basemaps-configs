# /// script
# requires-python = ">=3.11"
# ///
"""Find the styles to publish: those whose built JSON changed between two builds.

  uv run scripts/changed.py diff <before_dir> <after_dir>
  uv run scripts/changed.py names <text>

Both print a report and, inside GitHub Actions, write the step outputs
styles=, removed= and new= and the job summary.
"""
import os
import re
import sys
from pathlib import Path

from common import STYLES_DIR, Fail, load_json, load_style, style_names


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


def style_ids(folder):
    ids = {}
    for path in sorted(Path(folder).glob("*.json")):
        style_id = load_json(path).get("id")
        if style_id:
            ids[path.stem] = style_id
    return ids


def deleted_names(before_styles, after_styles):
    after_ids = set(style_ids(after_styles).values())
    seen = set()
    removed = []
    for name, style_id in style_ids(before_styles).items():
        if style_id not in after_ids and style_id not in seen:
            seen.add(style_id)
            removed.append(name)
    return removed


def new_styles(changed):
    return [name for name in changed if "id" not in load_style(name)]


def report(changed, removed, new=()):
    new_set = set(new)
    lines = ["### Styles to publish"]
    lines += [f"- `{name}` (new: created on merge)" if name in new_set else f"- `{name}`" for name in changed] or ["No styles change."]
    if removed:
        lines += ["", "### Styles to delete"]
        lines += [f"- `{name}`" for name in removed]
        lines += ["", "Merging deletes these from Mapbox after approval."]
    return "\n".join(lines) + "\n"


def append(key, text):
    path = os.environ.get(key)
    if path:
        with open(path, "a", encoding="utf-8") as f:
            f.write(text)


def write_outputs(changed, removed, new=()):
    text = report(changed, removed, new)
    append("GITHUB_OUTPUT", f"styles={' '.join(changed)}\nremoved={' '.join(removed)}\nnew={' '.join(new)}\n")
    append("GITHUB_STEP_SUMMARY", text)
    print(text, end="")
    print(f"::notice title=Styles to publish::{', '.join(changed) or 'none'}")
    if removed:
        print(f"::warning title=Styles to delete::{', '.join(removed)} will be deleted from Mapbox on merge")


def main():
    args = sys.argv[1:]
    try:
        if len(args) == 3 and args[0] == "diff":
            before, after = Path(args[1]), Path(args[2])
            changed, removed = compare(before, after)
            if (before / "styles").is_dir():
                removed = deleted_names(before / "styles", STYLES_DIR)
            write_outputs(changed, removed, new_styles(changed))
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
