import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from loop_prompt import LIMIT, TEMPLATES, build_prompt
from task_registry import get_task


class PromptTest(TestCase):
    def test_all_templates_are_bounded_and_redacted(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "straight-ssh.json").write_text('{"host":"robot@private-lab.internal"}')
            leak = ('/home/alice/secret.json private-lab.internal OPENAI_API_KEY=small_secret sk-proj-Ab01234567 '
                    '{"OLD_PROVIDER_TOKEN":"historical-sensitive"} ' + "測定"*9000)
            row = {"plan": {"choice": "reverse/15", "action": "explore"},
                   "evaluation": {"passed": True, "objective": -0.01, "reasons": [leak]}}
            loop = type("Fixture", (), {"root": root, "store": root, "overview": lambda *_: {
                "verdict": {"status": "stuck", "headline":"Stuck"},
                "nights": [{"date":"2026-12-08","pdca":{"rounds":[row]*15,"errors":[{"message":leak}],
                                                      "diagnostics":[{"reason":leak}]}}],
                "model": {}, "series": [], "comparison":{"errors":{}}, "plan":{}, "candidate":None,
            }})()
            task = get_task("straight_course")
            with patch.dict("os.environ", {"OPENAI_API_KEY": "small_secret"}):
                for kind in ("auto", *TEMPLATES):
                    result = build_prompt(loop, task, kind)
                    self.assertLessEqual(result["bytes"], LIMIT)
                    self.assertEqual(result["bytes"], len(result["text"].encode()))
                    for secret in ("/home/", "private-lab.internal", "KEY", "small_secret", "sk-proj", "historical-sensitive"):
                        self.assertNotIn(secret, result["text"])
            self.assertIn("[Evidence truncated]", build_prompt(loop, task)["text"])
