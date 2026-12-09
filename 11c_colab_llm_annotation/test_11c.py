"""Static and synthetic integration tests; fixtures never leave TemporaryDirectory."""

from collections import Counter
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch


HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "colab_package"))

import colab_runtime as runtime
import evaluation
from protocol import storage


def fixture_prediction(label="Positive", confidence="high", mixed=False, review=False):
    return {
        "predicted_sentiment": label, "confidence": confidence,
        "mixed_sentiment": mixed, "reason": "Chỉ là dữ liệu fixture kiểm thử.",
        "needs_human_review": review,
    }


class Task11CTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.package = runtime.load_package(HERE / "colab_package")
        cls.source, cls.selected, cls.blind, cls.selection_sha = evaluation.load_source()
        cls.plan = evaluation.core_plan()
        _, _, cls.gold_master, _, _, _, _, _ = evaluation.source_data.load(ROOT)

    def test_package_checksums_schema_and_model_input_exclusions(self):
        manifest = self.package["manifest"]
        self.assertEqual(len(self.package["samples"]), 300)
        self.assertEqual(len(self.package["pilot"]), 6)
        self.assertEqual(set(self.package["pilot_ids"]),
                         set(__import__("pilot").pilot_ids(self.source)))
        self.assertEqual(set(runtime.INPUT_FIELDS),
                         {"annotation_id", "raw_comment", "clean_comment_basic", "clean_comment_teencode"})
        for row in self.package["samples"] + self.package["pilot"]:
            self.assertEqual(set(row), set(runtime.INPUT_FIELDS))
            for field in ("rating", "weak_label", "sample_group", "duplicate_group_id",
                          "final_sentiment_label", "sentiment_label"):
                self.assertNotIn(field, row)
        self.assertEqual(manifest["sample_group_counts"], {"A": 150, "B": 100, "C": 50})
        self.assertEqual(manifest["source_dataset_rows"], 21605)
        self.assertEqual(manifest["privacy_scan"]["results"]["email"]["matched_comment_rows"], 0)
        self.assertEqual(manifest["privacy_scan"]["results"]["phone"]["matched_comment_rows"], 0)
        self.assertEqual(manifest["privacy_scan"]["results"]["url"]["matched_comment_rows"], 0)

    def test_few_shot_has_two_gold_examples_per_class_and_no_store_name_example(self):
        examples = self.package["examples"]
        self.assertEqual({label: sum(row["sentiment"] == label for row in examples)
                          for label in ("Positive", "Neutral", "Negative")},
                         {"Positive": 2, "Neutral": 2, "Negative": 2})
        audit = json.loads((HERE / "few_shot_selection_audit.json").read_text(encoding="utf-8"))
        ids = {row["annotation_id"] for row in audit["examples"]}
        self.assertNotIn("ann_5c347ff1d811ee7229a11791", ids)
        self.assertIn("ann_53b9c577a30dd79ef09ec035", ids)
        self.assertIn("ann_05beb0de75f8fb52f2c9808f", ids)
        self.assertEqual(len(ids), 6)
        self.assertIn("4 of 200", audit["neutral_caveat"])
        self.assertTrue(all("annotation_id" not in row for row in examples))

    def test_prompts_and_schema_are_consistent(self):
        zero = self.package["prompts"]["zero_shot"]
        few = self.package["prompts"]["few_shot"]
        guide = self.package["files"]["guideline_v1.1.md"].decode("utf-8-sig")
        self.assertIn(guide, zero)
        self.assertIn(guide, few)
        self.assertIn("Không có ví dụ Gold", zero)
        self.assertNotIn("gold_sentiment", zero)
        self.assertIn("sáu ví dụ Gold cố định", few)
        self.assertEqual(set(self.package["schema"]["required"]), {
            "predicted_sentiment", "confidence", "mixed_sentiment", "reason", "needs_human_review"})

    def test_strict_schema_rejects_bad_json_and_types(self):
        good = fixture_prediction()
        self.assertEqual(runtime.validate_prediction(good), good)
        for bad in (
            good | {"mixed_sentiment": "false"},
            good | {"predicted_sentiment": "Maybe"},
            good | {"reason": ""},
            good | {"extra": 1},
        ):
            with self.assertRaises(ValueError):
                runtime.validate_prediction(bad)
        with self.assertRaises(ValueError):
            runtime.strict_json('{"a":1,"a":2}')
        with self.assertRaises(json.JSONDecodeError):
            runtime.strict_json("this is not JSON")

    def test_prompt_contains_only_text_and_no_annotation_id(self):
        row = self.package["pilot"][0] | {"rating": "DO_NOT_SEND",
                                          "sentiment_weak_label": "DO_NOT_SEND",
                                          "sample_group": "DO_NOT_SEND"}
        for method in runtime.METHODS:
            messages = runtime.build_messages(
                row, method, self.package["prompts"][method], self.package["examples"])
            rendered = runtime.canonical_json(messages)
            self.assertNotIn(row["annotation_id"], rendered)
            self.assertNotIn("DO_NOT_SEND", rendered)
            self.assertIn(row["raw_comment"], rendered)
            self.assertIn(row["clean_comment_basic"], rendered)
            self.assertIn(row["clean_comment_teencode"], rendered)
        zero_messages = runtime.build_messages(
            row, "zero_shot", self.package["prompts"]["zero_shot"], self.package["examples"])
        self.assertEqual(len(zero_messages), 1)
        few_messages = runtime.build_messages(
            row, "few_shot", self.package["prompts"]["few_shot"], self.package["examples"])
        self.assertEqual(len(few_messages), 13)

    def test_notebooks_are_valid_python_and_encode_model_specific_requirements(self):
        for filename, model_token in (
            ("01_Qwen3_8B_Annotation.ipynb", "Qwen/Qwen3-8B"),
            ("02_Gemma3_12B_Annotation.ipynb", "google/gemma-3-12b-it"),
        ):
            notebook = json.loads((HERE / filename).read_text(encoding="utf-8"))
            self.assertEqual(notebook["nbformat"], 4)
            self.assertEqual(notebook["metadata"]["kernelspec"]["name"], "python3")
            code_cells = [cell["source"] for cell in notebook["cells"] if cell["cell_type"] == "code"]
            self.assertGreaterEqual(len(code_cells), 8)
            for index, lines in enumerate(code_cells):
                compile("".join(lines), f"{filename}:cell{index}", "exec")
            all_text = "\n".join("".join(cell["source"]) for cell in notebook["cells"])
            self.assertIn(model_token, all_text)
            self.assertIn("nvidia-smi", all_text)
            self.assertIn("APPROVE_300 = False", all_text)
            self.assertIn("assert_pilot_ready", all_text)
            self.assertIn("CONFIRM_DATA_RIGHTS = False", all_text)
            self.assertIn("CONFIRM_PRIVACY_REVIEW = False", all_text)
            self.assertNotIn("api.openai.com", all_text)
            self.assertNotIn("generativelanguage.googleapis.com", all_text)
        qwen_code = (HERE / "colab_package" / "colab_runtime.py").read_text(encoding="utf-8")
        self.assertIn("enable_thinking=False", qwen_code)
        gemma_text = ((HERE / "01_Qwen3_8B_Annotation.ipynb").read_text(encoding="utf-8")
                      + (HERE / "02_Gemma3_12B_Annotation.ipynb").read_text(encoding="utf-8"))
        self.assertIn("Gemma3ForConditionalGeneration", gemma_text)
        self.assertIn("AutoProcessor", (HERE / "02_Gemma3_12B_Annotation.ipynb").read_text(encoding="utf-8"))

    def test_checkpoint_journal_resume_and_attempt_history(self):
        ids = set(self.package["sample_by_id"])
        valid = {
            "annotation_id": self.package["pilot_ids"][0],
            "validation_status": "valid", "attempt_number": 1,
            "predicted_sentiment": "Positive", "confidence": "high",
            "mixed_sentiment": False, "reason": "Fixture.", "needs_human_review": False,
        }
        failed = {
            "annotation_id": self.package["pilot_ids"][1],
            "validation_status": "schema_error", "attempt_number": 1,
        }
        with TemporaryDirectory() as temp:
            path = Path(temp) / "attempts.jsonl"
            raw = b""
            raw = runtime._append_attempt(path, raw, valid)
            raw = runtime._append_attempt(path, raw, failed)
            attempts = runtime._load_attempts(path, ids)
            latest = runtime._latest_by_id(attempts)
            self.assertEqual(len(attempts), 2)
            self.assertEqual(latest[valid["annotation_id"]]["validation_status"], "valid")
            self.assertEqual(latest[failed["annotation_id"]]["attempt_number"], 1)
            retry = failed | {"validation_status": "valid", "attempt_number": 2,
                              "predicted_sentiment": "Neutral", "confidence": "low",
                              "mixed_sentiment": False, "reason": "Fixture retry.",
                              "needs_human_review": True}
            runtime._append_attempt(path, raw, retry)
            recovered = runtime._load_attempts(path, ids)
            self.assertEqual(len(recovered), 3)
            self.assertEqual(runtime._latest_by_id(recovered)[failed["annotation_id"]]["attempt_number"], 2)
            self.assertEqual(runtime._latest_by_id(recovered)[failed["annotation_id"]]["predicted_sentiment"], "Neutral")

    def test_full_run_requires_explicit_approval_and_both_pilot_artifacts(self):
        with TemporaryDirectory() as temp:
            with self.assertRaisesRegex(ValueError, "approve_300=True"):
                runtime.run_method(
                    self.package, model=None, tokenizer_or_processor=None, model_kind="qwen",
                    model_id="Qwen/Qwen3-8B", model_revision="a" * 40, method="zero_shot",
                    output_root=Path(temp), gpu_name="fixture", compute_dtype="float16",
                    full=True, approve_300=False)
            with self.assertRaisesRegex(ValueError, "Chưa có pilot 6"):
                runtime.assert_pilot_ready(
                    self.package, model_id="Qwen/Qwen3-8B", model_revision="a" * 40,
                    model_kind="qwen", method="zero_shot", output_root=Path(temp),
                    gpu_name="fixture", compute_dtype="float16")

    def _synthetic_csvs(self, folder):
        core_ids = {row["annotation_id"] for row in self.plan["rows"]}
        pilot_ids = set(self.package["pilot_ids"])
        risk_candidates = sorted(set(self.source.rows) - core_ids - pilot_ids)
        emphasized = risk_candidates[0]
        malformed = risk_candidates[1]
        outputs = {}
        for config, (model_id, method) in evaluation.CONFIGS.items():
            rows = []
            for source_row in self.package["samples"]:
                ident = source_row["annotation_id"]
                prediction = fixture_prediction()
                if ident == emphasized:
                    if config == "qwen_zero":
                        prediction = fixture_prediction("Neutral", "low", True, True)
                    elif config == "qwen_few":
                        prediction = fixture_prediction("Negative", "low", True, True)
                if ident == malformed and config == "gemma_zero":
                    row = {
                        "annotation_id": ident, "model_id": model_id, "model_revision": "a" * 40,
                        "annotation_method": method, "predicted_sentiment": "", "confidence": "",
                        "mixed_sentiment": "", "reason": "", "needs_human_review": "",
                        "raw_response": "{broken", "prompt_sha256": "b" * 64,
                        "input_sha256": runtime.input_sha256(source_row), "inference_seconds": "0.25",
                        "timestamp": "2026-11-24T00:00:00+00:00", "validation_status": "schema_error",
                        "error_message": "fixture schema error", "attempt_number": "1",
                        "run_id": hashlib.sha256(config.encode()).hexdigest()[:20],
                    }
                else:
                    row = {
                        "annotation_id": ident, "model_id": model_id, "model_revision": "a" * 40,
                        "annotation_method": method, **prediction,
                        "raw_response": json.dumps(prediction, ensure_ascii=False),
                        "prompt_sha256": "b" * 64, "input_sha256": runtime.input_sha256(source_row),
                        "inference_seconds": "0.25", "timestamp": "2026-11-24T00:00:00+00:00",
                        "validation_status": "valid", "error_message": "", "attempt_number": "1",
                        "run_id": hashlib.sha256(config.encode()).hexdigest()[:20],
                    }
                rows.append(row)
            path = Path(folder) / f"{config}.csv"
            path.write_bytes(runtime._csv_bytes(rows))
            outputs[config] = path
        return outputs, emphasized, malformed

    def test_import_risk20_blind_packet_and_checkpointed_human_analysis(self):
        with TemporaryDirectory() as temp:
            temp_work = Path(temp) / "11c"
            (temp_work / "evaluation").mkdir(parents=True)
            shutil.copy2(HERE / "evaluation" / "plan_core55.json",
                         temp_work / "evaluation" / "plan_core55.json")
            outputs, emphasized, malformed = self._synthetic_csvs(Path(temp))
            with patch.object(evaluation, "WORK", temp_work):
                set_id, import_path, loaded = evaluation.import_results(outputs)
                self.assertEqual(set(loaded), set(evaluation.CONFIGS))
                session_id, session = evaluation.prepare_blind(set_id)
                private = json.loads((session / "private" / "evaluation_plan.json").read_text(encoding="utf-8"))
                self.assertEqual(len(private["selection"]), 75)
                self.assertEqual(len(private["risk_ids"]), 20)
                self.assertNotIn(emphasized, self.package["pilot_ids"])
                self.assertIn(emphasized, private["risk_ids"])
                self.assertIn(malformed, private["risk_ids"])
                blind_rows = storage.read_csv((session / "blind" / "annotator_A.csv").read_bytes())
                self.assertEqual(len(blind_rows), 75)
                self.assertTrue(all(not row[key] for row in blind_rows for key in storage.FIELDS))
                blind_text = (session / "blind" / "annotator_A.csv").read_text(encoding="utf-8-sig")
                self.assertNotIn("sample_group", blind_text)
                self.assertNotIn("predicted_sentiment", blind_text)
                self.assertFalse(set(row["annotation_id"] for row in blind_rows) & set(self.package["pilot_ids"]))

                pilot_data = storage.Pilot(
                    "A", tuple(blind_rows), storage.sha((session / "blind" / "annotator_A.csv").read_bytes()),
                    session / "blind" / storage.GUIDE_FILE)
                store = storage.Store(session / "human", pilot_data)
                with storage.annotator_lock(store.lock):
                    store.load()
                    for row in pilot_data.rows:
                        # Synthetic unit fixture in temp only; never a researcher annotation.
                        store.commit(row["annotation_id"], {
                            "annotation_status": "labeled", "sentiment_label": "Positive",
                            "annotation_confidence": "high", "mixed_sentiment": "false",
                            "uncertainty_reason": "", "annotation_note": "synthetic test fixture",
                        })
                report_dir, report = evaluation.analyze(session_id)
                self.assertEqual(set(report["subsets"]), {
                    "all_75", "core55", "random_A_30", "core_B_15", "core_C_10", "risk_20"})
                self.assertEqual(report["subsets"]["all_75"]["n"], 75)
                self.assertEqual(report["subsets"]["risk_20"]["n"], 20)
                self.assertEqual(len(report["subsets"]["all_75"]["models"]), 4)
                self.assertTrue((report_dir / "analysis.md").is_file())
                self.assertTrue((report_dir / "cases.csv").is_file())
                report_text = (report_dir / "analysis.md").read_text(encoding="utf-8")
                self.assertIn("Precision, recall, F1", report_text)
                self.assertIn("confusion matrix", report_text)
                self.assertIn("random_A_30", report_text)
                self.assertIn("risk_20", report_text)

    def test_import_rejects_wrong_id_set(self):
        with TemporaryDirectory() as temp:
            paths, _, _ = self._synthetic_csvs(Path(temp))
            rows = runtime.csv_dicts(paths["qwen_zero"].read_bytes(), runtime.OUTPUT_FIELDS, "fixture")
            rows[0]["annotation_id"] = "ann_" + "0" * 24
            paths["qwen_zero"].write_bytes(runtime._csv_bytes(rows))
            with self.assertRaises(ValueError):
                evaluation.validate_result_file(
                    paths["qwen_zero"], "qwen_zero", self.source.rows, set(self.package["pilot_ids"]))

    def test_tool09_gui_smoke_opens_blank_shared_blind_session(self):
        import tkinter as tk
        from importlib.util import module_from_spec, spec_from_file_location

        with TemporaryDirectory() as temp:
            temp_work = Path(temp) / "11c"
            (temp_work / "evaluation").mkdir(parents=True)
            shutil.copy2(HERE / "evaluation" / "plan_core55.json",
                         temp_work / "evaluation" / "plan_core55.json")
            outputs, _, _ = self._synthetic_csvs(Path(temp))
            with patch.object(evaluation, "WORK", temp_work):
                set_id, _, _ = evaluation.import_results(outputs)
                session_id, session = evaluation.prepare_blind(set_id)
                blind_data = (session / "blind" / "annotator_A.csv").read_bytes()
                pilot_data = storage.Pilot(
                    "A", tuple(storage.read_csv(blind_data)), storage.sha(blind_data),
                    session / "blind" / storage.GUIDE_FILE)
                store = storage.Store(session / "human", pilot_data)
                with storage.annotator_lock(store.lock):
                    store.load()
                    try:
                        root = tk.Tk()
                    except tk.TclError as error:
                        self.skipTest(f"Tk display unavailable for GUI smoke test: {error}")
                    root.withdraw()
                    try:
                        spec = spec_from_file_location(
                            "task09_11c_gui_smoke", evaluation.TASK09 / "09_sentiment_annotation_ui.py")
                        ui = module_from_spec(spec)
                        spec.loader.exec_module(ui)
                        window = ui.Workbench(root, store, title="Task 11C · test")
                        root.update_idletasks()
                        root.update()
                        self.assertEqual(len(window.rows), 75)
                        self.assertEqual(store.state["records"], {})
                        self.assertEqual(store.state["drafts"], {})
                    finally:
                        root.destroy()

    def test_core55_is_fixed_prediction_independent_and_stratified(self):
        plan = evaluation.core_plan()
        ids = {row["annotation_id"] for row in plan["rows"]}
        self.assertEqual(len(ids), 55)
        self.assertFalse(ids & set(self.package["pilot_ids"]))
        groups = Counter(self.selected[ident]["sample_group"] for ident in ids)
        self.assertEqual(groups, {"A": 30, "B": 15, "C": 10})
        self.assertTrue(plan["prediction_independent"])
        gold_duplicate_groups = {row["duplicate_group_id"] for row in self.gold_master.values()}
        task11a_duplicate_groups = {row["duplicate_group_id"] for row in self.selected.values()}
        self.assertFalse(gold_duplicate_groups & task11a_duplicate_groups)

    def test_cli_smoke_verifies_core_plan(self):
        result = subprocess.run(
            [sys.executable, "-B", str(HERE / "11c_colab_llm_annotation.py"), "plan-core"],
            cwd=ROOT, capture_output=True, text=True, check=True)
        summary = json.loads(result.stdout)
        self.assertEqual(summary["status"], "verified")
        self.assertEqual(summary["rows"], 55)


if __name__ == "__main__":
    unittest.main()
