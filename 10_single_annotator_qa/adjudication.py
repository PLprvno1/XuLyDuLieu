"""Persist human decisions for the review queue without changing either round."""

import csv
from datetime import UTC, datetime
import io

from protocol import OUTCOMES, csv_bytes, outcome, parse_time, storage
from qa_rules import FLAG_DESCRIPTIONS


LEGACY_FIELDS = ("annotation_id", "final_status", "final_sentiment_label", "reason",
                 "decision_source", "decided_at_utc", "round2_results_sha256")
FINAL_FIELDS = (*LEGACY_FIELDS, "review_status")
REVIEWED = "human_reviewed"
SOURCES = {"Round 1": "round1", "Round 2": "round2", "Đánh giá lại": "reassessment"}
DISPLAY = {key: key.capitalize() if key.islower() else key for key in OUTCOMES}
MIXED_FLAGS = {"mixed_true_evidence_unclear", "mixed_false_both_signals"}
HIGH_RISK_FLAGS = {"possible_irony", "high_confidence_nuance", "basic_difference", "teencode_difference"}
FLAG_FILTERS = {
    "Tất cả loại cờ": "all", "Bất đồng quyết định": "disagreement", "Neutral": "neutral",
    "Mixed bất thường": "mixed", "QA ưu tiên cao": "high_risk",
    "Neutral ít mẫu": "neutral_review", "High confidence, nhiều sắc thái": "high_confidence_nuance",
    "Mixed true, bằng chứng chưa rõ": "mixed_true_evidence_unclear",
    "Mixed false, có cả khen và chê": "mixed_false_both_signals", "Nghi mỉa mai": "possible_irony",
    "Phủ định": "negation", "Đánh giá yếu": "weak_evaluation", "Khác bản Basic": "basic_difference",
    "Khác bản Teencode": "teencode_difference",
}
STATUS_FILTERS = {"Chưa phân xử": "pending", "Đã phân xử": "reviewed", "Tất cả trạng thái": "all"}


def review_priority(entry):
    flags = set(entry["qa_flags"].split("|"))
    return ("disagreement" if entry["outcome_changed"] == "true" else None,
            "neutral" if "Neutral" in (entry["round1_outcome"], entry["round2_outcome"]) else None,
            "mixed" if flags & MIXED_FLAGS else None,
            "high_risk" if flags & HIGH_RISK_FLAGS else None)


def filtered_ids(queue, reviewed, flag="all", status="pending"):
    ranked = sorted(queue, key=lambda ident: next(
        (index for index, tag in enumerate(review_priority(queue[ident])) if tag), 4))
    return [ident for ident in ranked
            if (status == "all" or (ident in reviewed) == (status == "reviewed"))
            and (flag == "all" or flag in review_priority(queue[ident]) or flag in queue[ident]["qa_flags"].split("|"))]


class Decisions:
    def __init__(self, review):
        self.review = review
        self.path = review.path / "adjudication_decisions.csv"
        self.records = {}
        if self.path.exists():
            reader = csv.DictReader(io.StringIO(self.path.read_bytes().decode("utf-8-sig"), newline=""),
                                    strict=True)
            fields = tuple(reader.fieldnames or ())
            if fields not in (LEGACY_FIELDS, FINAL_FIELDS):
                raise ValueError("CSV phân xử sai danh sách cột.")
            for row in reader:
                ident = row["annotation_id"]
                if None in row or None in row.values() or ident in self.records:
                    raise ValueError("CSV phân xử thiếu trường hoặc có ID trùng.")
                expected = self.record(ident, row["final_sentiment_label"] or row["final_status"],
                                       row["reason"], row["decision_source"], row["decided_at_utc"])
                if fields == LEGACY_FIELDS:
                    row["review_status"] = REVIEWED  # Legacy rows were also explicitly saved.
                if row != expected:
                    raise ValueError(f"Quyết định phân xử không khớp hàng đợi hiện tại tại {ident}.")
                self.records[ident] = row

    def record(self, ident, final, reason, source, timestamp):
        if ident not in self.review.queue or final not in OUTCOMES or not reason.strip():
            raise ValueError("Hãy chọn nhãn hoặc trạng thái cuối và nhập lý do phân xử.")
        if source not in SOURCES.values():
            raise ValueError("Hãy chọn nguồn quyết định.")
        if source != "reassessment":
            rows = self.review.first if source == "round1" else self.review.second
            if ident not in rows or outcome(rows[ident]) != final:
                raise ValueError("Kết quả cuối phải khớp lượt được chọn làm nguồn. "
                                 "Chọn Đánh giá lại nếu cần một quyết định độc lập.")
        parse_time(timestamp)
        labeled = final in storage.LABELS
        return dict(annotation_id=ident, final_status="labeled" if labeled else final,
                    final_sentiment_label=final if labeled else "", reason=reason.strip(),
                    decision_source=source, decided_at_utc=timestamp,
                    round2_results_sha256=self.review.path.name, review_status=REVIEWED)

    def save(self, ident, final, reason, source):
        record = self.record(ident, final, reason, source, datetime.now(UTC).isoformat())
        self.write({ident: record})

    def keep_round1(self, ids, reason):
        ids = tuple(ids)
        if len(ids) < 2 or len(set(ids)) != len(ids) or any(ident not in self.review.queue for ident in ids):
            raise ValueError("Hãy chọn ít nhất hai ID khác nhau trong hàng đợi.")
        if self.records.keys() & set(ids):
            raise ValueError("Chọn các mẫu chưa phân xử để xác nhận hàng loạt.")
        timestamp = datetime.now(UTC).isoformat()
        records = {ident: self.record(ident, outcome(self.review.first[ident]), reason, "round1", timestamp)
                   for ident in ids}
        self.write(records)

    def write(self, records):
        proposed = self.records | records
        rows = [proposed[key] for key in self.review.queue if key in proposed]
        storage.atomic_write(self.path, csv_bytes(rows, FINAL_FIELDS))
        self.records = proposed


def describe(row):
    if row is None:
        return "Mẫu không được chọn vào Round 2."
    return (f"Quyết định · {DISPLAY[outcome(row)]}\nConfidence · {row['annotation_confidence']}\n"
            f"Mixed · {row['mixed_sentiment'] or 'Chưa ghi'}\n"
            f"Lý do · {row['uncertainty_reason']}\nGhi chú · {row['annotation_note']}")


def open_window(review):
    import tkinter as tk
    from tkinter import messagebox, simpledialog, ttk

    with storage.annotator_lock(review.path / "adjudication.lock"):
        decisions = Decisions(review)
        try:
            root = tk.Tk()
        except tk.TclError as error:
            raise OSError(f"Không mở được cửa sổ phân xử. {error}") from error
        root.title("Tool 10 · Phân xử nhãn pilot Highlands Coffee")
        root.geometry("1240x810")
        root.minsize(980, 650)
        root.option_add("*Font", ("Segoe UI", 10))
        root.columnconfigure(1, weight=1)
        root.rowconfigure(1, weight=1)
        keys = []
        progress = tk.StringVar(root)
        flag_filter = tk.StringVar(root, value=next(iter(FLAG_FILTERS)))
        status_filter = tk.StringVar(root, value=next(iter(STATUS_FILTERS)))
        applied_filters = (flag_filter.get(), status_filter.get())
        final, source = tk.StringVar(root), tk.StringVar(root)
        current = None
        initial = ("", "", "")

        header = ttk.Frame(root, padding=10)
        header.grid(row=0, column=0, columnspan=2, sticky="ew")
        ttk.Label(header, textvariable=progress).pack(side="left")
        status_box = ttk.Combobox(header, textvariable=status_filter, state="readonly",
                                  values=tuple(STATUS_FILTERS), width=17)
        status_box.pack(side="right")
        flag_box = ttk.Combobox(header, textvariable=flag_filter, state="readonly",
                                values=tuple(FLAG_FILTERS), width=31)
        flag_box.pack(side="right", padx=6)
        sidebar = ttk.Frame(root, padding=(12, 0, 7, 10))
        sidebar.grid(row=1, column=0, rowspan=2, sticky="ns")
        listing = tk.Listbox(sidebar, width=42, selectmode="extended", exportselection=False)
        scroll = ttk.Scrollbar(sidebar, command=listing.yview)
        listing.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        listing.pack(side="left", fill="y")

        def textbox(parent, height, width=1):
            frame = ttk.Frame(parent)
            frame.pack(fill="both", expand=True)
            view = tk.Text(frame, wrap="word", height=height, width=width, padx=6, pady=4)
            bar = ttk.Scrollbar(frame, command=view.yview)
            view.configure(yscrollcommand=bar.set)
            bar.pack(side="right", fill="y")
            view.pack(side="left", fill="both", expand=True)
            return view

        body = ttk.Frame(root, padding=(4, 0, 12, 4))
        body.grid(row=1, column=1, sticky="nsew")
        active_item = tk.StringVar(root)
        ttk.Label(body, textvariable=active_item).pack(anchor="w")
        variants = ttk.Notebook(body)
        variants.pack(fill="both", expand=True)
        texts = {}
        for key, name in zip(storage.TEXT, ("Raw", "Basic", "Teencode")):
            tab = ttk.Frame(variants)
            variants.add(tab, text=name)
            texts[key] = textbox(tab, 8)
        comparison = ttk.Frame(body)
        comparison.pack(fill="x", pady=5)
        result_views = []
        for index, title in enumerate(("Round 1", "Round 2", "Tín hiệu cần kiểm duyệt")):
            panel = ttk.Labelframe(comparison, text=title, padding=4)
            panel.grid(row=0, column=index, sticky="nsew", padx=(0, 4))
            comparison.columnconfigure(index, weight=1, uniform="review")
            result_views.append(textbox(panel, 9))

        controls = ttk.Frame(root, padding=(4, 4, 12, 10))
        controls.grid(row=2, column=1, sticky="ew")
        pick = ttk.Frame(controls)
        pick.pack(fill="x")
        ttk.Label(pick, text="Quyết định cuối").pack(side="left", padx=(0, 5))
        final_box = ttk.Combobox(pick, textvariable=final, state="readonly", values=tuple(DISPLAY.values()))
        final_box.pack(side="left")
        ttk.Label(pick, text="Nguồn quyết định").pack(side="left", padx=(12, 5))
        source_box = ttk.Combobox(pick, textvariable=source, state="readonly")
        source_box.pack(side="left")
        ttk.Label(controls, text="Lý do phân xử").pack(anchor="w", pady=(4, 0))
        reason = textbox(controls, 3, 20)
        feedback = tk.StringVar(root)
        footer = ttk.Frame(controls)
        footer.pack(fill="x", pady=(5, 0))

        def put(widget, value, readonly=False):
            widget.configure(state="normal")
            widget.delete("1.0", "end")
            widget.insert("1.0", value)
            if readonly:
                widget.configure(state="disabled")

        def listing_text(ident):
            badges = ("Bất đồng", "Neutral", "Mixed", "QA cao")
            priority = next((label for tag, label in zip(review_priority(review.queue[ident]), badges) if tag), "")
            mark = "✓ " if ident in decisions.records else "   "
            return mark + (f"{priority} · " if priority else "") + ident

        def form():
            return final.get(), source.get(), reason.get("1.0", "end-1c")

        def show(ident):
            nonlocal current, initial
            current = ident
            active_item.set(ident or "Không có mẫu khớp bộ lọc")
            if ident is None:
                for widget in (*texts.values(), *result_views):
                    put(widget, "", True)
                final.set("")
                source.set("")
                put(reason, "", True)
                initial = form()
                return
            first, second = review.first[current], review.second.get(current)
            for field, widget in texts.items():
                put(widget, first[field], True)
            put(result_views[0], describe(first), True)
            put(result_views[1], describe(second), True)
            entry = review.queue[current]
            differences = [title for key, title in (("outcome_changed", "Khác quyết định"),
                           ("confidence_changed", "Khác confidence"), ("mixed_changed", "Khác cờ mixed"))
                           if entry[key] == "true"]
            for key in filter(None, entry["qa_flags"].split("|")):
                differences.append(FLAG_DESCRIPTIONS.get(key, key))
            if entry["qa_evidence"]:
                differences += ["", entry["qa_evidence"]]
            put(result_views[2], "\n".join(differences), True)
            source_box.configure(values=tuple(label for label, key in SOURCES.items()
                                              if key != "round2" or second is not None))
            saved = decisions.records.get(current)
            final.set(DISPLAY[saved["final_sentiment_label"] or saved["final_status"]] if saved else "")
            source.set(next(label for label, key in SOURCES.items()
                            if key == saved["decision_source"]) if saved else "")
            put(reason, saved["reason"] if saved else "")
            initial = form()

        def can_leave():
            return (current is None or form() == initial or messagebox.askyesno(
                "Quyết định chưa lưu", "Bỏ các thay đổi chưa lưu của mẫu này?", parent=root))

        def selected_ids():
            return [keys[index] for index in listing.curselection()]

        def update_controls():
            selected = selected_ids()
            progress.set(f"Đã phân xử {len(decisions.records)}/{len(review.queue)}  ·  "
                         f"Hiện {len(keys)}  ·  Đang chọn {len(selected)}")
            batch_button.configure(state="normal" if len(selected) >= 2 and
                                   not decisions.records.keys() & set(selected) else "disabled")
            save_button.configure(state="normal" if current else "disabled")
            final_box.configure(state="readonly" if current else "disabled")
            source_box.configure(state="readonly" if current else "disabled")

        def select_index(index):
            listing.selection_clear(0, "end")
            listing.selection_set(index)
            listing.activate(index)
            listing.selection_anchor(index)
            listing.see(index)

        def refresh(preferred=None, index=0):
            nonlocal keys, applied_filters
            applied_filters = flag_filter.get(), status_filter.get()
            keys = filtered_ids(review.queue, decisions.records, FLAG_FILTERS[applied_filters[0]],
                                STATUS_FILTERS[applied_filters[1]])
            listing.delete(0, "end")
            for ident in keys:
                listing.insert("end", listing_text(ident))
            if keys:
                index = keys.index(preferred) if preferred in keys else min(index, len(keys) - 1)
                select_index(index)
                show(keys[index])
            else:
                show(None)
            update_controls()

        def change_filters(_event=None):
            if can_leave():
                refresh(current)
                feedback.set("")
            else:
                flag_filter.set(applied_filters[0])
                status_filter.set(applied_filters[1])

        def navigate(_event=None):
            selection = listing.curselection()
            if selection:
                active = listing.index("active")
                index = active if active in selection else selection[0]
            if selection and keys[index] != current:
                if can_leave():
                    show(keys[index])
                    feedback.set("")
                else:
                    select_index(keys.index(current))
            update_controls()

        def save():
            selected, source_label, explanation = form()
            key = next((key for key, label in DISPLAY.items() if label == selected), "")
            try:
                decisions.save(current, key, explanation, SOURCES.get(source_label, ""))
            except (ValueError, OSError) as error:
                messagebox.showerror("Chưa lưu được quyết định", str(error), parent=root)
                return
            refresh(current, keys.index(current))
            feedback.set("Đã lưu quyết định phân xử")

        def keep_round1():
            selected = selected_ids()
            explanation = simpledialog.askstring("Giữ nguyên nhãn Round 1",
                                                 "Nhập lý do áp dụng cho tất cả mẫu đang chọn.", parent=root)
            if explanation is None:
                return
            if not explanation.strip():
                messagebox.showerror("Cần lý do phân xử", "Hãy nhập lý do giữ nguyên nhãn Round 1.", parent=root)
                return
            if not can_leave() or not messagebox.askyesno(
                    "Xác nhận kiểm duyệt hàng loạt",
                    f"Xác nhận bạn đã kiểm tra từng mục trong {len(selected)} mẫu đang chọn và đồng ý giữ "
                    "quyết định Round 1 cho tất cả các mục này?", default="no", parent=root):
                return
            try:
                decisions.keep_round1(selected, explanation)
            except (ValueError, OSError) as error:
                messagebox.showerror("Chưa lưu được quyết định", str(error), parent=root)
                return
            refresh(current, keys.index(selected[0]))
            feedback.set(f"Đã xác nhận {len(selected)} mẫu giữ nguyên Round 1")

        listing.bind("<<ListboxSelect>>", navigate)
        flag_box.bind("<<ComboboxSelected>>", change_filters)
        status_box.bind("<<ComboboxSelected>>", change_filters)
        save_button = ttk.Button(footer, text="Xác nhận phân xử", command=save)
        save_button.pack(side="right")
        batch_button = ttk.Button(footer, text="Giữ nguyên nhãn Round 1", command=keep_round1)
        batch_button.pack(side="right", padx=8)
        ttk.Label(footer, textvariable=feedback).pack(side="right", padx=8)
        refresh()
        root.protocol("WM_DELETE_WINDOW", lambda: root.destroy() if can_leave() else None)
        root.mainloop()
