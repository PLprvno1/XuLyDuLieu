"""Windows checks with fake tensors and inference. No model or review labels are produced."""
import csv
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "colab_package"))
import colab_runtime_optimized as opt


class Tensor:
    def __init__(self, rows):
        self.rows = rows
        self.shape = (len(rows), len(rows[0]))

    def new_full(self, shape, value):
        return Tensor([[value] * shape[1] for _ in range(shape[0])])


def cat(items, dim):
    if dim == 0:
        return Tensor([row for item in items for row in item.rows])
    return Tensor([sum((item.rows[0] for item in items), [])])


class FakeOOM(Exception):
    pass


class FakeEngine:
    def __init__(self, profile="fp16", oom_above=2, bad=False):
        self.info = dict(profile=profile, kind="qwen", model_id="fixture", gpu="fake",
                         model_revision="a" * 40, versions={}, compute_dtype="fp16",
                         backend_requested="auto", backend_resolved="sdpa", device_map={})
        self.torch = SimpleNamespace(cuda=SimpleNamespace(
            reset_peak_memory_stats=lambda: None, max_memory_allocated=lambda: 0,
            max_memory_reserved=lambda: 0))
        self.oom_above, self.bad, self.batches = oom_above, bad, []
        self.stop = None

    def encode(self, messages):
        text = json.loads(messages[-1]["content"].split("Dữ liệu bình luận (JSON):\n")[-1].split("\nÁp dụng")[0])
        return {"input_ids": Tensor([[int(text["comment"]["raw_comment"])]])}

    def context(self):
        return 4096

    def generate(self, inputs, limit, use_cache=True, measure=False):
        self.batches.append(len(inputs))
        if len(inputs) > self.oom_above:
            raise FakeOOM
        if self.stop is not None:
            self.stop.touch()
        raw = []
        for item in inputs:
            value = item["input_ids"].rows[0][0]
            raw.append("invalid" if self.bad else json.dumps(dict(
                predicted_sentiment=("Positive", "Neutral", "Negative")[value % 3],
                confidence="high", mixed_sentiment=False, reason="Synthetic test",
                needs_human_review=False)))
        return raw, [12] * len(inputs), {"gpu_seconds": 0.001}

    @staticmethod
    def oom(error):
        return isinstance(error, FakeOOM)

    @staticmethod
    def recover_oom():
        pass


class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.package, cls.dev, cls.config = opt.verify_package(HERE)
        cls.fixture = [dict(annotation_id=f"ann_{i:024x}", **dict.fromkeys(opt.legacy.TEXT_FIELDS, str(i)))
                       for i in range(6)]

    def run_fixture(self, engine, output, **kwargs):
        scope = kwargs.pop("scope", "pilot")
        return opt.execute(engine, self.package, self.fixture, HERE, output, "zero_shot",
                           scope=scope, progress=False, **kwargs)

    def test_package_sources_zip_and_notebooks(self):
        manifest = json.loads((HERE / "manifest.json").read_bytes())
        for name, expected in manifest["source_sha256"].items():
            self.assertEqual(opt.legacy.sha256((HERE.parent / name).read_bytes()), expected)
        with ZipFile(HERE / "11D_Colab_Optimized_Package.zip") as archive:
            self.assertIsNone(archive.testzip())
            self.assertEqual(len(archive.namelist()), len(manifest["files"]) + 1)
            self.assertFalse(any("evaluation" in name or "selection_audit" in name for name in archive.namelist()))
            for name, expected in manifest["files"].items():
                self.assertEqual(opt.legacy.sha256(archive.read("11D_Colab_Optimized_Package/" + name)), expected)
        for notebook in HERE.glob("*.ipynb"):
            value = json.loads(notebook.read_bytes())
            self.assertEqual(value["nbformat"], 4)
            self.assertEqual(len({cell["id"] for cell in value["cells"]}), len(value["cells"]))
            for cell in value["cells"]:
                if cell["cell_type"] == "code":
                    compile(cell["source"], str(notebook), "exec")
            self.assertIn("APPROVE_300 = False", notebook.read_text(encoding="utf-8"))

    def test_development_unique_and_disjoint(self):
        self.assertEqual(len(self.dev), 36)
        audit = json.loads((HERE / "development_selection_audit.json").read_bytes())
        self.assertEqual(len({r["duplicate_group_id"] for r in audit}), 36)
        self.assertEqual(len({r["annotation_id"] for r in self.dev}), 36)
        self.assertTrue(set(r["annotation_id"] for r in self.dev).isdisjoint(self.package["sample_by_id"]))
        self.assertEqual(set(self.dev[0]), set(opt.legacy.INPUT_FIELDS))

    def test_native_dtype_avoids_emulation_and_has_old_torch_fallback(self):
        cuda = SimpleNamespace(is_bf16_supported=lambda including_emulation=True: including_emulation)
        torch = SimpleNamespace(cuda=cuda, float16="fp16", bfloat16="bf16")
        self.assertEqual(opt.choose_dtype(torch, "baseline"), "bf16")
        self.assertEqual(opt.choose_dtype(torch, "native"), "fp16")
        cuda.is_bf16_supported = lambda: True
        cuda.get_device_capability = lambda: (7, 5)
        self.assertEqual(opt.choose_dtype(torch, "native"), "fp16")

    def test_padding_keeps_attention_mask_and_has_single_width(self):
        torch = SimpleNamespace(cat=cat, ones_like=lambda t: t.new_full(t.shape, 1))
        inputs, width = opt.left_pad(torch, [{"input_ids": Tensor([[10, 11]])},
                                             {"input_ids": Tensor([[12]])}], 99)
        self.assertEqual(width, 2)
        self.assertEqual(inputs["input_ids"].rows, [[10, 11], [99, 12]])
        self.assertEqual(inputs["attention_mask"].rows, [[1, 1], [0, 1]])

    def test_decode_uses_padded_width_and_individual_eos(self):
        class Generated:
            def __getitem__(self, selection):
                _, suffix = selection
                return SimpleNamespace(tolist=lambda: [r[suffix] for r in
                                                       [[10, 11, 31, 2, 99], [99, 12, 41, 42, 2]]])

        output, lengths = opt.decode_suffixes(Generated(), 2, [2], SimpleNamespace(decode=lambda seq, **_: seq))
        self.assertEqual(output, [[31, 2], [41, 42, 2]])
        self.assertEqual(lengths, [2, 3])

    def test_gemma_processor_receives_structured_text(self):
        def template(messages, **options):
            self.assertEqual(messages, [{"role": "user", "content": [{"type": "text", "text": "Sample"}]}])
            self.assertTrue(options["return_dict"])
            self.assertFalse(options["truncation"])
            return {"input_ids": Tensor([[1]])}
        processor = SimpleNamespace(pad_token_id=0, apply_chat_template=template)
        engine = opt.Engine(None, None, processor, {"kind": "gemma"})
        self.assertEqual(engine.encode([{"role": "user", "content": "Sample"}])["input_ids"].rows, [[1]])

    def test_oom_split_preserves_ids_attempts_and_resume(self):
        with TemporaryDirectory() as tmp:
            engine = FakeEngine()
            folder, result, rows = self.run_fixture(engine, tmp, batch_size=4, max_rows=4)
            self.assertEqual(engine.batches, [4, 2, 2])
            self.assertEqual(result["valid_predictions"], 4)
            self.assertEqual(result["timing"]["oom_batches"], 1)
            self.assertEqual([r["attempt_number"] for r in rows], [2] * 4)
            folder2, result, rows = self.run_fixture(engine, tmp, batch_size=4)
            self.assertEqual(folder, folder2)
            self.assertEqual(len(rows), 6)
            self.assertEqual([r["predicted_sentiment"] for r in rows],
                             ["Positive", "Neutral", "Negative"] * 2)
            with (folder / "predictions.csv").open(encoding="utf-8-sig", newline="") as handle:
                self.assertEqual([r["annotation_id"] for r in csv.DictReader(handle)],
                                 [r["annotation_id"] for r in self.fixture])

    def test_schema_retry_and_rebuild_csv(self):
        with TemporaryDirectory() as tmp:
            folder, result, _ = self.run_fixture(FakeEngine(bad=True), tmp, batch_size=2)
            self.assertEqual(result["schema_errors"], 6)
            (folder / "predictions.csv").unlink()
            _, _, rows = self.run_fixture(FakeEngine(), tmp, batch_size=2, retry_failed=True)
            self.assertEqual([r["attempt_number"] for r in rows], [2] * 6)
            self.assertTrue((folder / "predictions.csv").is_file())

    def test_detects_corruption_missing_tip_and_stops_after_batch(self):
        with TemporaryDirectory() as tmp:
            engine = FakeEngine()
            engine.stop = Path(tmp) / "stop"
            folder, result, _ = self.run_fixture(engine, tmp, batch_size=2, stop_file=engine.stop)
            self.assertEqual(result["rows_in_export"], 2)
            tip = next(folder.glob("*.chunk"))
            payload = tip.read_bytes()
            tip.write_bytes(payload + b"broken")
            with self.assertRaisesRegex(ValueError, "checksum"):
                self.run_fixture(engine, tmp, batch_size=2)
            tip.unlink()
            with self.assertRaisesRegex(ValueError, "missing"):
                self.run_fixture(engine, tmp, batch_size=2)

    def test_benchmark_baseline_technical_then_compact(self):
        with TemporaryDirectory() as tmp:
            config = dict(batch_sizes=[1, 2, 4, 8], compact_limits=[256, 128, 96])
            args = self.package, self.fixture, HERE, Path(tmp), "zero_shot", config, "test"
            opt.benchmark(FakeEngine("baseline"), *args, progress=False)
            path, _ = opt.benchmark(FakeEngine(), *args, progress=False)
            technical = json.loads(path.read_bytes())
            self.assertEqual(len(technical["runs"]), 3)
            self.assertIn(technical["fastest_measured_batch"], [1, 2])
            self.assertEqual(technical["runs"][1]["quality"]["polarity_agreement"], 1)
            compact, _ = opt.benchmark(FakeEngine(), *args, compact=True, progress=False)
            self.assertEqual([r["limit"] for r in json.loads(compact.read_bytes())["runs"]], [256, 128, 96])

    def test_full_requires_explicit_approval(self):
        with TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "approval"):
                self.run_fixture(FakeEngine(), tmp, scope="full")


if __name__ == "__main__":
    unittest.main()
