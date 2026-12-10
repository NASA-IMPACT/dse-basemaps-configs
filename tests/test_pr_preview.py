import importlib
import json
import subprocess
import tempfile
import types
from unittest import mock
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import pr_preview
from common import Fail, load_json, STYLES_DIR

LIVE = load_json(STYLES_DIR / "dse-test.json")["id"]


class Comment(unittest.TestCase):
    def test_links(self):
        text = pr_preview.render({"dse-test": "p1"}, "pk.x")
        self.assertIn(f"https://agent.mapbox.com/tools/style-compare?access_token=pk.x&before=teamimpact/{LIVE}&after=teamimpact/p1#4/39/-96", text)
        self.assertIn("https://console.mapbox.com/studio/styles/teamimpact/p1/edit/", text)
        self.assertIn(f"https://console.mapbox.com/studio/styles/teamimpact/{LIVE}/edit/", text)

    def test_no_token_no_compare_link(self):
        self.assertNotIn("style-compare", pr_preview.render({"dse-test": "p1"}, None))

    def test_new_style_has_no_live_link(self):
        text = pr_preview.render({"brand-new": "p1"}, "pk.x")
        self.assertIn("https://console.mapbox.com/studio/styles/teamimpact/p1/edit/", text)
        self.assertNotIn("compare", text)
        self.assertNotIn("[live]", text)

    def test_removed_styles_listed_in_comment(self):
        text = pr_preview.render({}, None, ["dse-test"])
        self.assertIn("### To be deleted on merge", text)
        self.assertIn("- `dse-test`", text)
        self.assertIn(f"[live](https://console.mapbox.com/studio/styles/teamimpact/{LIVE}/edit/)", text)
        self.assertNotIn("No styles change", text)

    def test_removed_style_without_id_has_no_link(self):
        text = pr_preview.render({}, None, ["gone-style"])
        self.assertIn("- `gone-style`", text)
        self.assertNotIn("live", text)

    def test_previews_and_removed_together(self):
        text = pr_preview.render({"dse-test": "p1"}, "pk.x", ["dse-dark-test"])
        self.assertIn("- `dse-test`:", text)
        self.assertIn("### To be deleted on merge", text)
        self.assertIn("- `dse-dark-test`:", text)

    def test_imports_without_requests(self):
        result = subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, 'scripts'); import pr_preview"], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)


class Styles(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)
        self.api = mock.Mock(return_value={"id": "created"})
        self.get_all = mock.Mock(return_value=[])
        self.mapbox = types.SimpleNamespace(api=self.api, get_all=self.get_all, USERNAME="teamimpact")
        patcher = mock.patch.dict(sys.modules, {"mapbox": self.mapbox})
        patcher.start()
        self.addCleanup(patcher.stop)

    def listed(self, *styles):
        self.get_all.return_value = [{"name": name, "id": style_id} for name, style_id in styles]

    def built(self, name="dse-test"):
        (self.folder / f"{name}.json").write_text(json.dumps({"id": "real", "name": name, "layers": []}))

    def test_new_style_is_created(self):
        self.built()
        self.assertEqual(pr_preview.update(12, self.folder, {}), {"dse-test": "created"})
        args, kwargs = self.api.call_args
        self.assertEqual(args[0], "post")
        self.assertEqual(kwargs["json"]["name"], "dse-test-pr-12")
        self.assertNotIn("id", kwargs["json"])

    def test_existing_preview_is_patched(self):
        self.built()
        self.assertEqual(pr_preview.update(12, self.folder, {"dse-test": "p1"}), {"dse-test": "p1"})
        self.assertEqual([call.args[1].rsplit("/", 2)[-2:] for call in self.api.call_args_list], [["p1", "draft"], ["teamimpact", "p1"]])
        self.assertTrue(all(call.args[0] == "patch" for call in self.api.call_args_list))

    def test_gone_preview_is_recreated(self):
        self.built()
        self.api.side_effect = [None, {"id": "new"}]
        self.assertEqual(pr_preview.update(12, self.folder, {"dse-test": "p1"}), {"dse-test": "new"})
        self.assertEqual(self.api.call_args.args[0], "post")

    def test_sentinel_only_is_empty_and_deletes_stale(self):
        (self.folder / "changed.txt").write_text("")
        self.assertEqual(pr_preview.update(12, self.folder, {"old": "p1"}), {})
        self.assertEqual([c.args[0] for c in self.api.call_args_list], ["delete"])

    def test_real_style_id_is_refused(self):
        self.built()
        with self.assertRaises(Fail):
            pr_preview.update(12, self.folder, {"dse-test": LIVE})
        self.api.assert_not_called()

    def test_bad_name_is_refused(self):
        self.built("Bad_Name")
        with self.assertRaises(Fail):
            pr_preview.update(12, self.folder, {})

    def test_delete_all(self):
        pr_preview.delete_all({"a": "p1", "b": "p2"})
        self.assertEqual([c.args[0] for c in self.api.call_args_list], ["delete", "delete"])

    def test_other_prs_and_other_styles_are_ignored(self):
        self.listed(("dse-test-pr-1", "p1"), ("dse-test-pr-120", "p120"), ("some-map", "other"), ("dse-test-pr-12", "p12"))
        self.assertEqual(pr_preview.find_previews(12), {"dse-test": "p12"})


class Command(unittest.TestCase):
    setUp = Styles.setUp
    listed = Styles.listed

    def run_main(self, *args):
        posted = []
        with mock.patch.object(sys, "argv", ["pr_preview.py", *args]), \
             mock.patch.object(pr_preview, "post_comment", lambda pr, body, create: posted.append((pr, body, create))):
            pr_preview.main()
        return [(pr, body) for pr, body, create in posted if create]

    def test_usage(self):
        result = subprocess.run([sys.executable, "scripts/pr_preview.py"], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn("usage:", result.stderr)

    def test_nothing_to_say_posts_no_comment(self):
        self.assertEqual(self.run_main("update", "12", str(self.folder)), [])

    def test_delete_only_pr_posts_a_comment(self):
        (self.folder / "removed.txt").write_text("dse-test\n")
        [(pr, body)] = self.run_main("update", "12", str(self.folder))
        self.assertEqual(pr, 12)
        self.assertIn("### To be deleted on merge", body)

    def test_removed_txt_ignored_when_absent(self):
        self.assertEqual(self.run_main("update", "12", str(self.folder)), [])

    def test_update_stale_preview_says_no_previews(self):
        self.listed(("old-pr-12", "p1"))
        [(pr, body)] = self.run_main("update", "12", str(self.folder))
        self.assertEqual(self.api.call_args.args[0], "delete")
        self.assertIn("No styles change; no previews.", body)

    def test_delete_says_previews_are_deleted(self):
        self.listed(("old-pr-12", "p1"))
        [(pr, body)] = self.run_main("delete", "12")
        self.assertEqual((pr, self.api.call_args.args[0]), (12, "delete"))
        self.assertIn("previews are deleted", body)
        self.assertNotIn("No styles change", body)

    def test_delete_with_no_previews_posts_nothing(self):
        self.assertEqual(self.run_main("delete", "12"), [])

    def test_delete_keeps_artifacts(self):
        with mock.patch.object(pr_preview, "delete_artifacts") as artifacts:
            self.run_main("delete", "12")
        artifacts.assert_not_called()

    def test_cleanup_deletes_styles_then_artifacts(self):
        self.listed(("old-pr-12", "p1"))
        with mock.patch.object(pr_preview, "delete_artifacts") as artifacts:
            [(pr, body)] = self.run_main("cleanup", "12")
        self.assertEqual(self.api.call_args.args[0], "delete")
        self.assertIn("previews are deleted", body)
        artifacts.assert_called_once_with(12)


class PostComment(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.found = ""
        def gh(*args):
            self.calls.append(args)
            return self.found if "--paginate" in args else ""
        patchers = [mock.patch.object(pr_preview, "gh", gh), mock.patch.dict("os.environ", {"GITHUB_REPOSITORY": "o/r"})]
        for p in patchers:
            p.start()
            self.addCleanup(p.stop)

    def test_edits_first_existing_comment(self):
        self.found = "11\n22\n"
        pr_preview.post_comment(12, "body")
        self.assertEqual(self.calls[-1][:4], ("api", "-X", "PATCH", "repos/o/r/issues/comments/11"))

    def test_edits_but_never_adds_when_create_is_false(self):
        self.found = "11\n"
        pr_preview.post_comment(12, "body", create=False)
        self.assertEqual(self.calls[-1][2], "PATCH")
        self.calls.clear()
        self.found = ""
        pr_preview.post_comment(12, "body", create=False)
        self.assertEqual(len(self.calls), 1)

    def test_adds_comment_when_none(self):
        pr_preview.post_comment(12, "body")
        self.assertEqual(self.calls[-1], ("api", "-X", "POST", "repos/o/r/issues/12/comments", "-f", "body=body"))


class DeleteArtifacts(unittest.TestCase):
    def test_deletes_live_preview_artifacts_of_the_prs_commits(self):
        calls = []
        replies = {
            "repos/o/r/pulls/12": "feat/x\n",
            "repos/o/r/pulls/12/commits": "a1\nb2\n",
            "repos/o/r/actions/runs?event=pull_request&branch=feat%2Fx": "100 a1\n200 other\n",
            "repos/o/r/actions/runs/100/artifacts": "7\n",
        }
        def gh(*args):
            calls.append(args)
            return replies.get(args[1], "") if args[1] != "-X" else ""
        with mock.patch.object(pr_preview, "gh", gh), mock.patch.dict("os.environ", {"GITHUB_REPOSITORY": "o/r"}):
            pr_preview.delete_artifacts(12)
        self.assertEqual([c for c in calls if c[1] == "-X"], [("api", "-X", "DELETE", "repos/o/r/actions/artifacts/7")])
        self.assertNotIn("repos/o/r/actions/runs/200/artifacts", [c[1] for c in calls])


class Paging(unittest.TestCase):
    def setUp(self):
        self.request = mock.Mock()
        fake = types.SimpleNamespace(request=self.request, RequestException=Exception)
        patcher = mock.patch.dict(sys.modules, {"requests": fake})
        patcher.start()
        self.addCleanup(patcher.stop)
        sys.modules.pop("mapbox", None)
        self.mapbox = importlib.import_module("mapbox")
        self.addCleanup(sys.modules.pop, "mapbox", None)
        self.mapbox._token = "fake"

    def page(self, items, next_url=None, status=200):
        return types.SimpleNamespace(status_code=status, text="error fake", json=lambda: items,
                                     links={"next": {"url": next_url}} if next_url else {})

    def test_pages_are_followed_without_the_old_token(self):
        url = "https://api.mapbox.com/styles/v1/teamimpact?start=p1&access_token=old"
        self.request.side_effect = [self.page([1], url), self.page([2])]
        self.assertEqual(self.mapbox.get_all("https://api.mapbox.com/styles/v1/teamimpact"), [1, 2])
        args, kwargs = self.request.call_args
        self.assertEqual(args[1], "https://api.mapbox.com/styles/v1/teamimpact?start=p1")
        self.assertEqual(kwargs["params"]["access_token"], "fake")

    def test_next_page_on_another_host_is_refused(self):
        self.request.return_value = self.page([1], "http://evil.example/styles?access_token=old")
        with self.assertRaisesRegex(Fail, "next page is not on https://api.mapbox.com"):
            self.mapbox.get_all("https://api.mapbox.com/styles/v1/teamimpact")
        self.assertEqual(self.request.call_count, 1)

    def test_token_across_the_cut_is_redacted(self):
        page = self.page([], status=403)
        page.text = "x" * 498 + "fake"
        self.request.return_value = page
        with self.assertRaises(Fail) as caught:
            self.mapbox.get_all("https://api.mapbox.com/styles/v1/teamimpact")
        self.assertNotIn("fa", str(caught.exception)[-10:])

    def test_error_redacts_token(self):
        self.request.return_value = self.page([], status=403)
        with self.assertRaisesRegex(Fail, r"GET .*HTTP 403 error \[redacted\]"):
            self.mapbox.get_all("https://api.mapbox.com/styles/v1/teamimpact")


if __name__ == "__main__":
    unittest.main()
