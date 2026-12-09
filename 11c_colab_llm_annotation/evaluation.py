"""Shared Task 11C four-configuration import and blind human evaluation."""

from collections import Counter
from datetime import datetime, timezone
import csv
import hashlib
import importlib.util
import io
import json
import math
from pathlib import Path
import re
import sys


ROOT = Path(__file__).resolve().parent.parent
WORK = Path(__file__).resolve().parent
TASK10 = ROOT / "10_single_annotator_qa"
TASK09 = ROOT / "09_annotation_ui"
TASK11A = ROOT / "11_annotation_expansion"
TASK11B = ROOT / "11b_ai_prelabeling"
sys.path.insert(0, str(TASK10))
sys.path.insert(0, str(TASK09))
sys.path.insert(0, str(TASK11A))
sys.path.insert(0, str(TASK11B))
sys.path.insert(0, str(WORK / "colab_package"))

import annotation_storage as storage
import colab_runtime as runtime
import pilot
import source_data
from qa_rules import normalize, signals


SEED = 20261123
CORE_QUOTAS = {"A": 30, "B": 15, "C": 10}
RISK_COUNT = 20
CONFIGS = {
    "qwen_zero": ("Qwen/Qwen3-8B", "zero_shot"),
    "qwen_few": ("Qwen/Qwen3-8B", "few_shot"),
    "gemma_zero": ("google/gemma-3-12b-it", "zero_shot"),
    "gemma_few": ("google/gemma-3-12b-it", "few_shot"),
}
ALL_OUTCOMES = ("Positive", "Neutral", "Negative", "Uncertain", "Exclude")
CLASS_LABELS = ("Positive", "Neutral", "Negative")
PREDICTION_FIELDS = ("annotation_id", *runtime.OUTPUT_FIELDS[1:])
RISK_WEIGHTS = {
    "model_error": 8, "configuration_disagreement": 5, "predicted_neutral": 3,
    "mixed": 2, "negation": 2, "possible_irony": 2, "low_confidence": 1,
    "needs_human_review": 1, "uncertain_or_exclude": 1, "contrast": 1,
}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")


def csv_bytes(rows, fields):
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fields, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode("utf-8-sig")


def atomic_new(path, data):
    """Write once; an existing artifact must have identical bytes."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if path.read_bytes() != data:
            raise ValueError(f"Artefact đã tồn tại với nội dung khác; không ghi đè: {path}")
        return
    temporary = path.with_name(f".{path.name}.tmp")
    if temporary.exists():
        temporary.unlink()
    temporary.write_bytes(data)
    temporary.replace(path)
    if path.read_bytes() != data:
        raise OSError(f"Kiểm tra sau khi ghi thất bại: {path}")


def load_source():
    package = TASK11A / "package"
    task_source = pilot.sources(ROOT)
    selected_data = (package / "selected_300.csv").read_bytes()
    selected_rows = source_data.read_rows(
        selected_data, ("annotation_id", "sample_group", "duplicate_group_id", *storage.TEXT))
    selected = {row["annotation_id"]: row for row in selected_rows}
    if len(selected) != 300 or set(selected) != set(task_source.rows):
        raise ValueError("Task 11A selected rows không khớp nguồn đã kiểm chứng.")
    blind_path = package / "blind" / "annotator_A_blind.csv"
    blind = storage.read_csv(blind_path.read_bytes())
    blind_by_id = {row["annotation_id"]: row for row in blind}
    if len(blind_by_id) != 300 or set(blind_by_id) != set(selected):
        raise ValueError("Blind packet 11A không khớp tập 300.")
    for ident in selected:
        if (any(selected[ident][key] != task_source.rows[ident][key] for key in storage.TEXT)
                or any(blind_by_id[ident][key] != selected[ident][key] for key in storage.TEXT)
                or any(blind_by_id[ident][key] for key in storage.FIELDS)):
            raise ValueError(f"Text hoặc vùng quyết định Task 11A sai tại {ident}.")
    return task_source, selected, blind_by_id, storage.sha(selected_data)


def core_plan():
    path = WORK / "evaluation" / "plan_core55.json"
    if not path.is_file():
        raise ValueError("Thiếu kế hoạch Core55 cố định. Chạy prepare_11c.py trước.")
    plan = json.loads(path.read_text(encoding="utf-8"))
    if (plan.get("prediction_independent") is not True or plan.get("seed") != SEED
            or plan.get("quotas") != CORE_QUOTAS or plan.get("size") != 55):
        raise ValueError("Core55 plan sai thiết kế.")
    rows = plan.get("rows", [])
    ids = [row.get("annotation_id") for row in rows]
    if len(ids) != 55 or len(set(ids)) != 55:
        raise ValueError("Core55 plan cần 55 ID duy nhất.")
    return plan


def risk_flags(row, predictions):
    valid = [prediction for prediction in predictions.values()
             if prediction["validation_status"] == "valid"]
    labels = {prediction["predicted_sentiment"] for prediction in valid}
    flags = []
    if len(valid) != len(CONFIGS):
        flags.append("model_error")
    if len(labels) > 1:
        flags.append("configuration_disagreement")
    if any(prediction["predicted_sentiment"] == "Neutral" for prediction in valid):
        flags.append("predicted_neutral")
    if any(prediction["mixed_sentiment"] is True for prediction in valid):
        flags.append("mixed")
    if any(prediction["confidence"] == "low" for prediction in valid):
        flags.append("low_confidence")
    if any(prediction["needs_human_review"] is True for prediction in valid):
        flags.append("needs_human_review")
    if any(prediction["predicted_sentiment"] in ("Uncertain", "Exclude") for prediction in valid):
        flags.append("uncertain_or_exclude")
    evidence = signals(normalize(row["clean_comment_teencode"] or row["raw_comment"]))
    if evidence.get("negation"):
        flags.append("negation")
    if evidence.get("irony"):
        flags.append("possible_irony")
    if evidence.get("contrast"):
        flags.append("contrast")
    return flags


def select_risk20(candidates, selected_rows, predictions_by_config):
    ranked = []
    risk_detail = {}
    for ident in candidates:
        flags = risk_flags(selected_rows[ident], {
            config: results[ident] for config, results in predictions_by_config.items()
        })
        score = sum(RISK_WEIGHTS[flag] for flag in flags)
        tie = sha(f"{SEED}|11C_risk20|{ident}".encode("utf-8"))
        ranked.append((-score, tie, ident))
        risk_detail[ident] = {"score": score, "flags": flags}
    ranked.sort()
    return [ident for _, _, ident in ranked[:RISK_COUNT]], risk_detail


def _valid_prediction(row, ident, expected_model, expected_method, expected_input_sha):
    if (row["annotation_id"] != ident or row["model_id"] != expected_model
            or row["annotation_method"] != expected_method
            or row["input_sha256"] != expected_input_sha):
        raise ValueError(f"ID, model, method hoặc input checksum sai tại {ident}.")
    if not row["model_revision"] or not row["run_id"] or not re.fullmatch(r"[a-f0-9]{64}", row["prompt_sha256"]):
        raise ValueError(f"Thiếu revision, run ID hoặc prompt checksum tại {ident}.")
    if row["validation_status"] not in ("valid", "schema_error", "inference_error"):
        raise ValueError(f"validation_status không hợp lệ tại {ident}.")
    try:
        seconds = float(row["inference_seconds"])
    except (ValueError, TypeError) as error:
        raise ValueError(f"inference_seconds sai tại {ident}.") from error
    if not math.isfinite(seconds) or seconds < 0:
        raise ValueError(f"inference_seconds âm tại {ident}.")
    if row["validation_status"] == "valid":
        prediction = runtime.validate_prediction(runtime.strict_json(row["raw_response"]))
        if row["mixed_sentiment"] not in ("true", "false") or row["needs_human_review"] not in ("true", "false"):
            raise ValueError(f"Cờ boolean trong CSV sai tại {ident}.")
        saved = {
            "predicted_sentiment": row["predicted_sentiment"],
            "confidence": row["confidence"],
            "mixed_sentiment": row["mixed_sentiment"] == "true",
            "reason": row["reason"],
            "needs_human_review": row["needs_human_review"] == "true",
        }
        if prediction != saved:
            raise ValueError(f"Nhãn trong CSV không khớp raw response tại {ident}.")
        row["mixed_sentiment"] = saved["mixed_sentiment"]
        row["needs_human_review"] = saved["needs_human_review"]
        row["inference_seconds"] = seconds
    elif any(row[field] for field in (
            "predicted_sentiment", "confidence", "mixed_sentiment", "reason", "needs_human_review")):
        raise ValueError(f"Dòng lỗi phải giữ các trường dự đoán trống tại {ident}.")
    return row


def _check_set_id(set_id):
    if not re.fullmatch(r"[a-f0-9]{64}", str(set_id)):
        raise ValueError("Import set ID phải là SHA256 64 ký tự.")


def validate_result_file(path, config_name, source_rows, pilot_ids):
    if config_name not in CONFIGS:
        raise ValueError("Tên cấu hình không hợp lệ.")
    expected_model, expected_method = CONFIGS[config_name]
    data = Path(path).read_bytes()
    rows = runtime.csv_dicts(data, runtime.OUTPUT_FIELDS, f"{config_name} CSV")
    ids = [row["annotation_id"] for row in rows]
    if len(rows) != 300 or len(set(ids)) != 300 or set(ids) != set(source_rows):
        raise ValueError(f"{config_name} phải có đúng một dòng cho từng ID trong 300.")
    for row in rows:
        ident = row["annotation_id"]
        _valid_prediction(row, ident, expected_model, expected_method,
                          runtime.input_sha256(source_rows[ident]))
    revisions = {row["model_revision"] for row in rows}
    runs = {row["run_id"] for row in rows}
    if len(revisions) != 1 or len(runs) != 1:
        raise ValueError(f"{config_name} trộn revision hoặc run.")
    by_id = {row["annotation_id"]: row for row in rows}
    invalid_pilot = [ident for ident in pilot_ids if by_id[ident]["validation_status"] != "valid"]
    if invalid_pilot:
        raise ValueError(f"{config_name} có pilot chưa hợp lệ; xử lý pilot trước khi freeze 300.")
    return data, by_id


def import_results(paths, root=None):
    if root is None:
        root = WORK
    task_source, selected_rows, _, input_sha = load_source()
    expected_pilots = set(pilot.pilot_ids(task_source))
    if set(paths) != set(CONFIGS):
        raise ValueError("Cần đúng bốn file Qwen/Gemma × Zero/Few-shot.")
    loaded, raw = {}, {}
    for config_name in CONFIGS:
        data, indexed = validate_result_file(paths[config_name], config_name,
                                             task_source.rows, expected_pilots)
        loaded[config_name], raw[config_name] = indexed, data
    digests = {name: sha(raw[name]) for name in CONFIGS}
    set_id = sha(runtime.canonical_json({
        "configs": digests, "task11a_selected_sha256": input_sha,
        "core55_sha256": sha((WORK / "evaluation" / "plan_core55.json").read_bytes()),
    }).encode("utf-8"))
    destination = Path(root) / "evaluation" / "import_sets" / set_id
    source_files = {}
    for name, data in raw.items():
        filename = f"{name}.csv"
        source_files[filename] = sha(data)
        atomic_new(destination / filename, data)
    manifest = {
        "set_id": set_id, "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "task11a_selected_sha256": input_sha,
        "core55_sha256": sha((WORK / "evaluation" / "plan_core55.json").read_bytes()),
        "config_files_sha256": source_files,
        "configs": list(CONFIGS),
        "rows_per_config": 300,
        "pilot_ids": sorted(expected_pilots),
        "api_claim": "Not asserted; imported outputs are Colab local-weight inference exports.",
    }
    manifest_path = destination / "import_manifest.json"
    if manifest_path.exists():
        existing = json.loads(manifest_path.read_text(encoding="utf-8"))
        if (existing.get("set_id") != set_id or existing.get("config_files_sha256") != source_files
                or any(sha((destination / name).read_bytes()) != digest for name, digest in source_files.items())):
            raise ValueError("Import set đã tồn tại nhưng checksum khác.")
    else:
        atomic_new(manifest_path, json_bytes(manifest))
    return set_id, destination, loaded


def _load_import_set(set_id):
    _check_set_id(set_id)
    folder = WORK / "evaluation" / "import_sets" / set_id
    manifest = json.loads((folder / "import_manifest.json").read_text(encoding="utf-8"))
    if manifest.get("set_id") != set_id or set(manifest.get("configs", ())) != set(CONFIGS):
        raise ValueError("Import set manifest sai.")
    task_source, selected_rows, blind_rows, input_sha = load_source()
    fixed_pilot = set(pilot.pilot_ids(task_source))
    if (manifest["task11a_selected_sha256"] != input_sha
            or manifest["core55_sha256"] != sha((WORK / "evaluation/plan_core55.json").read_bytes())):
        raise ValueError("Import set không khớp nguồn hiện tại.")
    by_config = {}
    for name, (model_id, method) in CONFIGS.items():
        filename = f"{name}.csv"
        data = (folder / filename).read_bytes()
        if sha(data) != manifest["config_files_sha256"][filename]:
            raise ValueError(f"Checksum import sai: {filename}")
        rows = runtime.csv_dicts(data, runtime.OUTPUT_FIELDS, filename)
        if len(rows) != 300 or len({r["annotation_id"] for r in rows}) != 300:
            raise ValueError(f"{filename} không có 300 dòng duy nhất.")
        indexed = {row["annotation_id"]: row for row in rows}
        if set(indexed) != set(task_source.rows):
            raise ValueError(f"{filename} không khớp 300 ID.")
        for ident, row in indexed.items():
            _valid_prediction(row, ident, model_id, method, runtime.input_sha256(task_source.rows[ident]))
        if any(indexed[ident]["validation_status"] != "valid" for ident in fixed_pilot):
            raise ValueError(f"{name} có pilot lỗi.")
        by_config[name] = indexed
    return folder, manifest, task_source, selected_rows, blind_rows, by_config


def prepare_blind(set_id):
    """Freeze a shared blind 75 only after all four full prediction exports validate."""
    import_folder, import_manifest, task_source, selected_rows, blind_rows, by_config = _load_import_set(set_id)
    plan = core_plan()
    core = {row["annotation_id"]: row for row in plan["rows"]}
    if set(core) & set(pilot.pilot_ids(task_source)):
        raise ValueError("Core55 contains pilot ID.")
    actual_groups = Counter(selected_rows[ident]["sample_group"] for ident in core)
    if actual_groups != CORE_QUOTAS:
        raise ValueError("Core55 quota no longer matches source sampling.")
    eligible = set(task_source.rows) - set(pilot.pilot_ids(task_source)) - set(core)
    risk_ids, detail = select_risk20(eligible, selected_rows, by_config)
    if len(risk_ids) != RISK_COUNT or len(set(risk_ids)) != RISK_COUNT or set(risk_ids) & set(core):
        raise ValueError("Risk20 selection invalid.")
    selection = dict(core)
    selection.update({ident: {"stratum": selected_rows[ident]["sample_group"],
                              "selection": "risk_20"} for ident in risk_ids})
    if len(selection) != 75 or set(selection) & set(pilot.pilot_ids(task_source)):
        raise ValueError("Shared blind set must contain 75 non-pilot IDs.")
    ordered_ids = sorted(selection, key=lambda ident: (
        sha(f"{SEED}|11C_eval_display|{ident}".encode("utf-8")), ident))
    rows = []
    for ident in ordered_ids:
        row = blind_rows[ident].copy()
        if any(row[key] for key in storage.FIELDS):
            raise ValueError(f"Nguồn blind đã có quyết định tại {ident}.")
        rows.append(row)
    template = csv_bytes(rows, storage.BLIND)
    prediction_hash = sha(runtime.canonical_json({
        config: import_manifest["config_files_sha256"][f"{config}.csv"] for config in CONFIGS
    }).encode("utf-8"))
    session_id = sha(runtime.canonical_json({
        "prediction_set_id": set_id, "prediction_files_sha256": import_manifest["config_files_sha256"],
        "core55_sha256": sha((WORK / "evaluation/plan_core55.json").read_bytes()),
    }).encode("utf-8"))
    session = WORK / "evaluation" / "sessions" / session_id
    blind_dir = session / "blind"
    blind_manifest = {
        "annotator_id": "A", "guideline_version": storage.GUIDELINE,
        "rows": 75, "template_sha256": storage.sha(template),
        "guideline_sha256": storage.sha(task_source.guide),
    }
    private_plan = {
        "session_id": session_id, "prediction_set_id": set_id,
        "prediction_manifest_sha256": sha((import_folder / "import_manifest.json").read_bytes()),
        "prediction_files_sha256": import_manifest["config_files_sha256"],
        "predictions_sha256": prediction_hash,
        "core55_sha256": sha((WORK / "evaluation/plan_core55.json").read_bytes()),
        "selection": {ident: selection[ident] for ident in ordered_ids},
        "risk20_detail": {ident: detail[ident] for ident in risk_ids},
        "risk_weights": RISK_WEIGHTS,
        "risk_selection_rule": "After four complete outputs: rank eligible non-pilot/non-core IDs by "
            "predeclared weighted risk flags (model error 8, disagreement 5, Neutral 3, mixed 2, "
            "negation/irony 2 each, remaining flags 1), then seeded SHA256 tie-break.",
        "risk_ids": risk_ids,
        "pilot_ids_excluded": sorted(pilot.pilot_ids(task_source)),
        "created_at_utc": import_manifest["created_at_utc"],
    }
    atomic_new(blind_dir / "annotator_A.csv", template)
    atomic_new(blind_dir / storage.GUIDE_FILE, task_source.guide)
    atomic_new(blind_dir / "manifest.json", json_bytes(blind_manifest))
    atomic_new(session / "private" / "evaluation_plan.json", json_bytes(private_plan))
    return session_id, session


def open_blind(session_id):
    _check_set_id(session_id)
    session = WORK / "evaluation" / "sessions" / session_id
    folder = session / "blind"
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    data = (folder / "annotator_A.csv").read_bytes()
    if storage.sha(data) != manifest["template_sha256"]:
        raise ValueError("Checksum blind template sai.")
    rows = storage.read_csv(data)
    ids = [row["annotation_id"] for row in rows]
    if len(rows) != 75 or len(set(ids)) != 75 or any(any(row[key] for key in storage.FIELDS) for row in rows):
        raise ValueError("GUI packet phải có 75 ID duy nhất và mọi trường quyết định trống.")
    if storage.sha((folder / storage.GUIDE_FILE).read_bytes()) != manifest["guideline_sha256"]:
        raise ValueError("Checksum guideline blind sai.")
    pilot_data = storage.Pilot("A", tuple(rows), manifest["template_sha256"], folder / storage.GUIDE_FILE)
    store = storage.Store(session / "human", pilot_data)
    with storage.annotator_lock(store.lock):
        try:
            import tkinter as tk
            from importlib.util import module_from_spec, spec_from_file_location
            spec = spec_from_file_location("tool09_11c_blind_ui", TASK09 / "09_sentiment_annotation_ui.py")
            ui = module_from_spec(spec)
            spec.loader.exec_module(ui)
            root = tk.Tk()
        except Exception as error:
            raise OSError(f"Không mở được GUI Tool 09 cho blind evaluation: {error}") from error
        root.withdraw()
        try:
            store.load()
            ui.Workbench(root, store, title="Task 11C · Đánh giá blind 75")
            root.deiconify()
            root.mainloop()
        finally:
            try:
                root.destroy()
            except Exception:
                pass


def _load_human(session):
    folder = session / "blind"
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    template_data = (folder / "annotator_A.csv").read_bytes()
    if storage.sha(template_data) != manifest["template_sha256"]:
        raise ValueError("Blind template đã thay đổi.")
    pilot_data = storage.Pilot(
        "A", tuple(storage.read_csv(template_data)), manifest["template_sha256"],
        folder / storage.GUIDE_FILE)
    store = storage.Store(session / "human", pilot_data)
    if not store.path.exists():
        raise ValueError("Chưa có kết quả người gán nhãn.")
    with storage.annotator_lock(store.lock):
        state = store.checked_state(store.path.read_bytes())
        results_data = store.results.read_bytes()
        rows = storage.read_csv(results_data)
        progress = json.loads(store.progress.read_text(encoding="utf-8"))
        if (len(rows) != 75 or len(state["records"]) != 75 or state["drafts"]
                or progress["total"] != 75 or progress["completed"] != 75 or progress["pending"] != 0
                or progress["draft_count"] != 0 or progress["results_sha256"] != storage.sha(results_data)
                or progress["source_template_sha256"] != pilot_data.template_sha
                or progress["last_checkpoint_utc"] != state["updated_at"]):
            raise ValueError("Cần hoàn tất và lưu đủ 75 mục, không còn draft, trước khi analyze.")
        source = {row["annotation_id"]: row for row in pilot_data.rows}
        actual = {row["annotation_id"]: row for row in rows}
        if len(actual) != 75 or set(actual) != set(source):
            raise ValueError("Human results không ánh xạ đúng ID blind.")
        for ident, row in actual.items():
            if any(row[field] != source[ident][field] for field in storage.IMMUTABLE):
                raise ValueError(f"Human results đã đổi ID/text/blind metadata tại {ident}.")
            storage.validate_fields({key: row[key] for key in storage.FIELDS})
            if not row["annotation_status"]:
                raise ValueError(f"Chưa có nhãn hoàn tất tại {ident}.")
        return pilot_data, actual, storage.sha(results_data)


def _kappa(matrix, categories):
    n = sum(sum(row.values()) for row in matrix.values())
    if not n:
        return None
    left = {label: sum(matrix[label].values()) for label in categories}
    right = {label: sum(matrix[row][label] for row in categories) for label in categories}
    observed = sum(matrix[label][label] for label in categories) / n
    expected = sum(left[label] * right[label] for label in categories) / (n * n)
    return None if expected == 1 else (observed - expected) / (1 - expected)


def _five_outcome_score(pairs):
    categories = (*ALL_OUTCOMES, "no_prediction")
    matrix = {row: dict.fromkeys(categories, 0) for row in categories}
    for left, right in pairs:
        matrix[left][right] += 1
    matches = sum(matrix[label][label] for label in categories)
    n = len(pairs)
    return {
        "n": n, "agreement_count": matches,
        "percent_agreement": 100 * matches / n if n else None,
        "cohens_kappa": _kappa(matrix, categories), "matrix_human_rows_model_columns": matrix,
    }


def _class_metrics(human_rows, model_rows):
    matrix = {human: dict.fromkeys((*CLASS_LABELS, "Abstain"), 0) for human in CLASS_LABELS}
    human_labeled = [row for row in human_rows if row["sentiment_label"] in CLASS_LABELS]
    for human in human_labeled:
        ident = human["annotation_id"]
        prediction = model_rows[ident]
        target = prediction["predicted_sentiment"] if prediction["validation_status"] == "valid" else "Abstain"
        if target not in CLASS_LABELS:
            target = "Abstain"
        matrix[human["sentiment_label"]][target] += 1
    support = {label: sum(matrix[label].values()) for label in CLASS_LABELS}
    per_class = {}
    f1_values = []
    correct = sum(matrix[label][label] for label in CLASS_LABELS)
    for label in CLASS_LABELS:
        tp = matrix[label][label]
        predicted = sum(matrix[row][label] for row in CLASS_LABELS)
        precision = tp / predicted if predicted else 0.0
        recall = tp / support[label] if support[label] else 0.0
        f1 = (2 * precision * recall / (precision + recall)) if precision + recall else 0.0
        f1_values.append(f1)
        per_class[label] = {
            "support": support[label], "predicted": predicted,
            "precision": precision, "recall": recall, "f1": f1,
        }
    square_categories = (*CLASS_LABELS, "Abstain")
    square = {label: dict.fromkeys(square_categories, 0) for label in square_categories}
    for human in CLASS_LABELS:
        for predicted in (*CLASS_LABELS, "Abstain"):
            square[human][predicted] = matrix[human][predicted]
    return {
        "human_labeled_n": len(human_labeled),
        "coverage_polarity_within_human_labeled": (
            sum(sum(matrix[row][label] for row in CLASS_LABELS) for label in CLASS_LABELS)
            / len(human_labeled) if human_labeled else None),
        "accuracy_all_human_labeled_denominator": correct / len(human_labeled) if human_labeled else None,
        "macro_f1_three_classes_zero_division_0": sum(f1_values) / 3 if human_labeled else None,
        "cohens_kappa_with_abstain_category": _kappa(square, square_categories),
        "per_class": per_class,
        "confusion_matrix_human_rows_model_columns": matrix,
        "abstentions_including_uncertain_exclude_and_errors": sum(matrix[row]["Abstain"] for row in CLASS_LABELS),
    }


def _subset_metrics(ids, human, predictions_by_config):
    human_rows = [human[ident] for ident in ids]
    outcome_counts = Counter(
        row["sentiment_label"] or row["annotation_status"] for row in human_rows)
    output = {
        "n": len(ids), "human_outcome_counts": dict(outcome_counts),
        "models": {},
        "pairwise_model_agreement": {},
    }
    for config, predictions in predictions_by_config.items():
        valid = [predictions[ident] for ident in ids if predictions[ident]["validation_status"] == "valid"]
        full_pairs = [
            (human[ident]["sentiment_label"] or human[ident]["annotation_status"],
             predictions[ident]["predicted_sentiment"]
             if predictions[ident]["validation_status"] == "valid" else "no_prediction")
            for ident in ids
        ]
        seconds = [float(predictions[ident]["inference_seconds"]) for ident in ids
                   if predictions[ident]["validation_status"] == "valid"]
        model_metrics = _class_metrics(human_rows, predictions)
        model_metrics.update({
            "valid_schema_n": len(valid),
            "valid_schema_rate_all_subset": len(valid) / len(ids) if ids else None,
            "predicted_uncertain_n": sum(row["predicted_sentiment"] == "Uncertain" for row in valid),
            "predicted_exclude_n": sum(row["predicted_sentiment"] == "Exclude" for row in valid),
            "schema_error_n": sum(predictions[ident]["validation_status"] == "schema_error" for ident in ids),
            "inference_error_n": sum(predictions[ident]["validation_status"] == "inference_error" for ident in ids),
            "mean_inference_seconds_valid": sum(seconds) / len(seconds) if seconds else None,
            "five_outcome_plus_no_prediction": _five_outcome_score(full_pairs),
        })
        output["models"][config] = model_metrics
    configs = tuple(predictions_by_config)
    for index, left in enumerate(configs):
        for right in configs[index + 1:]:
            comparable = [ident for ident in ids
                          if predictions_by_config[left][ident]["validation_status"] == "valid"
                          and predictions_by_config[right][ident]["validation_status"] == "valid"]
            pairs = [(predictions_by_config[left][ident]["predicted_sentiment"],
                      predictions_by_config[right][ident]["predicted_sentiment"])
                     for ident in comparable]
            score = _five_outcome_score(pairs)
            output["pairwise_model_agreement"][f"{left}__{right}"] = score
    all_valid = [ident for ident in ids if all(
        predictions_by_config[name][ident]["validation_status"] == "valid" for name in configs)]
    output["four_way_unanimous_n"] = sum(
        len({predictions_by_config[name][ident]["predicted_sentiment"] for name in configs}) == 1
        for ident in all_valid)
    output["four_way_comparable_n"] = len(all_valid)
    return output


def analyze(session_id):
    _check_set_id(session_id)
    session = WORK / "evaluation" / "sessions" / session_id
    private_path = session / "private" / "evaluation_plan.json"
    private = json.loads(private_path.read_text(encoding="utf-8"))
    if private.get("session_id") != session_id:
        raise ValueError("Private plan không khớp session.")
    pilot_data, human, human_sha = _load_human(session)
    import_folder, import_manifest, task_source, selected_rows, _, predictions = _load_import_set(
        private["prediction_set_id"])
    if (private["prediction_manifest_sha256"] != sha((import_folder / "import_manifest.json").read_bytes())
            or private["prediction_files_sha256"] != import_manifest["config_files_sha256"]
            or private["predictions_sha256"] != sha(runtime.canonical_json({
                config: import_manifest["config_files_sha256"][f"{config}.csv"] for config in CONFIGS
            }).encode("utf-8"))):
        raise ValueError("Predictions không còn khớp lock trước gán blind.")
    plan = core_plan()
    expected_core = {row["annotation_id"] for row in plan["rows"]}
    actual_core = {ident for ident, item in private["selection"].items()
                   if item["selection"] != "risk_20"}
    actual_risk = {ident for ident, item in private["selection"].items()
                   if item["selection"] == "risk_20"}
    if (actual_core != expected_core or len(actual_risk) != RISK_COUNT
            or set(private.get("pilot_ids_excluded", ())) & set(private["selection"])):
        raise ValueError("Blind selection không khớp core55, risk20 hoặc loại trừ pilot.")
    ids = list(private["selection"])
    if len(ids) != 75 or set(ids) != set(human) or set(ids) != {
            row["annotation_id"] for row in pilot_data.rows}:
        raise ValueError("Tập human decision không khớp 75 ID đã freeze.")
    for ident, row in human.items():
        if row["annotation_status"] == "labeled" and row["sentiment_label"] not in CLASS_LABELS:
            raise ValueError(f"Nhân polarity không hợp lệ tại {ident}.")

    selection = private["selection"]
    subsets = {
        "all_75": ids,
        "core55": [ident for ident in ids if selection[ident]["selection"] != "risk_20"],
        "random_A_30": [ident for ident in ids if selection[ident]["selection"] == "core_random_A"],
        "core_B_15": [ident for ident in ids if selection[ident]["selection"] == "core_seeded_B"],
        "core_C_10": [ident for ident in ids if selection[ident]["selection"] == "core_seeded_C"],
        "risk_20": [ident for ident in ids if selection[ident]["selection"] == "risk_20"],
    }
    report = {
        "session_id": session_id, "prediction_set_id": private["prediction_set_id"],
        "annotator_id": "A", "guideline_version": storage.GUIDELINE,
        "human_results_sha256": human_sha,
        "prediction_files_sha256": private["prediction_files_sha256"],
        "interval_and_sampling_note": (
            "55 core rows are seeded independent of model predictions; risk20 is purposive and selected only "
            "after all four outputs. The combined 75 is not a probability sample."
        ),
        "subsets": {
            name: _subset_metrics(subset, human, predictions) for name, subset in subsets.items()
        },
    }
    case_rows = []
    for ident in ids:
        row = {
            "annotation_id": ident,
            "stratum": selection[ident]["stratum"],
            "selection": selection[ident]["selection"],
            "human_outcome": human[ident]["sentiment_label"] or human[ident]["annotation_status"],
            "human_mixed_sentiment": human[ident]["mixed_sentiment"],
        }
        for config in CONFIGS:
            item = predictions[config][ident]
            row[f"{config}_sentiment"] = item["predicted_sentiment"]
            row[f"{config}_validation_status"] = item["validation_status"]
            row[f"{config}_confidence"] = item["confidence"]
            row[f"{config}_mixed"] = item["mixed_sentiment"]
            row[f"{config}_inference_seconds"] = item["inference_seconds"]
        case_rows.append(row)
    result_fields = tuple(case_rows[0])
    report_dir = session / "analysis" / human_sha
    atomic_new(report_dir / "analysis.json", json_bytes(report))
    atomic_new(report_dir / "cases.csv", csv_bytes(case_rows, result_fields))
    atomic_new(report_dir / "analysis.md", markdown_report(report).encode("utf-8"))
    return report_dir, report


def markdown_report(report):
    lines = [
        "# Task 11C · Đánh giá bốn cấu hình LLM",
        "",
        f"Session: {report['session_id']}. Annotator: A. Human-result SHA256: {report['human_results_sha256']}.",
        "",
        "55 mẫu core được chọn trước, độc lập với dự đoán. Risk20 được chọn sau bốn đầu ra theo trọng số định trước. "
        "Vì vậy toàn bộ 75 là tập đánh giá có thành phần chọn có chủ đích, không phải Gold Test đại diện.",
        "",
        "Các chỉ số ba lớp lấy mẫu số là toàn bộ mục có nhãn human Positive/Neutral/Negative trong subset. "
        "Uncertain, Exclude, schema lỗi và inference lỗi được tính là Abstain cho confusion matrix/accuracy, "
        "đồng thời coverage và số lỗi được báo riêng. Macro-F1 dùng cả ba lớp; zero_division=0. Kappa ba lớp "
        "dùng thêm cột/nhóm Abstain. Bảng năm trạng thái giữ cả Uncertain/Exclude và no_prediction.",
        "",
    ]
    for subset_name, subset in report["subsets"].items():
        lines += [f"## {subset_name}", "", f"N={subset['n']}; human outcomes={subset['human_outcome_counts']}.", ""]
        lines += [
            "| Cấu hình | Accuracy | Macro-F1 | Kappa | Human-labeled N | Polarity coverage | Valid schema | Uncertain | Exclude | Schema errors | Inference errors | Mean sec |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
        for config, metrics in subset["models"].items():
            def fmt(value):
                return "NA" if value is None else f"{value:.4f}"
            lines.append(
                f"| {config} | {fmt(metrics['accuracy_all_human_labeled_denominator'])} "
                f"| {fmt(metrics['macro_f1_three_classes_zero_division_0'])} "
                f"| {fmt(metrics['cohens_kappa_with_abstain_category'])} "
                f"| {metrics['human_labeled_n']} | {fmt(metrics['coverage_polarity_within_human_labeled'])} "
                f"| {metrics['valid_schema_n']}/{subset['n']} | {metrics['predicted_uncertain_n']} "
                f"| {metrics['predicted_exclude_n']} | {metrics['schema_error_n']} "
                f"| {metrics['inference_error_n']} | {fmt(metrics['mean_inference_seconds_valid'])} |"
            )
        for config, metrics in subset["models"].items():
            lines += ["", f"### {config} · Precision, recall, F1 và confusion matrix", "",
                      "| Nhãn human | Support | Precision | Recall | F1 |", "|---|---:|---:|---:|---:|"]
            for label, values in metrics["per_class"].items():
                lines.append(f"| {label} | {values['support']} | {values['precision']:.4f} "
                             f"| {values['recall']:.4f} | {values['f1']:.4f} |")
            matrix = metrics["confusion_matrix_human_rows_model_columns"]
            columns = (*CLASS_LABELS, "Abstain")
            lines += ["", "| Human ↓ / model → | " + " | ".join(columns) + " |",
                      "|" + "---|" * (len(columns) + 1)]
            for label in CLASS_LABELS:
                lines.append(f"| {label} | " + " | ".join(str(matrix[label][key]) for key in columns) + " |")
            five = metrics["five_outcome_plus_no_prediction"]
            five_percent = "NA" if five["percent_agreement"] is None else f"{five['percent_agreement']:.2f}%"
            lines += ["", f"- Agreement trên 5 trạng thái + no_prediction: "
                      f"{five['agreement_count']}/{five['n']} "
                      f"({five_percent}); "
                      f"kappa {fmt(five['cohens_kappa'])}.", ""]
        lines += ["", "### Pairwise model agreement", "",
                  "| Cặp cấu hình | N cùng schema hợp lệ | Agreement | Cohen's kappa |",
                  "|---|---:|---:|---:|"]
        for name, score in subset["pairwise_model_agreement"].items():
            agree = score["percent_agreement"]
            kappa = score["cohens_kappa"]
            lines.append(f"| {name} | {score['n']} | "
                         f"{'NA' if agree is None else f'{agree:.2f}%'} | "
                         f"{'NA' if kappa is None else f'{kappa:.4f}'} |")
        lines += ["", f"Bốn cấu hình cùng hợp lệ: {subset['four_way_comparable_n']}; "
                  f"đồng thuận tuyệt đối: {subset['four_way_unanimous_n']}.", ""]
    lines += [
        "## Giới hạn",
        "",
        "Chỉ một Annotator A gán nhãn; kết quả so sánh với nhãn một người và tập 75 không đại diện. "
        "Risk20 được tuyển theo đầu ra nên không dùng để ước lượng hiệu năng quần thể. Mẫu A random riêng "
        "cũng chỉ gồm 30 mẫu. Kết quả này không chứng minh chất lượng Gold tuyệt đối và không phải test cuối "
        "cho bốn mô hình ML nghiên cứu. Không loại bỏ dòng lỗi hoặc các trạng thái Uncertain/Exclude.",
        "",
    ]
    return "\n".join(lines)

