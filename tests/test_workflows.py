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


class PublishWorkflow(unittest.TestCase):
    def setUp(self):
        self.text = (ROOT / ".github/workflows/publish.yml").read_text()

    def test_triggers(self):
        self.assertIn("branches: [main]", self.text)
        self.assertIn("workflow_dispatch:", self.text)

    def test_only_main_plans(self):
        self.assertIn("if: github.ref == 'refs/heads/main'", self.text)

    def test_publish_waits_for_approval(self):
        self.assertIn("environment: main", self.text)
        self.assertIn("if: needs.plan.outputs.styles != ''", self.text)

    def test_token_only_in_publish_job(self):
        self.assertEqual(self.text.count("secrets.MAPBOX_TOKEN"), 1)
        self.assertGreater(self.text.index("secrets.MAPBOX_TOKEN"), self.text.index("environment: main"))
        self.assertNotIn("secrets.", self.text.split("\n  publish:", 1)[0])

    def test_typed_input_goes_through_env(self):
        self.assertEqual(self.text.count("${{ inputs.styles }}"), 1)
        line = next(line for line in self.text.splitlines() if "${{ inputs.styles }}" in line)
        self.assertEqual(line.strip(), "STYLES_INPUT: ${{ inputs.styles }}")

    def test_one_publish_at_a_time(self):
        self.assertIn("group: mapbox-publish", self.text)
        self.assertIn("cancel-in-progress: false", self.text)

    def test_least_privilege(self):
        self.assertRegex(self.text, r"permissions:\s*\n\s*contents: read")


class Readme(unittest.TestCase):
    def test_publishing_section(self):
        text = (ROOT / "README.md").read_text()
        for part in ("### Publishing to Mapbox", ".github/workflows/publish.yml", "Run workflow", "approve", "delete it in Studio"):
            self.assertIn(part, text)
        self.assertNotIn("### Pushing to Mapbox", text)

    def test_no_manual_push_after_shared_changes(self):
        text = " ".join((ROOT / "README.md").read_text().split()).lower()
        self.assertNotIn("push every style", text)


if __name__ == "__main__":
    unittest.main()
