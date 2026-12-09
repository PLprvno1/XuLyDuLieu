"""Freeze a blind evaluation set and compare only completed human decisions."""

from collections import Counter
from importlib.util import module_from_spec, spec_from_file_location

import llm
from pilot import TOOL09, checked_bytes, csv_bytes, index_rows, load_run, pilot_ids, rank, read_object, reasons, storage
from protocol import checked_decisions, compare_rows, progress_check, publish
from analysis import score_outcomes


CORE = {"A": 30, "B": 15, "C": 10}
TARGETED = 20
SIZE = sum(CORE.values()) + TARGETED
RISKS = ("predicted_neutral", "low_confidence", "mixed", "negation", "possible_irony",
         "uncertain_or_exclude", "model_review")


def sample(source, results):
    if source.rows.keys() != results.keys():
        raise ValueError("Cần đủ 300 dự đoán hợp lệ để chọn tập đánh giá 75 mẫu.")
    eligible = source.rows.keys() - set(pilot_ids(source))
    chosen = {}
    for group, size in CORE.items():
        population = (ident for ident in eligible if source.groups[ident] == group)
        for ident in sorted(population, key=lambda ident: rank("eval_core", ident))[:size]:
            chosen[ident] = "random_A" if group == "A" else f"seeded_{group}"
    flags = {ident: reasons(source.rows[ident], results[ident]) for ident in eligible - chosen.keys()}
    streams = {flag: iter(sorted((ident for ident, values in flags.items() if flag in values),
                                 key=lambda ident: (-len(flags[ident]), rank(f"eval_{flag}", ident)))) for flag in RISKS}
    while len(chosen) < SIZE:
        previous = len(chosen)
        for flag, stream in streams.items():
            ident = next((ident for ident in stream if ident not in chosen), None)
            if ident:
                chosen[ident] = f"priority_{flag}"
            if len(chosen) == SIZE:
                break
        if previous == len(chosen):
            remainder = sorted(eligible - chosen.keys(), key=lambda ident: rank("eval_fallback", ident))
            chosen.update({ident: "priority_fallback_random" for ident in remainder[:SIZE - len(chosen)]})
    return {ident: chosen[ident] for ident in sorted(chosen, key=lambda ident: rank("eval_display", ident))}


def prediction_digest(results):
    return storage.sha(storage.json_bytes({ident: dict(sorted(values.items())) for ident, values in sorted(results.items())}))


def prepare(path, source):
    with storage.annotator_lock(path / "run.lock"):
        _, results, _ = load_run(path, source)
        selection = sample(source, results)
        rows = [source.rows[ident] for ident in selection]
        data = csv_bytes(rows, storage.BLIND)
        publish(path / "evaluation_packet", {
            "blind/annotator_A.csv": data, f"blind/{storage.GUIDE_FILE}": source.guide,
            "blind/manifest.json": storage.json_bytes(dict(rows=SIZE, template_sha256=storage.sha(data),
                                                            guideline_sha256=storage.sha(source.guide))),
            "verification.json": storage.json_bytes(dict(predictions_sha256=prediction_digest(results),
                                                           selection=selection)),
        }, readonly=True)
    return path / "evaluation_packet" / "blind"


def load_blind(path):
    folder = path / "evaluation_packet" / "blind"
    manifest = read_object((folder / "manifest.json").read_bytes())
    data = checked_bytes(folder / "annotator_A.csv", manifest["template_sha256"])
    rows = storage.read_csv(data)
    index_rows(rows, SIZE, "Blind 11B")
    if (manifest["rows"] != SIZE or any(row["annotator_id"] != "A"
            or row["annotation_guideline_version"] != storage.GUIDELINE
            or any(row[key] for key in storage.FIELDS) for row in rows)):
        raise ValueError("Gói đánh giá đưa vào GUI có trường điền sẵn hoặc sai định danh.")
    guide = folder / storage.GUIDE_FILE
    checked_bytes(guide, manifest["guideline_sha256"])
    return storage.Pilot("A", tuple(rows), storage.sha(data), guide)


def open_window(path):
    import tkinter as tk

    pilot = load_blind(path)
    spec = spec_from_file_location("tool09_eval", TOOL09 / "09_sentiment_annotation_ui.py")
    ui = module_from_spec(spec)
    spec.loader.exec_module(ui)
    store = storage.Store(path / "evaluation_human", pilot)
    with storage.annotator_lock(store.lock):
        try:
            root = tk.Tk()
        except tk.TclError as error:
            raise OSError(f"Không mở được GUI đánh giá. {error}") from error
        root.withdraw()
        try:
            store.load()
            ui.Workbench(root, store, title="Tool 11B · Đánh giá blind")
            root.deiconify()
            root.mainloop()
        finally:
            try:
                root.destroy()
            except tk.TclError:
                pass


def human_decisions(path, pilot):
    base = path / "evaluation_human"
    if not (base / "state" / "annotator_A.json").is_file():
        raise ValueError(f"Chưa có quyết định blind của Annotator A. Cần đủ {SIZE} mục.")
    store = storage.Store(base, pilot)
    with storage.annotator_lock(store.lock):
        state = store.checked_state(store.path.read_bytes())
        if len(state["records"]) != SIZE or state["drafts"]:
            raise ValueError(f"Đã có {len(state['records'])}/{SIZE} quyết định. Hãy hoàn tất và lưu hết bản nháp.")
        data = store.results.read_bytes()
        progress = read_object(store.progress.read_bytes())
        rows = storage.read_csv(data)
        decisions = index_rows(rows, SIZE, "Kết quả đánh giá blind")
        compare_rows({r["annotation_id"]: r for r in pilot.rows}, decisions, storage.IMMUTABLE, "Đánh giá")
        checked_decisions(rows)
        progress_check(progress, data, rows)
        if (progress["source_template_sha256"] != pilot.template_sha or
                progress["last_checkpoint_utc"] != state["updated_at"] or any(
                    state["records"][ident] != {key: row[key] for key in storage.FIELDS}
                    for ident, row in decisions.items())):
            raise ValueError("Quyết định người dùng không khớp hồ sơ, checksum hoặc gói blind.")
        return decisions, storage.sha(data)


def analyze(path, source):
    pilot = load_blind(path)
    human, sha = human_decisions(path, pilot)
    with storage.annotator_lock(path / "run.lock"):
        _, predictions, _ = load_run(path, source)
        selection = sample(source, predictions)
        frozen = read_object((path / "evaluation_packet" / "verification.json").read_bytes())
        if (frozen != dict(predictions_sha256=prediction_digest(predictions), selection=selection)
                or tuple(selection) != tuple(human) or any(row != source.rows[row["annotation_id"]] for row in pilot.rows)):
            raise ValueError("Tập đánh giá không khớp thiết kế hoặc dự đoán cố định trước khi gán blind.")
        cases = []
        for ident, row in human.items():
            model = predictions[ident]
            cases.append(dict(annotation_id=ident, group=source.groups[ident], selection=selection[ident],
                              human=row["sentiment_label"] or row["annotation_status"].capitalize(),
                              ai=model["predicted_sentiment"], ai_confidence=model["confidence"],
                              ai_mixed=model["mixed_sentiment"], human_mixed=row["mixed_sentiment"],
                              flags="|".join(reasons(row, model)), ai_reason=model["reason"]))
        subsets = {"all_75": cases, "random_A": [r for r in cases if r["selection"] == "random_A"],
                   **{f"group_{g}": [r for r in cases if r["group"] == g] for g in CORE},
                   "priority_20": [r for r in cases if r["selection"].startswith("priority_")]}
        metrics = {name: score_outcomes([(r["human"], r["ai"]) for r in subset], llm.OUTCOMES)
                   for name, subset in subsets.items()}
        errors = [r for r in cases if r["human"] != r["ai"]]
        error_patterns = Counter((r["human"], r["ai"]) for r in errors)
        error_flags = Counter(flag for row in errors for flag in row["flags"].split("|") if flag)
        summary = dict(annotator="A", human_sha256=sha, predictions_sha256=frozen["predictions_sha256"],
                       matrix_direction="human_rows_ai_columns", subsets=metrics, error_count=len(errors),
                       error_patterns=[dict(human=a, ai=b, n=n) for (a, b), n in sorted(error_patterns.items())],
                       errors_by_flag=dict(error_flags))
        lines = ["# 11B · Đánh giá độc lập AI và Annotator A", "",
                 "Hàng ma trận là quyết định người dùng, cột là gợi ý AI. Nhóm 75 gồm mẫu chọn có chủ đích. "
                 "Nhóm random_A được lấy ngẫu nhiên từ 148 mẫu A còn lại sau khi bỏ hai mục pilot. "
                 "Một người gán nhãn và lớp ít mẫu giới hạn cách diễn giải. Kết quả chỉ đánh giá gợi ý AI.", ""]
        for name, score in metrics.items():
            value = score["cohens_kappa"]
            kappa = f"{value:.4f}" if value is not None else "không xác định"
            lines.append(f"- {name} · {score['agreement_count']}/{score['n']} khớp, kappa {kappa}.")
        lines += ["", f"Có {len(errors)} bất đồng. Xem `errors.csv` và `analysis.json` để kiểm tra hướng lỗi và cờ QA.", ""]
        output = path / "evaluation_reports" / sha
        publish(output, {"analysis.json": storage.json_bytes(summary), "analysis.md": "\n".join(lines).encode("utf-8"),
                         "errors.csv": csv_bytes(errors, tuple(cases[0]))}, readonly=True)
        return output
