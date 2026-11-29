import os
import stat
import subprocess
import tempfile
import time
import unittest

HOOK = os.path.join(os.path.dirname(__file__), "..", "scripts", "state-hook.sh")


def run(root, env=None, stdin='{"hook_event_name":"UserPromptSubmit"}'):
    e = {k: v for k, v in os.environ.items() if k not in ("CLAUDE_PROJECT_DIR", "LAB_KIT_BIN")}
    e["CLAUDE_PROJECT_DIR"] = root
    e.update(env or {})
    p = subprocess.run(["bash", HOOK], input=stdin, capture_output=True, text=True, env=e, timeout=20)
    return p.returncode, p.stdout


class StateHookTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def fake_bin(self, body, name="labkit", where=None):
        where = where or os.path.join(self.root, ".cache")
        os.makedirs(where, exist_ok=True)
        path = os.path.join(where, name)
        with open(path, "w") as f:
            f.write("#!/usr/bin/env bash\n" + body + "\n")
        os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR)
        return path

    def test_not_a_lab_project_is_silent(self):
        self.assertEqual(run(self.root), (0, ""))

    def test_missing_binary_one_line(self):
        os.makedirs(os.path.join(self.root, "ledger", "cards"))
        rc, out = run(self.root)
        self.assertEqual(rc, 0)
        self.assertIn("unavailable", out)
        self.assertEqual(len(out.strip().splitlines()), 1)

    def test_prints_brief(self):
        os.makedirs(os.path.join(self.root, "ledger", "cards"))
        self.fake_bin('[ "$3 $4" = "state --brief" ] && echo "## Current state" && echo "Needs you: nothing."')
        rc, out = run(self.root)
        self.assertEqual(rc, 0)
        self.assertIn("Needs you: nothing.", out)

    def test_stale_binary(self):
        os.makedirs(os.path.join(self.root, "ledger", "cards"))
        self.fake_bin("echo ok")
        time.sleep(1.1)
        os.makedirs(os.path.join(self.root, "labkit"))
        open(os.path.join(self.root, "labkit", "main.go"), "w").close()
        with open(os.path.join(self.root, ".cache", "labkit.src"), "w") as f:
            f.write("labtest\nlabkit\n")   # the first dir does not exist: skipped
        rc, out = run(self.root)
        self.assertEqual(rc, 0)
        self.assertIn("older than its sources in " + os.path.join(self.root, "labkit"), out)

    def test_no_src_file_means_no_stale_check(self):
        os.makedirs(os.path.join(self.root, "ledger", "cards"))
        self.fake_bin("echo ok")
        time.sleep(1.1)
        os.makedirs(os.path.join(self.root, "labkit"))
        open(os.path.join(self.root, "labkit", "main.go"), "w").close()
        self.assertEqual(run(self.root), (0, "ok\n"))

    def test_old_labtest_name_is_not_used(self):
        os.makedirs(os.path.join(self.root, "ledger", "cards"))
        self.fake_bin("echo old", name="labtest")
        rc, out = run(self.root, env={"PATH": "/usr/bin:/bin"})
        self.assertIn("unavailable", out)

    def test_path_fallback(self):
        os.makedirs(os.path.join(self.root, "ledger", "cards"))
        pathdir = os.path.join(self.root, "pathbin")
        self.fake_bin("echo from-path", where=pathdir)
        rc, out = run(self.root, env={"PATH": pathdir + ":/usr/bin:/bin"})
        self.assertEqual((rc, out.strip()), (0, "from-path"))

    def test_project_binary_beats_path(self):
        os.makedirs(os.path.join(self.root, "ledger", "cards"))
        pathdir = os.path.join(self.root, "pathbin")
        self.fake_bin("echo from-path", where=pathdir)
        self.fake_bin("echo from-project")
        rc, out = run(self.root, env={"PATH": pathdir + ":/usr/bin:/bin"})
        self.assertEqual(out.strip(), "from-project")

    def test_override_beats_project_binary(self):
        os.makedirs(os.path.join(self.root, "ledger", "cards"))
        self.fake_bin("echo from-project")
        other = self.fake_bin("echo from-override", name="other", where=os.path.join(self.root, "x"))
        self.assertEqual(run(self.root, env={"LAB_KIT_BIN": other})[1].strip(), "from-override")

    def test_failing_binary_exits_zero(self):
        os.makedirs(os.path.join(self.root, "ledger", "cards"))
        self.fake_bin("echo boom >&2; exit 3")
        rc, out = run(self.root)
        self.assertEqual(rc, 0)
        self.assertIn("failed: boom", out)

    def test_lab_kit_bin_override(self):
        os.makedirs(os.path.join(self.root, "ledger", "cards"))
        other = self.fake_bin("echo from-override")
        rc, out = run(self.root, env={"LAB_KIT_BIN": other})
        self.assertEqual((rc, out.strip()), (0, "from-override"))


if __name__ == "__main__":
    unittest.main()
