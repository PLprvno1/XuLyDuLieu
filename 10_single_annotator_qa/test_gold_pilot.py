import csv
from pathlib import Path
import tempfile
import tkinter as tk
from tkinter import messagebox, ttk
import unittest
from unittest.mock import patch

import gold_pilot as gold
import gold_review_ui
from protocol import HERE, read_object, storage


class GoldTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inputs = gold.load_baseline(HERE)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        self.baseline = self.inputs[0]
        folder = self.work / "gold_pilot_v1_review"
        folder.mkdir()
        self.log = gold.ExceptionLog(folder, "1" * 64)

    def export(self, log=None):
        return gold.export(self.work, *self.inputs, log or self.log)

    def fields(self, ident):
        return {key: self.baseline[ident][key] for key in gold.LABEL_FIELDS}

    def test_provisional_round_trip_and_audit_hashes(self):
        path, manifest = self.export()
        self.assertEqual(manifest, self.export()[1])
        self.assertEqual(manifest, read_object((path / "gold_pilot_v1_manifest.json").read_bytes()))
        self.assertEqual(manifest["status"], "provisional")
        self.assertEqual(manifest["exceptions_confirmed"], 0)
        self.assertEqual(manifest["by_status"], {"labeled": 199, "uncertain": 1, "exclude": 0})
        self.assertEqual(manifest["by_label_source"], {"round1": 80, "adjudication": 120})
        self.assertEqual(manifest["supervised_eligible"], 195)
        self.assertEqual(len(manifest["adjudication_changes"]), 3)
        self.assertEqual(manifest["intra_annotator_agreement"]["random_40"]["percent_agreement"], 95.0)
        self.assertEqual(manifest["intra_annotator_agreement"]["all_50"]["percent_agreement"], 94.0)
        for name, digest in manifest["output_sha256"].items():
            self.assertEqual(storage.sha((path / name).read_bytes()), digest)
        for name, digest in manifest["input_sha256"].items():
            self.assertEqual(storage.sha((HERE / name).read_bytes()), digest)
        with (path / "gold_pilot_v1.csv").open(encoding="utf-8-sig", newline="") as handle:
            rows = list(csv.DictReader(handle))
        self.assertEqual(len({row["annotation_id"] for row in rows}), 200)
        for row in rows:
            source = self.baseline[row["annotation_id"]]
            self.assertTrue(all(row[key] == source[key] for key in storage.TEXT))
            for key in storage.TEXT:
                self.assertEqual(row[f"{key}_sha256"], storage.sha(row[key].encode("utf-8")))
        protected = next(row for row in rows if row["annotation_id"] == gold.PROTECTED)
        self.assertEqual(protected["final_status"], "uncertain")
        self.assertEqual(protected["final_sentiment_label"], "")
        self.assertEqual(protected["final_reason"], protected["adjudication_reason"])
        self.assertEqual(protected["supervised_eligible"], "false")

    def test_precise_confirmation_gate_and_versioned_history(self):
        provisional, _ = self.export()
        original = (provisional / "gold_pilot_v1_manifest.json").read_bytes()
        ids = list(gold.EXCEPTIONS)
        excluded = self.fields(ids[0]) | dict(final_status="exclude", final_sentiment_label="")
        self.log.save(ids[0], excluded, "Quyết định thử trong thư mục tạm")
        partial, manifest = self.export()
        self.assertEqual(manifest["status"], "provisional")
        self.assertEqual(manifest["by_status"]["exclude"], 1)
        self.assertEqual(gold.apply_exceptions(self.baseline, self.log.latest)[ids[0]]["supervised_eligible"], "false")
        for ident in ids[1:]:
            self.log.save(ident, self.fields(ident), "Giữ nguyên trong kiểm thử")
        restored = gold.ExceptionLog(self.log.path.parent, self.log.baseline_sha)
        final, manifest = self.export(restored)
        self.assertEqual(manifest["status"], "finalized")
        self.assertEqual(manifest["exceptions_confirmed"], 4)
        self.assertEqual(len({provisional, partial, final}), 3)
        self.assertEqual((provisional / "gold_pilot_v1_manifest.json").read_bytes(), original)
        restored.save(ids[0], self.fields(ids[0]), "Sửa quyết định thử")
        newer, manifest = self.export(restored)
        self.assertNotEqual(newer, final)
        self.assertEqual(len(gold.ExceptionLog(self.log.path.parent, self.log.baseline_sha).events), 5)
        self.assertEqual(manifest["exception_review_revisions"][ids[0]], 5)

    def test_invalid_or_unconfirmed_exceptions_cannot_change_pilot(self):
        ident = next(iter(gold.EXCEPTIONS))
        for item, values, reason in ((gold.PROTECTED, self.fields(gold.PROTECTED), "invalid"),
                                     (ident, self.fields(ident), "  "),
                                     (ident, self.fields(ident) | {"final_status": "exclude"}, "invalid"),
                                     (ident, self.fields(ident) | {"final_confidence": ""}, "invalid")):
            with self.assertRaises(ValueError):
                self.log.save(item, values, reason)
        self.assertFalse(self.log.path.exists())
        self.assertFalse(self.log.events)

    def test_gui_cancel_then_confirm_one_exception(self):
        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Không mở được Tk: {error}")
        root.withdraw()
        errors = []

        def widgets(parent):
            for child in parent.winfo_children():
                yield child
                yield from widgets(child)

        def exercise():
            try:
                controls = list(widgets(root))
                action = next(w for w in controls if isinstance(w, ttk.Button) and w["text"] == "Xác nhận và lưu")
                edit = next(w for w in controls if isinstance(w, tk.Text) and w["state"] == "normal")
                edit.insert("1.0", "Kiểm thử GUI trong thư mục tạm")
                with patch.object(messagebox, "askyesno", side_effect=(False, True)):
                    action.invoke()
                    self.assertFalse(self.log.path.exists())
                    action.invoke()
                self.assertEqual(set(self.log.latest), {next(iter(gold.EXCEPTIONS))})
            except Exception as error:
                errors.append(error)
            finally:
                root.destroy()

        root.after(60, exercise)
        with patch.object(tk, "Tk", return_value=root):
            gold_review_ui.open_window(self.baseline, self.log)
        if errors:
            raise errors[0]


if __name__ == "__main__":
    unittest.main()
