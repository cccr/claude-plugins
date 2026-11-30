import importlib.util
import json
import os
import subprocess
import tempfile
import unittest

HOOK = os.path.join(os.path.dirname(__file__), "..", "scripts", "agents-hook.py")
_spec = importlib.util.spec_from_file_location("agents_hook", HOOK)
agents_hook = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(agents_hook)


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

    def test_mask_table(self):
        # (input, must not survive, must survive): a new gap is one line here
        pk = "-----BEGIN RSA PRIVATE KEY-----\nMIIABC\n-----END RSA PRIVATE KEY-----"
        table = [
            ("Authorization: Bearer abcdef123456TOKEN", "abcdef123456TOKEN", "Authorization"),
            ("token ghp_" + "a" * 30, "a" * 30, ""),
            ("key sk-" + "b" * 24, "b" * 24, ""),
            ("id AKIA" + "C" * 16, "C" * 16, ""),
            (pk, "MIIABC", ""),
            ('{"password": "hunter2secret"}', "hunter2secret", "password"),
            ('api_key = "abc def ghijk"', "ghijk", "api_key"),
            ("https://u:hunter2pw@h/x", "hunter2pw", "h/x"),
            ("https://user:pa/ss9word@host/x", "ss9word", "host/x"),
            ("mysql://root:pa@ss@h/db", "ss@h", "h/db"),
            ("curl -u bob:s3cretpw x", "s3cretpw", "curl"),
            ("curl --user bob:s3cretpw x", "s3cretpw", ""),
            ("x --password hunter2pw", "hunter2pw", ""),
            ("mysql -pSTUCKPW db", "STUCKPW", "db"),
            ("mysql -u r -p SEPPW db", "SEPPW", "db"),
            ("aws_secret_access_key = wJalrXUtnFEMIK7MDENG", "wJalrXUtnFEMIK7MDENG", "aws_secret_access_key"),
            ("AWS_SECRET_ACCESS_KEY = wJalrXUtnFEMIK7MDENG", "wJalrXUtnFEMIK7MDENG", ""),
            ("secret_access_key = wJalrXUtnFEMIK7MDENG", "wJalrXUtnFEMIK7MDENG", ""),
            ("secret_key: abcdefgh1234", "abcdefgh1234", ""),
            ("client_credentials: abcdefgh1234", "abcdefgh1234", ""),
            ("sshpass -p SSHPW ssh h", "SSHPW", "ssh h"),
            ("sshpass -pSSHPW ssh h", "SSHPW", "ssh h"),
            ("redis-cli -h r -a REDISPW ping", "REDISPW", "ping"),
            ("redis-cli -p 6379 ping", "", "redis-cli -p 6379 ping"),
            ("db pwd=PWDVAL1", "PWDVAL1", "pwd"),
            ('{"tok": "TOKVAL"}', "TOKVAL", "tok"),
            ("tok=TOKVAL12", "TOKVAL12", ""),
            ("mkdir -p /a/b && cp -p x y; ls -p; ssh -p 22 h; find . -print", "", "mkdir -p /a/b && cp -p x y; ls -p; ssh -p 22 h; find . -print"),
        ]
        for text, gone, kept in table:
            out = agents_hook.mask(text)
            if gone:
                self.assertNotIn(gone, out, text)
            self.assertIn(kept, out, text)

    def test_transcript_report_and_tokens(self):
        # one API message is logged once per content block: count it once; the reviewer of E-0050 ended
        # on a SubagentHandback call, so the hook's last_assistant_message was empty
        tp = os.path.join(self.root, "sub.jsonl")
        u = {"input_tokens": 2, "output_tokens": 10, "cache_creation_input_tokens": 100, "cache_read_input_tokens": 5000}
        rows = [{"type": "user", "message": {"content": "Card E-0050"}},
                {"type": "assistant", "message": {"id": "m1", "model": "m", "usage": u,
                 "content": [{"type": "text", "text": "Let me look."}]}},
                {"type": "assistant", "message": {"id": "m1", "model": "m", "usage": u,
                 "content": [{"type": "tool_use", "name": "Bash", "input": {}}]}},
                {"type": "assistant", "message": {"id": "m2", "model": "m", "usage": u,
                 "content": [{"type": "tool_use", "name": "SubagentHandback",
                              "input": {"message": "approve: token=abcdefghij all good"}}]}}]
        with open(tp, "w") as f:
            f.write("\n".join(json.dumps(r) for r in rows) + "\n")
        self.fire({"hook_event_name": "SubagentStop", "session_id": "s", "agent_id": "a1", "agent_type": "t",
                   "agent_transcript_path": tp, "last_assistant_message": ""})
        r = self.rows()[0]
        self.assertEqual(r["tokens"], 2 * 112)
        self.assertEqual(r["report"], "approve: token=*** all good")

    def test_bash_summary_skips_scene_setting(self):
        for cmd, want in [("cd ~/drone-lab && go test ./...", "go"), ("export A=1; FOO=2 ./lab state", "lab"),
                          ("cd /x", ""), ("a=1 b=2 /usr/bin/curl x | jq", "curl"), ("cd /x\nmake test", "make")]:
            self.assertEqual(agents_hook.summary("Bash", {"command": cmd}), want, cmd)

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
