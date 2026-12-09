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

    def test_preview_artifact_only_for_this_repo_into_main(self):
        for part in ("name: preview", "retention-days: 30", "overwrite: true", "actions/upload-artifact@v4", "github.base_ref == 'main'", "github.event.pull_request.head.repo.full_name == github.repository", '"$RUNNER_TEMP/preview/changed.txt"'):
            self.assertIn(part, self.text)

    def test_no_secrets_in_build(self):
        self.assertNotIn("secrets.", self.text)

    def test_job_still_named_build(self):
        jobs = self.text.split("\njobs:\n", 1)[1]
        self.assertIn("\n  build:\n", "\n" + jobs)


class PreviewWorkflow(unittest.TestCase):
    def setUp(self):
        self.text = (ROOT / ".github/workflows/preview.yml").read_text()
        self.preview = self.text.split("\n  preview:", 1)[1].split("\n  cleanup:", 1)[0]
        self.cleanup = self.text.split("\n  cleanup:", 1)[1]

    def test_triggers(self):
        for part in ("workflow_run:", "workflows: [Build]", "pull_request_target:", "types: [closed]"):
            self.assertIn(part, self.text)

    def test_never_checks_out_the_pr(self):
        import re
        for section in re.findall(r"- uses: actions/checkout@v4(?:\n(?!\s*- ).*)*", self.text):
            self.assertNotRegex(section, r"(?m)^\s*ref:")
            self.assertNotIn("github.event.pull_request.head.sha", section)
            self.assertNotIn("workflow_run.head_sha", section)

    def test_only_this_repo(self):
        self.assertIn("head_repository.full_name == github.repository", self.text)
        self.assertIn("head.repo.full_name == github.repository", self.text)

    def test_merged_prs_are_left_to_publish(self):
        self.assertIn("github.event.pull_request.merged == false", self.text)

    def test_tokens_only_in_preview_environment(self):
        for job in (self.preview, self.cleanup):
            self.assertIn("environment: pr-preview", job)
            if "secrets." in job:
                self.assertGreater(job.index("secrets."), job.index("environment: pr-preview"))

    def test_artifact_from_the_triggering_run(self):
        self.assertIn("run-id: ${{ github.event.workflow_run.id }}", self.preview)

    def test_only_latest_commit_of_open_pr(self):
        self.assertIn("HEAD_SHA: ${{ github.event.workflow_run.head_sha }}", self.preview)
        self.assertIn("[.state, .head.sha]", self.preview)

    def test_close_deletes_artifacts(self):
        self.assertIn("actions/runs?event=pull_request&branch=$HEAD_REF", self.cleanup)
        self.assertIn("-X DELETE", self.cleanup)
        self.assertIn("actions/artifacts/", self.cleanup)

    def test_preview_job_keeps_artifact(self):
        self.assertNotIn("-X DELETE", self.preview)

    def test_cleanup_has_its_own_queue(self):
        self.assertIn("group: preview-${{ github.event.workflow_run.head_branch }}", self.preview)
        self.assertIn("group: preview-cleanup-${{ github.event.pull_request.head.ref }}", self.cleanup)

    def test_preview_rechecks_after_update(self):
        update = self.preview.index("pr_preview.py update")
        step = self.preview.index("name: Clean up if the PR closed during preview", update)
        recheck = self.preview.index("--jq", step)
        delete = self.preview.index("pr_preview.py delete", recheck)
        self.assertLess(update, recheck)
        self.assertLess(recheck, delete)
        self.assertIn(".merged", self.preview[recheck:delete])
        self.assertIn("if: steps.pr.outputs.number != ''", self.preview[update:recheck])

    def test_cleanup_skips_expired_artifacts(self):
        self.assertIn('select(.name == "preview" and .expired == false)', self.cleanup)

    def test_cleanup_filters_runs_by_pr(self):
        self.assertIn('pulls/$PR/commits', self.cleanup)
        self.assertIn('env.SHAS', self.cleanup)
        self.assertIn('.head_sha', self.cleanup)
        self.assertIn('PR: ${{ github.event.pull_request.number }}', self.cleanup)

    def test_finds_pr_from_head_commit(self):
        self.assertNotIn('workflow_run.pull_requests', self.text)
        self.assertIn('commits/$HEAD_SHA/pulls', self.preview)
        self.assertIn('HEAD_REPO: ${{ github.event.workflow_run.head_repository.full_name }}', self.preview)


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

    def test_cleanup_after_publish(self):
        for part in ("needs: [plan, publish]", "if: always() && github.event_name == 'push'", "actions/runs?event=pull_request&branch="):
            self.assertIn(part, self.text)
        self.assertNotIn("needs.publish.result", self.text)

    def test_token_only_in_publish_job(self):
        self.assertEqual(self.text.count("secrets.MAPBOX_TOKEN"), 2)
        plan = self.text.split("\n  publish:", 1)[0]
        publish, cleanup = self.text.split("\n  publish:", 1)[1].split("\n  cleanup:", 1)
        self.assertNotIn("secrets.", plan)
        self.assertGreater(publish.index("secrets.MAPBOX_TOKEN"), publish.index("environment: main"))
        self.assertGreater(cleanup.index("secrets.MAPBOX_TOKEN"), cleanup.index("environment: pr-preview"))

    def test_cleanup_skips_expired_artifacts(self):
        cleanup = self.text.split("\n  cleanup:", 1)[1]
        self.assertIn('select(.name == "preview" and .expired == false)', cleanup)

    def test_cleanup_filters_runs_by_pr(self):
        cleanup = self.text.split("\n  cleanup:", 1)[1]
        self.assertIn('pulls/$PR/commits', cleanup)
        self.assertIn('env.SHAS', cleanup)
        self.assertIn('.head_sha', cleanup)
        self.assertIn('PR: ${{ steps.pr.outputs.number }}', cleanup)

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
    def test_preview_paragraph(self):
        text = (ROOT / "README.md").read_text()
        for part in ("preview.yml", "compare", "-pr-<n>", "deleted"):
            self.assertIn(part, text)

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
