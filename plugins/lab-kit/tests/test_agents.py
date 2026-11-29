import os
import re
import unittest

AGENTS = os.path.join(os.path.dirname(__file__), "..", "agents")
ROLES = {"analyst": "sonnet", "coder": "sonnet", "reviewer": "sonnet",
         "spec-writer": "haiku", "librarian": "haiku", "designer": "opus"}


def front(text):
    m = re.match(r"---\n(.*?)\n---\n", text, re.S)
    return dict(l.split(": ", 1) for l in m.group(1).splitlines())


class AgentsTest(unittest.TestCase):
    def test_six_roles(self):
        self.assertEqual({f[:-3] for f in os.listdir(AGENTS)}, set(ROLES))

    def test_each_agent(self):
        for role, model in ROLES.items():
            with open(os.path.join(AGENTS, role + ".md")) as f:
                text = f.read()
            fm = front(text)
            self.assertEqual(fm["name"], role)
            self.assertEqual(fm["model"], model, role)
            self.assertEqual(fm["omitClaudeMd"], "true", role)
            self.assertIn("tools", fm)
            # reads AUTONOMY, then the project part, which wins on conflict, then the card
            i, j = text.index("ledger/AUTONOMY.md"), text.index("docs/agents/%s.md" % role.upper())
            self.assertLess(i, j)
            self.assertIn("the project wins", text)
            self.assertIn("## What you return", text)


if __name__ == "__main__":
    unittest.main()
