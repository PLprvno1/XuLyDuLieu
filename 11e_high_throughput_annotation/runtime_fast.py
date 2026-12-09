"""Shared inference for Windows and Colab. No model is loaded on import."""
from collections import Counter
from datetime import datetime, timezone
import csv
import importlib.metadata
import io
import json
from pathlib import Path
import platform
import re
import subprocess
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "colab_package"))
import colab_runtime_optimized as previous

legacy = previous.legacy
blob, digest, atomic = previous.blob, previous.digest, legacy._write_atomic
LABELS = dict(P="Positive", N="Negative", U="Neutral", X="Uncertain", E="Exclude")
CONFIDENCE = dict(H="high", M="medium", L="low")
MODEL_IDS = dict(qwen="Qwen/Qwen3-8B", gemma="google/gemma-3-12b-it")
FIELDS = (*legacy.OUTPUT_FIELDS, "output_mode", "input_tokens", "output_tokens",
          "token_limit_hit", "candidate_scores", "candidate_token_ids", "batch_size_actual")
PREDICTION_FIELDS = ("predicted_sentiment", "confidence", "mixed_sentiment", "reason", "needs_human_review")
OOM_RETRY = "CUDA OOM; retry smaller batch"
MODE_RULES = {
    "compact": 'Trả đúng JSON {"s":"P","c":"H","m":0,"r":0}. '
               's: P Positive, N Negative, U Neutral, X Uncertain, E Exclude. '
               'c: H high, M medium, L low. m: mixed, r: cần người xem; hai cờ là số nguyên 0 hoặc 1. '
               'Không thêm khóa, Markdown hoặc giải thích.',
    "label": "Chỉ trả chính xác một mã, không giải thích: P Positive, N Negative, U Neutral, X Uncertain, E Exclude.",
}
MODE_RULES["logits"] = MODE_RULES["label"]


def verify_package(root=ROOT):
    root = Path(root)
    manifest = json.loads((root / "manifest.json").read_bytes())
    for name, expected in manifest["files"].items():
        if legacy.sha256((root / name).read_bytes()) != expected:
            raise ValueError(f"Package checksum mismatch: {name}")
    package = legacy.load_package(root / "colab_package")
    dev = legacy.csv_dicts((root / "benchmark_dev.csv").read_bytes(), legacy.INPUT_FIELDS, "development")
    ids = set(legacy._unique_ids(dev, 36, "development"))
    plan = json.loads((root / "benchmark_plan.json").read_bytes())
    if (ids & package["sample_by_id"].keys() or len(set(plan["screen_ids"])) != 8
            or len(set(plan["smoke_ids"])) != 3 or not set(plan["smoke_ids"]) <= set(plan["screen_ids"]) <= ids):
        raise ValueError("Invalid development split")
    return package, dev, plan


def deduplicate_variants(row):
    texts, same_as = {}, {}
    for key in legacy.TEXT_FIELDS:
        original = next((name for name, value in texts.items() if value == row[key]), None)
        if original is None:
            texts[key] = row[key]
        else:
            same_as[key] = original
    return dict(text=texts, identical_to=same_as)


def make_messages(package, row, method, prompt, mode, root):
    if prompt == "compact" and mode == "full":
        return previous.messages_for(package, row, method, prompt, root)
    if prompt == "original":
        guide = package["prompts"][method]
    else:
        file = {"compact": "prompt_compact_v1.txt", "ultra": "prompt_ultra_compact.txt"}[prompt]
        guide = (root / file).read_text(encoding="utf-8")
    if mode != "full":
        rule = MODE_RULES[mode]
        guide = rule + "\nYêu cầu định dạng trên áp dụng cho câu trả lời cuối và ưu tiên hơn các ví dụ hoặc định dạng cũ.\n\n" + guide
    messages = legacy.build_messages(row, method, guide, package["examples"])
    if prompt == "ultra":
        final = legacy.canonical_json({"comment": deduplicate_variants(row)})
        messages[-1]["content"] = messages[-1]["content"].rsplit("Dữ liệu bình luận (JSON):\n", 1)[0] + "Dữ liệu bình luận (JSON):\n" + final
    if mode != "full" and method == "few_shot":
        messages[-1]["content"] += "\n" + rule
    return messages


def parse_output(raw, mode):
    if mode == "full":
        return legacy.validate_prediction(legacy.strict_json(raw))
    result = dict.fromkeys(PREDICTION_FIELDS)
    if mode in ("label", "logits"):
        if raw.strip() not in LABELS:
            raise ValueError("Unknown label code")
        return result | {"predicted_sentiment": LABELS[raw.strip()]}
    if mode != "compact":
        raise ValueError("Unknown output mode")
    obj = legacy.strict_json(raw)
    if (not isinstance(obj, dict) or obj.keys() != {"s", "c", "m", "r"}
            or obj["s"] not in LABELS or obj["c"] not in CONFIDENCE
            or any(type(obj[key]) is not int or obj[key] not in (0, 1) for key in ("m", "r"))):
        raise ValueError("Invalid compact JSON")
    return result | dict(predicted_sentiment=LABELS[obj["s"]], confidence=CONFIDENCE[obj["c"]],
                         mixed_sentiment=bool(obj["m"]), needs_human_review=bool(obj["r"]))


def candidate_tokens(prefix, rendered, tokenize):
    """Verify that each canonical continuation is an exact suffix in template context."""
    result = {}
    for code in LABELS:
        combined = tokenize(rendered + code)
        if combined[:len(prefix)] != prefix or len(combined) <= len(prefix):
            raise ValueError(f"Unstable token boundary for candidate {code}")
        result[code] = combined[len(prefix):]
    if len({tuple(ids) for ids in result.values()}) != len(LABELS):
        raise ValueError("Candidate token paths are ambiguous")
    return result


class Engine(previous.Engine):
    def prepare(self, messages, mode):
        if mode == "full":
            return self.encode(messages), {}
        if self.info["kind"] == "qwen":
            rendered = self.processor.apply_chat_template(
                messages, tokenize=False, add_generation_prompt=True, enable_thinking=False)
            encoded = dict(self.processor(rendered, add_special_tokens=False, return_tensors="pt",
                                          truncation=False))
        else:
            structured = [{"role": m["role"], "content": [{"type": "text", "text": m["content"]}]}
                          for m in messages]
            rendered = self.processor.apply_chat_template(structured, tokenize=False, add_generation_prompt=True)
            encoded = self.encode(messages)
        tokenizer = getattr(self.processor, "tokenizer", self.processor)
        def tokenize(text):
            return tokenizer(text, add_special_tokens=False, truncation=False)["input_ids"]
        prefix = encoded["input_ids"][0].tolist()
        if mode == "logits":
            info = {"candidate_token_ids": candidate_tokens(prefix, rendered, tokenize)}
        elif mode == "label":
            try:
                info = {"candidate_token_ids": candidate_tokens(prefix, rendered, tokenize)}
            except ValueError:
                info = {"candidate_token_ids": None}
        else:
            control = tokenize(rendered + '{"s":"P","c":"H","m":0,"r":0}')
            clean_prefix = control[:len(prefix)] == prefix
            info = {"compact_example_tokens": len(control) - len(prefix) if clean_prefix else None}
        return encoded, info

    def forward(self, encodings, keep):
        torch = self.torch
        inputs, _ = previous.left_pad(torch, encodings, self.pad)
        inputs = {key: val.to(self.model.device) for key, val in inputs.items()}
        mask = inputs["attention_mask"]
        # Match the pinned generation helper's mask-derived, zero-based positions.
        positions = mask.long().cumsum(-1) - 1
        positions.masked_fill_(mask == 0, 1)
        with torch.inference_mode():
            return self.model(**inputs, position_ids=positions, use_cache=False,
                              logits_to_keep=keep, return_dict=True).logits.float()

    def score(self, encodings, token_paths):
        torch = self.torch
        codes = tuple(LABELS)
        if all(len(paths[c]) == 1 for paths in token_paths for c in codes):
            logits = self.forward(encodings, 1)[:, -1, :]
            indexes = torch.tensor([[paths[c][0] for c in codes] for paths in token_paths], device=logits.device)
            values = logits.gather(-1, indexes)
        else:
            columns = []
            for code in codes:
                targets = [paths[code] for paths in token_paths]
                inputs = []
                for encoded, target in zip(encodings, targets, strict=True):
                    extra = target[:-1]
                    inputs.append({key: torch.cat((val, val.new_tensor([
                        extra if key == "input_ids" else [int(key == "attention_mask")] * len(extra)])), dim=-1)
                                   for key, val in encoded.items()})
                keep = max(map(len, targets))
                logits = self.forward(inputs, keep).log_softmax(-1)
                scores = []
                for index, target in enumerate(targets):
                    logits_row = logits[index, -len(target):]
                    ids = torch.tensor(target, device=logits.device).unsqueeze(-1)
                    scores.append(logits_row.gather(-1, ids).sum())
                columns.append(torch.stack(scores))
                del logits
            values = torch.stack(columns, dim=-1)
        normalized = values.softmax(-1).tolist()
        if any(not all(0 <= score <= 1 for score in row) for row in normalized):
            raise ValueError("Nonfinite candidate scores")
        return [dict(zip(codes, row, strict=True)) for row in normalized]

    def infer(self, prepared, config):
        encodings = [item[0] for item in prepared]
        before = perf_counter()
        mode = config["mode"]
        if mode == "logits":
            scores = self.score(encodings, [item[1]["candidate_token_ids"] for item in prepared])
            return [(max(s, key=s.get), 0, s) for s in scores], {"generation_seconds": perf_counter() - before}
        if config["diagnostic"]:
            raw, lengths, timings = super().generate(encodings, config["limit"], measure=True)
            return list(zip(raw, lengths, [None] * len(raw), strict=True)), timings
        inputs, width = previous.left_pad(self.torch, encodings, self.pad)
        inputs = {key: val.to(self.model.device) for key, val in inputs.items()}
        with self.torch.inference_mode():
            tokens = self.model.generate(**inputs, do_sample=False, use_cache=True,
                                         max_new_tokens=config["limit"], pad_token_id=self.pad)
        raw, lengths = previous.decode_suffixes(tokens, width, self.model.generation_config.eos_token_id,
                                               self.processor)
        return list(zip(raw, lengths, [None] * len(raw), strict=True)), {"generation_seconds": perf_counter() - before}


def load_engine(kind, revision, *, rights=False, privacy=False, gemma_terms=False, allow_download=False,
                token=None, cache_dir=None, dtype="fp16", backend="auto"):
    if not (rights and privacy):
        raise ValueError("Confirm data rights and privacy review first")
    if kind == "gemma" and not gemma_terms:
        raise ValueError("Accept Gemma terms first")
    if not re.fullmatch(r"[a-f0-9]{40}", revision):
        raise ValueError("Use a fixed model commit SHA")
    import torch
    from huggingface_hub import snapshot_download
    from transformers import (AutoModelForCausalLM, AutoProcessor, AutoTokenizer,
                              BitsAndBytesConfig, Gemma3ForConditionalGeneration)

    if not torch.cuda.is_available():
        raise RuntimeError("CUDA GPU is required")
    import transformers
    if transformers.__version__ != "4.56.2":
        raise RuntimeError("Install pinned Transformers 4.56.2 and restart the runtime")
    torch.manual_seed(20261123)
    started = perf_counter()
    snapshot = snapshot_download(MODEL_IDS[kind], revision=revision, token=token, cache_dir=cache_dir,
                                 local_files_only=not allow_download,
                                 allow_patterns=["*.json", "*.jinja", "*.safetensors", "*.model", "*.txt"])
    snapshot_seconds = perf_counter() - started
    started = perf_counter()
    compute = previous.choose_dtype(torch, dtype)
    processor_cls, model_cls = ((AutoTokenizer, AutoModelForCausalLM) if kind == "qwen"
                                else (AutoProcessor, Gemma3ForConditionalGeneration))
    processor = processor_cls.from_pretrained(snapshot, local_files_only=True, trust_remote_code=False)
    options = {} if backend == "auto" else dict(attn_implementation=backend)
    model = model_cls.from_pretrained(
        snapshot, local_files_only=True, trust_remote_code=False, device_map="auto", torch_dtype=compute,
        quantization_config=BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4",
                                                bnb_4bit_use_double_quant=True, bnb_4bit_compute_dtype=compute),
        **options).eval()
    torch.cuda.synchronize()
    device_map = {key: str(value) for key, value in model.hf_device_map.items()}
    try:
        driver = subprocess.run(["nvidia-smi", "--query-gpu=driver_version", "--format=csv,noheader"],
                                check=True, capture_output=True, text=True, timeout=5)
        driver_versions = sorted(set(driver.stdout.split()))
    except (OSError, subprocess.SubprocessError):
        driver_versions = None
    info = dict(model_id=MODEL_IDS[kind], kind=kind, model_revision=revision, dtype_profile=dtype,
                compute_dtype=str(compute), model_dtype=str(model.dtype), bnb_dtype=str(compute),
                gpu=torch.cuda.get_device_name(), capability=list(torch.cuda.get_device_capability()),
                total_vram=torch.cuda.get_device_properties(0).total_memory, cuda=torch.version.cuda,
                platform=platform.platform(), python=platform.python_version(), driver_versions=driver_versions,
                versions=legacy._versions() | {name: importlib.metadata.version(name)
                    for name in ("tokenizers", "huggingface_hub", "torchvision")},
                quantization="NF4 4-bit double quantization", backend_requested=backend,
                backend=getattr(model.config, "_attn_implementation", None), device_map=device_map,
                offload={k: v for k, v in device_map.items() if v in ("cpu", "disk")})
    return Engine(torch, model, processor, info), dict(snapshot_seconds=snapshot_seconds,
                                                       load_seconds=perf_counter() - started)


class Journal(previous.Journal):
    def _accept(self, records):
        for record in records:
            ident = record["annotation_id"]
            status = record["validation_status"]
            if (ident not in self.rows or record["run_id"] != self.metadata["run_id"]
                    or record["output_mode"] != self.metadata["config"]["mode"]
                    or record["attempt_number"] != self.counts[ident] + 1
                    or record["input_sha256"] != legacy.input_sha256(self.rows[ident])
                    or self.latest.get(ident, {}).get("validation_status") == "valid"
                    or status not in ("valid", "schema_error", "inference_error")):
                raise ValueError("Invalid checkpoint identity, attempt order or duplicate success")
            if status == "valid":
                expected = parse_output(record["raw_response"], record["output_mode"])
                if any(record[key] != value for key, value in expected.items()):
                    raise ValueError("Stored prediction differs from raw output")
            self.counts[ident] += 1
            self.latest[ident] = record
            self.records.append(record)

    def export(self, report):
        buffer = io.StringIO(newline="")
        writer = csv.DictWriter(buffer, fieldnames=FIELDS)
        writer.writeheader()
        for record in self.ordered():
            writer.writerow({key: legacy.canonical_json(value) if value is None or isinstance(value, (dict, bool))
                             else value for key, value in record.items()})
        csv_bytes = buffer.getvalue().encode("utf-8-sig")
        atomic(self.folder / "predictions.csv", csv_bytes)
        atomic(self.folder / "report.json", blob(report))
        atomic(self.folder / "export_cursor.json",
               blob(dict(checkpoint=self.tip, prediction_sha256=legacy.sha256(csv_bytes))))


def configuration(*, mode="logits", prompt="ultra", method="zero_shot", batch=4, limit=None,
                  token_budget=8192, diagnostic=False):
    limits = {"full": (256,), "compact": (32, 64), "label": (8,), "logits": (0,)}
    if (mode not in limits or prompt not in ("original", "compact", "ultra")
            or method not in legacy.METHODS or batch not in (1, 2, 4, 8, 16)
            or type(token_budget) is not int or token_budget < 1):
        raise ValueError("Invalid inference configuration")
    limit = limits[mode][-1] if limit is None else limit
    if limit not in limits[mode] or (diagnostic and mode == "logits"):
        raise ValueError("Invalid output limit or diagnostic mode")
    return dict(mode=mode, prompt=prompt, method=method, batch=batch, limit=limit,
                token_budget=token_budget, diagnostic=diagnostic)


def initial_batch(engine):
    free, _ = engine.torch.cuda.mem_get_info()
    return 8 if free >= 5 * 1024**3 else 4 if free >= 2 * 1024**3 else 1


def run_metadata(engine, rows, config, scope, tag, root):
    metadata = dict(task="11E", schema="11E-prediction-v1", environment=engine.info, config=config,
                    scope=scope, tag=tag, pad_token_id=engine.pad, do_sample=False, seed=20261123,
                    cache=dict(generation=True, candidate_scoring=False, cross_review=False),
                    batching=dict(length_sort_window=32, left_padding=True, split_oom=True),
                    mapping=LABELS, confidence_codes=CONFIDENCE,
                    manifest_sha256=legacy.sha256((root / "manifest.json").read_bytes()),
                    input_sha256=digest([(r["annotation_id"], legacy.input_sha256(r)) for r in rows]))
    return metadata | {"run_id": digest(metadata)[:24]}


def _record(row, meta, journal, prepared, response=None, error=None, elapsed=0, batch=0):
    encoded, details, prompt_hash = prepared
    raw, tokens, scores = response or ("", 0, None)
    prediction = dict.fromkeys(PREDICTION_FIELDS)
    status = "inference_error" if error else "valid"
    if not error:
        try:
            prediction = parse_output(raw, meta["config"]["mode"])
        except (TypeError, ValueError):
            status, error = "schema_error", "Output does not match the selected schema"
    limit = meta["config"]["limit"]
    return dict(annotation_id=row["annotation_id"], model_id=meta["environment"]["model_id"],
                model_revision=meta["environment"]["model_revision"], annotation_method=meta["config"]["method"],
                **prediction, raw_response=raw, prompt_sha256=prompt_hash,
                input_sha256=legacy.input_sha256(row), inference_seconds=elapsed,
                timestamp=datetime.now(timezone.utc).isoformat(), validation_status=status, error_message=error or "",
                attempt_number=journal.counts[row["annotation_id"]] + 1, run_id=meta["run_id"],
                output_mode=meta["config"]["mode"], input_tokens=encoded["input_ids"].shape[-1] if encoded else 0,
                output_tokens=tokens, token_limit_hit=bool(limit and tokens >= limit),
                candidate_scores=scores, candidate_token_ids=details.get("candidate_token_ids"), batch_size_actual=batch)


def execute(engine, package, rows, config, output, *, scope, tag, root=ROOT, deadline=None,
            max_rows=None, approve_annotate=False, retry_failed=False, progress=True,
            expected_run=None, warmup=False, stop_file=None):
    root = Path(root)
    if configuration(**config) != config:
        raise ValueError("Use a normalized configuration")
    if scope == "annotation" and (not approve_annotate or rows != package["samples"]):
        raise ValueError("Annotation requires approval and the exact frozen 300")
    if config["diagnostic"] and (scope != "diagnostic" or len(rows) > 4):
        raise ValueError("Forward profiling is limited to four diagnostic reviews")
    if not rows or len({row["annotation_id"] for row in rows}) != len(rows):
        raise ValueError("Expected nonempty rows with unique IDs")
    if max_rows is not None and max_rows < 1:
        raise ValueError("Row budget must be positive")
    meta = run_metadata(engine, rows, config, scope, tag, root)
    if expected_run is not None and meta["run_id"] != expected_run:
        raise ValueError("Current environment or configuration differs from the saved run")
    folder = Path(output) / scope / meta["run_id"]
    with previous.run_lock(folder):
        if progress:
            print(f"{engine.info['model_id']} | {scope} | {config['mode']} | {folder}", flush=True)
        return _run(engine, package, rows, config, meta, folder, root, deadline,
                    max_rows, retry_failed, progress, warmup, stop_file)


def _run(engine, package, rows, config, meta, folder, root, deadline, max_rows, retry_failed, progress, warmup,
         stop_file):
    setup_started = perf_counter()
    journal = Journal(folder, meta, rows)
    def done(record):
        return record and record["error_message"] != OOM_RETRY and (
            record["validation_status"] == "valid" or not retry_failed)
    pending = [row for row in rows if not done(journal.latest.get(row["annotation_id"]))][:max_rows]
    batch = config["batch"]
    timings = Counter()
    completed = set()
    observed_tokenizations = Counter()
    last_update = last_export = 0
    timings["checkpoint_setup_seconds"] = perf_counter() - setup_started

    def prepare(row):
        messages = make_messages(package, row, config["method"], config["prompt"], config["mode"], root)
        try:
            encoded, details = engine.prepare(messages, config["mode"])
            return (encoded, details, legacy.messages_sha256(messages)), None
        except (TypeError, ValueError, RuntimeError) as exc:
            return (None, {}, legacy.messages_sha256(messages)), f"Input preparation failed ({type(exc).__name__})"

    def expired():
        return ((deadline is not None and perf_counter() >= deadline) or (folder / "STOP").exists()
                or (stop_file is not None and Path(stop_file).exists()))

    warmup_seconds = 0
    warmup_failed = False
    if warmup and pending and not expired():
        before = perf_counter()
        packet, error = prepare(pending[0])
        if not error and packet[0]["input_ids"].shape[-1] + reserved_tokens(packet[1], config) <= engine.context():
            try:
                engine.infer([packet], config)
            except Exception as exc:
                if engine.oom(exc):
                    exc.__traceback__ = None
                    engine.recover_oom()
                warmup_failed = True
        else:
            warmup_failed = True
        warmup_seconds = perf_counter() - before
    engine.torch.cuda.reset_peak_memory_stats()
    started = perf_counter()
    def report():
        records = journal.ordered()
        valid = [r for r in records if r["validation_status"] == "valid"]
        elapsed = perf_counter() - started + timings["checkpoint_setup_seconds"]
        return dict(run_id=meta["run_id"], total=len(rows), exported=len(records),
                    processed=sum(r["error_message"] != OOM_RETRY for r in records),
                    session_processed=len(completed), valid=len(valid),
                    schema_errors=sum(r["validation_status"] == "schema_error" for r in records),
                    inference_errors=sum(r["validation_status"] == "inference_error" for r in records),
                    outcome_counts=dict(Counter(r["predicted_sentiment"] for r in valid)),
                    wall_seconds=elapsed, seconds_per_review=elapsed / len(completed) if completed else None,
                    throughput=len(completed) / elapsed if completed and elapsed else None,
                    input_tokens=sum(r["input_tokens"] for r in records), output_tokens=sum(r["output_tokens"] for r in records),
                    token_limit_hits=sum(r["token_limit_hit"] for r in records),
                    actual_batch_max=max((r["batch_size_actual"] for r in records), default=0),
                    peak_vram_bytes=engine.torch.cuda.max_memory_allocated(),
                    peak_reserved_bytes=engine.torch.cuda.max_memory_reserved(),
                    timing=dict(timings), warmup_seconds=warmup_seconds, warmup_failed=warmup_failed,
                    tokenizer_observations=dict(observed_tokenizations), last_checkpoint=journal.tip)

    def commit(records):
        start = perf_counter()
        journal.commit(records)
        timings["checkpoint_seconds"] += perf_counter() - start

    for start in range(0, len(pending), 32):
        queue = []
        for row in pending[start:start + 32]:
            if expired():
                break
            before = perf_counter()
            packet, error = prepare(row)
            timings["tokenization_seconds"] += perf_counter() - before
            encoded, details, _ = packet
            extra = reserved_tokens(details, config)
            length = encoded["input_ids"].shape[-1] if encoded else 0
            if not error and length + extra > engine.context():
                error = "Input exceeds model context without truncation"
            if error:
                commit([_record(row, meta, journal, packet, error=error)])
                completed.add(row["annotation_id"])
            else:
                if "candidate_token_ids" in details:
                    paths = details["candidate_token_ids"]
                    key = str([len(ids) for ids in paths.values()]) if paths else "unstable_boundary"
                    observed_tokenizations[key] += 1
                if "compact_example_tokens" in details:
                    observed_tokenizations[f"compact_example:{details['compact_example_tokens']}"] += 1
                queue.append((length + extra, row, packet))
        queue.sort(key=lambda item: item[0])
        while queue and not expired():
            count = min(batch, len(queue))
            while count > 1 and queue[count - 1][0] * count > config["token_budget"]:
                count -= 1
            group = queue[:count]
            before = perf_counter()
            error = None
            try:
                results, metrics = engine.infer([item[2] for item in group], config)
                if len(results) != count:
                    raise ValueError("Batch mapping mismatch")
            except Exception as exc:
                oom = engine.oom(exc)
                error = OOM_RETRY if oom and count > 1 else (
                    "CUDA OOM at batch 1" if oom else f"Inference failed ({type(exc).__name__})")
                if oom:
                    exc.__traceback__ = None
                    engine.recover_oom()
                    timings["oom_batches"] += 1
                results, metrics = [None] * count, {}
            elapsed = perf_counter() - before
            timings.update(metrics)
            timings["inference_wall_seconds"] += elapsed
            before = perf_counter()
            records = [_record(row, meta, journal, packet, result, error, elapsed / count, count)
                       for (_, row, packet), result in zip(group, results, strict=True)]
            timings["validation_seconds"] += perf_counter() - before
            commit(records)
            if error == OOM_RETRY:
                batch = max(1, count // 2)
                if meta["scope"].startswith("benchmark"):
                    # Screening rejects this configuration without spending the rest of its budget.
                    queue.clear()
                    break
                continue
            del queue[:count]
            completed.update(record["annotation_id"] for record in records)
            if len(completed) - last_export >= 32:
                before = perf_counter()
                journal.export(report())
                timings["checkpoint_seconds"] += perf_counter() - before
                last_export = len(completed)
            if progress and perf_counter() - last_update >= 5:
                summary = report()
                speed = summary["throughput"] or 0
                eta = (len(pending) - len(completed)) / speed if speed else 0
                print(f"{summary['processed']}/{len(rows)} | batch {count} | {speed:.2f} review/s | "
                      f"{summary['seconds_per_review'] or 0:.2f} s/review | {summary['wall_seconds']:.0f}s | ETA {eta:.0f}s | "
                      f"tokens {summary['input_tokens']}/{summary['output_tokens']} | "
                      f"peak {summary['peak_vram_bytes'] // 2**20} MiB | "
                      f"errors {summary['schema_errors'] + summary['inference_errors']} | {journal.tip[:6]}", flush=True)
                last_update = perf_counter()
        if expired() or (meta["scope"].startswith("benchmark") and timings["oom_batches"]):
            break
    before = perf_counter()
    journal.export(report())
    timings["checkpoint_seconds"] += perf_counter() - before
    final = report() | {"measurement_finalized": True}
    atomic(folder / "report.json", blob(final))
    return folder, final, journal.ordered()


def reserved_tokens(details, config):
    paths = details.get("candidate_token_ids")
    if config["mode"] == "logits" and paths:
        return max(map(len, paths.values()))
    return config["limit"]
