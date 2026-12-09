from collections import Counter
from datetime import UTC, datetime, timedelta
from importlib.util import module_from_spec, spec_from_file_location
from contextlib import redirect_stdout
import io
from pathlib import Path
import shutil
import stat
import tempfile
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk
import unittest
from unittest.mock import patch

import adjudication
import analysis
import protocol as p
from qa_rules import review_flags


PROJECT = p.HERE.parent
PROGRESS_REL = Path("09_annotation_ui/reports") / p.PROGRESS_NAME
RESULT_REL = Path("09_annotation_ui/results") / p.CSV_NAME
INPUTS = (PROGRESS_REL, RESULT_REL, *(Path("08_annotation") / name for name in (
    "sampling_manifest.json", p.storage.GUIDE_FILE, p.MASTER_NAME, p.TEMPLATE_NAME)))
spec = spec_from_file_location("tool10_cli", p.HERE / "10_single_annotator_qa.py")
cli = module_from_spec(spec)
spec.loader.exec_module(cli)


def decision(label="Positive", *, confidence="high", mixed="false", note=""):
    return p.storage.EMPTY | dict(annotation_status="labeled", sentiment_label=label,
                                  annotation_confidence=confidence, mixed_sentiment=mixed,
                                  annotation_note=note)


class ProtocolTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.project = Path(temp.name)
        self.work = self.project / "task10"
        for relative in INPUTS:
            target = self.project / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(PROJECT / relative, target)

    def prepare_with_elapsed_wait(self):
        # Allow integration testing here only. The production package and clock are untouched.
        path = self.project / PROGRESS_REL
        progress = p.read_object(path.read_bytes())
        progress["last_checkpoint_utc"] = (datetime.now(UTC) - timedelta(days=8)).isoformat()
        path.write_bytes(p.storage.json_bytes(progress))
        p.prepare(self.project, self.work)
        pilot, starts = p.load_round2_pilot(self.work)
        return pilot, starts

    def prepare_early_fixture(self):
        path = self.project / PROGRESS_REL
        progress = p.read_object(path.read_bytes())
        progress["last_checkpoint_utc"] = (datetime.now(UTC) - timedelta(minutes=10)).isoformat()
        path.write_bytes(p.storage.json_bytes(progress))
        p.prepare(self.project, self.work)
        return p.load_round2_pilot(self.work)

    def test_freeze_byte_exact_readonly_and_retry(self):
        before = {name: (self.project / name).read_bytes() for name in INPUTS}
        summary = p.prepare(self.project, self.work)
        self.assertEqual(summary, p.prepare(self.project, self.work))
        archived = self.work / "protocol" / "round1_frozen"
        self.assertEqual((archived / p.CSV_NAME).read_bytes(), before[RESULT_REL])
        self.assertEqual((archived / p.PROGRESS_NAME).read_bytes(), before[PROGRESS_REL])
        self.assertFalse((archived / p.CSV_NAME).stat().st_mode & stat.S_IWRITE)
        self.assertEqual(summary["by_outcome"], dict(Positive=106, Neutral=5, Negative=89,
                                                    uncertain=0, exclude=0))
        self.assertEqual(summary["by_confidence"], dict(high=178, medium=12, low=10))
        self.assertEqual(summary["by_mixed"], {"true": 19, "false": 181, "unset": 0})
        self.assertEqual(len(set(summary["annotation_ids"])), 200)
        self.assertEqual(before, {name: (self.project / name).read_bytes() for name in INPUTS})

    def test_mismatch_stops_before_creating_output(self):
        path = self.project / RESULT_REL
        path.write_bytes(path.read_bytes() + b"\r\n")
        with self.assertRaisesRegex(ValueError, "SHA256.*Round 1"):
            p.prepare(self.project, self.work)
        self.assertFalse(self.work.exists())

    def test_freeze_tamper_is_detected(self):
        p.prepare(self.project, self.work)
        path = self.work / "protocol" / "round1_frozen" / p.CSV_NAME
        path.chmod(stat.S_IWRITE)
        path.write_bytes(path.read_bytes() + b"\r\n")
        with self.assertRaisesRegex(ValueError, "SHA256"):
            p.load_frozen(self.work, *p.load_round2_pilot(self.work))
        with self.assertRaisesRegex(ValueError, "Gói đã tồn tại"):
            p.prepare(self.project, self.work)

    def test_selection_is_reproducible_independent_and_blind(self):
        p.prepare(self.project, self.work)
        pilot, starts = p.load_round2_pilot(self.work)
        first, groups, _ = p.load_frozen(self.work, pilot, starts)
        self.assertEqual(Counter(groups.values()), {"random": 40, "enriched": 10})
        self.assertEqual(len(groups), 50)
        self.assertEqual(list(groups.items()), list(p.sample_round2(dict(reversed(list(first.items())))).items()))
        enriched = [ident for ident, group in groups.items() if group == "enriched"]
        self.assertTrue(all(p.challenge_tier(first[ident]) is not None for ident in enriched))
        altered = {ident: row | dict(sentiment_label="Neutral", rating="0", sentiment_weak_label="hidden")
                   for ident, row in first.items()}
        self.assertEqual(groups, p.sample_round2(altered))
        altered = {ident: row | dict(annotation_confidence="low", mixed_sentiment="true")
                   for ident, row in altered.items()}
        self.assertEqual({ident for ident, group in groups.items() if group == "random"},
                         {ident for ident, group in p.sample_round2(altered).items() if group == "random"})
        self.assertNotEqual(list(groups), [ident for ident in first if ident in groups])
        for row in pilot.rows:
            original = first[row["annotation_id"]]
            self.assertEqual(tuple(row), p.storage.BLIND)
            self.assertTrue(all(not row[field] for field in p.storage.FIELDS))
            self.assertTrue(all(row[field] == original[field] for field in p.storage.IMMUTABLE))
        # The GUI loader needs only the blind package, even when all private files are absent.
        copy = self.project / "gui_only"
        shutil.copytree(self.work / "protocol" / "round2_blind", copy / "protocol" / "round2_blind")
        self.assertEqual(p.load_round2_pilot(copy)[0].rows, pilot.rows)

    def test_date_gate_includes_exact_seven_days(self):
        manifest = p.prepare(self.project, self.work)
        checkpoint = p.parse_time(manifest["round1_last_checkpoint_utc"])
        _, starts = p.load_round2_pilot(self.work)
        self.assertEqual(starts - checkpoint, timedelta(days=7))
        with self.assertRaisesRegex(ValueError, "mở từ"):
            p.require_wait(starts, starts - timedelta(microseconds=1))
        p.require_wait(starts, starts)
        future = datetime.now(UTC) + timedelta(days=1)
        pilot, _ = p.load_round2_pilot(self.work)
        with patch.object(cli, "load_round2_pilot", return_value=(pilot, future)), \
                patch.object(analysis, "load_round2_pilot", return_value=(pilot, future)):
            with self.assertRaisesRegex(ValueError, "mở từ"):
                cli.open_round2(self.work)
            with self.assertRaisesRegex(ValueError, "mở từ"):
                analysis.release(self.work)
        self.assertFalse((self.work / "round2").exists())
        self.assertFalse((self.work / "post_round2").exists())

    def test_complete_gate_qa_adjudication_and_wrong_join(self):
        pilot, starts = self.prepare_with_elapsed_wait()
        with self.assertRaisesRegex(ValueError, "Chưa có hồ sơ"):
            analysis.release(self.work)
        store = p.storage.Store(self.work / "round2", pilot)
        with p.storage.annotator_lock(store.lock):
            store.load()
            for ident in store.ids[:-1]:
                store.commit(ident, decision("Positive"))
        with self.assertRaisesRegex(ValueError, "49/50"):
            analysis.release(self.work)
        self.assertFalse((self.work / "post_round2").exists())

        final_id = store.ids[-1]
        with p.storage.annotator_lock(store.lock):
            store.commit(final_id, p.storage.EMPTY | dict(annotation_status="uncertain",
                         annotation_confidence="low", uncertainty_reason="Kiểm thử trong thư mục tạm"))
            store.draft(store.ids[0], decision("Neutral"))
        with self.assertRaisesRegex(ValueError, "còn nháp"):
            analysis.release(self.work)
        with p.storage.annotator_lock(store.lock):
            store.draft(store.ids[0], decision("Positive"))
            store.sync_exports()

        review = analysis.release(self.work)
        report = p.read_object((review.path / "reports" / "reliability.json").read_bytes())
        self.assertEqual(report["design"], "intra_annotator")
        self.assertEqual(report["subsets"]["random_40"]["decisions"]["n"], 40)
        all50 = report["subsets"]["all_50"]
        self.assertEqual(all50["decisions"]["n"], 50)
        self.assertTrue(all50["decisions"]["neutral_sparse"])
        self.assertEqual(all50["polarity_when_both_labeled"]["n"], 49)
        self.assertEqual(all50["mixed_changes"]["comparable"], 49)
        self.assertEqual(all50["mixed_changes"]["missing_either_round"], 1)
        self.assertEqual(review.queue[final_id]["outcome_changed"], "true")
        self.assertEqual(report["qa_flag_counts"]["neutral_review"], 5)
        before = store.results.read_bytes()
        adjudication.Decisions(review).save(final_id, "uncertain", "Đọc lại toàn văn.", "round2")
        records = adjudication.Decisions(review).records
        self.assertEqual(records[final_id]["reason"], "Đọc lại toàn văn.")
        with self.assertRaisesRegex(ValueError, "phải khớp lượt"):
            adjudication.Decisions(review).save(final_id, "Negative", "Đọc lại.", "round2")
        self.assertEqual(before, store.results.read_bytes())
        with p.storage.annotator_lock(store.lock):
            store.position(store.ids[1], "all")
            store.sync_exports()
        self.assertEqual(analysis.release(self.work).path, review.path)

        rows = p.storage.read_csv(before)
        initial, subsequent = rows[:2]
        for field in p.storage.TEXT:
            initial[field], subsequent[field] = subsequent[field], initial[field]
        corrupted = p.csv_bytes(rows, p.storage.BLIND)
        store.results.write_bytes(corrupted)
        progress = p.read_object(store.progress.read_bytes())
        progress["results_sha256"] = p.storage.sha(corrupted)
        store.progress.write_bytes(p.storage.json_bytes(progress))
        with self.assertRaisesRegex(ValueError, "văn bản không khớp annotation ID"):
            p.completed_round2(store, starts)

        rows = p.storage.read_csv(before)
        initial, final = rows[0], rows[-1]
        for field in p.storage.FIELDS:
            initial[field], final[field] = final[field], initial[field]
        swapped = p.csv_bytes(rows, p.storage.BLIND)
        store.results.write_bytes(swapped)
        progress["results_sha256"] = p.storage.sha(swapped)
        store.progress.write_bytes(p.storage.json_bytes(progress))
        with self.assertRaisesRegex(ValueError, "không khớp hồ sơ đã lưu theo ID"):
            p.completed_round2(store, starts)
        self.assertEqual(list((self.work / "post_round2").iterdir()), [review.path])

    def test_early_analysis_and_adjudication_are_isolated(self):
        pilot, starts = self.prepare_early_fixture()
        with self.assertRaisesRegex(ValueError, "mở từ"):
            analysis.release(self.work)
        with self.assertRaisesRegex(ValueError, "Chưa có hồ sơ"):
            analysis.release(self.work, allow_early=True)
        early = p.EarlyStore(self.work / "round2_early", pilot, starts)
        with p.storage.annotator_lock(early.lock):
            early.load()
            for ident in early.ids[:-1]:
                early.commit(ident, decision("Positive"))
        with self.assertRaisesRegex(ValueError, "49/50"):
            analysis.release(self.work, allow_early=True)
        with p.storage.annotator_lock(early.lock):
            early.commit(early.ids[-1], decision("Negative"))
        with patch.object(cli, "HERE", self.work), redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(["analyze", "--allow-early"]), 0)
            with patch.object(adjudication, "open_window") as window:
                self.assertEqual(cli.main(["adjudicate", "--allow-early"]), 0)
            review = window.call_args.args[0]
        self.assertEqual(review.path.relative_to(self.work).parts[0], "post_round2_early")
        report = p.read_object((review.path / "reports" / "reliability.json").read_bytes())
        opened = p.parse_time(report["round2_started_at_utc"])
        completed = p.parse_time(report["round2_completed_at_utc"])
        checkpoint = p.parse_time(report["round1_checkpoint_utc"])
        self.assertEqual(checkpoint, starts - timedelta(days=7))
        self.assertEqual(report["interval_type"], p.early_interval_type(checkpoint, opened))
        self.assertEqual(report["round1_to_round2_start_seconds"], (opened - checkpoint).total_seconds())
        self.assertEqual(report["round1_to_round2_completion_seconds"], (completed - checkpoint).total_seconds())
        self.assertGreaterEqual(completed, opened)
        self.assertIn("memory bias", (review.path / "reports" / "reliability.md").read_text(encoding="utf-8"))
        for key, size in (("random_40", 40), ("all_50", 50)):
            result = report["subsets"][key]["decisions"]
            self.assertEqual(result["n"], size)
            self.assertIn("cohens_kappa", result)
            self.assertIn("percent_agreement", result)
            self.assertIn("confusion_matrix_round1_by_round2", result)
        ident = next(iter(review.queue))
        decisions = adjudication.Decisions(review)
        decisions.save(ident, p.outcome(review.first[ident]), "Kiểm tra trong thư mục tạm", "round1")
        self.assertTrue(decisions.path.is_relative_to(self.work / "post_round2_early"))
        self.assertFalse((self.work / "post_round2").exists())
        self.assertFalse((self.work / "round2").exists())
        with p.storage.annotator_lock(early.lock):
            early.position(early.ids[1], "all")
            early.sync_exports()
        self.assertEqual(analysis.release(self.work, allow_early=True).path, review.path)

    def test_early_entrypoint_opens_blank_and_restores(self):
        pilot, _ = self.prepare_early_fixture()
        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Không mở được Tk: {error}")
        root.destroy()
        workbench = cli.round2_workbench()

        def open_window(root, store, *, title):
            app = workbench(root, store, title=title)
            self.assertIn("Round 2 sớm", root.title())
            self.assertEqual(app.collect(), p.storage.EMPTY)
            self.assertEqual(store.pilot.rows, pilot.rows)
            app.choice.set("Positive")
            app.confidence.set("high")
            app.mixed.set("false")
            app.save_clicked()
            app.move(1)
            root.after(40, app.close)

        def reopen_window(root, store, *, title):
            app = workbench(root, store, title=title)
            self.assertIn("2/50", app.location.get())
            self.assertEqual(app.collect(), p.storage.EMPTY)
            app.move(-1)
            self.assertEqual(app.collect(), decision())
            root.after(40, app.close)

        args = ["--round", "2", "--annotator", "A", "--allow-early"]
        for callback in (open_window, reopen_window):
            with patch.object(cli, "HERE", self.work), patch.object(cli, "round2_workbench", return_value=callback):
                self.assertEqual(cli.main(args), 0)
        self.assertFalse((self.work / "round2").exists())


class CalculationTests(unittest.TestCase):
    def test_interval_type_uses_local_date(self):
        checkpoint = p.parse_time("2026-11-23T16:59:00+00:00")
        self.assertEqual(p.early_interval_type(checkpoint, checkpoint + timedelta(seconds=30)), "same_day")
        self.assertEqual(p.early_interval_type(checkpoint, checkpoint + timedelta(minutes=1)), "early_reannotation")

    def test_hand_calculated_kappa_and_per_label(self):
        pairs = [("Positive", "Positive"), ("Positive", "Negative"),
                 ("Negative", "Positive"), ("Negative", "Negative"), ("Neutral", "Neutral")]
        score = analysis.score_outcomes(pairs, p.OUTCOMES)
        self.assertEqual(score["percent_agreement"], 60)
        self.assertAlmostEqual(score["cohens_kappa"], 0.375)
        self.assertEqual(score["confusion_matrix_round1_by_round2"]["Positive"]["Negative"], 1)
        self.assertEqual(score["per_label"]["Positive"]["symmetric_agreement"], 0.5)
        self.assertIsNone(score["per_label"]["exclude"]["agreement_given_round1"])

    def test_undefined_kappa_and_absent_neutral(self):
        for pairs in ([], [("Positive", "Positive")] * 50):
            score = analysis.score_outcomes(pairs, p.OUTCOMES)
            self.assertIsNone(score["cohens_kappa"])
            self.assertTrue(score["neutral_sparse"])

    def test_qa_flags_remain_heuristics(self):
        raw = "Nhanh ghê 🙃, nước ngon nhưng chờ lâu. Chỗ ngồi bình thường, ko sạch."
        row = decision("Neutral") | dict(raw_comment=raw, clean_comment_basic="nước ngon",
                                         clean_comment_teencode=raw.replace("ko", "được"))
        baseline = row.copy()
        flags = review_flags(row, rare_neutral=True)
        self.assertEqual(set(flags), {"neutral_review", "high_confidence_nuance",
                                      "mixed_false_both_signals", "possible_irony", "negation",
                                      "weak_evaluation", "basic_difference", "teencode_difference"})
        self.assertEqual(row, baseline)
        text = "Không ngon."
        only = row | dict(raw_comment=text, clean_comment_basic=text, clean_comment_teencode=text,
                          mixed_sentiment="true")
        self.assertIn("mixed_true_evidence_unclear", review_flags(only, rare_neutral=False))
        short = row | dict(raw_comment="Tầng ba!", clean_comment_basic="Tầng ba", clean_comment_teencode="Tầng bốn")
        short_flags = review_flags(short, rare_neutral=False)
        self.assertNotIn("basic_difference", short_flags)
        self.assertIn("teencode_difference", short_flags)


class GuiTests(unittest.TestCase):
    def root(self):
        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Không mở được Tk: {error}")
        root.withdraw()
        return root

    def test_blind_window_saves_and_reopens(self):
        with tempfile.TemporaryDirectory() as temp:
            pilot, _ = p.load_round2_pilot(p.HERE)
            Workbench = cli.round2_workbench()
            base = Path(temp)
            store = p.storage.Store(base, pilot)
            with p.storage.annotator_lock(store.lock):
                store.load()
                root = self.root()
                app = Workbench(root, store, title="Tool 10 · Gán nhãn Round 2")
                root.update()
                self.assertIn("Round 2", root.title())
                self.assertIn("0/50", app.stats.get())
                self.assertEqual(app.collect(), p.storage.EMPTY)
                for key, text in app.text_widgets.items():
                    self.assertEqual(text.get("1.0", "end-1c"), pilot.rows[0][key])
                    self.assertEqual(text["state"], "disabled")
                app.choice.set("Positive")
                app.confidence.set("medium")
                app.mixed.set("false")
                app.note.insert("1.0", "Ghi chú thử ☕")
                app.save_clicked()
                app.move(1)
                self.assertEqual(app.collect(), p.storage.EMPTY)
                app.note.insert("1.0", "Dở dang")
                app.close()
            reopened = p.storage.Store(base, pilot)
            with p.storage.annotator_lock(reopened.lock):
                reopened.load()
                root = self.root()
                try:
                    app = Workbench(root, reopened, title="Tool 10 · Gán nhãn Round 2")
                    root.update()
                    self.assertIn("2/50", app.location.get())
                    self.assertEqual(app.collect()["annotation_note"], "Dở dang")
                    app.move(-1)
                    self.assertEqual(app.collect(), decision(confidence="medium", note="Ghi chú thử ☕"))
                finally:
                    root.destroy()

    def test_adjudication_window_opens_with_two_rounds(self):
        with tempfile.TemporaryDirectory() as temp:
            view = Path(temp) / ("1" * 64)
            view.mkdir()
            ident = f"ann_{1:024x}"
            text = dict.fromkeys(p.storage.TEXT, "Bình luận thử ☕")
            first = {ident: text | decision()}
            second = {ident: text | decision("Negative")}
            queue, _ = analysis.build_queue(first, second, {ident: "random"})
            root = self.root()
            root.after(60, root.destroy)
            with patch.object(tk, "Tk", return_value=root):
                adjudication.open_window(analysis.Review(view, first, second, queue))
            self.assertFalse((view / "adjudication_decisions.csv").exists())

    def test_adjudication_filters_and_explicit_batch_confirmation(self):
        with tempfile.TemporaryDirectory() as temp:
            review, ids = review_fixture(Path(temp))
            root = self.root()
            errors = []

            def widgets(parent):
                for child in parent.winfo_children():
                    yield child
                    yield from widgets(child)

            def exercise():
                try:
                    root.deiconify()
                    root.update_idletasks()
                    views = list(widgets(root))
                    listing = next(w for w in views if isinstance(w, tk.Listbox))
                    filters = [w for w in views if isinstance(w, ttk.Combobox)]
                    flags = next(w for w in filters if "Phủ định" in w["values"])
                    status = next(w for w in filters if "Đã phân xử" in w["values"])
                    batch = next(w for w in views if isinstance(w, ttk.Button)
                                 and w["text"] == "Giữ nguyên nhãn Round 1")
                    self.assertTrue(listing.get(0).endswith(ids[4]))
                    flags.set("Phủ định")
                    flags.event_generate("<<ComboboxSelected>>")
                    root.update()
                    self.assertEqual(listing.size(), 2)
                    x, y, _, height = listing.bbox(1)
                    listing.event_generate("<Control-ButtonPress-1>", x=x+3, y=y+height//2)
                    listing.event_generate("<Control-ButtonRelease-1>", x=x+3, y=y+height//2)
                    root.update()
                    self.assertEqual(listing.curselection(), (0, 1))
                    self.assertTrue(batch.instate(["!disabled"]))
                    path = review.path / "adjudication_decisions.csv"
                    self.assertFalse(path.exists())
                    with patch.object(simpledialog, "askstring", return_value="Đã kiểm tra cả hai mục"), \
                            patch.object(messagebox, "askyesno", side_effect=[False, True]) as confirm:
                        batch.invoke()
                        self.assertFalse(path.exists())
                        batch.invoke()
                        self.assertEqual(confirm.call_count, 2)
                    self.assertEqual(listing.size(), 0)
                    status.set("Đã phân xử")
                    status.event_generate("<<ComboboxSelected>>")
                    self.assertEqual(listing.size(), 2)
                    self.assertTrue(all(row.startswith("✓") for row in listing.get(0, "end")))
                    self.assertEqual(set(adjudication.Decisions(review).records), {ids[0], ids[1]})
                except Exception as error:
                    errors.append(error)
                finally:
                    root.destroy()

            root.after(60, exercise)
            with patch.object(tk, "Tk", return_value=root):
                adjudication.open_window(review)
            if errors:
                raise errors[0]


def review_fixture(base):
    path = base / ("2" * 64)
    path.mkdir()
    ids = [f"ann_{i:024x}" for i in range(6)]
    text = dict.fromkeys(p.storage.TEXT, "Bình luận thử ☕")
    first = {ident: text | decision("Neutral" if ident == ids[1] else "Positive") for ident in ids}
    second = {ids[4]: text | decision("Negative")}
    flags = ["negation", "neutral_review|negation", "mixed_true_evidence_unclear",
             "possible_irony|teencode_difference", "", "weak_evaluation"]
    queue = {ident: {"round1_outcome": p.outcome(first[ident]),
                     "round2_outcome": "Negative" if ident == ids[4] else "",
                     "qa_flags": flag, "qa_evidence": "", "confidence_changed": "",
                     "mixed_changed": "", "outcome_changed": "true" if ident == ids[4] else ""}
             for ident, flag in zip(ids, flags)}
    return analysis.Review(path, first, second, queue), ids


class AdjudicationTests(unittest.TestCase):
    def test_priority_and_each_filter_combines_with_status(self):
        with tempfile.TemporaryDirectory() as temp:
            review, ids = review_fixture(Path(temp))
            self.assertEqual(adjudication.filtered_ids(review.queue, {}), [ids[i] for i in (4, 1, 2, 3, 0, 5)])
            for flag, indices in {"disagreement": [4], "neutral": [1], "mixed": [2], "high_risk": [3],
                                  "negation": [1, 0], "possible_irony": [3], "basic_difference": []}.items():
                with self.subTest(flag=flag):
                    self.assertEqual(adjudication.filtered_ids(review.queue, {}, flag), [ids[i] for i in indices])
            self.assertEqual(adjudication.filtered_ids(review.queue, {ids[1]}, "negation", "reviewed"), [ids[1]])
            self.assertEqual(adjudication.filtered_ids(review.queue, {ids[1]}, "negation", "pending"), [ids[0]])

    def test_batch_writes_only_selected_records_and_recovers_legacy(self):
        with tempfile.TemporaryDirectory() as temp:
            review, ids = review_fixture(Path(temp))
            decisions = adjudication.Decisions(review)
            legacy = decisions.record(ids[4], "Negative", "Đã xem", "round2", datetime.now(UTC).isoformat())
            del legacy["review_status"]
            original = p.csv_bytes([legacy], adjudication.LEGACY_FIELDS)
            decisions.path.write_bytes(original)
            decisions = adjudication.Decisions(review)
            self.assertEqual(decisions.path.read_bytes(), original)
            for invalid, reason in (([ids[0], ids[4]], "OK"), ([ids[0], ids[0]], "OK"),
                                    ([ids[0], ids[1]], "  "), ([ids[0], "unknown"], "OK")):
                with self.assertRaises(ValueError):
                    decisions.keep_round1(invalid, reason)
                self.assertEqual(decisions.path.read_bytes(), original)
            with patch.object(p.storage, "atomic_write", side_effect=OSError("Không ghi được")):
                with self.assertRaises(OSError):
                    decisions.keep_round1(ids[:2], "Đã xem")
            self.assertEqual(set(decisions.records), {ids[4]})
            self.assertEqual(decisions.path.read_bytes(), original)
            decisions.keep_round1(ids[:2], "Đã kiểm tra")
            reopened = adjudication.Decisions(review).records
            self.assertEqual(set(reopened), {ids[0], ids[1], ids[4]})
            self.assertEqual(reopened[ids[4]], legacy | {"review_status": adjudication.REVIEWED})
            for ident in ids[:2]:
                row = reopened[ident]
                self.assertEqual(row["final_sentiment_label"], review.first[ident]["sentiment_label"])
                self.assertEqual(row["decision_source"], "round1")
                self.assertEqual(row["reason"], "Đã kiểm tra")
                self.assertEqual(row["review_status"], "human_reviewed")
                self.assertIsNotNone(p.parse_time(row["decided_at_utc"]))


if __name__ == "__main__":
    unittest.main()
