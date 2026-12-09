"""Windows workbench for independent, text-only sentiment annotation."""
import argparse
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import sys
import tkinter as tk
from tkinter import messagebox, ttk
import csv

from annotation_storage import (EMPTY, FIELDS, GUIDELINE, LABELS, Store,
                                annotator_lock, load_pilot, selected_filter, validate_fields)


HERE = Path(__file__).resolve().parent
SLATE = "#142b33"
INK = "#20343b"
LIGHT = "#eef3f2"
WHITE = "#ffffff"
ACCENT = "#006858"
FILTERS = {
    "Tất cả": "all", "Chưa gán nhãn": "pending", "Đã gán nhãn": "labeled",
    "Positive": "Positive", "Neutral": "Neutral", "Negative": "Negative",
    "Uncertain": "uncertain", "Exclude": "exclude",
}
CHOICES = {name: ("labeled", name) for name in LABELS} | {
    "Uncertain": ("uncertain", ""), "Exclude": ("exclude", ""),
}
IO_ERRORS = (OSError, ValueError, csv.Error)


class Workbench:
    def __init__(self, root, store, *, title="Tool 09 · Gán nhãn cảm xúc"):
        self.root = root
        self.store = store
        self.title = title
        self.rows = {r["annotation_id"]: r for r in store.pilot.rows}
        self.order = {ident: i for i, ident in enumerate(store.ids)}
        self.current = store.state["current_id"]
        self.filter_by = store.state["filter"]
        self.draft_job = None
        self.loading = False
        self.choice = tk.StringVar(root)
        self.confidence = tk.StringVar(root)
        self.mixed = tk.StringVar(root)
        self.reason = tk.StringVar(root)
        self.filter_text = tk.StringVar(root)
        self.jump = tk.StringVar(root)
        self.location = tk.StringVar(root)
        self.stats = tk.StringVar(root)
        self.save_feedback = tk.StringVar(root)
        self.variant_hints = {}
        self.text_widgets = {}
        self.build()
        self.show_record()
        self.feedback("Đã mở hồ sơ")
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind("<Control-s>", lambda _event: self.save_clicked())

    def build(self):
        root = self.root
        root.title(f"{self.title} Highlands Coffee · {self.store.pilot.person}")
        root.geometry("1160x780")
        root.minsize(980, 680)
        root.configure(bg=LIGHT)
        root.option_add("*Font", ("Segoe UI", 10))
        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure("TFrame", background=LIGHT)
        style.configure("TLabel", background=LIGHT, foreground=INK)
        style.configure("TLabelframe", background=LIGHT, padding=9)
        style.configure("TLabelframe.Label", background=LIGHT, foreground=SLATE,
                        font=("Segoe UI", 10, "bold"))
        style.configure("TButton", padding=(9, 5))
        style.configure("Save.TButton", foreground=WHITE, background=ACCENT, padding=(15, 6))
        style.map("Save.TButton", background=[("active", "#005347")])
        style.configure("Choice.TRadiobutton", padding=(6, 6), background=LIGHT, foreground=INK)
        style.map("Choice.TRadiobutton", foreground=[("selected", ACCENT)],
                  background=[("active", "#ddeae6")])
        style.configure("Pilot.Horizontal.TProgressbar", background="#249d83",
                        troughcolor="#3a535a", bordercolor=SLATE)

        header = tk.Frame(root, bg=SLATE, padx=20, pady=11)
        header.pack(fill="x")
        head = tk.Frame(header, bg=SLATE)
        head.pack(fill="x")
        tk.Label(head, text=self.title, fg=WHITE, bg=SLATE,
                 font=("Segoe UI", 18, "bold")).pack(side="left")
        tk.Label(head, text=f"Annotator {self.store.pilot.person}   ·   Hướng dẫn v{GUIDELINE}",
                 fg="#bbdfd6", bg=SLATE).pack(side="right")
        tk.Label(header, textvariable=self.location, fg=WHITE, bg=SLATE,
                 anchor="w").pack(fill="x", pady=(5, 3))
        self.progress_bar = ttk.Progressbar(header, maximum=len(self.rows),
                                             style="Pilot.Horizontal.TProgressbar")
        self.progress_bar.pack(fill="x")
        tk.Label(header, textvariable=self.stats, fg="#d4e8e3", bg=SLATE,
                 anchor="w").pack(fill="x", pady=(4, 0))

        toolbar = ttk.Frame(root, padding=(19, 8, 19, 5))
        toolbar.pack(fill="x")
        ttk.Label(toolbar, text="Lọc theo trạng thái").pack(side="left", padx=(0, 5))
        self.filter_combo = ttk.Combobox(toolbar, textvariable=self.filter_text,
                                         values=tuple(FILTERS), state="readonly", width=16)
        self.filter_combo.pack(side="left")
        self.filter_combo.bind("<<ComboboxSelected>>", self.change_filter)
        ttk.Button(toolbar, text="Mở hướng dẫn v1.1", command=self.open_guideline).pack(side="right")
        ttk.Button(toolbar, text="Tới ID", command=self.go_to_id).pack(side="right", padx=(4, 10))
        jump = ttk.Entry(toolbar, textvariable=self.jump, width=29)
        jump.pack(side="right")
        jump.bind("<Return>", lambda _event: self.go_to_id())

        body = ttk.Frame(root, padding=(19, 5))
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=1, minsize=465)
        body.columnconfigure(1, weight=0, minsize=353)
        body.rowconfigure(0, weight=1)
        left = ttk.Frame(body)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 13))
        left.columnconfigure(0, weight=1)
        for row, weight in enumerate((4, 2, 2)):
            left.rowconfigure(row, weight=weight)
        for index, (key, label) in enumerate(zip(
                ("raw_comment", "clean_comment_basic", "clean_comment_teencode"),
                ("Bình luận gốc", "Văn bản Basic", "Văn bản Teencode"))):
            block = ttk.Labelframe(left, text=label)
            block.grid(row=index, column=0, sticky="nsew", pady=(0, 5))
            self.text_widgets[key] = self.text_box(
                block, height=3 if index == 0 else 2, font_size=13 if index == 0 else 11)
            self.text_widgets[key].configure(state="disabled", takefocus=False)
            if index:
                var = tk.StringVar(root)
                self.variant_hints[key] = var
                ttk.Label(block, textvariable=var, foreground=ACCENT).pack(anchor="w", pady=(2, 0))

        panel = ttk.Frame(body)
        panel.grid(row=0, column=1, sticky="nsew")
        decision = ttk.Labelframe(panel, text="Quyết định gán nhãn")
        decision.pack(fill="x")
        for name in CHOICES:
            ttk.Radiobutton(decision, text=name, value=name, variable=self.choice,
                            style="Choice.TRadiobutton").pack(side="left")
        ttk.Button(panel, text="Khôi phục lựa chọn đã lưu", command=self.restore_form).pack(
            anchor="w", pady=(4, 5))
        meta = ttk.Labelframe(panel, text="Thông tin quyết định")
        meta.pack(fill="x")
        pick = ttk.Frame(meta)
        pick.pack(fill="x")
        self.choice_box(pick, "Confidence", self.confidence, ("", "high", "medium", "low"))
        self.choice_box(pick, "Cảm xúc hỗn hợp", self.mixed, ("", "true", "false"))
        ttk.Label(meta, text="Lý do (bắt buộc với Uncertain / Exclude)").pack(
            anchor="w", pady=(9, 2))
        ttk.Entry(meta, textvariable=self.reason).pack(fill="x")
        notes = ttk.Labelframe(panel, text="Ghi chú")
        notes.pack(fill="both", expand=True, pady=(8, 5))
        self.note = self.text_box(notes, height=3)
        self.note.bind("<<Modified>>", self.note_modified)
        for var in (self.choice, self.confidence, self.mixed, self.reason):
            var.trace_add("write", self.queue_draft)

        footer = ttk.Frame(root, padding=(19, 3, 19, 9))
        footer.pack(fill="x")
        ttk.Button(footer, text="Trước", command=lambda: self.move(-1)).pack(side="left")
        ttk.Button(footer, text="Tiếp", command=lambda: self.move(1)).pack(side="left", padx=5)
        ttk.Button(footer, text="Mẫu chưa gán nhãn tiếp theo", command=self.next_pending).pack(side="left")
        ttk.Button(footer, text="Lưu", command=self.save_clicked, style="Save.TButton").pack(side="right")
        ttk.Label(footer, textvariable=self.save_feedback, wraplength=470).pack(side="right", padx=9)

    @staticmethod
    def text_box(parent, height, font_size=10):
        box = tk.Frame(parent, bg=WHITE)
        box.pack(fill="both", expand=True)
        scroll = ttk.Scrollbar(box)
        scroll.pack(side="right", fill="y")
        text = tk.Text(box, height=height, width=1, wrap="word", relief="flat",
                       font=("Segoe UI", font_size), bg=WHITE, fg=INK, padx=8, pady=7,
                       yscrollcommand=scroll.set)
        text.pack(side="left", fill="both", expand=True)
        scroll.configure(command=text.yview)
        return text

    @staticmethod
    def choice_box(parent, label, var, values):
        group = ttk.Frame(parent)
        group.pack(side="left", padx=(0, 16))
        ttk.Label(group, text=label).pack(anchor="w")
        ttk.Combobox(group, textvariable=var, values=values,
                     state="readonly", width=11).pack(anchor="w")

    def open_guideline(self):
        try:
            os.startfile(self.store.pilot.guideline_path)
        except (OSError, AttributeError) as error:
            messagebox.showerror("Hướng dẫn", str(error), parent=self.root)

    def show_record(self):
        self.loading = True
        try:
            row = self.rows[self.current]
            for key, view in self.text_widgets.items():
                view.configure(state="normal")
                view.delete("1.0", "end")
                view.insert("1.0", row[key])
                view.configure(state="disabled")
                if key in self.variant_hints:
                    self.variant_hints[key].set("Có khác biệt với bản gốc"
                                                if row[key] != row["raw_comment"] else "")
            record = self.store.state["drafts"].get(
                self.current, self.store.state["records"].get(self.current, EMPTY))
            self.load_form(record)
            self.filter_text.set(next(label for label, value in FILTERS.items()
                                      if value == self.filter_by))
            self.jump.set("")
            self.update_progress()
        finally:
            self.loading = False

    def load_form(self, record):
        status, label, confidence, mixed, reason, note = (record[k] for k in FIELDS)
        self.choice.set(label or {"uncertain": "Uncertain", "exclude": "Exclude"}.get(status, ""))
        self.confidence.set(confidence)
        self.mixed.set(mixed)
        self.reason.set(reason)
        self.note.delete("1.0", "end")
        self.note.insert("1.0", note)
        self.note.edit_modified(False)

    def collect(self):
        status, label = CHOICES.get(self.choice.get(), ("", ""))
        return dict(zip(FIELDS, (status, label, self.confidence.get(), self.mixed.get(),
                                self.reason.get(), self.note.get("1.0", "end-1c"))))

    def update_progress(self):
        done = len(self.store.state["records"])
        total = len(self.rows)
        match_count = sum(selected_filter(self.store.state, ident, self.filter_by)
                          for ident in self.rows)
        self.location.set(f"Mẫu {self.order[self.current]+1}/{total}   ·   {self.current}"
                          f"   ·   {match_count} mẫu theo bộ lọc")
        self.progress_bar["value"] = done
        counts = self.store.counts()
        self.stats.set(f"Đã hoàn thành {done}/{total}   ·   " + "   ·   ".join(
            f"{key.capitalize() if key.islower() else key} {n}" for key, n in counts.items()))

    def feedback(self, text):
        saved = datetime.fromisoformat(self.store.state["updated_at"])
        local = saved.astimezone(timezone(timedelta(hours=7)))
        self.save_feedback.set(f"{text}   ·   {local:%H:%M:%S %d/%m/%Y} (UTC+7)")

    def note_modified(self, _event):
        if self.note.edit_modified():
            self.note.edit_modified(False)
            self.queue_draft()

    def cancel_draft_job(self):
        if self.draft_job is not None:
            self.root.after_cancel(self.draft_job)
            self.draft_job = None

    def queue_draft(self, *_):
        if not self.loading:
            self.cancel_draft_job()
            self.draft_job = self.root.after(400, self.flush_draft)

    def flush_draft(self):
        self.cancel_draft_job()
        try:
            saved_before = self.store.state["updated_at"]
            self.store.draft(self.current, self.collect())
            if self.store.state["updated_at"] != saved_before:
                self.feedback("Đã lưu nháp")
            return True
        except IO_ERRORS as error:
            self.save_feedback.set(f"Lỗi lưu nháp · {error}")
            return False

    def restore_form(self):
        if self.collect() == self.store.state["records"].get(self.current, EMPTY):
            return
        if not messagebox.askyesno("Khôi phục biểu mẫu", "Bỏ chỉnh sửa nháp của mẫu này?",
                                   parent=self.root):
            return
        self.loading = True
        try:
            self.load_form(self.store.state["records"].get(self.current, EMPTY))
        finally:
            self.loading = False
        if not self.flush_draft():
            messagebox.showerror("Lỗi lưu", self.save_feedback.get(), parent=self.root)

    def checkpoint(self, *, closing=False):
        self.cancel_draft_job()
        record = self.collect()
        old = self.store.state["records"].get(self.current, EMPTY)
        if old["annotation_status"] and any(record[k] != old[k] for k in FIELDS[:2]):
            confirmed = messagebox.askyesno(
                "Đổi quyết định đã lưu",
                "Mẫu này đã có quyết định. Bạn xác nhận lưu quyết định mới?",
                parent=self.root)
            if not confirmed:
                self.flush_draft()
                return False
        try:
            self.store.draft(self.current, record)
            try:
                validate_fields(record)
            except ValueError as invalid:
                if closing:
                    self.store.sync_exports()
                    return messagebox.askyesno(
                        "Mẫu còn dang dở", f"{invalid}\nĐã ghi bản nháp. Đóng và tiếp tục sau?",
                        parent=self.root)
                raise
            self.store.commit(self.current, record)
            self.feedback("Đã lưu thành công" if record["annotation_status"]
                          else "Đã lưu nháp" if record != EMPTY else "Đã lưu thành công")
            self.update_progress()
            return True
        except IO_ERRORS as error:
            self.save_feedback.set(f"Lỗi lưu · {error}")
            messagebox.showerror("Chưa hoàn tất lưu", str(error), parent=self.root)
            return False

    def save_clicked(self):
        self.checkpoint()
        return "break"

    def transition(self, target, filter_by):
        try:
            self.store.position(target, filter_by)
        except IO_ERRORS as error:
            messagebox.showerror("Không thể chuyển mẫu", str(error), parent=self.root)
            return
        self.current, self.filter_by = target, filter_by
        self.show_record()

    def move(self, direction):
        if not self.checkpoint():
            return
        index = self.order[self.current]
        order = (self.store.ids[index+1:] if direction == 1
                 else tuple(reversed(self.store.ids[:index])))
        for ident in order:
            if selected_filter(self.store.state, ident, self.filter_by):
                self.transition(ident, self.filter_by)
                return
        self.feedback("Đã đến cuối danh sách" if direction == 1 else "Đã đến đầu danh sách")

    def next_pending(self):
        if not self.checkpoint():
            return
        index = self.order[self.current]
        for ident in (*self.store.ids[index+1:], *self.store.ids[:index]):
            if selected_filter(self.store.state, ident, "pending"):
                self.transition(ident, "pending")
                return
        self.feedback("Danh sách đã hoàn thành" if self.current in self.store.state["records"]
                      else "Chỉ còn mẫu hiện tại chưa gán nhãn")

    def change_filter(self, _event=None):
        filter_by = FILTERS[self.filter_text.get()]
        self.filter_text.set(next(k for k, v in FILTERS.items() if v == self.filter_by))
        if not self.checkpoint():
            return
        if selected_filter(self.store.state, self.current, filter_by):
            self.transition(self.current, filter_by)
            return
        first = next((i for i in self.rows if selected_filter(self.store.state, i, filter_by)), None)
        if first:
            self.transition(first, filter_by)
        else:
            self.feedback("Bộ lọc này chưa có mẫu")

    def go_to_id(self):
        ident = self.jump.get().strip().lower()
        if ident not in self.rows:
            messagebox.showerror("Annotation ID", "Không tìm thấy ID trong pilot.", parent=self.root)
        elif self.checkpoint():
            self.transition(ident, "all")

    def close(self):
        if self.checkpoint(closing=True):
            self.root.destroy()


def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--annotator", required=True, choices=("A", "B"))
    parser.add_argument("--input-dir", type=Path, default=HERE.parent / "08_annotation",
                        help="Thư mục chứa đúng gói Task 08B được bàn giao.")
    parser.add_argument("--work-dir", type=Path, default=HERE,
                        help="Thư mục lưu hồ sơ, CSV và tiến độ của người dùng.")
    parser.add_argument("--recover-backup", action="store_true",
                        help="Khôi phục có chủ đích từ backup khi hồ sơ chính lỗi.")
    args = parser.parse_args()
    try:
        root = tk.Tk()
    except tk.TclError as error:
        print(f"Tool 09 không mở được cửa sổ · {error}", file=sys.stderr)
        return 1
    root.withdraw()
    try:
        pilot = load_pilot(args.input_dir.resolve(), args.annotator)
        store = Store(args.work_dir.resolve(), pilot)
        with annotator_lock(store.lock):
            store.load(recover=args.recover_backup)
            Workbench(root, store)
            root.deiconify()
            root.mainloop()
    except IO_ERRORS as error:
        print(f"Tool 09 dừng · {error}", file=sys.stderr)
        messagebox.showerror("Tool 09 · Không thể mở hồ sơ", str(error), parent=root)
        root.destroy()
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
