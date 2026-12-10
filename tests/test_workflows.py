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

    def test_removed_list_goes_to_the_preview(self):
        self.assertIn("REMOVED: ${{ steps.list.outputs.removed }}", self.text)
        self.assertIn('"$RUNNER_TEMP/preview/removed.txt"', self.text)

    def test_new_and_changed_styles_go_to_the_preview(self):
        for part in ("NEW: ${{ steps.list.outputs.new }}", "CHANGED: ${{ steps.list.outputs.changed }}", "for name in $NEW $CHANGED; do"):
            self.assertIn(part, self.text)
        self.assertNotIn("outputs.styles", self.text)

    def test_no_secrets_in_build(self):
        self.assertNotIn("secrets.", self.text)

    def test_job_still_named_build(self):
        jobs = self.text.split("\njobs:\n", 1)[1]
        self.assertIn("\n  build:\n", "\n" + jobs)

    def test_build_has_no_workflow_dispatch(self):
        self.assertNotIn("workflow_dispatch:", self.text)
        for step_name in ("name: List the styles this PR would publish", "name: Save the changed styles for the preview"):
            section = self.text.split(step_name, 1)[1].split("\n      - name:", 1)[0]
            self.assertIn("github.event_name == 'pull_request'", section)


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
        self.assertIn(".head.sha == env.HEAD_SHA", self.preview)
        self.assertIn(".head.ref == env.HEAD_BRANCH", self.preview)

    def test_preview_job_keeps_artifact(self):
        self.assertNotIn("pr_preview.py cleanup", self.preview)

    def test_cleanup_has_its_own_queue(self):
        self.assertIn("group: preview-${{ github.event.workflow_run.head_branch }}", self.preview)
        self.assertIn("group: preview-cleanup-${{ github.event.pull_request.head.ref }}", self.cleanup)

    def test_preview_rechecks_after_update(self):
        update = self.preview.index("pr_preview.py update")
        step = self.preview.index("name: Clean up if the PR closed during preview", update)
        self.assertIn('if [ "$state" = "closed false" ]; then', self.preview[step:])
        self.assertIn('pr_preview.py delete "$PR"', self.preview[step:])

    def test_close_deletes_artifacts(self):
        self.assertIn('pr_preview.py cleanup "$PR"', self.cleanup)

    def test_finds_pr_from_head_commit(self):
        self.assertNotIn('workflow_run.pull_requests', self.text)
        self.assertIn('commits/$HEAD_SHA/pulls', self.preview)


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
        self.assertIn("if: needs.plan.outputs.new != '' || needs.plan.outputs.changed != '' || needs.plan.outputs.removed != ''", self.text)

    def test_cleanup_after_publish(self):
        for part in ("needs: [plan, publish]", "if: always() && github.event_name == 'push'"):
            self.assertIn(part, self.text)
        self.assertNotIn("needs.publish.result", self.text)

    def test_cleanup_only_for_the_pr_merged_as_this_commit(self):
        self.assertIn(".merge_commit_sha == env.SHA", self.text)
        self.assertNotIn(".[0].number", self.text)

    def test_cleanup_deletes_artifacts(self):
        cleanup = self.text.split("\n  cleanup:", 1)[1]
        self.assertIn('pr_preview.py cleanup "$PR"', cleanup)
        self.assertIn("actions: write", cleanup)

    def test_token_only_in_publish_job(self):
        self.assertEqual(self.text.count("secrets.MAPBOX_TOKEN"), 2)
        plan = self.text.split("\n  publish:", 1)[0]
        publish, cleanup = self.text.split("\n  publish:", 1)[1].split("\n  cleanup:", 1)
        self.assertNotIn("secrets.", plan)
        self.assertGreater(publish.index("secrets.MAPBOX_TOKEN"), publish.index("environment: main"))
        self.assertGreater(cleanup.index("secrets.MAPBOX_TOKEN"), cleanup.index("environment: pr-preview"))

    def test_typed_input_goes_through_env(self):
        self.assertEqual(self.text.count("${{ inputs.styles }}"), 1)
        line = next(line for line in self.text.splitlines() if "${{ inputs.styles }}" in line)
        self.assertEqual(line.strip(), "STYLES_INPUT: ${{ inputs.styles }}")

    def test_one_publish_at_a_time(self):
        self.assertIn("group: mapbox-publish", self.text)
        self.assertIn("cancel-in-progress: false", self.text)

    def test_least_privilege(self):
        self.assertRegex(self.text, r"permissions:\s*\n\s*contents: read")

    def test_delete_after_merge_only(self):
        for part in (
            "name: Delete removed styles",
            "if: github.event_name == 'push' && needs.plan.outputs.removed != ''",
            'scripts/remove.py --at "$BEFORE" $REMOVED',
            "BEFORE: ${{ github.event.before }}",
        ):
            self.assertIn(part, self.text)
        self.assertGreater(self.text.index("name: Delete removed styles"), self.text.index("environment: main"))

    def test_removed_only_merge_publishes(self):
        publish = self.text.split("\n  publish:", 1)[1].split("\n  cleanup:", 1)[0]
        if_line = next(line for line in publish.splitlines() if line.strip().startswith("if:"))
        self.assertIn("needs.plan.outputs.removed != ''", if_line)
        self.assertIn("fetch-depth: 0", publish)

    def publish_steps(self):
        publish = self.text.split("\n  publish:", 1)[1].split("\n  cleanup:", 1)[0]
        return {step.split("\n", 1)[0]: step for step in publish.split("\n      - ")[1:]}

    def test_plan_outputs_the_three_lists(self):
        plan = self.text.split("\n  publish:", 1)[0]
        for name in ("new", "changed", "removed"):
            self.assertIn(f"{name}: ${{{{ steps.find.outputs.{name} }}}}", plan)
        self.assertNotIn("outputs.styles", self.text)
        self.assertNotRegex(self.text, r"\$STYLES\b")

    def test_steps_run_in_order(self):
        names = [name for name in self.publish_steps() if name.startswith("name: ")]
        self.assertEqual(names, ["name: Create new styles", "name: Update changed styles", "name: Delete removed styles", "name: Open the id PR"])

    def test_each_script_gets_only_its_own_list(self):
        steps = self.publish_steps()
        for name, script, own in (
            ("Create new styles", "uv run scripts/create.py $NEW", "new"),
            ("Update changed styles", "uv run scripts/push.py $CHANGED", "changed"),
            ("Delete removed styles", 'uv run scripts/remove.py --at "$BEFORE" $REMOVED', "removed"),
        ):
            step = steps[f"name: {name}"]
            self.assertIn(f"needs.plan.outputs.{own} != ''", step.split("\n", 2)[1])
            self.assertIn(f"{own.upper()}: ${{{{ needs.plan.outputs.{own} }}}}", step)
            self.assertIn(script, step)
            for other in {"new", "changed", "removed"} - {own}:
                self.assertNotIn(f"outputs.{other}", step)
                self.assertNotIn(f"${other.upper()}", step)
        publish = "".join(steps.values())
        for script in ("scripts/create.py", "scripts/push.py", "scripts/remove.py"):
            self.assertEqual(publish.count(script), 1, script)

    def test_id_pr_only_for_new_styles(self):
        publish = self.text.split("\n  publish:", 1)[1].split("\n  cleanup:", 1)[0]
        step = publish.split("name: Open the id PR", 1)[1]
        for part in (
            "if: needs.plan.outputs.new != ''",
            "gh pr create --base main",
            "Select **Approve workflows to run** in this PR to start its build check.",
            "mapbox-ids/${GITHUB_SHA::7}",
        ):
            self.assertIn(part, step)
        self.assertNotIn("gh workflow run", step)

    def test_publish_permissions(self):
        plan = self.text.split("\n  publish:", 1)[0]
        publish = self.text.split("\n  publish:", 1)[1].split("\n  cleanup:", 1)[0]
        self.assertNotIn("write", plan)
        for perm in ("contents: write", "pull-requests: write"):
            self.assertIn(perm, publish)
        self.assertNotIn("actions: write", publish)

    def test_publish_env_has_gh_and_before(self):
        publish = self.text.split("\n  publish:", 1)[1].split("\n  cleanup:", 1)[0]
        self.assertIn("GH_TOKEN: ${{ github.token }}", publish)
        self.assertIn("BEFORE: ${{ github.event.before }}", publish)


class Readme(unittest.TestCase):
    def test_preview_paragraph(self):
        text = (ROOT / "README.md").read_text()
        for part in ("preview.yml", "compare", "-pr-<n>", "deleted"):
            self.assertIn(part, text)

    def test_publishing_section(self):
        text = (ROOT / "README.md").read_text()
        for part in ("### Publishing to Mapbox", ".github/workflows/publish.yml", "Run workflow", "approve"):
            self.assertIn(part, text)
        self.assertNotIn("### Pushing to Mapbox", text)

    def test_create_and_delete_through_prs(self):
        text = (ROOT / "README.md").read_text()
        self.assertIn("id PR", text)
        self.assertIn("deleted from Mapbox", text)
        self.assertIn("styles:list", text)
        self.assertIn("reusing a single existing Mapbox style with the same name", text)
        self.assertNotIn("delete it in Studio", text)

    def test_three_lists_and_their_steps(self):
        text = " ".join((ROOT / "README.md").read_text().split())
        for part in (
            "three lists that never overlap",
            "**new**", "*Create new styles* runs `create.py`",
            "**changed**", "*Update changed styles* runs `push.py`",
            "**removed**", "*Delete removed styles* runs `remove.py`",
            "typed names go into the changed list",
        ):
            self.assertIn(part, text)

    def test_no_manual_push_after_shared_changes(self):
        text = " ".join((ROOT / "README.md").read_text().split()).lower()
        self.assertNotIn("push every style", text)


if __name__ == "__main__":
    unittest.main()
