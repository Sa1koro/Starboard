"""Play a mixed conversation through the audit's offline host and hold the input to its budget."""

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "tools/audit_token_budget.py"


class TokenBudgetTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.enterContext(patch.dict(sys.modules))
        self.enterContext(patch.object(sys, "path", list(sys.path)))
        spec = importlib.util.spec_from_file_location("audit_token_budget", SCRIPT)
        self.audit = sys.modules[spec.name] = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.audit)

    def test_only_a_long_shared_prefix_is_cheap(self):
        chat = self.audit.Chat(None, "", None, 0)
        for text in ("好" * 5000, "好" * 5000 + "新" * 5000, "好" * 20000, "换" * 20000):
            req = self.audit.NS(system_prompt="")
            chat.send(req, "", [{"role": "user", "content": text}], 0)
        first, longer, same, other = chat.requests
        self.assertEqual((first.cached, other.cached), (0, 0))
        # Too short to count at 3,000 tokens, then everything but the last 2,050 tokens.
        self.assertEqual(longer.cached, 0)
        self.assertEqual(same.cached, 0)
        chat.send(req, "", [{"role": "user", "content": "好" * 20000}], 0)
        self.assertAlmostEqual(chat.requests[-1].cached, chat.requests[-1].total - 2050)

    async def test_mixed_conversation_stays_small(self):
        audit = self.audit
        audit.stub_host()
        folder = Path(self.enterContext(tempfile.TemporaryDirectory(ignore_cleanup_errors=True)))
        sys.path.insert(0, str(folder))
        with contextlib.redirect_stdout(io.StringIO()) as out:
            (version,) = audit.collect("no-such-commit", folder)
        self.assertIn("no-such-commit", out.getvalue())
        chat = audit.Chat(version.start(), "人格", lambda mode: "", 30)
        turns = [await chat.turn(case) for case in audit.session(2)]
        self.assertEqual(len({t.system for t in turns}), 1)
        for case, turn in zip(audit.session(2), turns):
            with self.subTest(case=case.text):
                self.assertLessEqual(turn.injected, 2000)
                self.assertLessEqual(turn.returned, 3 * 2200 + 200)
                self.assertLessEqual(len(turn.requests), 5)
                self.assertLess(turn.temporary, 6500)
        saved = json.dumps(chat.history, ensure_ascii=False)
        self.assertLess(len(saved), 9000)
        self.assertNotIn("turn_guidance", saved)
        self.assertNotIn("BEGIN CONTEXT", saved)


if __name__ == "__main__":
    unittest.main()
