"""Offline regression tests, run with python scripts/test_workflow.py."""
import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from validate_workflow import REGISTRY, suggest_prefix, validate
from workflow import compact, generate_workflow, inference_prefix


class WorkflowTest(unittest.TestCase):
    def setUp(self):
        self.args = SimpleNamespace(
            model_configs=["a|b"], extra_configs=["tokenizer_config|a|tokenizer"],
            generate_workflow=Path("test.json"), instructions=None, fps=25,
            widget_defaults=None, widget_values={}, prompt=None, seed=None, lyrics=None,
        )
        self.schema = {"required": {
            "pipe": ["DIFFSYNTH_PIPE"], "prompt": ["STRING"],
            "seed": ["INT", {"control_after_generate": True}],
            "num_inference_steps": ["INT"],
        }, "optional": {"image": ["IMAGE"], "strength": ["FLOAT", {"forceInput": True}]}}
        self.meta = {"loader": {
            "required": {"model_configs": ["DIFFSYNTH_MODEL_CONFIG_LIST"]},
            "optional": {"tokenizer_config": ["DIFFSYNTH_MODEL_CONFIG"], "vram_limit": ["DIFFSYNTH_VRAM_LIMIT"]},
        }, "inference": self.schema}

    def draft(self, key="ZImage"):
        meta = REGISTRY[key]
        self.meta.update(type_name=key, display_name=meta.display_name, output_type=meta.output_type)
        return json.loads(compact(generate_workflow(self.meta, self.args)))

    def test_connections_and_note(self):
        for key in ("ZImage", "WanVideo", "AceStep", "LTX2AudioVideo"):
            for count in range(1, 9):
                with self.subTest(key=key, count=count):
                    self.args.model_configs = ["a|b"] * count
                    graph = self.draft(key)
                    self.assertEqual(validate(graph, "test"), [])
                    self.assertEqual(graph["nodes"][0]["title"], "Getting Started")
                    if key == "LTX2AudioVideo":
                        video = next(n for n in graph["nodes"] if n["type"] == "CreateVideo")
                        self.assertIsNotNone(video["inputs"][2]["link"])
                        self.assertEqual(video["widgets_values"][0], 25)

    def test_invalid_drafts(self):
        graph = self.draft()
        graph["nodes"].pop(0)
        self.assertTrue(validate(graph, "test"))
        graph = self.draft()
        graph["links"][-1][0] += 1
        graph["last_link_id"] += 1
        self.assertTrue(validate(graph, "test"))

    def test_prefix(self):
        self.assertEqual(inference_prefix(self.schema, self.args), [])
        self.args.prompt = "test"
        self.assertEqual(inference_prefix(self.schema, self.args), ["test"])
        self.args.widget_values = {"num_inference_steps": 8}
        with self.assertRaises(ValueError):
            inference_prefix(self.schema, self.args)
        self.args.seed = 42
        self.assertEqual(inference_prefix(self.schema, self.args), ["test", 42, "fixed", 8])
        self.args.seed = None
        self.args.widget_defaults = dict(prompt="", seed=0, control_after_generate="randomize", num_inference_steps=8)
        self.assertEqual(inference_prefix(self.schema, self.args), ["test", 0, "randomize", 8])

    def test_trim(self):
        defaults = dict(prompt="", seed=42, control_after_generate="fixed", steps=8, tiled=False)
        values = list(defaults.values())
        for locks, expected in [([], []), (["control_after_generate"], values[:3]), (["steps"], values[:4])]:
            trimmed = suggest_prefix(values, defaults, locks)
            self.assertEqual(trimmed, expected)
            self.assertEqual(suggest_prefix(trimmed, defaults, locks), expected)
        values[-1] = 0
        self.assertEqual(len(suggest_prefix(values, defaults, [])), 5)


if __name__ == "__main__":
    unittest.main()
