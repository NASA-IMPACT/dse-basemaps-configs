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
        text = changed.report(["dse-test"], ["old"])
        for part in ("### Styles to publish", "- `dse-test`", "### Removed styles", "- `old`", "Delete these in Mapbox Studio"):
            self.assertIn(part, text)

    def test_report_with_nothing_changed(self):
        text = changed.report([], [])
        self.assertIn("No styles change.", text)
        self.assertNotIn("### Removed styles", text)

    def test_outputs_written_to_github_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            output, summary = Path(tmp) / "output", Path(tmp) / "summary"
            with mock.patch.dict(os.environ, {"GITHUB_OUTPUT": str(output), "GITHUB_STEP_SUMMARY": str(summary)}):
                changed.write_outputs(["a", "b"], ["c"])
            lines = output.read_text().splitlines()
            self.assertIn("styles=a b", lines)
            self.assertIn("removed=c", lines)
            self.assertIn("- `a`", summary.read_text())

    def test_names_command_rejects_unknown_style(self):
        result = subprocess.run(
            [sys.executable, "scripts/changed.py", "names", "nope"], cwd=ROOT, capture_output=True, text=True
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("no style nope", result.stderr)


if __name__ == "__main__":
    unittest.main()
