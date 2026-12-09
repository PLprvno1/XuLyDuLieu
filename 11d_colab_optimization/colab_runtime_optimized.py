"""Batched local inference and independent Task 11D runs."""
from collections import Counter
from contextlib import contextmanager, nullcontext
from datetime import datetime, timezone
import gc
import json
from pathlib import Path
import re
from time import perf_counter

import colab_runtime as legacy


def blob(value):
    return (legacy.canonical_json(value) + "\n").encode()


def digest(value):
    return legacy.sha256(blob(value))


def verify_package(root):
    root = Path(root)
    data = json.loads((root / "manifest.json").read_bytes())
    for name, expected in data["files"].items():
        if legacy.sha256((root / name).read_bytes()) != expected:
            raise ValueError(f"Checksum mismatch: {name}")
    package = legacy.load_package(root / "colab_package")
    dev = legacy.csv_dicts((root / "benchmark_dev.csv").read_bytes(), legacy.INPUT_FIELDS, "development")
    ids = legacy._unique_ids(dev, 36, "development")
    if set(ids) & set(package["sample_by_id"]):
        raise ValueError("Development and 300 overlap")
    return package, dev, json.loads((root / "benchmark_config.json").read_bytes())


def choose_dtype(torch, profile):
    if profile == "baseline":
        return torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16
    if profile == "fp16":
        return torch.float16
    if profile != "native":
        raise ValueError("Unknown dtype profile")
    try:
        supported = torch.cuda.is_bf16_supported(including_emulation=False)
    except TypeError:
        supported = torch.cuda.get_device_capability()[0] >= 8
    return torch.bfloat16 if supported else torch.float16


def load_model(model_id, revision, kind, profile, token, cache_dir=None, backend="auto"):
    import torch
    from huggingface_hub import snapshot_download
    from transformers import (AutoModelForCausalLM, AutoProcessor, AutoTokenizer,
                              BitsAndBytesConfig, Gemma3ForConditionalGeneration)

    if not re.fullmatch(r"[a-f0-9]{40}", revision):
        raise ValueError("Use the 40-character model commit from the Task 11C run manifest")
    if not torch.cuda.is_available():
        raise RuntimeError("CUDA GPU required")
    dtype = choose_dtype(torch, profile)
    start = perf_counter()
    snapshot = snapshot_download(model_id, revision=revision, token=token, cache_dir=cache_dir,
                                 allow_patterns=["*.json", "*.jinja", "*.safetensors", "*.model", "*.txt"])
    download_seconds = perf_counter() - start
    start = perf_counter()
    model_cls, processor_cls = ((AutoModelForCausalLM, AutoTokenizer) if kind == "qwen"
                                else (Gemma3ForConditionalGeneration, AutoProcessor))
    processor = processor_cls.from_pretrained(snapshot, trust_remote_code=False)
    options = {} if backend == "auto" else {"attn_implementation": backend}
    torch.cuda.reset_peak_memory_stats()
    model = model_cls.from_pretrained(
        snapshot, device_map="auto", torch_dtype=dtype, trust_remote_code=False,
        quantization_config=BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4",
                                                bnb_4bit_use_double_quant=True, bnb_4bit_compute_dtype=dtype),
        **options).eval()
    torch.cuda.synchronize()
    device_map = {name: str(place) for name, place in model.hf_device_map.items()}
    info = dict(model_id=model_id, model_revision=revision, kind=kind, profile=profile,
                gpu=torch.cuda.get_device_name(), capability=list(torch.cuda.get_device_capability()),
                total_vram_bytes=torch.cuda.get_device_properties(0).total_memory,
                allocated_after_load_bytes=torch.cuda.memory_allocated(),
                reserved_after_load_bytes=torch.cuda.memory_reserved(),
                peak_load_bytes=torch.cuda.max_memory_allocated(), compute_dtype=str(dtype),
                model_dtype=str(model.dtype), bnb_compute_dtype=str(dtype),
                quantization="NF4 4-bit double quantization", device_map=device_map,
                offload={name: place for name, place in device_map.items() if place in ("cpu", "disk")},
                backend_requested=backend, backend_resolved=getattr(model.config, "_attn_implementation", None),
                versions=legacy._versions(), cuda_version=torch.version.cuda)
    return Engine(torch, model, processor, info), {
        "snapshot_seconds": download_seconds, "model_load_seconds": perf_counter() - start}


def messages_for(package, row, method, prompt, root):
    if prompt == "original":
        return legacy.build_messages(row, method, package["prompts"][method], package["examples"])
    compact = (Path(root) / "prompt_compact_v1.txt").read_text(encoding="utf-8")
    messages = legacy.build_messages(row, method, compact, package["examples"])
    if method == "few_shot":
        messages[0]["content"] = "Đọc sáu ví dụ Gold sau theo hướng dẫn.\n" + messages[0]["content"]
        messages[-1]["content"] += "\nÁp dụng schema năm trường đã nêu. Chỉ trả JSON cho bình luận mới."
    return messages


class Engine:
    def __init__(self, torch, model, processor, info):
        self.torch, self.model, self.processor, self.info = torch, model, processor, info
        tokenizer = getattr(processor, "tokenizer", processor)
        self.pad = tokenizer.pad_token_id
        if self.pad is None:
            self.pad = tokenizer.eos_token_id
        if not isinstance(self.pad, int):
            raise ValueError("No scalar padding token")

    def encode(self, messages):
        if self.info["kind"] == "qwen":
            rendered = self.processor.apply_chat_template(
                messages, tokenize=False, add_generation_prompt=True, enable_thinking=False)
            return dict(self.processor(rendered, add_special_tokens=False, return_tensors="pt",
                                       truncation=False))
        return dict(self.processor.apply_chat_template(
            [{"role": message["role"], "content": [{"type": "text", "text": message["content"]}]}
             for message in messages],
            tokenize=True, return_tensors="pt", return_dict=True, add_generation_prompt=True,
            truncation=False))

    def context(self):
        return legacy._context_limit(self.model, self.processor)

    def generate(self, encodings, limit, use_cache=True, measure=False):
        torch = self.torch
        started = perf_counter()
        inputs, width = left_pad(torch, encodings, self.pad)
        inputs = {key: val.to(self.model.device) for key, val in inputs.items()}
        forwards = []
        hooks = []
        if measure:
            def begin(_module, _args):
                event = torch.cuda.Event(enable_timing=True)
                event.record()
                forwards.append([event, None])

            def end(_module, _args, _output):
                event = torch.cuda.Event(enable_timing=True)
                event.record()
                forwards[-1][1] = event

            hooks = [self.model.register_forward_pre_hook(begin), self.model.register_forward_hook(end)]
        try:
            torch.cuda.synchronize()
            gpu_start = perf_counter()
            with torch.inference_mode():
                tokens = self.model.generate(**inputs, do_sample=False, max_new_tokens=limit,
                                             use_cache=use_cache, pad_token_id=self.pad)
            torch.cuda.synchronize()
            gpu_seconds = perf_counter() - gpu_start
            if tokens.shape[0] != len(encodings):
                raise ValueError("Generation returned a different number of sequences")
            raw, lengths = decode_suffixes(tokens, width, self.model.generation_config.eos_token_id,
                                           self.processor)
            forward_seconds = [a.elapsed_time(b) / 1000 for a, b in forwards]
        finally:
            for hook in hooks:
                hook.remove()
        return raw, lengths, dict(gpu_seconds=gpu_seconds, generate_wall=perf_counter() - started,
                                  prefill_forward_seconds=sum(forward_seconds[:1]),
                                  decode_forward_seconds=sum(forward_seconds[1:]),
                                  padded_input_tokens=width * len(encodings))

    def recover_oom(self):
        gc.collect()
        self.torch.cuda.empty_cache()

    def oom(self, exc):
        return isinstance(exc, self.torch.cuda.OutOfMemoryError)


def left_pad(torch, encodings, pad):
    keys = set(encodings[0]) | {"attention_mask"}
    if keys - {"input_ids", "attention_mask", "token_type_ids"}:
        raise ValueError("Unexpected tensors in text-only processor output")
    width = max(item["input_ids"].shape[-1] for item in encodings)
    output = {}
    for key in sorted(keys):
        parts = []
        for item in encodings:
            length = item["input_ids"].shape[-1]
            value = item.get(key)
            if value is None and key == "attention_mask":
                value = torch.ones_like(item["input_ids"])
            if value is None or tuple(value.shape) != (1, length):
                raise ValueError("Inconsistent batch input")
            prefix = value.new_full((1, width - length), pad if key == "input_ids" else 0)
            parts.append(torch.cat((prefix, value), dim=-1))
        output[key] = torch.cat(parts, dim=0)
    return output, width


def decode_suffixes(tokens, width, eos, processor):
    end_ids = {eos} if isinstance(eos, int) else set(eos or ())
    raw, lengths = [], []
    for suffix in tokens[:, width:].tolist():
        length = next((i + 1 for i, token in enumerate(suffix) if token in end_ids), len(suffix))
        lengths.append(length)
        raw.append(processor.decode(suffix[:length], skip_special_tokens=True,
                                    clean_up_tokenization_spaces=False))
    return raw, lengths


class Journal:
    def __init__(self, folder, metadata, rows):
        self.folder = Path(folder)
        metadata = json.loads(blob(metadata))
        self.metadata = metadata
        self.rows = {row["annotation_id"]: row for row in rows}
        self.records, self.latest, self.counts = [], {}, Counter()
        self.tip, self.sequence = "", 0
        self.folder.mkdir(parents=True, exist_ok=True)
        manifest = self.folder / "run_manifest.json"
        if manifest.exists() and manifest.read_bytes() != blob(metadata):
            raise ValueError("Run manifest differs from current configuration")
        if not manifest.exists():
            if any(self.folder.glob("*.chunk")):
                raise ValueError("Checkpoints exist without a run manifest")
            legacy._write_atomic(manifest, blob(metadata))
        for path in sorted(self.folder.glob("*.chunk")):
            payload = path.read_bytes()
            self.sequence += 1
            expected = f"{self.sequence:06d}-{legacy.sha256(payload)}.chunk"
            if path.name != expected:
                raise ValueError("Checkpoint missing or invalid checksum")
            chunk = json.loads(payload)
            if chunk["previous"] != self.tip:
                raise ValueError("Checkpoint chain broken")
            self._accept(chunk["records"])
            self.tip = path.name
        for cursor in [self.folder / "export_cursor.json", self.folder / "committed_tip.json"]:
            if not cursor.exists():
                continue
            exported_tip = json.loads(cursor.read_bytes())["checkpoint"]
            if exported_tip and not (self.folder / exported_tip).is_file():
                raise ValueError("Checkpoint referenced by last export is missing")

    def _accept(self, records):
        for rec in records:
            ident = rec["annotation_id"]
            if (ident not in self.rows or rec["run_id"] != self.metadata["run_id"]
                    or rec["attempt_number"] != self.counts[ident] + 1
                    or rec["input_sha256"] != legacy.input_sha256(self.rows[ident])
                    or self.latest.get(ident, {}).get("validation_status") == "valid"):
                raise ValueError("Invalid attempt identity, duplicate success or attempt order")
            legacy._validate_attempt(rec, self.rows)
            self.counts[ident] += 1
            self.latest[ident] = rec
            self.records.append(rec)

    def commit(self, records):
        self._accept(records)
        payload = blob(dict(previous=self.tip, records=records))
        self.sequence += 1
        name = f"{self.sequence:06d}-{legacy.sha256(payload)}.chunk"
        legacy._write_atomic(self.folder / name, payload)
        self.tip = name
        legacy._write_atomic(self.folder / "committed_tip.json", blob(dict(checkpoint=self.tip)))

    def ordered(self):
        return [self.latest[ident] for ident in self.rows if ident in self.latest]

    def export(self, report):
        csv = legacy._csv_bytes(self.ordered())
        legacy._write_atomic(self.folder / "predictions.csv", csv)
        legacy._write_atomic(self.folder / "report.json", blob(report))
        legacy._write_atomic(self.folder / "export_cursor.json",
                             blob(dict(checkpoint=self.tip, prediction_sha256=legacy.sha256(csv))))


@contextmanager
def run_lock(folder):
    import os

    folder.mkdir(parents=True, exist_ok=True)
    with (folder / "writer.lock").open("a+b") as handle:
        if os.name == "nt":
            import msvcrt
            if handle.seek(0, os.SEEK_END) == 0:
                handle.write(b"\0")
                handle.flush()
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def percentile(values, fraction):
    values = sorted(values)
    if not values:
        return None
    index = (len(values) - 1) * fraction
    low, high = int(index), min(int(index) + 1, len(values) - 1)
    return values[low] + (values[high] - values[low]) * (index - low)


def compare(baseline, candidate):
    first = {row["annotation_id"]: row for row in baseline}
    second = {row["annotation_id"]: row for row in candidate}
    if first.keys() != second.keys() or len(first) != len(baseline) or len(second) != len(candidate):
        raise ValueError("Comparison requires identical unique ID sets")
    fields = ("predicted_sentiment", "mixed_sentiment", "validation_status")
    disagreements, paired = [], []
    for ident in first:
        a, b = first[ident], second[ident]
        both = a["validation_status"] == b["validation_status"] == "valid"
        if both:
            paired.append((a, b))
        if any(a[key] != b[key] for key in fields):
            disagreements.append(dict(annotation_id=ident, baseline={k: a[k] for k in fields},
                                      candidate={k: b[k] for k in fields}))
    def agreement(pairs, key):
        return sum(a[key] == b[key] for a, b in pairs) / len(pairs) if pairs else None
    polarity = [pair for pair in paired if all(row["predicted_sentiment"] in legacy.OUTCOMES[:3] for row in pair)]
    statuses = [pair for pair in paired if any(row["predicted_sentiment"] in ("Uncertain", "Exclude") for row in pair)]
    overall = agreement(paired, "predicted_sentiment")
    return dict(n=len(first), paired_valid=len(paired), polarity_n=len(polarity),
                polarity_agreement=agreement(polarity, "predicted_sentiment"),
                label_change_rate=1 - overall if overall is not None else None,
                mixed_agreement=agreement(paired, "mixed_sentiment"),
                uncertain_exclude_n=len(statuses),
                uncertain_exclude_agreement=agreement(statuses, "predicted_sentiment"),
                baseline_validity=sum(r["validation_status"] == "valid" for r in baseline) / len(first),
                candidate_validity=sum(r["validation_status"] == "valid" for r in candidate) / len(first),
                disagreements=disagreements)


def execute(engine, package, rows, root, output_root, method, *, scope, batch_size=1,
            prompt="original", limit=256, profile_io="chunk", max_rows=None, export_every=32,
            retry_failed=False, approved=False, tag="default", progress=True, use_cache=True,
            stop_file=None):
    if method not in legacy.METHODS or prompt not in ("original", "compact"):
        raise ValueError("Invalid method or prompt")
    if scope not in ("pilot", "benchmark", "full") or batch_size not in (1, 2, 4, 8, 16):
        raise ValueError("Invalid scope or batch size")
    if limit not in (96, 128, 256) or export_every < 1 or (max_rows is not None and max_rows < 1):
        raise ValueError("Invalid output limit, checkpoint interval or session budget")
    if scope == "full" and not approved:
        raise ValueError("Explicit approval required for the 300 reviews")
    if scope == "full" and list(rows) != package["samples"]:
        raise ValueError("Full run requires the exact frozen 300 in original order")
    if profile_io not in ("chunk", "legacy") or (profile_io == "legacy" and (batch_size != 1 or scope != "benchmark")):
        raise ValueError("Legacy I/O is available only for batch-1 benchmarks")
    source_hash = (Path(root) / "prompt_compact_v1.txt").read_bytes() if prompt == "compact" else package["prompts"][method].encode()
    stable_hardware = {k: v for k, v in engine.info.items() if k not in (
        "allocated_after_load_bytes", "reserved_after_load_bytes", "peak_load_bytes")}
    meta = dict(stable_hardware, task="11D", method=method, scope=scope, prompt=prompt,
                prompt_sha256=legacy.sha256(source_hash), package_sha256=legacy.sha256(
                    (Path(root) / "manifest.json").read_bytes()), max_new_tokens=limit,
                batch_size=batch_size, use_cache=use_cache, do_sample=False, io=profile_io,
                export_every=export_every, tag=tag, length_bucketing=False,
                prefix_caching=False, seed=20261123, pad_token_id=getattr(engine, "pad", None),
                input_sha256=digest([(r["annotation_id"], legacy.input_sha256(r)) for r in rows]))
    meta["run_id"] = digest(meta)[:24]
    folder = Path(output_root) / scope / meta["run_id"]
    with run_lock(folder):
        if progress:
            print(f"Run: {folder}")
        return _execute(engine, package, rows, root, method, meta, folder, max_rows, retry_failed,
                        progress, Path(stop_file) if stop_file else folder / "STOP")


def _execute(engine, package, rows, root, method, meta, folder, max_rows, retry_failed, progress, stop_file):
    setup_start = perf_counter()
    journal = Journal(folder, meta, rows)
    old_io = meta["io"] == "legacy"
    legacy_history = b""
    if old_io and (folder / "legacy_attempts.jsonl").exists():
        raise ValueError("Use a fresh benchmark tag for the legacy baseline")
    pending = [r for r in rows if r["annotation_id"] not in journal.latest or
               journal.latest[r["annotation_id"]]["error_message"] == "CUDA OOM; splitting batch" or
               (retry_failed and journal.latest[r["annotation_id"]]["validation_status"] != "valid")]
    pending = pending[:max_rows]
    times = Counter()
    lengths, latencies, batch_log = [], [], []
    batch_size, index, exported = meta["batch_size"], 0, 0
    limit = meta["max_new_tokens"]
    measured = meta["scope"] == "benchmark"
    initial_count = len(journal.latest)
    times["checkpoint_read_setup_seconds"] = perf_counter() - setup_start
    if measured and pending and not stop_file.exists():
        # Exclude warm-up from timings and the attempt journal.
        encoded = engine.encode(messages_for(package, pending[0], method, meta["prompt"], root))
        if encoded["input_ids"].shape[-1] + limit <= engine.context():
            try:
                engine.generate([encoded], limit, meta["use_cache"])
            except Exception as exc:
                if not engine.oom(exc):
                    raise
                exc.__traceback__ = None
                engine.recover_oom()
    if measured:
        engine.torch.cuda.reset_peak_memory_stats()
    started = perf_counter()
    def report():
        elapsed = perf_counter() - started
        end_to_end = elapsed + times["checkpoint_read_setup_seconds"]
        summary = legacy._summary(journal.ordered(), meta["scope"], len(rows))
        return dict(summary, session_rows=index, run_id=meta["run_id"], wall_seconds=end_to_end,
                    throughput=index / end_to_end if index else None, seconds_per_review=end_to_end / index if index else None,
                    p50_batch_latency_seconds=percentile(latencies, .5), p95_batch_latency_seconds=percentile(latencies, .95),
                    input_tokens=sum(lengths), input_tokens_per_review=sum(lengths) / len(lengths) if lengths else None,
                    timing=dict(times), batches=batch_log,
                    peak_allocated_bytes=engine.torch.cuda.max_memory_allocated(),
                    peak_reserved_bytes=engine.torch.cuda.max_memory_reserved(),
                    last_checkpoint=journal.tip)

    encoded_cache = {}
    display = nullcontext()
    if progress:
        from tqdm.auto import tqdm
        display = tqdm(total=len(rows), initial=initial_count, unit="review",
                       desc=f"{meta['model_id']} | {method}")
    with display as bar:
        while index < len(pending) and not stop_file.exists():
            batch_start = perf_counter()
            batch = pending[index:index + batch_size]
            records, ready = [], []
            for row in batch:
                ident = row["annotation_id"]
                if ident in encoded_cache:
                    ready.append(encoded_cache[ident])
                    continue
                begin = perf_counter()
                messages = messages_for(package, row, method, meta["prompt"], root)
                prompt_hash = legacy.messages_sha256(messages)
                try:
                    encoded = engine.encode(messages)
                except (ValueError, TypeError) as exc:
                    encoded, error = None, f"Tokenization error ({type(exc).__name__})"
                else:
                    error = None
                times["tokenization_seconds"] += perf_counter() - begin
                if encoded is not None:
                    length = encoded["input_ids"].shape[-1]
                    if length + limit <= engine.context():
                        item = (row, prompt_hash, encoded, length)
                        encoded_cache[ident] = item
                        ready.append(item)
                        continue
                    error = "Input exceeds context without truncation"
                records.append(legacy._run_record(row, "", meta, method, prompt_hash,
                                                  journal.counts[row["annotation_id"]] + 1, 0, error))
            oom = False
            if ready:
                begin = perf_counter()
                error = None
                try:
                    raw, generated, timing = engine.generate([item[2] for item in ready], limit,
                                                             meta["use_cache"], measure=measured)
                except Exception as exc:
                    oom = engine.oom(exc)
                    error = ("CUDA OOM; splitting batch" if batch_size > 1 else "CUDA OOM at batch 1"
                             ) if oom else f"Generation failed ({type(exc).__name__})"
                    exc.__traceback__ = None
                    raw, generated, timing = [""] * len(ready), [0] * len(ready), {}
                generation_elapsed = perf_counter() - begin
                times.update(timing)
                if oom:
                    times["oom_seconds"] += generation_elapsed
                    times["oom_batches"] += 1
                    engine.recover_oom()
                else:
                    lengths.extend(item[3] for item in ready)
                times["output_tokens"] += sum(generated)
                times["output_token_limit_hits"] += sum(
                    n == limit for n in generated)
                begin = perf_counter()
                for (row, prompt_hash, _, _), response in zip(ready, raw, strict=True):
                    records.append(legacy._run_record(row, response, meta, method, prompt_hash,
                                                      journal.counts[row["annotation_id"]] + 1,
                                                      generation_elapsed / len(ready), error))
                times["json_validation_seconds"] += perf_counter() - begin
            begin = perf_counter()
            if oom and batch_size > 1:
                records = [rec for rec in records if rec["error_message"] == "CUDA OOM; splitting batch"]
            if old_io:
                legacy_history = legacy._append_attempt(folder / "legacy_attempts.jsonl", legacy_history, records[0])
                journal._accept(records)
                journal.export(report())
            else:
                journal.commit(records)
            times["checkpoint_io_seconds"] += perf_counter() - begin
            if oom and batch_size > 1:
                batch_log.append(dict(size=len(batch), oom=True))
                batch_size //= 2
                continue
            index += len(batch)
            for row in batch:
                encoded_cache.pop(row["annotation_id"], None)
            elapsed_batch = perf_counter() - batch_start
            latencies.append(elapsed_batch)
            batch_log.append(dict(size=len(batch), seconds=elapsed_batch, oom=oom))
            if not old_io and index - exported >= meta["export_every"]:
                begin = perf_counter()
                journal.export(report())
                times["checkpoint_io_seconds"] += perf_counter() - begin
                exported = index
            if bar is not None:
                summary = report()
                bar.update(len(journal.latest) - bar.n)
                bar.set_postfix(batch=batch_size, valid=summary["valid_predictions"],
                            schema=summary["schema_errors"], errors=summary["inference_errors"],
                            uncertain=summary["outcome_counts"]["Uncertain"], exclude=summary["outcome_counts"]["Exclude"],
                            reviews_s=round(summary["throughput"] or 0, 2),
                            sec_review=round(summary["seconds_per_review"] or 0, 2),
                            vram_mib=engine.torch.cuda.memory_allocated() // (1024**2),
                            checkpoint=journal.tip[:6] or "legacy")
    begin = perf_counter()
    journal.export(report())
    times["checkpoint_io_seconds"] += perf_counter() - begin
    summary = report()
    legacy._write_atomic(folder / "report.json", blob(summary))
    return folder, summary, journal.ordered()


def benchmark(engine, package, dev, root, output, method, config, tag, *, compact=False, loading=None,
              progress=True):
    plan = ([(1, "original", 256, "legacy")] if engine.info["profile"] == "baseline" else
            [(size, "original", 256, "chunk") for size in config["batch_sizes"]])
    base_path = Path(output) / "benchmark" / f"{tag}-{engine.info['kind']}-{method}"
    if not re.fullmatch(r"[A-Za-z0-9_-]+", tag):
        raise ValueError("Use an alphanumeric benchmark tag")
    baseline_file, dev_file = base_path / "baseline.json", base_path / "technical.json"
    if compact:
        technical = json.loads(dev_file.read_bytes())
        if engine.info["profile"] == "baseline" or technical["fastest_measured_batch"] is None:
            raise ValueError("Compact requires a successful technical benchmark")
        keys = ("profile", "compute_dtype", "backend_requested", "backend_resolved", "device_map")
        if any(technical["environment"][key] != engine.info[key] for key in keys):
            raise ValueError("Compact must use the technical benchmark configuration")
        plan = [(technical["fastest_measured_batch"], "compact", limit, "chunk")
                for limit in config["compact_limits"]]
    comparison_file = base_path / ("compact.json" if compact else
                                   "baseline.json" if engine.info["profile"] == "baseline" else "technical.json")
    if comparison_file.exists():
        raise ValueError("Benchmark report already exists. Use a new tag for a new trial.")
    baseline = None
    if comparison_file != baseline_file:
        reference = json.loads(baseline_file.read_bytes())
        if (reference["model_revision"] != engine.info["model_revision"]
                or reference["gpu"] != engine.info["gpu"]
                or reference["versions"] != engine.info["versions"]):
            raise ValueError("Benchmark model revision, GPU or dependencies differ")
        baseline = reference["runs"][0]["decisions"]
    results = []
    for size, prompt, limit, io in plan:
        folder, report, decisions = execute(engine, package, dev, root, output, method, scope="benchmark",
                                            batch_size=size, prompt=prompt, limit=limit, profile_io=io, tag=tag,
                                            progress=progress)
        fields = ("annotation_id", "predicted_sentiment", "mixed_sentiment", "validation_status")
        result = dict(batch=size, prompt=prompt, limit=limit, path=str(folder), performance=report,
                      decisions=[{key: row[key] for key in fields} for row in decisions] if baseline is None else None,
                      quality=compare(baseline, decisions) if baseline is not None else None)
        results.append(result)
        if report["timing"].get("oom_batches"):
            break
    feasible = [r for r in results if not r["performance"]["timing"].get("oom_batches")
                and r["performance"]["session_rows"] == len(dev)
                and r["performance"]["valid_predictions"] == len(dev)]
    fastest = min(feasible, key=lambda r: r["performance"]["seconds_per_review"]) if feasible else None
    report = dict(model_revision=engine.info["model_revision"], gpu=engine.info["gpu"],
                  versions=engine.info["versions"], environment=engine.info, loading=loading, runs=results,
                  fastest_measured_batch=fastest["batch"] if fastest else None)
    if compact:
        original = next(x for x in technical["runs"] if x["batch"] == technical["fastest_measured_batch"])
        report["original_input_tokens"] = original["performance"]["input_tokens"]
    legacy._write_atomic(comparison_file, blob(report))
    return comparison_file, [{k: v for k, v in r.items() if k not in ("decisions", "quality")}
                             for r in results]
