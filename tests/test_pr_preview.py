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


class Comment(unittest.TestCase):
    def test_links(self):
        text = pr_preview.render(12, {"test": "p1"}, {"test": "l1"}, "pk.x")
        self.assertIn("https://agent.mapbox.com/tools/style-compare?access_token=pk.x&before=teamimpact/l1&after=teamimpact/p1#4/39/-96", text)
        self.assertIn("https://console.mapbox.com/studio/styles/teamimpact/p1/edit/", text)
        self.assertIn("https://console.mapbox.com/studio/styles/teamimpact/l1/edit/", text)

    def test_no_token_no_compare_link(self):
        self.assertNotIn("style-compare", pr_preview.render(12, {"test": "p1"}, {"test": "l1"}, None))

    def test_new_style_has_no_live_link(self):
        text = pr_preview.render(12, {"test": "p1"}, {}, "pk.x")
        self.assertIn("https://console.mapbox.com/studio/styles/teamimpact/p1/edit/", text)
        self.assertNotIn("compare", text)
        self.assertNotIn("[live]", text)

    def test_imports_without_requests(self):
        result = subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, 'scripts'); import pr_preview"], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)


class Styles(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)
        self.api = mock.Mock(return_value={"id": "created"})
        self.mapbox = types.SimpleNamespace(api=self.api, USERNAME="teamimpact", token=lambda: "fake")
        self.requests = types.SimpleNamespace(get=mock.Mock(), RequestException=Exception)
        self.requests.get.return_value = self.page([])
        patcher = mock.patch.dict(sys.modules, {"mapbox": self.mapbox, "requests": self.requests})
        patcher.start()
        self.addCleanup(patcher.stop)

    def page(self, styles, next_url=None, status=200):
        return types.SimpleNamespace(status_code=status, text="error", json=lambda: styles,
                                     links={"next": {"url": next_url}} if next_url else {})

    def listed(self, *styles):
        self.requests.get.return_value = self.page([{"name": name, "id": style_id} for name, style_id in styles])

    def built(self, name="dse-test"):
        (self.folder / f"{name}.json").write_text(json.dumps({"id": "real", "name": name, "layers": []}))

    def test_new_style_is_created(self):
        self.built()
        self.assertEqual(pr_preview.update(12, self.folder), {"dse-test": "created"})
        args, kwargs = self.api.call_args
        self.assertEqual(args[0], "post")
        self.assertEqual(kwargs["json"]["name"], "dse-test-pr-12")
        self.assertNotIn("id", kwargs["json"])

    def test_existing_preview_is_patched(self):
        self.built()
        self.listed(("dse-test-pr-12", "p1"))
        self.assertEqual(pr_preview.update(12, self.folder), {"dse-test": "p1"})
        self.assertEqual([call.args[1].rsplit("/", 2)[-2:] for call in self.api.call_args_list], [["p1", "draft"], ["teamimpact", "p1"]])
        self.assertTrue(all(call.args[0] == "patch" for call in self.api.call_args_list))

    def test_gone_preview_is_recreated(self):
        self.built()
        self.listed(("dse-test-pr-12", "p1"))
        self.api.side_effect = [None, {"id": "new"}]
        self.assertEqual(pr_preview.update(12, self.folder), {"dse-test": "new"})
        self.assertEqual(self.api.call_args.args[0], "post")

    def test_sentinel_only_is_empty_and_deletes_stale(self):
        (self.folder / "changed.txt").write_text("")
        self.listed(("old-pr-12", "p1"))
        self.assertEqual(pr_preview.update(12, self.folder), {})
        self.assertEqual([c.args[0] for c in self.api.call_args_list], ["delete"])

    def test_stale_preview_is_deleted(self):
        self.listed(("old-pr-12", "p1"))
        self.assertEqual(pr_preview.update(12, self.folder), {})
        self.assertEqual(self.api.call_args.args[0], "delete")

    def test_real_style_id_is_refused(self):
        self.built()
        real_id = load_json(STYLES_DIR / "dse-test.json")["id"]
        self.listed(("dse-test-pr-12", real_id))
        with self.assertRaises(Fail):
            pr_preview.update(12, self.folder)
        self.api.assert_not_called()

    def test_bad_name_is_refused(self):
        self.built("Bad_Name")
        with self.assertRaises(Fail):
            pr_preview.update(12, self.folder)

    def test_delete_all(self):
        self.listed(("a-pr-12", "p1"), ("b-pr-12", "p2"))
        self.assertEqual(pr_preview.delete_all(12), {})
        self.assertEqual(self.api.call_count, 2)

    def test_other_prs_and_other_styles_are_ignored(self):
        self.listed(("dse-test-pr-1", "p1"), ("dse-test-pr-120", "p120"), ("some-map", "other"), ("dse-test-pr-12", "p12"))
        pr_preview.delete_all(12)
        self.assertEqual(self.api.call_count, 1)
        self.assertTrue(self.api.call_args.args[1].endswith("/p12"))

    def test_pages_are_followed(self):
        url = "https://api.mapbox.com/styles/v1/teamimpact?start=p1&access_token=old"
        self.requests.get.side_effect = [self.page([{"name": "a-pr-12", "id": "p1"}], url), self.page([{"name": "b-pr-12", "id": "p2"}])]
        self.assertEqual(pr_preview.find_previews(12), {"a": "p1", "b": "p2"})
        self.assertEqual(self.requests.get.call_count, 2)
        self.assertNotIn("access_token=old", self.requests.get.call_args.args[0])
        self.assertEqual(self.requests.get.call_args.kwargs["params"]["access_token"], "fake")

    def test_listing_error_raises_fail(self):
        self.requests.get.return_value = self.page([], status=403)
        with self.assertRaisesRegex(Fail, "GET .*HTTP 403"):
            pr_preview.find_previews(12)


class Command(unittest.TestCase):
    setUp = Styles.setUp
    page = Styles.page
    listed = Styles.listed

    def test_usage(self):
        result = subprocess.run([sys.executable, "scripts/pr_preview.py"], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn("usage:", result.stderr)

    def test_nothing_to_say_writes_no_comment(self):
        out = self.folder / "comment.txt"
        with mock.patch.object(sys, "argv", ["pr_preview.py", "update", "12", str(self.folder), str(out)]):
            pr_preview.main()
        self.assertFalse(out.exists())

    def test_delete_writes_empty_comment(self):
        self.listed(("old-pr-12", "p1"))
        out = self.folder / "comment.txt"
        with mock.patch.object(sys, "argv", ["pr_preview.py", "delete", "12", str(out)]):
            pr_preview.main()
        self.assertEqual(self.api.call_args.args[0], "delete")
        self.assertIn("No styles change; no previews.", out.read_text())

    def test_update_stale_preview_writes_empty_comment(self):
        self.listed(("old-pr-12", "p1"))
        out = self.folder / "comment.txt"
        with mock.patch.object(sys, "argv", ["pr_preview.py", "update", "12", str(self.folder), str(out)]):
            pr_preview.main()
        self.assertEqual(self.api.call_args.args[0], "delete")
        self.assertIn("No styles change; no previews.", out.read_text())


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
