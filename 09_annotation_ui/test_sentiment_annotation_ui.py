import csv
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import tkinter as tk
import unittest
from unittest.mock import patch

import annotation_storage as storage


HERE = Path(__file__).resolve().parent
REAL = HERE.parent / "08_annotation"
spec = importlib.util.spec_from_file_location("tool09", HERE / "09_sentiment_annotation_ui.py")
ui = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ui)


def sample_row(i, person):
    raw = f"Mẫu thử số {i}, có dấu tiếng Việt.\nEmoji ☕ 😊"
    return storage.EMPTY | dict(annotation_id=f"ann_{i:024x}", annotator_id=person,
                                raw_comment=raw, clean_comment_basic=raw,
                                clean_comment_teencode=raw + "!",
                                annotation_guideline_version=storage.GUIDELINE)


def fixture_package(path, person):
    path.mkdir(exist_ok=True)
    template = f"pilot_annotator_{person}.csv"
    rows = [sample_row(i, person) for i in range(200)]
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, storage.BLIND)
    writer.writeheader()
    writer.writerows(rows)
    data = buffer.getvalue().encode("utf-8-sig")
    (path / template).write_bytes(data)
    docs = {}
    for name in (storage.GUIDE_FILE, storage.SCHEMA_FILE):
        content = (REAL / name).read_bytes()
        (path / name).write_bytes(content)
        docs[name] = {"sha256": storage.sha(content)}
    manifest = {
        "annotator_id": person, "guideline_version": "1.1", "documents": docs,
        "template": {"name": template, "rows": len(rows), "sha256": storage.sha(data)},
        "text_sha256": {r["annotation_id"]: {k: storage.sha(r[k].encode()) for k in storage.TEXT}
                        for r in rows},
    }
    (path / f"pilot_annotator_{person}_manifest.json").write_bytes(storage.json_bytes(manifest))
    return storage.load_pilot(path, person)


def decision(label, note=""):
    return storage.EMPTY | dict(annotation_status="labeled", sentiment_label=label,
                                annotation_confidence="high", mixed_sentiment="false",
                                annotation_note=note)


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.pack = self.base / "input"
        self.pilot = fixture_package(self.pack, "A")
        self.store = storage.Store(self.base, self.pilot)
        self.store.load()
        self.first = self.store.ids[0]

    def test_blind_load_and_source_unchanged(self):
        before = {p.name: p.read_bytes() for p in self.pack.iterdir()}
        self.store.commit(self.first, decision("Positive", "Nhiều dòng\nVẫn giữ ☕"))
        rows = storage.read_csv(self.store.results.read_bytes())
        self.assertEqual(tuple(rows[0]), storage.BLIND)
        for source, result in zip(self.pilot.rows, rows):
            self.assertTrue(all(source[key] == result[key] for key in storage.IMMUTABLE))
        self.assertEqual(rows[0]["annotation_note"], "Nhiều dòng\nVẫn giữ ☕")
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.pack.iterdir()})
        self.assertTrue(all(not row["sentiment_label"] for row in rows[1:]))

    def test_wrong_annotator_or_wrong_bytes_fail_before_loading(self):
        (self.pack / "pilot_annotator_B_manifest.json").write_bytes(
            (self.pack / "pilot_annotator_A_manifest.json").read_bytes())
        with self.assertRaisesRegex(ValueError, "annotator"):
            storage.load_pilot(self.pack, "B")
        source = self.pack / "pilot_annotator_A.csv"
        source.write_bytes(source.read_bytes() + b"\r\n")
        with self.assertRaisesRegex(ValueError, "SHA256"):
            storage.load_pilot(self.pack, "A")

    def test_individual_text_checksum_checked(self):
        manifest = self.pack / "pilot_annotator_A_manifest.json"
        data = json.loads(manifest.read_bytes())
        data["text_sha256"][self.first]["clean_comment_basic"] = "0" * 64
        manifest.write_bytes(storage.json_bytes(data))
        with self.assertRaisesRegex(ValueError, "Checksum văn bản"):
            storage.load_pilot(self.pack, "A")

    def test_invalid_decisions_never_published(self):
        cases = [
            storage.EMPTY | dict(annotation_status="labeled"),
            storage.EMPTY | dict(annotation_status="exclude", sentiment_label="Neutral"),
            storage.EMPTY | dict(annotation_status="uncertain", uncertainty_reason="  "),
            decision("Negative") | dict(annotation_confidence=""),
            decision("Neutral") | dict(mixed_sentiment=""),
        ]
        initial = self.store.results.read_bytes()
        for record in cases:
            with self.subTest(record=record), self.assertRaises(ValueError):
                self.store.commit(self.first, record)
        self.assertEqual(self.store.results.read_bytes(), initial)

    def test_note_draft_resume_and_reports(self):
        draft = storage.EMPTY | {"annotation_note": "Chưa quyết định\nTiếng Việt 😊"}
        self.store.commit(self.first, draft)
        self.store.position(self.store.ids[3], "pending")
        opened = storage.Store(self.base, self.pilot)
        opened.load()
        self.assertEqual(opened.state["drafts"][self.first], draft)
        self.assertEqual(opened.state["current_id"], self.store.ids[3])
        self.assertEqual(opened.state["filter"], "pending")
        self.assertEqual(storage.read_csv(opened.results.read_bytes())[0]["annotation_note"], "")
        self.assertEqual(json.loads(opened.progress.read_bytes())["draft_count"], 1)

    def test_a_and_b_files_and_locks_are_independent(self):
        b = storage.Store(self.base, fixture_package(self.pack, "B"))
        with storage.annotator_lock(self.store.lock), storage.annotator_lock(b.lock):
            with self.assertRaises(OSError), storage.annotator_lock(self.store.lock):
                pass
            self.store.commit(self.first, decision("Positive"))
            a_data = self.store.results.read_bytes()
            b.load()
            b.commit(self.first, decision("Negative"))
        self.assertEqual(self.store.results.read_bytes(), a_data)
        self.assertEqual(storage.read_csv(b.results.read_bytes())[0]["sentiment_label"], "Negative")
        self.assertEqual(storage.read_csv(b.results.read_bytes())[0]["annotator_id"], "B")

    def test_failed_replace_preserves_existing_bytes(self):
        dest = self.base / "atomic.bin"
        dest.write_bytes(b"saved")
        with patch.object(storage.os, "replace", side_effect=OSError("busy")):
            with self.assertRaises(OSError):
                storage.atomic_write(dest, b"new")
        self.assertEqual(dest.read_bytes(), b"saved")
        self.assertFalse(list(dest.parent.glob("*.tmp")))

    def test_reopen_repairs_exports_after_partial_checkpoint(self):
        original = self.store.results.read_bytes()
        atomic = storage.atomic_write
        def deny_export(path, data):
            if path == self.store.results:
                raise OSError("CSV đang mở")
            atomic(path, data)
        with patch.object(storage, "atomic_write", side_effect=deny_export):
            with self.assertRaises(OSError):
                self.store.commit(self.first, decision("Positive"))
        self.assertEqual(self.store.results.read_bytes(), original)
        reopened = storage.Store(self.base, self.pilot)
        reopened.load()
        self.assertEqual(storage.read_csv(reopened.results.read_bytes())[0]["sentiment_label"], "Positive")

    def test_backup_requires_explicit_recovery(self):
        self.store.commit(self.first, decision("Positive"))
        self.store.position(self.store.ids[1], "all")
        self.store.path.write_bytes(b"damaged")
        with self.assertRaisesRegex(ValueError, "--recover-backup"):
            storage.Store(self.base, self.pilot).load()
        self.assertEqual(self.store.path.read_bytes(), b"damaged")
        reopened = storage.Store(self.base, self.pilot)
        reopened.load(recover=True)
        self.assertEqual(reopened.state["records"][self.first]["sentiment_label"], "Positive")
        self.assertEqual(len(list(reopened.path.parent.glob("*.damaged-*.json"))), 1)

    def test_forced_process_exit_releases_lock_and_keeps_saved_draft(self):
        code = """
import os, sys
from pathlib import Path
from annotation_storage import EMPTY, Store, annotator_lock, load_pilot
base = Path(sys.argv[1])
store = Store(base, load_pilot(base / 'input', 'A'))
with annotator_lock(store.lock):
    store.load()
    store.draft(store.ids[0], EMPTY | {'annotation_note': 'force-exit draft'})
    original_replace = os.replace
    def crash_before_replace(source, target):
        if target == store.path:
            os._exit(91)
        original_replace(source, target)
    os.replace = crash_before_replace
    store.commit(store.ids[0], EMPTY | {'annotation_status': 'labeled',
        'sentiment_label': 'Negative', 'mixed_sentiment': 'false', 'annotation_confidence': 'high'})
"""
        self.store.commit(self.store.ids[1], decision("Neutral"))
        run = subprocess.run([sys.executable, "-B", "-c", code, str(self.base)],
                             cwd=HERE, check=False, timeout=15)
        self.assertEqual(run.returncode, 91)
        reopened = storage.Store(self.base, self.pilot)
        with storage.annotator_lock(reopened.lock):
            reopened.load()
        self.assertEqual(reopened.state["drafts"][self.first]["annotation_note"], "force-exit draft")
        self.assertEqual(reopened.state["records"][self.store.ids[1]]["sentiment_label"], "Neutral")
        self.assertNotIn(self.first, reopened.state["records"])


class WorkbenchTests(unittest.TestCase):
    def setUp(self):
        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Không mở được GUI: {error}")
        self.root = root
        self.addCleanup(self.close_window)
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)

    def close_window(self):
        try:
            self.root.destroy()
        except tk.TclError:
            pass

    def open(self, pilot):
        store = storage.Store(self.base, pilot)
        store.load()
        app = ui.Workbench(self.root, store)
        self.root.update()
        return app

    def test_real_pilot_opens_on_desktop_for_a_and_b(self):
        for person in "AB":
            with self.subTest(person=person):
                inputs = [REAL / f"pilot_annotator_{person}.csv",
                          REAL / f"pilot_annotator_{person}_manifest.json"]
                before = [p.read_bytes() for p in inputs]
                pilot = storage.load_pilot(REAL, person)
                app = self.open(pilot)
                self.assertTrue(self.root.winfo_viewable())
                self.assertIn("1/200", app.location.get())
                self.assertIn("0/200", app.stats.get())
                self.assertEqual(app.choice.get(), "")
                for field, widget in app.text_widgets.items():
                    widget.insert("end", "attempted edit")
                    self.assertEqual(widget["state"], "disabled")
                    self.assertEqual(widget.get("1.0", "end-1c"), pilot.rows[0][field])
                self.assertEqual([p.read_bytes() for p in inputs], before)
                for child in self.root.winfo_children():
                    child.destroy()

    def test_save_each_outcome_navigate_edit_close_and_reopen(self):
        pilot = fixture_package(self.base / "input", "A")
        app = self.open(pilot)
        for i, choice in enumerate(ui.CHOICES):
            self.assertEqual(app.current, app.store.ids[i])
            app.choice.set(choice)
            app.confidence.set("medium")
            app.mixed.set("false")
            if choice not in storage.LABELS:
                app.reason.set("Lý do thử")
            app.note.insert("1.0", f"Ghi chú {i}\n☕")
            if i == 0:
                app.save_clicked()
                self.assertIn("Đã lưu thành công", app.save_feedback.get())
            app.move(1)
        self.assertEqual(app.store.counts(), dict(Positive=1, Neutral=1, Negative=1,
                                                uncertain=1, exclude=1))
        app.move(-1)
        self.assertEqual(app.choice.get(), "Exclude")
        self.assertEqual(app.note.get("1.0", "end-1c"), "Ghi chú 4\n☕")
        app.jump.set(app.store.ids[0])
        app.go_to_id()
        app.choice.set("Negative")
        with patch.object(ui.messagebox, "askyesno", return_value=False) as confirm:
            self.assertFalse(app.checkpoint())
            confirm.assert_called_once()
        self.assertEqual(app.store.state["records"][app.current]["sentiment_label"], "Positive")
        with patch.object(ui.messagebox, "askyesno", return_value=True) as confirm:
            self.assertTrue(app.checkpoint())
            confirm.assert_called_once()
        app.next_pending()
        current = app.current
        self.assertEqual(current, app.store.ids[5])
        app.note.insert("1.0", "Nháp chưa chọn")
        app.close()
        self.root = tk.Tk()
        reopened = self.open(pilot)
        self.assertEqual(reopened.current, current)
        self.assertEqual(reopened.note.get("1.0", "end-1c"), "Nháp chưa chọn")
        self.assertEqual(reopened.choice.get(), "")
        self.assertEqual(reopened.store.counts()["Negative"], 2)

    def test_invalid_or_failed_save_prevents_navigation(self):
        app = self.open(fixture_package(self.base / "input", "A"))
        first = app.current
        app.choice.set("Uncertain")
        app.confidence.set("low")
        with patch.object(ui.messagebox, "showerror") as error:
            app.move(1)
        error.assert_called_once()
        self.assertIn("lý do", error.call_args.args[1])
        self.assertEqual(app.current, first)
        self.assertNotIn(first, app.store.state["records"])
        app.reason.set("Thiếu ngữ cảnh")
        with patch.object(app.store, "sync_exports", side_effect=OSError("CSV đang mở")), \
                patch.object(ui.messagebox, "showerror") as error:
            app.move(1)
        error.assert_called_once()
        self.assertEqual(app.current, first)
        app.move(1)
        self.assertNotEqual(app.current, first)

    def test_incomplete_controls_autosave_as_draft(self):
        app = self.open(fixture_package(self.base / "input", "A"))
        app.note.insert("1.0", "Nháp tự lưu")
        self.root.after(550, self.root.quit)
        self.root.mainloop()
        self.assertIn("Đã lưu nháp", app.save_feedback.get())
        self.assertEqual(app.store.state["drafts"][app.current]["annotation_note"], "Nháp tự lưu")
        self.assertEqual(app.store.state["records"], {})


if __name__ == "__main__":
    unittest.main()
