"""Plain-text checks on the GitHub workflows and the README's publishing section."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from common import ROOT  # noqa: E402


class BuildWorkflow(unittest.TestCase):
    def setUp(self):
        self.text = (ROOT / ".github/workflows/build.yml").read_text()

    def test_checkout_has_full_history(self):
        self.assertIn("fetch-depth: 0", self.text)

    def test_pr_step_lists_styles(self):
        for part in (
            "name: List the styles this PR would publish",
            "if: github.event_name == 'pull_request'",
            'scripts/build_at.sh "$BASE_SHA" "$RUNNER_TEMP/base-build"',
            'uv run scripts/changed.py diff "$RUNNER_TEMP/base-build" build',
        ):
            self.assertIn(part, self.text)

    def test_base_is_the_merge_commits_parent(self):
        self.assertIn('BASE_SHA=$(git rev-parse HEAD^1)', self.text)
        self.assertNotIn("github.event.pull_request.base.sha", self.text)

    def test_job_still_named_build(self):
        jobs = self.text.split("\njobs:\n", 1)[1]
        self.assertIn("\n  build:\n", "\n" + jobs)


if __name__ == "__main__":
    unittest.main()
