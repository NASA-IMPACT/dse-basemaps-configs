import json
import subprocess
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import remove
from common import STYLES_DIR, Fail, load_json

LIVE = load_json(STYLES_DIR / "dse-test.json")["id"]


class Remove(unittest.TestCase):
    def setUp(self):
        self.api = mock.Mock(return_value={})
        self.mapbox = types.SimpleNamespace(api=self.api, USERNAME="teamimpact")
        patcher = mock.patch.dict(sys.modules, {"mapbox": self.mapbox})
        patcher.start()
        self.addCleanup(patcher.stop)

    def git_returns(self, stdout="", returncode=0):
        return subprocess.CompletedProcess(["git"], returncode, stdout=stdout, stderr="")

    def test_deletes_by_id_from_before_commit(self):
        with mock.patch.object(remove.subprocess, "run", return_value=self.git_returns(json.dumps({"id": "abc", "look": "x"}))) as git:
            remove.remove("gone-style", "deadbeef")
        git.assert_called_once()
        self.assertIn("deadbeef:styles/gone-style.json", git.call_args.args[0])
        self.api.assert_called_once_with(
            "delete",
            "https://api.mapbox.com/styles/v1/teamimpact/abc",
            ok=(200, 201, 204, 404),
        )

    def test_rename_deletes_nothing(self):
        with mock.patch.object(remove.subprocess, "run", return_value=self.git_returns(json.dumps({"id": LIVE, "look": "light"}))):
            _, msg = remove.remove("dse-test-old", "deadbeef")
        self.assertIn("kept", msg)
        self.api.assert_not_called()

    def test_refuses_style_still_present(self):
        with mock.patch.object(remove.subprocess, "run", return_value=self.git_returns(json.dumps({"id": LIVE, "look": "light"}))):
            _, msg = remove.remove("dse-test", "deadbeef")
        self.assertIn("kept", msg)
        self.api.assert_not_called()

    def test_removed_file_without_id_deletes_nothing(self):
        with mock.patch.object(remove.subprocess, "run", return_value=self.git_returns(json.dumps({"look": "x"}))):
            _, msg = remove.remove("gone-style", "deadbeef")
        self.assertIn("no id", msg)
        self.api.assert_not_called()

    def test_unknown_at_commit_fails(self):
        with mock.patch.object(remove.subprocess, "run", return_value=self.git_returns(returncode=128)):
            with self.assertRaises(Fail):
                remove.remove("gone-style", "deadbeef")
        self.api.assert_not_called()

    def test_stops_at_first_error(self):
        with mock.patch.object(remove.subprocess, "run", side_effect=[self.git_returns(returncode=1), self.git_returns(json.dumps({"id": "abc"}))]), \
             mock.patch.object(sys, "argv", ["remove.py", "--at", "deadbeef", "first-gone", "second-gone"]):
            with self.assertRaises(SystemExit) as caught:
                remove.main()
        self.assertEqual(caught.exception.code, 1)
        self.api.assert_not_called()

    def test_usage(self):
        result = subprocess.run([sys.executable, "scripts/remove.py"], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn("usage:", result.stderr)

    def test_imports_without_requests(self):
        result = subprocess.run(
            [sys.executable, "-c", "import sys; sys.path.insert(0, 'scripts'); import remove"],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
