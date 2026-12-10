"""Tests for changed.py: which styles a build changed, typed names, and what goes to GitHub."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import changed  # noqa: E402
from common import ROOT, Fail  # noqa: E402


def write(folder, name, value, indent=2):
    (Path(folder) / f"{name}.json").write_text(json.dumps(value, indent=indent))


class Compare(unittest.TestCase):
    def setUp(self):
        self.before = tempfile.TemporaryDirectory()
        self.after = tempfile.TemporaryDirectory()
        self.addCleanup(self.before.cleanup)
        self.addCleanup(self.after.cleanup)

    def compare(self):
        return changed.compare(Path(self.before.name), Path(self.after.name))

    def test_unchanged_style_is_not_listed(self):
        write(self.before.name, "dse-test", {"name": "dse-test", "layers": []})
        write(self.after.name, "dse-test", {"name": "dse-test", "layers": []})
        self.assertEqual(self.compare(), ([], []))

    def test_changed_style_is_listed(self):
        write(self.before.name, "dse-test", {"name": "dse-test", "layers": []})
        write(self.after.name, "dse-test", {"name": "dse-test", "layers": [{"id": "x"}]})
        write(self.before.name, "air4us", {"name": "air4us", "layers": []})
        write(self.after.name, "air4us", {"name": "air4us", "layers": []})
        self.assertEqual(self.compare(), (["dse-test"], []))

    def test_formatting_only_difference_is_not_a_change(self):
        write(self.before.name, "dse-test", {"name": "dse-test", "layers": []}, indent=2)
        write(self.after.name, "dse-test", {"name": "dse-test", "layers": []}, indent=None)
        self.assertEqual(self.compare(), ([], []))

    def test_new_style_is_changed(self):
        write(self.after.name, "dse-test", {"name": "dse-test", "layers": []})
        self.assertEqual(self.compare(), (["dse-test"], []))

    def test_removed_style_is_reported(self):
        write(self.before.name, "old", {"name": "old", "layers": []})
        self.assertEqual(self.compare(), ([], ["old"]))

    def test_missing_before_folder_counts_as_empty(self):
        write(self.after.name, "b", {"name": "b"})
        write(self.after.name, "a", {"name": "a"})
        missing = Path(self.before.name) / "missing"
        self.assertEqual(changed.compare(missing, Path(self.after.name)), (["a", "b"], []))


class ParseNames(unittest.TestCase):
    def assertFails(self, text, says):
        with self.assertRaises(Fail) as caught:
            changed.parse_names(text)
        self.assertIn(says, str(caught.exception))

    def test_known_names_pass(self):
        self.assertEqual(changed.parse_names("dse-test, dse-dark-test dse-test"), ["dse-test", "dse-dark-test"])

    def test_unknown_name_fails(self):
        self.assertFails("dse-test nope", says="no style nope")

    def test_no_names_fails(self):
        self.assertFails("  , ", says="type at least one style name")


class Outputs(unittest.TestCase):
    def test_report_lists_styles_and_removed(self):
        text = changed.report([], ["dse-test"], ["old"])
        for part in ("### Styles to publish", "- `dse-test`", "### Styles to delete", "- `old`", "Merging deletes these from Mapbox after approval"):
            self.assertIn(part, text)
        self.assertNotIn("Mapbox Studio", text)

    def test_report_with_nothing_changed(self):
        text = changed.report([], [], [])
        self.assertIn("No styles change.", text)
        self.assertNotIn("### Styles to delete", text)

    def test_new_style_is_marked(self):
        text = changed.report(["a"], ["b"], [])
        self.assertIn("- `a` (new: created on merge)", text)
        self.assertIn("\n- `b`\n", text)

    def test_outputs_written_to_github_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            output, summary = Path(tmp) / "output", Path(tmp) / "summary"
            with mock.patch.dict(os.environ, {"GITHUB_OUTPUT": str(output), "GITHUB_STEP_SUMMARY": str(summary)}):
                changed.write_outputs([], ["a", "b"], ["c"])
            lines = output.read_text().splitlines()
            self.assertEqual(lines, ["new=", "changed=a b", "removed=c"])
            self.assertIn("- `a`", summary.read_text())

    def test_new_written_to_github_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "output"
            with mock.patch.dict(os.environ, {"GITHUB_OUTPUT": str(output)}):
                changed.write_outputs(["a"], ["b"], ["c"])
            self.assertEqual(output.read_text().splitlines(), ["new=a", "changed=b", "removed=c"])

    def test_split_new_by_id(self):
        self.assertEqual(changed.split_new(["dse-test"]), ([], ["dse-test"]))
        fake = {"a": {}, "b": {"id": "x"}, "c": {}}
        with mock.patch.object(changed, "load_style", side_effect=lambda name: fake[name]):
            self.assertEqual(changed.split_new(["a", "b", "c"]), (["a", "c"], ["b"]))

    def test_names_command_puts_typed_names_in_changed(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "output"
            with mock.patch.dict(os.environ, {"GITHUB_OUTPUT": str(output)}), \
                 mock.patch.object(sys, "argv", ["changed.py", "names", "dse-test"]):
                changed.main()
            self.assertEqual(output.read_text().splitlines(), ["new=", "changed=dse-test", "removed="])

    def test_names_command_rejects_unknown_style(self):
        result = subprocess.run(
            [sys.executable, "scripts/changed.py", "names", "nope"], cwd=ROOT, capture_output=True, text=True
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("no style nope", result.stderr)


class DeletedNames(unittest.TestCase):
    def setUp(self):
        self.before = tempfile.TemporaryDirectory()
        self.after = tempfile.TemporaryDirectory()
        self.addCleanup(self.before.cleanup)
        self.addCleanup(self.after.cleanup)

    def test_rename_deletes_nothing(self):
        write(self.before.name, "a", {"id": "id1"})
        write(self.after.name, "b", {"id": "id1"})
        self.assertEqual(changed.deleted_names(Path(self.before.name), Path(self.after.name)), [])

    def test_removed_file_with_id_is_listed(self):
        write(self.before.name, "old", {"id": "id2"})
        self.assertEqual(changed.deleted_names(Path(self.before.name), Path(self.after.name)), ["old"])

    def test_removed_file_without_id_deletes_nothing(self):
        write(self.before.name, "draft", {"look": "light"})
        self.assertEqual(changed.deleted_names(Path(self.before.name), Path(self.after.name)), [])

    def test_diff_command_uses_before_styles_and_skips_rename(self):
        before_build = Path(self.before.name) / "before"
        after_build = Path(self.before.name) / "after"
        before_styles = before_build / "styles"
        after_styles = Path(self.after.name)
        before_build.mkdir()
        after_build.mkdir()
        before_styles.mkdir()
        write(before_build, "a", {"name": "a"})
        write(after_build, "b", {"name": "b"})
        write(before_styles, "a", {"id": "id1"})
        write(after_styles, "b", {"id": "id1"})
        output = Path(self.before.name) / "output"
        with mock.patch.object(changed, "STYLES_DIR", after_styles), \
             mock.patch.object(changed, "load_style", side_effect=lambda n: json.loads((after_styles / f"{n}.json").read_text())), \
             mock.patch.dict(os.environ, {"GITHUB_OUTPUT": str(output)}), \
             mock.patch.object(sys, "argv", ["changed.py", "diff", str(before_build), str(after_build)]):
            changed.main()
        self.assertEqual(output.read_text().splitlines(), ["new=", "changed=b", "removed="])

    def test_diff_lists_never_overlap(self):
        before_build = Path(self.before.name) / "before"
        after_build = Path(self.before.name) / "after"
        before_styles = before_build / "styles"
        after_styles = Path(self.after.name)
        for folder in (before_build, after_build, before_styles):
            folder.mkdir()
        write(before_build, "kept", {"name": "kept", "layers": []})
        write(after_build, "kept", {"name": "kept", "layers": []})
        write(before_build, "edited", {"name": "edited", "layers": []})
        write(after_build, "edited", {"name": "edited", "layers": [{"id": "x"}]})
        write(before_build, "gone", {"name": "gone", "layers": []})
        write(after_build, "fresh", {"name": "fresh", "layers": []})
        write(before_styles, "kept", {"id": "id-kept"})
        write(before_styles, "edited", {"id": "id-edited"})
        write(before_styles, "gone", {"id": "id-gone"})
        write(after_styles, "kept", {"id": "id-kept"})
        write(after_styles, "edited", {"id": "id-edited"})
        write(after_styles, "fresh", {"look": "light"})
        output = Path(self.before.name) / "output"
        with mock.patch.object(changed, "STYLES_DIR", after_styles), \
             mock.patch.object(changed, "load_style", side_effect=lambda n: json.loads((after_styles / f"{n}.json").read_text())), \
             mock.patch.dict(os.environ, {"GITHUB_OUTPUT": str(output)}), \
             mock.patch.object(sys, "argv", ["changed.py", "diff", str(before_build), str(after_build)]):
            changed.main()
        lists = dict(line.split("=", 1) for line in output.read_text().splitlines())
        self.assertEqual(lists, {"new": "fresh", "changed": "edited", "removed": "gone"})
        names = [name for value in lists.values() for name in value.split()]
        self.assertEqual(len(names), len(set(names)))


if __name__ == "__main__":
    unittest.main()
