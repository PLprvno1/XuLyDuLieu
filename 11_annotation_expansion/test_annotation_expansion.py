from collections import Counter
from fractions import Fraction
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import shutil
import tempfile
import tkinter as tk
from tkinter import ttk
import unittest
from unittest.mock import patch

from selection import QUOTAS, assess, name_only, select
from source_data import GOLD_REVIEW_ID, HERE, load, read_rows, variant_keys
from protocol import read_object, storage


spec = spec_from_file_location("tool11a", HERE / "11_annotation_expansion.py")
tool = module_from_spec(spec)
spec.loader.exec_module(tool)


class ExpansionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source, cls.gold, cls.master, _, cls.hashes, _, cls.links, _ = load(HERE.parent)
        cls.package = HERE / "package"
        cls.manifest = read_object((cls.package / "manifest.json").read_bytes())
        cls.selected = read_rows((cls.package / "selected_300.csv").read_bytes(), tool.PROVENANCE)

    def test_source_output_hashes_and_gold_review_flag(self):
        self.assertEqual(self.manifest["input_sha256"], self.hashes)
        self.assertEqual(len(self.source), 21605)
        self.assertEqual(len(self.gold), 200)
        self.assertEqual(self.links, 461)
        for name, digest in self.manifest["output_sha256"].items():
            self.assertEqual(storage.sha((self.package / name).read_bytes()), digest)
        self.assertEqual(self.gold[GOLD_REVIEW_ID]["final_sentiment_label"], "Neutral")
        issue = read_rows((self.package / "gold_training_review.csv").read_bytes(),
                          ("annotation_id", "final_sentiment_label", "review_status"))
        self.assertEqual(issue, [dict(annotation_id=GOLD_REVIEW_ID, final_sentiment_label="Neutral",
                                     review_status="pending")])

    def test_reproducible_quota_gold_exclusion_and_exact_probabilities(self):
        selected, stats = select(dict(reversed(list(self.source.items()))), self.gold, self.master)
        self.assertEqual(stats, self.manifest["sampling"])
        self.assertEqual([r["annotation_id"] for r in selected], [r["annotation_id"] for r in self.selected])
        self.assertEqual(Counter(row["sample_group"] for row in selected), QUOTAS)
        self.assertEqual(len({r["duplicate_group_id"] for r in selected}), tool.SIZE)
        blocked = {r["duplicate_group_id"] for r in self.master.values()}
        seen = set().union(*(variant_keys(row) for row in self.gold.values()))
        for row in selected:
            self.assertNotIn(row["annotation_id"], self.gold)
            self.assertNotIn(row["duplicate_group_id"], blocked)
            self.assertFalse(seen & variant_keys(row))
            seen.update(variant_keys(row))
            probability = row["group_a_inclusion_probability"]
            if row["sample_group"] == "A":
                self.assertEqual(Fraction(probability),
                                 Fraction(150, stats["eligible_groups"] * row["eligible_group_members"]))
            else:
                self.assertEqual(probability, "")
            if row["sample_group"] == "B":
                self.assertFalse(any(name_only(row[field], row["business_name"]) for field in storage.TEXT))

    def test_nlp_considers_context_and_ignores_rating_and_weak_label(self):
        def row(text):
            return dict.fromkeys(storage.TEXT, text) | dict(business_name="Highlands Coffee Hồng Lạc",
                                                           teencode_changed="False", teencode_unresolved_tokens="")
        descriptive = row("Quán có hai tầng, khách gọi tại quầy.")
        self.assertGreater(assess(descriptive)[0], 0)
        self.assertEqual(assess(descriptive), assess(descriptive | dict(rating="1", sentiment_weak_label="Negative")))
        self.assertIsNone(assess(row("Highlands CF Hồng Lạc"))[0])
        self.assertIsNone(assess(row("Tạm ổn nhưng mình thất vọng và sẽ không quay lại."))[0])
        self.assertGreater(assess(row("Nhanh ghê 🙃! Chờ quá lâu."))[2]["irony"], 0)

    def copy_blind(self, work):
        shutil.copytree(self.package / "blind", work / "package" / "blind")

    def test_blind_package_has_only_whitelisted_values(self):
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            self.copy_blind(work)
            pilot = tool.load_blind(work)
            for row, private in zip(pilot.rows, self.selected, strict=True):
                self.assertEqual(tuple(row), storage.BLIND)
                self.assertTrue(all(row[key] == private[key] for key in ("annotation_id", *storage.TEXT)))
                self.assertTrue(all(row[key] == "" for key in storage.FIELDS))

    def test_gui_smoke_saves_reopens_and_keeps_blind_inputs(self):
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            self.copy_blind(work)
            pilot = tool.load_blind(work)
            for resumed in (False, True):
                try:
                    root = tk.Tk()
                except tk.TclError as error:
                    self.skipTest(str(error))
                errors = []

                def widgets(parent):
                    for child in parent.winfo_children():
                        yield child
                        yield from widgets(child)

                def exercise():
                    try:
                        self.assertIn("Tool 11A", root.title())
                        texts = [w for w in widgets(root) if isinstance(w, tk.Text)]
                        self.assertEqual([w.get("1.0", "end-1c") for w in texts[:3]],
                                         [pilot.rows[1 if resumed else 0][key] for key in storage.TEXT])
                        if not resumed:
                            self.assertTrue(all(w["state"] == "disabled" for w in texts[:3]))
                            views = list(widgets(root))
                            label = next(w for w in views if isinstance(w, ttk.Radiobutton) and w["value"] == "Positive")
                            self.assertEqual(root.getvar(label["variable"]), "")
                            label.invoke()
                            next(w for w in views if isinstance(w, ttk.Combobox) and "high" in w["values"]).set("high")
                            next(w for w in views if isinstance(w, ttk.Combobox) and "false" in w["values"]).set("false")
                            texts[3].insert("1.0", "Mẫu thử trong thư mục tạm")
                            next(w for w in views if isinstance(w, ttk.Button) and w["text"] == "Tiếp").invoke()
                        root.tk.call(root.protocol("WM_DELETE_WINDOW"))
                    except Exception as error:
                        errors.append(error)
                        root.destroy()

                root.after(60, exercise)
                with patch.object(tk, "Tk", return_value=root):
                    tool.open_window(work)
                if errors:
                    raise errors[0]
            store = storage.Store(work, pilot)
            state = store.checked_state(store.path.read_bytes())
            self.assertEqual(state["current_id"], pilot.rows[1]["annotation_id"])
            self.assertEqual(len(state["records"]), 1)
            self.assertEqual(state["records"][pilot.rows[0]["annotation_id"]]["sentiment_label"], "Positive")
            self.assertTrue(store.backup.exists())


if __name__ == "__main__":
    unittest.main()
