"""Review the four exceptions against the source text and prior decisions."""

import tkinter as tk
from tkinter import messagebox, ttk

from gold_pilot import EXCEPTIONS, LABEL_FIELDS
from protocol import storage


def open_window(rows, log):
    try:
        root = tk.Tk()
    except tk.TclError as error:
        raise OSError(f"Không mở được giao diện duyệt ngoại lệ. {error}") from error
    root.title("Gold Pilot v1 · Duyệt bốn ngoại lệ")
    root.geometry("1030x735")
    root.minsize(850, 670)
    root.option_add("*Font", ("Segoe UI", 10))
    panel = ttk.Frame(root, padding=12)
    panel.pack(fill="both", expand=True)
    toolbar = ttk.Frame(panel)
    toolbar.pack(fill="x")
    selector = ttk.Combobox(toolbar, state="readonly", width=34, values=tuple(EXCEPTIONS))
    selector.pack(side="left")
    progress = tk.StringVar(root)
    ttk.Label(toolbar, textvariable=progress).pack(side="right")
    question = tk.StringVar(root)
    ttk.Label(panel, textvariable=question, padding=(0, 8)).pack(anchor="w")
    tabs = ttk.Notebook(panel)
    tabs.pack(fill="both", expand=True)
    views = {}
    for key, title in zip(storage.TEXT, ("Raw", "Basic", "Teencode")):
        tab = ttk.Frame(tabs)
        tabs.add(tab, text=title)
        view = tk.Text(tab, wrap="word", height=7, padx=8, pady=5)
        bar = ttk.Scrollbar(tab, command=view.yview)
        view.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        view.pack(side="left", fill="both", expand=True)
        views[key] = view
    history = tk.Text(panel, height=6, wrap="word", padx=8, pady=5)
    history.pack(fill="x", pady=6)
    fields = ttk.Frame(panel)
    fields.pack(fill="x")
    variables = {key: tk.StringVar(root) for key in LABEL_FIELDS}
    boxes = {}
    for index, (key, title, options) in enumerate(zip(
            LABEL_FIELDS, ("Trạng thái cuối", "Nhãn cuối", "Mixed cuối", "Confidence cuối"),
            (storage.STATUSES, storage.LABELS, ("", "true", "false"), ("high", "medium", "low")))):
        ttk.Label(fields, text=title).grid(row=0, column=index, sticky="w", padx=(0, 8))
        box = ttk.Combobox(fields, textvariable=variables[key], values=options, state="readonly", width=17)
        box.grid(row=1, column=index, sticky="w", padx=(0, 8))
        boxes[key] = box
    ttk.Label(panel, text="Lý do xác nhận của người nghiên cứu").pack(anchor="w", pady=(6, 0))
    reason = tk.Text(panel, height=3, wrap="word", padx=6, pady=4)
    reason.pack(fill="x")
    footer = ttk.Frame(panel)
    footer.pack(fill="x", pady=(8, 0))
    current = None
    initial = None

    def put(widget, value, readonly=False):
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.insert("1.0", value)
        if readonly:
            widget.configure(state="disabled")

    def form():
        return {key: var.get() for key, var in variables.items()}, reason.get("1.0", "end-1c")

    def status_changed(_event=None):
        labeled = variables["final_status"].get() == "labeled"
        if not labeled:
            variables["final_sentiment_label"].set("")
        boxes["final_sentiment_label"].configure(state="readonly" if labeled else "disabled")

    def show(ident):
        nonlocal current, initial
        current = ident
        selector.set(ident)
        base = rows[ident]
        event = log.latest.get(ident)
        question.set(EXCEPTIONS[ident])
        progress.set(f"Đã xác nhận {len(log.latest)}/{len(EXCEPTIONS)} · "
                     + (f"Lần lưu {event['revision']}" if event else "Mẫu này đang chờ xác nhận"))
        for key, view in views.items():
            put(view, base[key], readonly=True)
        lines = []
        for prefix, label in (("round1", "Round 1"), ("round2", "Round 2")):
            result = base[f"{prefix}_sentiment_label"] or base[f"{prefix}_annotation_status"]
            values = " · ".join(filter(None, (result, base[f"{prefix}_annotation_confidence"],
                                             base[f"{prefix}_mixed_sentiment"])))
            lines.append(f"{label} · {values or 'Mẫu ngoài Round 2'}")
        result = base["final_sentiment_label"] or base["final_status"]
        lines.append(f"Sau phân xử · {result} · {base['adjudication_decision_source'] or 'Round 1'}")
        if base["final_reason"]:
            lines.append(base["final_reason"])
        put(history, "\n".join(lines), readonly=True)
        for key in variables:
            variables[key].set((event or base)[key])
        status_changed()
        put(reason, event["reason"] if event else "")
        initial = form()

    def can_leave():
        return form() == initial or messagebox.askyesno(
            "Có thay đổi chưa lưu", "Bỏ chỉnh sửa chưa xác nhận?", default="no", parent=root)

    def change(_event=None):
        if can_leave():
            show(selector.get())
        else:
            selector.set(current)

    def save():
        values, explanation = form()
        try:
            log.validate(current, values, explanation)
            if messagebox.askyesno("Xác nhận ngoại lệ", f"Lưu quyết định của bạn cho {current}?",
                                   default="no", parent=root):
                log.save(current, values, explanation)
                show(current)
        except (ValueError, OSError) as error:
            messagebox.showerror("Chưa lưu được", str(error), parent=root)

    ttk.Button(footer, text="Xác nhận và lưu", command=save).pack(side="right")
    boxes["final_status"].bind("<<ComboboxSelected>>", status_changed)
    selector.bind("<<ComboboxSelected>>", change)
    root.protocol("WM_DELETE_WINDOW", lambda: root.destroy() if can_leave() else None)
    show(next((ident for ident in EXCEPTIONS if ident not in log.latest), next(iter(EXCEPTIONS))))
    root.mainloop()
