"""Local Colab inference, validation, immutable run identity, and checkpoints.

This module makes no network/API requests. Model downloads are performed by the
notebook through Hugging Face Transformers; generation runs in the Colab VM.
"""

from collections import Counter
import csv
import hashlib
import importlib.metadata
import io
import json
import os
from pathlib import Path
import re
import tempfile
from datetime import datetime, timezone


TEXT_FIELDS = ("raw_comment", "clean_comment_basic", "clean_comment_teencode")
INPUT_FIELDS = ("annotation_id", *TEXT_FIELDS)
OUTCOMES = ("Positive", "Neutral", "Negative", "Uncertain", "Exclude")
CONFIDENCE = ("high", "medium", "low")
METHODS = ("zero_shot", "few_shot")
OUTPUT_FIELDS = (
    "annotation_id", "model_id", "model_revision", "annotation_method",
    "predicted_sentiment", "confidence", "mixed_sentiment", "reason",
    "needs_human_review", "raw_response", "prompt_sha256", "input_sha256",
    "inference_seconds", "timestamp", "validation_status", "error_message",
    "attempt_number", "run_id",
)
PACKAGE_FILES = (
    "pilot_6.csv", "samples_300.csv", "few_shot_examples.json",
    "guideline_v1.1.md", "prompt_zero_shot.txt", "prompt_few_shot.txt",
    "output_schema.json", "privacy_scan.json", "colab_runtime.py",
)
RUN_CONFIG_VERSION = "11C-run-v1"


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def canonical_json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def canonical_text_input(row):
    return {key: row[key] for key in TEXT_FIELDS}


def input_sha256(row):
    return sha256(canonical_json(canonical_text_input(row)).encode("utf-8"))


def csv_dicts(data, expected_fields, name):
    reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
    if tuple(reader.fieldnames or ()) != tuple(expected_fields):
        raise ValueError(f"{name} có header không đúng schema.")
    rows = list(reader)
    if any(None in row or None in row.values() for row in rows):
        raise ValueError(f"{name} có dòng thừa hoặc thiếu cột.")
    return rows


def _unique_ids(rows, expected, name):
    ids = [row["annotation_id"] for row in rows]
    if (len(rows) != expected or len(set(ids)) != expected
            or any(not re.fullmatch(r"ann_[a-f0-9]{24}", ident) for ident in ids)):
        raise ValueError(f"{name} cần đúng {expected} annotation ID hợp lệ và duy nhất.")
    return ids


def load_package(package_dir):
    """Check package hashes and ensure no sampling or label fields enter model input."""
    package_dir = Path(package_dir)
    manifest_path = package_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("package_version") != "11C.1" or manifest.get("guideline_version") != "1.1":
        raise ValueError("Phiên bản gói hoặc guideline không được hỗ trợ.")
    expected_files = set(PACKAGE_FILES)
    if set(manifest.get("file_sha256", {})) != expected_files:
        raise ValueError("Manifest thiếu hoặc có thừa tài nguyên gói.")
    files = {}
    for name in PACKAGE_FILES:
        data = (package_dir / name).read_bytes()
        if sha256(data) != manifest["file_sha256"][name]:
            raise ValueError(f"SHA256 không khớp: {name}")
        files[name] = data

    samples = csv_dicts(files["samples_300.csv"], INPUT_FIELDS, "samples_300.csv")
    ids = _unique_ids(samples, 300, "samples_300.csv")
    pilot = csv_dicts(files["pilot_6.csv"], INPUT_FIELDS, "pilot_6.csv")
    pilot_ids = _unique_ids(pilot, 6, "pilot_6.csv")
    if (pilot_ids != manifest.get("pilot_ids")
            or any(ident not in set(ids) for ident in pilot_ids)
            or any(next(row for row in samples if row["annotation_id"] == ident) != pilot_row
                   for ident, pilot_row in zip(pilot_ids, pilot))):
        raise ValueError("Sáu mẫu pilot không khớp manifest hoặc bộ 300.")
    schema = json.loads(files["output_schema.json"])
    if (schema.get("type") != "object" or schema.get("additionalProperties") is not False
            or set(schema.get("required", ())) != {
                "predicted_sentiment", "confidence", "mixed_sentiment", "reason", "needs_human_review"}):
        raise ValueError("Schema đầu ra trong gói sai cấu trúc.")
    examples = json.loads(files["few_shot_examples.json"])
    if len(examples) != 6 or Counter(x.get("sentiment") for x in examples) != {
            "Positive": 2, "Neutral": 2, "Negative": 2}:
        raise ValueError("Few-shot cần đúng hai ví dụ cho từng polarity.")
    for example in examples:
        if (set(example) != {*TEXT_FIELDS, "sentiment", "mixed_sentiment"}
                or example["sentiment"] not in ("Positive", "Neutral", "Negative")
                or type(example["mixed_sentiment"]) is not bool
                or any(not isinstance(example[key], str) for key in TEXT_FIELDS)):
            raise ValueError("Ví dụ Few-shot sai schema.")
    if any(key in row for row in samples + pilot for key in (
            "rating", "weak_label", "sentiment_weak_label", "sample_group", "selection_reason",
            "ranking_score", "duplicate_group_id", "final_sentiment_label", "sentiment_label")):
        raise ValueError("Gói model input có trường metadata hoặc nhãn bị cấm.")
    return {
        "directory": package_dir, "manifest": manifest, "samples": samples, "pilot": pilot,
        "pilot_ids": tuple(pilot_ids), "examples": examples, "schema": schema, "files": files,
        "prompts": {
            "zero_shot": files["prompt_zero_shot.txt"].decode("utf-8-sig"),
            "few_shot": files["prompt_few_shot.txt"].decode("utf-8-sig"),
        },
        "sample_by_id": {row["annotation_id"]: row for row in samples},
    }


def validate_prediction(value):
    """Strict schema validation; invalid output is recorded, never repaired."""
    expected = {"predicted_sentiment", "confidence", "mixed_sentiment", "reason", "needs_human_review"}
    if not isinstance(value, dict) or set(value) != expected:
        raise ValueError("JSON phải có đúng năm trường bắt buộc.")
    if value["predicted_sentiment"] not in OUTCOMES:
        raise ValueError("predicted_sentiment không thuộc enum cho phép.")
    if value["confidence"] not in CONFIDENCE:
        raise ValueError("confidence phải là high, medium hoặc low.")
    if type(value["mixed_sentiment"]) is not bool or type(value["needs_human_review"]) is not bool:
        raise ValueError("Hai trường cờ phải có kiểu boolean.")
    if not isinstance(value["reason"], str) or not value["reason"].strip() or len(value["reason"]) > 1500:
        raise ValueError("reason phải là chuỗi có nội dung và không quá 1500 ký tự.")
    return value


def strict_json(text):
    def object_pairs(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("JSON có khóa trùng.")
            result[key] = value
        return result
    return json.loads(text, object_pairs_hook=object_pairs)


def _comment_payload(row):
    # Deliberately excludes annotation_id and every sampling, rating, or label field.
    return {"comment": canonical_text_input(row)}


def build_messages(row, method, prompt_text, examples):
    if method not in METHODS:
        raise ValueError("Phương pháp annotation không hợp lệ.")
    messages = []
    if method == "few_shot":
        for example in examples:
            user = prompt_text if not messages else "Ví dụ gold tiếp theo. Chỉ quan sát văn bản và nhãn polarity đã xác nhận."
            user += "\n\nDữ liệu ví dụ (JSON):\n" + canonical_json({
                "comment": {key: example[key] for key in TEXT_FIELDS}
            })
            messages.append({"role": "user", "content": user})
            messages.append({"role": "assistant", "content": canonical_json({
                "gold_sentiment": example["sentiment"],
                "gold_mixed_sentiment": example["mixed_sentiment"],
            })})
        final_user = "Phân loại bình luận mới. Không dùng annotation ID vì không được cung cấp.\n"
    else:
        final_user = prompt_text + "\n\n"
    final_user += "Dữ liệu bình luận (JSON):\n" + canonical_json(_comment_payload(row))
    messages.append({"role": "user", "content": final_user})
    return messages


def messages_sha256(messages):
    return sha256(canonical_json(messages).encode("utf-8"))


def _input_ids(encoded):
    return encoded["input_ids"] if isinstance(encoded, dict) else encoded.input_ids


def _context_limit(model, tokenizer_or_processor):
    config = getattr(model, "config", None)
    if config is not None and hasattr(config, "get_text_config"):
        config = config.get_text_config()
    value = getattr(config, "max_position_embeddings", None)
    if isinstance(value, int) and value > 0:
        return value
    tokenizer = getattr(tokenizer_or_processor, "tokenizer", tokenizer_or_processor)
    value = getattr(tokenizer, "model_max_length", None)
    if isinstance(value, int) and 0 < value < 10**7:
        return value
    raise ValueError("Không xác định được giới hạn context; không suy đoán hoặc cắt văn bản.")


def generate_raw(model, tokenizer_or_processor, model_kind, messages, max_new_tokens=256):
    """Generate one untruncated response using the model's own official chat template."""
    import torch

    if model_kind == "qwen":
        tokenizer = tokenizer_or_processor
        rendered = tokenizer.apply_chat_template(
            messages, tokenize=False, add_generation_prompt=True, enable_thinking=False)
        inputs = tokenizer(rendered, add_special_tokens=False, return_tensors="pt")
        decoder = tokenizer
    elif model_kind == "gemma":
        processor = tokenizer_or_processor
        inputs = processor.apply_chat_template(
            messages, add_generation_prompt=True, tokenize=True, return_dict=True, return_tensors="pt")
        decoder = processor
    else:
        raise ValueError("model_kind phải là qwen hoặc gemma.")

    input_length = int(_input_ids(inputs).shape[-1])
    if input_length + max_new_tokens > _context_limit(model, tokenizer_or_processor):
        raise ValueError(
            f"Đầu vào {input_length} tokens + {max_new_tokens} output vượt giới hạn context; "
            "không tự cắt nội dung."
        )
    inputs = inputs.to(model.device)
    with torch.inference_mode():
        generated = model.generate(**inputs, do_sample=False, max_new_tokens=max_new_tokens)
    suffix = generated[0][input_length:]
    return decoder.decode(suffix, skip_special_tokens=True, clean_up_tokenization_spaces=False)


def _write_atomic(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp",
                                         delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        if temporary.read_bytes() != data:
            raise OSError("Xác minh tệp checkpoint tạm thất bại.")
        os.replace(temporary, path)
        if path.read_bytes() != data:
            raise OSError("Xác minh checkpoint sau khi ghi thất bại.")
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _csv_bytes(rows):
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, OUTPUT_FIELDS, extrasaction="raise")
    writer.writeheader()
    normalized = []
    for row in rows:
        item = dict(row)
        for field in ("mixed_sentiment", "needs_human_review"):
            if type(item.get(field)) is bool:
                item[field] = str(item[field]).lower()
        normalized.append(item)
    writer.writerows(normalized)
    return output.getvalue().encode("utf-8-sig")


def _versions():
    names = ("torch", "transformers", "accelerate", "bitsandbytes", "safetensors", "jsonschema")
    result = {}
    for name in names:
        try:
            result[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            result[name] = "not_installed"
    return result


def _validate_attempt(row, expected_ids):
    if not isinstance(row, dict) or row.get("annotation_id") not in expected_ids:
        raise ValueError("Checkpoint có annotation ID ngoài pilot.")
    if row.get("validation_status") not in ("valid", "schema_error", "inference_error"):
        raise ValueError("Checkpoint có trạng thái validation lạ.")
    if type(row.get("attempt_number")) is not int or row["attempt_number"] < 1:
        raise ValueError("Checkpoint có số attempt sai.")
    if row["validation_status"] == "valid":
        prediction = {key: row[key] for key in (
            "predicted_sentiment", "confidence", "mixed_sentiment", "reason", "needs_human_review")}
        validate_prediction(prediction)


def _load_attempts(path, expected_ids):
    if not path.exists():
        return []
    data = path.read_bytes()
    if data and not data.endswith(b"\n"):
        raise ValueError("Checkpoint kết thúc giữa dòng; giữ nguyên file và kiểm tra bản sao lưu.")
    rows = []
    for line in data.splitlines():
        value = strict_json(line.decode("utf-8"))
        _validate_attempt(value, expected_ids)
        rows.append(value)
    return rows


def _append_attempt(path, prior_bytes, record):
    line = (canonical_json(record) + "\n").encode("utf-8")
    _write_atomic(path, prior_bytes + line)
    return prior_bytes + line


def _latest_by_id(attempts):
    latest = {}
    for record in attempts:
        latest[record["annotation_id"]] = record
    return latest


def _run_record(row, raw, metadata, method, prompt_hash, attempt_number, inference_seconds, error=None):
    valid = None
    status = "inference_error" if error else "schema_error"
    message = str(error)[:1000] if error else ""
    if error is None:
        try:
            valid = validate_prediction(strict_json(raw))
            status = "valid"
        except (ValueError, TypeError, json.JSONDecodeError) as exc:
            message = f"{type(exc).__name__}: {exc}"[:1000]
    empty = dict.fromkeys((
        "predicted_sentiment", "confidence", "mixed_sentiment", "reason", "needs_human_review"), "")
    return {
        "annotation_id": row["annotation_id"], "model_id": metadata["model_id"],
        "model_revision": metadata["model_revision"], "annotation_method": method,
        **(valid if valid is not None else empty), "raw_response": raw,
        "prompt_sha256": prompt_hash, "input_sha256": input_sha256(row),
        "inference_seconds": round(float(inference_seconds), 6),
        "timestamp": datetime.now(timezone.utc).isoformat(), "validation_status": status,
        "error_message": message, "attempt_number": attempt_number, "run_id": metadata["run_id"],
    }


def _summary(rows, scope, total):
    valid = [row for row in rows if row["validation_status"] == "valid"]
    counts = dict.fromkeys(OUTCOMES, 0)
    counts.update(Counter(row["predicted_sentiment"] for row in valid))
    return {
        "scope": scope, "rows_in_export": len(rows), "intended_rows": total,
        "valid_predictions": len(valid), "schema_errors": sum(r["validation_status"] == "schema_error" for r in rows),
        "inference_errors": sum(r["validation_status"] == "inference_error" for r in rows),
        "needs_human_review": sum(r["needs_human_review"] is True for r in valid),
        "outcome_counts": counts,
        "mean_inference_seconds_valid": (
            sum(r["inference_seconds"] for r in valid) / len(valid) if valid else None),
    }


def _run_metadata(package, *, model_id, model_revision, model_kind, method, gpu_name,
                  compute_dtype, max_new_tokens):
    if not re.fullmatch(r"[a-f0-9]{40}", str(model_revision)):
        raise ValueError("model_revision phải là commit SHA cố định từ snapshot đã tải.")
    metadata = {
        "run_config_version": RUN_CONFIG_VERSION, "model_id": model_id,
        "model_revision": model_revision, "model_kind": model_kind, "method": method,
        "prompt_file_sha256": sha256(package["files"][
            "prompt_zero_shot.txt" if method == "zero_shot" else "prompt_few_shot.txt"]),
        "guideline_sha256": package["manifest"]["file_sha256"]["guideline_v1.1.md"],
        "examples_sha256": package["manifest"]["file_sha256"]["few_shot_examples.json"] if method == "few_shot" else None,
        "input_file_sha256": package["manifest"]["file_sha256"]["samples_300.csv"],
        "schema_sha256": package["manifest"]["file_sha256"]["output_schema.json"],
        "gpu_name": gpu_name, "compute_dtype": compute_dtype,
        "quantization": {"load_in_4bit": True, "quant_type": "nf4", "double_quant": True},
        "decoding": {"do_sample": False, "max_new_tokens": max_new_tokens, "batch_size": 1},
        "chat_template": ({"enable_thinking": False} if model_kind == "qwen"
                          else {"processor_apply_chat_template": True}),
        "package_versions": _versions(),
    }
    metadata["run_id"] = sha256(canonical_json(metadata).encode("utf-8"))[:20]
    return metadata


def assert_pilot_ready(package, *, model_id, model_revision, model_kind, method,
                       output_root, gpu_name, compute_dtype, max_new_tokens=256):
    """Validate a locked six-row pilot before any method can begin its 300-row stage."""
    metadata = _run_metadata(
        package, model_id=model_id, model_revision=model_revision, model_kind=model_kind,
        method=method, gpu_name=gpu_name, compute_dtype=compute_dtype,
        max_new_tokens=max_new_tokens)
    folder = Path(output_root) / re.sub(r"[^A-Za-z0-9._-]", "_", model_id) / method / metadata["run_id"]
    manifest_path = folder / "run_manifest.json"
    csv_path = folder / "pilot_6_checkpoint.csv"
    lock_path = folder / "pilot_6_locked.json"
    if not all(path.is_file() for path in (manifest_path, csv_path, lock_path)):
        raise ValueError(f"Chưa có pilot 6 đã khóa cho {model_id} / {method}.")
    expected_manifest = (json.dumps(metadata, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    if manifest_path.read_bytes() != expected_manifest:
        raise ValueError("Run manifest của pilot không khớp cấu hình hiện tại.")
    rows = csv_dicts(csv_path.read_bytes(), OUTPUT_FIELDS, "pilot_6_checkpoint.csv")
    if [row["annotation_id"] for row in rows] != list(package["pilot_ids"]):
        raise ValueError("Pilot CSV không khớp sáu ID theo thứ tự cố định.")
    lock = json.loads(lock_path.read_text(encoding="utf-8"))
    if (lock.get("run_id") != metadata["run_id"]
            or lock.get("pilot_ids") != list(package["pilot_ids"])
            or lock.get("prediction_sha256") != sha256(csv_path.read_bytes())):
        raise ValueError("Pilot lock/checksum không khớp.")
    for row in rows:
        if (row["validation_status"] != "valid" or row["model_id"] != model_id
                or row["model_revision"] != model_revision or row["annotation_method"] != method
                or row["run_id"] != metadata["run_id"]
                or row["input_sha256"] != input_sha256(package["sample_by_id"][row["annotation_id"]])):
            raise ValueError(f"Pilot chưa có đủ dự đoán hợp lệ cho {row['annotation_id']}.")
        prediction = validate_prediction(strict_json(row["raw_response"]))
        saved = {
            "predicted_sentiment": row["predicted_sentiment"], "confidence": row["confidence"],
            "mixed_sentiment": row["mixed_sentiment"] == "true",
            "reason": row["reason"], "needs_human_review": row["needs_human_review"] == "true",
        }
        if prediction != saved:
            raise ValueError(f"Pilot CSV không khớp raw response tại {row['annotation_id']}.")
    return {"run_id": metadata["run_id"], "method": method, "valid_pilot_rows": len(rows)}


def run_method(package, *, model, tokenizer_or_processor, model_kind, model_id, model_revision,
               method, output_root, gpu_name, compute_dtype, max_new_tokens=256,
               full=False, approve_300=False, retry_failed=False):
    """Pilot-first, resumable inference in one immutable model/method configuration."""
    if method not in METHODS:
        raise ValueError("annotation_method không hợp lệ.")
    if full and not approve_300:
        raise ValueError("Cần chủ động đặt approve_300=True trước khi chạy đủ 300.")
    expected_pilot = set(package["pilot_ids"])
    try:
        import torch
        if not torch.cuda.is_available():
            raise ValueError("Cần GPU CUDA hoạt động trước khi nạp model.")
        actual_gpu = torch.cuda.get_device_name(0)
    except ImportError as error:
        raise ValueError("Thiếu PyTorch; cài dependencies trong notebook trước.") from error
    if gpu_name != actual_gpu:
        raise ValueError("Tên GPU khai báo không khớp thiết bị thực tế.")

    prompt_text = package["prompts"][method]
    examples = package["examples"]
    sample_by_id = package["sample_by_id"]
    metadata = _run_metadata(
        package, model_id=model_id, model_revision=model_revision, model_kind=model_kind,
        method=method, gpu_name=gpu_name, compute_dtype=compute_dtype,
        max_new_tokens=max_new_tokens)
    folder = Path(output_root) / re.sub(r"[^A-Za-z0-9._-]", "_", model_id) / method / metadata["run_id"]
    folder.mkdir(parents=True, exist_ok=True)
    manifest_path = folder / "run_manifest.json"
    manifest_data = (json.dumps(metadata, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    if manifest_path.exists() and manifest_path.read_bytes() != manifest_data:
        raise ValueError("Thư mục run đã có manifest khác; dừng để tránh ghi đè kết quả.")
    if not manifest_path.exists():
        _write_atomic(manifest_path, manifest_data)

    checkpoint = folder / "attempts.jsonl"
    attempts = _load_attempts(checkpoint, set(sample_by_id))
    latest = _latest_by_id(attempts)
    if full and not expected_pilot <= {
            ident for ident, row in latest.items() if row["validation_status"] == "valid"}:
        raise ValueError("Cần 6 dự đoán pilot hợp lệ của cùng model, method và run trước khi bật 300.")
    if full:
        lock_path = folder / "pilot_6_locked.json"
        if not lock_path.is_file():
            raise ValueError("Cần khóa CSV pilot hợp lệ trước khi bật 300.")
        pilot_rows = [latest[ident] for ident in package["pilot_ids"]]
        pilot_csv = _csv_bytes(pilot_rows)
        locked = json.loads(lock_path.read_text(encoding="utf-8"))
        if (locked.get("run_id") != metadata["run_id"]
                or locked.get("pilot_ids") != list(package["pilot_ids"])
                or locked.get("prediction_sha256") != sha256(pilot_csv)):
            raise ValueError("Pilot lock/checksum không khớp; dừng để giữ nguyên kết quả đã khóa.")
    if not full and attempts and any(record["run_id"] != metadata["run_id"] for record in attempts):
        raise ValueError("Checkpoint thuộc cấu hình khác.")

    target = list(package["samples"]) if full else list(package["pilot"])
    prior_bytes = checkpoint.read_bytes() if checkpoint.exists() else b""
    for row in target:
        ident = row["annotation_id"]
        prior = latest.get(ident)
        if prior and (prior["validation_status"] == "valid" or not retry_failed):
            continue
        attempt_no = 1 + sum(item["annotation_id"] == ident for item in attempts)
        messages = build_messages(row, method, prompt_text, examples)
        prompt_hash = messages_sha256(messages)
        import time
        start = time.perf_counter()
        raw, error = "", None
        try:
            raw = generate_raw(model, tokenizer_or_processor, model_kind, messages, max_new_tokens)
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
        elapsed = time.perf_counter() - start
        record = _run_record(row, raw, metadata, method, prompt_hash, attempt_no, elapsed, error)
        prior_bytes = _append_attempt(checkpoint, prior_bytes, record)
        attempts.append(record)
        latest[ident] = record
        current = [latest[item["annotation_id"]] for item in target if item["annotation_id"] in latest]
        summary = _summary(current, "300" if full else "pilot_6", len(target))
        export_name = "predictions_300_checkpoint.csv" if full else "pilot_6_checkpoint.csv"
        _write_atomic(folder / export_name, _csv_bytes(current))
        summary_data = (json.dumps(summary, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        _write_atomic(folder / ("report_300_checkpoint.json" if full else "pilot_report.json"), summary_data)

    current = [latest[item["annotation_id"]] for item in target if item["annotation_id"] in latest]
    summary = _summary(current, "300" if full else "pilot_6", len(target))
    export_name = "predictions_300_checkpoint.csv" if full else "pilot_6_checkpoint.csv"
    _write_atomic(folder / export_name, _csv_bytes(current))
    summary_path = folder / ("report_300_checkpoint.json" if full else "pilot_report.json")
    _write_atomic(summary_path, (json.dumps(summary, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    if not full and len(current) == 6 and summary["valid_predictions"] == 6:
        lock = folder / "pilot_6_locked.json"
        lock_value = {
            "run_id": metadata["run_id"], "prediction_sha256": sha256((folder / export_name).read_bytes()),
            "pilot_ids": list(package["pilot_ids"]), "locked_at_utc": datetime.now(timezone.utc).isoformat(),
        }
        if lock.exists():
            old = json.loads(lock.read_text(encoding="utf-8"))
            if (old.get("run_id") != metadata["run_id"]
                    or old.get("pilot_ids") != list(package["pilot_ids"])
                    or old.get("prediction_sha256") != lock_value["prediction_sha256"]):
                raise ValueError("Pilot lock khác run hiện tại.")
        else:
            lock_data = (json.dumps(lock_value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
            _write_atomic(lock, lock_data)
    print_summary = dict(summary, run_id=metadata["run_id"], output_directory=str(folder))
    return print_summary

