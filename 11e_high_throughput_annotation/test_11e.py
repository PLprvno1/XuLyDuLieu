"""Windows simulation with synthetic output and a temporary result directory."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from zipfile import ZipFile

import benchmark_runner as bench
import runtime_fast as fast


class FakeOOM(Exception):
    pass


class Fake:
    def __init__(self, max_batch=16):
        self.info = dict(model_id="fixture", model_revision="a" * 40, gpu="fixture", capability=[7, 5])
        self.pad = 0
        self.max_batch = max_batch
        self.calls = []
        self.stop_file = None
        self.torch = SimpleNamespace(cuda=SimpleNamespace(reset_peak_memory_stats=lambda: None,
            max_memory_allocated=lambda: 1024, max_memory_reserved=lambda: 2048))

    @staticmethod
    def prepare(messages, mode):
        content = messages[-1]["content"]
        payload, _ = json.JSONDecoder().raw_decode(content.split("Dữ liệu bình luận (JSON):\n", 1)[1])
        item = payload["comment"]
        text = item.get("text", item)["raw_comment"]
        number = int(text)
        metadata = {}
        if mode in ("label", "logits"):
            metadata["candidate_token_ids"] = {code: [i] for i, code in enumerate(fast.LABELS)}
        if mode == "compact":
            metadata["compact_example_tokens"] = 20
        return {"input_ids": SimpleNamespace(shape=(1, 100 + (38 - number) % 16)), "fixture": number}, metadata

    @staticmethod
    def context():
        return 10000

    def infer(self, items, config):
        ids = [item[0]["fixture"] for item in items]
        self.calls.append((config["mode"], ids))
        if len(items) > self.max_batch:
            raise FakeOOM()
        if self.stop_file:
            self.stop_file.touch()
        mode = config["mode"]
        results = []
        for n in ids:
            code = tuple(fast.LABELS)[n % 5]
            if mode == "full":
                raw = json.dumps(dict(predicted_sentiment=fast.LABELS[code], confidence="high",
                                       mixed_sentiment=False, reason="Fixture", needs_human_review=False))
            elif mode == "compact":
                raw = json.dumps(dict(s=code, c="H", m=0, r=0))
            else:
                raw = code
            results.append((raw, 0 if mode == "logits" else 10,
                            {candidate: float(code == candidate) for candidate in fast.LABELS} if mode == "logits" else None))
        return results, {"generation_seconds": 0.001}

    @staticmethod
    def oom(exc):
        return isinstance(exc, FakeOOM)

    @staticmethod
    def recover_oom():
        pass


class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.package, cls.dev, cls.plan = fast.verify_package()
        cls.synthetic = [dict(annotation_id=f"ann_{i:024x}", **dict.fromkeys(fast.legacy.TEXT_FIELDS, str(i)))
                         for i in range(36)]

    def test_schema_strict_and_nulls(self):
        parsed = fast.parse_output('{"s":"U","c":"L","m":1,"r":0}', "compact")
        self.assertEqual(parsed, dict(predicted_sentiment="Neutral", confidence="low", mixed_sentiment=True,
                                      needs_human_review=False, reason=None))
        for text in ('{"s":"Q","c":"L","m":1,"r":0}', '{"s":"U","c":"L","m":true,"r":0}',
                     '{"s":"U","s":"P","c":"L","m":0,"r":0}', '{"s":"U","c":"L","m":0,'):
            with self.assertRaises(ValueError):
                fast.parse_output(text, "compact")
        for mode in ("label", "logits"):
            self.assertEqual(fast.parse_output("X", mode)["predicted_sentiment"], "Uncertain")
            self.assertIsNone(fast.parse_output("X", mode)["confidence"])
            with self.assertRaises(ValueError):
                fast.parse_output("Unknown", mode)

    def test_template_suffix_verification_supports_multitoken(self):
        encode = lambda value: [10] + [ord(value[-1]), 11]
        paths = fast.candidate_tokens([10], "prompt\n", encode)
        self.assertEqual(paths["E"], [ord("E"), 11])
        self.assertEqual(fast.reserved_tokens({"candidate_token_ids": paths}, fast.configuration()), 2)
        with self.assertRaisesRegex(ValueError, "Unstable"):
            fast.candidate_tokens([9], "prompt\n", encode)
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            fast.candidate_tokens([10], "prompt\n", lambda _: [10, 20])

    def test_original_prompt_and_ultra_lossless_dedup(self):
        row = self.synthetic[0] | {"clean_comment_teencode": "Different", "rating": "DO_NOT_INCLUDE"}
        payload = fast.deduplicate_variants(row)
        reconstructed = payload["text"] | {
            key: payload["text"][target] for key, target in payload["identical_to"].items()}
        self.assertEqual(reconstructed, fast.legacy.canonical_text_input(row))
        for method in fast.legacy.METHODS:
            expected = fast.legacy.build_messages(row, method, self.package["prompts"][method],
                                                 self.package["examples"])
            self.assertEqual(fast.make_messages(self.package, row, method, "original", "full", fast.ROOT), expected)
            messages = fast.make_messages(self.package, row, method, "ultra", "label", fast.ROOT)
            self.assertNotIn("DO_NOT_INCLUDE", str(messages))
            self.assertNotIn(row["annotation_id"], str(messages))

    def test_oom_retry_mapping_budget_resume_and_duplicate_protection(self):
        with TemporaryDirectory() as temp:
            engine = Fake(max_batch=2)
            cfg = fast.configuration(batch=4, token_budget=450)
            args = engine, self.package, self.synthetic[:8], cfg, temp
            folder, report, records = fast.execute(*args, scope="fixture", tag="oom", max_rows=4, progress=False)
            self.assertEqual(report["processed"], 4)
            self.assertGreater(report["timing"]["oom_batches"], 0)
            self.assertEqual([r["annotation_id"] for r in records],
                             [r["annotation_id"] for r in self.synthetic[:4]])
            self.assertTrue(any(r["attempt_number"] == 2 for r in records))
            (folder / "predictions.csv").unlink()
            _, report, records = fast.execute(*args, scope="fixture", tag="oom",
                                               expected_run=report["run_id"], progress=False)
            self.assertEqual([r["predicted_sentiment"] for r in records], [fast.LABELS[tuple(fast.LABELS)[i % 5]]
                                                                         for i in range(8)])
            self.assertEqual(len(bench.read_csv(folder / "predictions.csv")), 8)
            chunk = sorted(folder.glob("*.chunk"))[-1]
            chunk.write_bytes(chunk.read_bytes() + b"invalid")
            with self.assertRaisesRegex(ValueError, "checksum"):
                fast.execute(*args, scope="fixture", tag="oom", progress=False)

    def test_soft_stop_at_batch_boundary(self):
        with TemporaryDirectory() as temp:
            engine = Fake()
            engine.stop_file = Path(temp) / "STOP"
            cfg = fast.configuration(batch=2)
            args = engine, self.package, self.synthetic[:8], cfg, temp
            _, report, _ = fast.execute(*args, scope="fixture", tag="stop", stop_file=engine.stop_file, progress=False)
            self.assertEqual((report["processed"], len(engine.calls)), (2, 1))
            engine.stop_file.unlink()
            engine.stop_file = None
            _, report, _ = fast.execute(*args, scope="fixture", tag="stop", progress=False)
            self.assertEqual(report["processed"], 8)

    def test_benchmark_stages_and_reconnect(self):
        with TemporaryDirectory() as temp:
            engine = Fake()
            plan = self.plan | {"smoke_ids": [r["annotation_id"] for r in self.synthetic[:3]],
                                "screen_ids": [r["annotation_id"] for r in self.synthetic[:8]]}
            args = engine, self.package, self.synthetic, plan, temp
            folder, state = bench.run(*args, progress=False)
            finished = [j for j in state["jobs"] if j["state"] == "completed"]
            self.assertEqual(len(finished), 3)
            # Simulate an abruptly terminated attempt on the next job.
            job = state["jobs"][3]
            job.update(state="running", attempts=[dict(state="running", run_id="fixture")])
            # Simulate a crash after a completed report was written but before plan state commit.
            state["jobs"][0]["state"] = "running"
            fast.atomic(folder / "state.json", fast.blob(state))
            _, state = bench.run(*args, max_configs=30, progress=False)
            self.assertEqual(len(state["jobs"][0]["attempts"]), 1)
            self.assertEqual(state["jobs"][0]["attempts"][0]["run_id"], finished[0]["attempts"][0]["run_id"])
            self.assertEqual(state["jobs"][3]["attempts"][0]["state"], "interrupted")
            self.assertEqual(state["jobs"][3]["attempts"][1]["state"], "completed")
            summary = json.loads((folder / "benchmark_summary.json").read_bytes())
            self.assertIn("B", summary["comparisons"])
            self.assertEqual(summary["comparisons"]["B"]["logits_b1"]["polarity_agreement"], 1)
            _, state = bench.run(*args, stage="confirm", max_configs=4, control=True, progress=False)
            self.assertEqual(sum(j["stage"] == "C" and j["state"] == "completed" for j in state["jobs"]), 3)
            self.assertTrue((folder / "benchmark_summary.csv").is_file())

    def test_confirm_requires_screen_and_annotation_is_gated(self):
        with TemporaryDirectory() as temp:
            with self.assertRaisesRegex(ValueError, "Stage B"):
                bench.run(Fake(), self.package, self.dev, self.plan, temp, stage="confirm", progress=False)
            with self.assertRaisesRegex(ValueError, "approval"):
                fast.execute(Fake(), self.package, self.package["samples"], fast.configuration(), temp,
                             scope="annotation", tag="gated", progress=False)
            with self.assertRaisesRegex(ValueError, "rights"):
                fast.load_engine("qwen", "a" * 40)

    def test_package_previous_checksums_zip_and_notebooks(self):
        manifest = json.loads((fast.ROOT / "manifest.json").read_bytes())
        self.assertEqual(len(self.dev), 36)
        for name, expected in manifest["previous_task_sha256"].items():
            self.assertEqual(fast.legacy.sha256((fast.ROOT.parent / name).read_bytes()), expected)
        with ZipFile(fast.ROOT / "11E_Fast_Annotation_Package.zip") as archive:
            self.assertIsNone(archive.testzip())
            self.assertFalse(any("evaluation/" in name or "selection_audit" in name for name in archive.namelist()))
            for name, expected in manifest["files"].items():
                self.assertEqual(fast.legacy.sha256(archive.read("11E_Fast_Annotation_Package/" + name)), expected)
        for name in manifest["editable_notebooks"]:
            self.assertNotIn(name, manifest["files"])
            data = json.loads((fast.ROOT / name).read_bytes())
            self.assertEqual((data["nbformat"], data["nbformat_minor"]), (4, 5))
            self.assertEqual(len({cell["id"] for cell in data["cells"]}), len(data["cells"]))
            for cell in data["cells"]:
                if cell["cell_type"] == "code":
                    compile(cell["source"], name, "exec")

    def test_cli_status_from_outside_package(self):
        with TemporaryDirectory() as temp:
            result = subprocess.run([sys.executable, "-B", str(fast.ROOT / "local_runner.py"),
                                     "--output", temp, "status"], cwd=temp, capture_output=True, check=True)
            self.assertEqual(json.loads(result.stdout), {"benchmarks": [], "annotations": []})


if __name__ == "__main__":
    unittest.main()
