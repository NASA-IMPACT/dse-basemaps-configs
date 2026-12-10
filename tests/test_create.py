import json
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import create
from common import Fail


class Create(unittest.TestCase):
    def setUp(self):
        self.api = mock.Mock(return_value={"id": "created", "layers": []})
        self.get_all = mock.Mock(return_value=[])
        self.mapbox = types.SimpleNamespace(api=self.api, get_all=self.get_all, USERNAME="teamimpact")
        patcher = mock.patch.dict(sys.modules, {"mapbox": self.mapbox})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_imports_without_requests(self):
        result = subprocess.run(
            [sys.executable, "-c", "import sys; sys.path.insert(0, 'scripts'); import create"],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_creates_when_no_match(self):
        self.get_all.return_value = [{"name": "other", "id": "other-1"}]
        with mock.patch.object(create, "load_json", return_value={"name": "dse-new", "layers": []}):
            style_id, _ = create.create_style("dse-new")
        self.assertEqual(style_id, "created")
        self.api.assert_called_once_with(
            "post",
            "https://api.mapbox.com/styles/v1/teamimpact",
            json={"name": "dse-new", "layers": []},
        )

    def test_reuses_existing_style_by_name(self):
        self.get_all.return_value = [{"name": "dse-new", "id": "exist-1"}]
        with mock.patch.object(create, "load_json", return_value={"name": "dse-new", "layers": []}):
            style_id, msg = create.create_style("dse-new")
        self.assertEqual(style_id, "exist-1")
        self.assertIn("existing", msg)
        self.assertNotIn("post", [c.args[0] for c in self.api.call_args_list])

    def test_reuse_sends_built_content_like_push(self):
        style = {"name": "dse-new", "layers": [{"id": "x"}]}
        self.get_all.return_value = [{"name": "dse-new", "id": "exist-1"}]
        self.api.return_value = {"layers": [{"id": "x"}], "modified": "now"}
        with mock.patch.object(create, "load_json", return_value=style):
            create.create_style("dse-new")
        self.assertEqual(self.api.call_args_list, [
            mock.call("patch", "https://api.mapbox.com/styles/v1/teamimpact/exist-1/draft", json=style),
            mock.call("patch", "https://api.mapbox.com/styles/v1/teamimpact/exist-1", json=style),
        ])

    def test_reuse_fails_when_mapbox_drops_layers(self):
        self.get_all.return_value = [{"name": "dse-new", "id": "exist-1"}]
        self.api.return_value = {"layers": []}
        with mock.patch.object(create, "load_json", return_value={"name": "dse-new", "layers": [{"id": "x"}]}):
            with self.assertRaises(Fail) as caught:
                create.create_style("dse-new")
        self.assertIn("Mapbox returned 0 layers, sent 1", str(caught.exception))

    def test_reused_id_is_recorded_into_style_file(self):
        self.get_all.return_value = [{"name": "dse-new", "id": "exist-1"}]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "dse-new.json"
            path.write_text(json.dumps({"look": "light"}) + "\n")
            with mock.patch.object(create, "load_style", side_effect=lambda _: json.loads(path.read_text())), \
                 mock.patch.object(create, "style_path", return_value=path), \
                 mock.patch.object(create, "load_json", return_value={"name": "dse-new", "layers": []}), \
                 mock.patch.object(create.build, "build"):
                create.create("dse-new")
            self.assertEqual(json.loads(path.read_text()), {"id": "exist-1", "look": "light"})
        self.assertNotIn("post", [c.args[0] for c in self.api.call_args_list])

    def test_fails_when_multiple_styles_have_name(self):
        self.get_all.return_value = [{"name": "dse-new", "id": "id1"}, {"name": "dse-new", "id": "id2"}]
        with mock.patch.object(create, "load_json", return_value={"name": "dse-new", "layers": []}):
            with self.assertRaises(Fail) as caught:
                create.create_style("dse-new")
        self.assertIn("2 styles named dse-new", str(caught.exception))
        self.assertIn("id1", str(caught.exception))
        self.assertIn("id2", str(caught.exception))
        self.api.assert_not_called()


if __name__ == "__main__":
    unittest.main()
