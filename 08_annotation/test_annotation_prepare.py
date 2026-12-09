import csv
import importlib.util
import itertools
import json
from pathlib import Path
import tempfile
import unittest


DIR = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("annotation_prepare", DIR / "08_annotation_prepare.py")
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)


def row(i, raw, basic=None, tee=None, **fields):
    return {
        "qa_row_number": str(i), "review_id": f"source-{i}",
        "place_id": f"place-{i % 5}", "raw_comment": raw,
        "clean_comment_basic": raw if basic is None else basic,
        "clean_comment_teencode": raw if tee is None else tee,
        "qa_duplicate_group_id": "", "teencode_changed": "False",
        "rating": str(i % 5 + 1), "preprocessing_flags": "", "qa_flags": "",
        "teencode_unresolved_tokens": "", **fields,
    }


class AnnotationPreparationTests(unittest.TestCase):
    def test_group_by_id_cross_variant_and_near_transitively(self):
        phrase = "đồ uống hôm nay ngon và không gian rất thoáng"
        rows = [
            row(1, phrase, tee=phrase + "!"),
            row(2, phrase + "!!"),
            row(3, "Nội dung khác", basic=phrase.upper() + "!!"),
            row(4, "text-only", review_id="source-3"),
            row(5, "👍"),
        ]
        stats, links = tool.group_rows(rows)
        self.assertEqual(len({r["duplicate_group_id"] for r in rows[:4]}), 1)
        self.assertEqual(stats["non_singleton_components"], 1)
        self.assertEqual(rows[2]["annotation_id"], rows[3]["annotation_id"])
        self.assertTrue(links)
        self.assertTrue(all(l["left_qa_row_number"] != l["right_qa_row_number"] for l in links))

    def test_prefix_join_matches_exhaustive_eligible_comparisons(self):
        stems = ["cà phê đậm vị và nhân viên phục vụ nhanh",
                 "nhân viên thân thiện hỗ trợ nhiệt tình"]
        variants = {s + end for s in stems for end in ("", ".", "!!", " nha", " 🌿")}
        variants.update({stems[0].replace("nhanh", "chậm"), "ngon", "?" * 25})
        grams = {s: {s[i:i+4] for i in range(len(s) - 3)} for s in variants
                 if len(s) >= tool.MIN_CHARS and any(c.isalnum() for c in s)}
        expected = {frozenset((a, b)) for a, b in itertools.combinations(grams, 2)
                    if len(grams[a] & grams[b]) * 5 >= len(grams[a] | grams[b]) * 4}
        actual = {frozenset((a, b)) for a, b, _, _ in tool.near_links(variants)}
        self.assertEqual(actual, expected)

    def test_same_row_variants_are_not_near_duplicate_evidence(self):
        a = "một câu đủ dài để kiểm tra biến thể gần trùng"
        rows = [row(1, a, basic=a, tee=a + "!")]
        stats, links = tool.group_rows(rows)
        self.assertEqual(links, [])
        self.assertEqual(stats["non_singleton_components"], 0)

    def test_id_uses_review_not_text_place_or_order(self):
        original = row(1, "giá được")
        updated = row(8, "giá tốt", review_id=original["review_id"])
        self.assertEqual(tool.annotation_id(original), tool.annotation_id(updated))
        self.assertNotEqual(tool.annotation_id(original), tool.annotation_id(row(8, "giá được")))

    def test_replay_rejects_shifted_log(self):
        source = row(1, "ko chờ lâu")
        edit = {k: source[k] for k in tool.KEY} | {
            "start": "0", "end": "2", "replacement": "không", "original_token": "ko",
            "text_sha256": tool.digest(source["clean_comment_basic"]),
        }
        self.assertEqual(tool.replay_edits(source, [edit]), "không chờ lâu")
        with self.assertRaises(ValueError):
            tool.replay_edits(source, [dict(edit, start="1")])

    def test_symbol_and_short_reviews_remain_eligible(self):
        self.assertEqual(tool.text_state("👍"), "symbols_or_emoji_only")
        self.assertEqual(tool.text_state("?!"), "punctuation_or_marks_only")
        self.assertEqual(tool.text_state("ok"), "has_letters_or_numbers")
        self.assertEqual(tool.text_state(" \u200b "), "empty_or_invisible")
        rows = [row(1, "👍"), row(2, "?!"), row(3, "ok"), row(4, " \u200b ")]
        tool.group_rows(rows)
        selected, _ = tool.sample(rows, 17, (0, 1, 2))
        self.assertEqual({r["raw_comment"] for r in selected}, {"👍", "?!", "ok"})

    def test_sample_is_stable_under_input_reordering(self):
        rows = [row(i, f"Câu {i}") for i in range(50)]
        rows.extend([row(100, "đặc biệt"), row(101, "đặc biệt")])
        tool.group_rows(rows)
        first, _ = tool.sample(rows, 17, (10, 10, 10))
        second, _ = tool.sample(list(reversed(rows)), 17, (10, 10, 10))
        self.assertEqual([r["annotation_id"] for r in first], [r["annotation_id"] for r in second])
        self.assertEqual(len({r["duplicate_group_id"] for r in first}), 30)

    def test_blind_schema_uses_exact_allowlist(self):
        schema = json.loads((DIR / "annotation_schema.json").read_text(encoding="utf-8"))
        self.assertEqual(tuple(schema["required"]), tool.BLIND)
        self.assertEqual(set(schema["properties"]), set(tool.BLIND))
        self.assertFalse(set(tool.BLIND) & {"rating", "sentiment_weak_label", "ai_suggestion",
                                           "review_decision", "sample_group", "duplicate_group_id"})

    def test_csv_round_trip_preserves_unicode_and_multiline(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "sample.csv"
            rows = [{"text": "= chữ,\nkhông bỏ emoji 🌿"}]
            tool.write_csv(path, ["text"], rows)
            self.assertEqual(tool.read_csv(path), (["text"], rows))
            with path.open("a", newline="", encoding="utf-8") as handle:
                csv.writer(handle).writerow(["one", "extra"])
            with self.assertRaises(ValueError):
                tool.read_csv(path)

    def test_missing_sources_block_without_creating_pilot(self):
        with tempfile.TemporaryDirectory(dir=DIR) as temp:
            test_root = Path(temp) / "source"
            output = Path(temp) / "out"
            test_root.mkdir()
            output.mkdir()
            with self.assertLogs(level="INFO"):
                self.assertEqual(tool.run(test_root, output, 17, False), 1)
            report = json.loads((output / "preflight_report.json").read_text(encoding="utf-8"))
            self.assertEqual(report["status"], "blocked")
            self.assertEqual(len(report["errors"]), len(tool.PATHS))
            self.assertFalse((output / "pilot_annotator_A.csv").exists())


if __name__ == "__main__":
    unittest.main()
