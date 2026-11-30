import json
import os
import subprocess
import tempfile
import unittest

HOOK = os.path.join(os.path.dirname(__file__), "..", "scripts", "agents-hook.py")


class AgentsHookTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        os.makedirs(os.path.join(self.root, "ledger", "cards"))
        self.log = os.path.join(self.root, ".cache", "agents.jsonl")

    def tearDown(self):
        self.tmp.cleanup()

    def fire(self, ev, env=None, raw=None):
        e = {k: v for k, v in os.environ.items() if k != "CLAUDE_PROJECT_DIR"}
        e["CLAUDE_PROJECT_DIR"] = self.root
        e.update(env or {})
        p = subprocess.run(["python3", HOOK], input=raw if raw is not None else json.dumps(ev),
                           capture_output=True, text=True, env=e, timeout=20)
        self.assertEqual((p.returncode, p.stdout), (0, ""))

    def rows(self):
        with open(self.log) as f:
            return [json.loads(x) for x in f]

    def test_tool_summary_has_no_contents(self):
        self.fire({"hook_event_name": "PreToolUse", "session_id": "s", "agent_id": "a1", "tool_name": "Bash",
                   "tool_input": {"command": "curl -H 'Authorization: Bearer abcdef123456' x"}})
        self.fire({"hook_event_name": "PreToolUse", "session_id": "s", "tool_name": "Write",
                   "tool_input": {"file_path": "/r/f.txt", "content": "SECRET BODY"}})
        r = self.rows()
        self.assertEqual((r[0]["agent"], r[0]["summary"]), ("a1", "curl"))
        self.assertEqual((r[1]["agent"], r[1]["summary"]), ("lead", "/r/f.txt"))
        with open(self.log) as f:
            self.assertNotIn("SECRET BODY", f.read())

    def test_spawn_start_stop(self):
        self.fire({"hook_event_name": "PreToolUse", "session_id": "s", "tool_name": "Agent",
                   "tool_input": {"subagent_type": "lab-kit:coder", "description": "do it",
                                  "prompt": "Card E-0055, token=abcdefghij"}})
        tp = os.path.join(self.root, "sub.jsonl")
        with open(tp, "w") as f:
            f.write(json.dumps({"type": "user", "message": {"content": "Card E-0055"}}) + "\n")
            f.write(json.dumps({"type": "assistant", "message": {"model": "m1",
                    "usage": {"input_tokens": 10, "output_tokens": 5}}}) + "\n")
        self.fire({"hook_event_name": "SubagentStart", "session_id": "s", "agent_id": "a1", "agent_type": "lab-kit:coder"})
        self.fire({"hook_event_name": "SubagentStop", "session_id": "s", "agent_id": "a1", "agent_type": "lab-kit:coder",
                   "agent_transcript_path": tp, "last_assistant_message": "done E-0055"})
        r = self.rows()
        self.assertEqual([x["ev"] for x in r], ["tool", "spawn", "start", "stop"])
        self.assertEqual(r[1]["cards"], ["E-0055"])
        self.assertNotIn("abcdefghij", r[1]["prompt"])
        self.assertEqual((r[3]["model"], r[3]["tokens"], r[3]["report"]), ("m1", 15, "done E-0055"))

    def test_masking(self):
        key = "-----BEGIN RSA PRIVATE KEY-----\nMIIABC\n-----END RSA PRIVATE KEY-----"
        secrets = ["abcdef123456TOKEN", "ghp_" + "a" * 30, "sk-" + "b" * 24, "AKIA" + "C" * 16, "MIIABC", "hunter2pw"]
        self.fire({"hook_event_name": "Stop", "session_id": "s", "last_assistant_message":
                   "curl -H 'Authorization: Bearer abcdef123456TOKEN' %s %s %s\n%s https://u:hunter2pw@h/x" % tuple(secrets[1:4] + [key])})
        with open(self.log) as f:
            body = f.read()
        for x in secrets:
            self.assertNotIn(x, body)

    def test_masking_quoted_url_cli(self):
        text = ('{"password": "hunter2secret"} api_key = "abc def ghijk" https://user:pa/ss9word@host/x '
                'curl -u bob:s3cretpw x; mysql -pSTUCKPW db; mysql -p SEPPW db')
        self.fire({"hook_event_name": "Stop", "session_id": "s", "last_assistant_message": text})
        with open(self.log) as f:
            body = f.read()
        for x in ["hunter2secret", "abc def", "ghijk", "pa/ss9word", "s3cretpw", "STUCKPW", "SEPPW"]:
            self.assertNotIn(x, body)
        self.assertIn("host/x", body)

    def test_summaries(self):
        self.fire({"hook_event_name": "PreToolUse", "session_id": "s", "tool_name": "Bash",
                   "tool_input": {"command": "TOKEN=abc123456 FOO=1 /usr/bin/curl x"}})
        self.fire({"hook_event_name": "PreToolUse", "session_id": "s", "tool_name": "WebFetch",
                   "tool_input": {"url": "https://user:pw@example.com/p"}})
        r = self.rows()
        self.assertEqual((r[0]["summary"], r[1]["summary"]), ("curl", "example.com"))
        self.assertEqual(os.stat(self.log).st_mode & 0o777, 0o600)

    def test_wake_signal_and_prompt(self):
        self.fire({"hook_event_name": "UserPromptSubmit", "session_id": "s",
                   "prompt": "<task-notification><summary>E-0052 done</summary></task-notification>"})
        self.fire({"hook_event_name": "UserPromptSubmit", "session_id": "s", "prompt": "hi"})
        r = self.rows()
        self.assertEqual((r[0]["ev"], r[0]["text"], r[0]["cards"]), ("signal", "E-0052 done", ["E-0052"]))
        self.assertEqual(r[1]["ev"], "prompt")

    def test_never_fails(self):
        self.fire(None, raw="not json")
        self.fire({"hook_event_name": "PreToolUse"}, env={"CLAUDE_PROJECT_DIR": "/nonexistent"})
        self.assertFalse(os.path.exists(self.log))

    def test_rotates(self):
        ev = {"hook_event_name": "Stop", "session_id": "s", "last_assistant_message": "x" * 100}
        self.fire(ev, env={"LAB_KIT_AGENTS_MAX_BYTES": "50"})
        self.fire(ev, env={"LAB_KIT_AGENTS_MAX_BYTES": "50"})
        self.assertTrue(os.path.exists(self.log + ".1"))
        self.assertEqual(len(self.rows()), 1)


if __name__ == "__main__":
    unittest.main()
