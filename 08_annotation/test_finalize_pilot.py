import importlib.util
from pathlib import Path
import tempfile
import unittest


HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("finalize_pilot", HERE / "08b_finalize_pilot.py")
revision = importlib.util.module_from_spec(spec)
spec.loader.exec_module(revision)


class FinalizePilotTests(unittest.TestCase):
    def test_replace_prefers_same_stratum_and_excludes_ai_and_original_groups(self):
        def trial(i, group, rating="2", length="02_6-20", proxy="teencode_changed"):
            return dict(annotation_id=f"ann_{i}", review_id=f"r{i}", qa_row_number=str(i),
                        duplicate_group_id=group, place_id=f"p{i}", rating=rating,
                        length_band=length, challenge_proxy=proxy,
                        sample_group="enriched_challenge", eligible="True")
        old = trial(1, "old")
        retained = trial(2, "keep")
        frame = [old, retained, trial(3, "keep"), trial(4, "old"), trial(5, "ai"),
                 trial(6, "mismatch", rating="1"), trial(7, "plain", proxy=""), trial(8, "new")]
        result, trace = revision.replace_overlaps(frame, [old, retained], {"1", "5"}, 17)
        again, _ = revision.replace_overlaps(list(reversed(frame)), [old, retained], {"1", "5"}, 17)
        self.assertEqual(result, again)
        self.assertEqual([r["qa_row_number"] for r in result], ["8", "2"])
        self.assertTrue(trace[0]["same_stratum"])

    def test_only_disconnect_edges_are_bridges(self):
        self.assertEqual(revision.graph_bridges([("a", "b"), ("a", "c"), ("b", "c"),
                                                 ("c", "d"), ("c", "c")]), {("c", "d")})

    def test_negation_edit_and_opposing_cues(self):
        negation, opposing, *_ = revision.lexical_flags(
            "đồ uống ngon và quán thoáng", "đồ uống không ngon và quán thoáng")
        self.assertIn("không", negation)
        self.assertTrue(opposing)

    def test_any_annotator_entry_blocks_replacement(self):
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp)
            for person in "AB":
                rows = [dict.fromkeys(revision.tool.BLIND, "") for _ in range(200)]
                for i, row in enumerate(rows):
                    row.update(annotation_id=f"ann_{i:024x}", annotator_id=person,
                               annotation_guideline_version="1.0")
                if person == "B":
                    rows[8]["annotation_note"] = "Nháp người dùng"
                revision.tool.write_csv(out / f"pilot_annotator_{person}.csv",
                                        revision.tool.BLIND, rows)
            with self.assertRaisesRegex(ValueError, "đã có dữ liệu"):
                revision.blank_templates(out)
