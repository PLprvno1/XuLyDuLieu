"""Resumable staged benchmark. Each measurement attempt owns a separate run."""
import csv
from datetime import datetime, timezone
import io
import json
from pathlib import Path
import re
from time import perf_counter

import runtime_fast as fast


def now():
    return datetime.now(timezone.utc).isoformat()


def _job(stage, name, mode, batch, method, prompt="ultra", limit=None):
    return dict(stage=stage, name=name, config=fast.configuration(
        mode=mode, batch=batch, method=method, prompt=prompt, limit=limit),
        state="pending", attempts=[])


def make_jobs(method, plan):
    return [_job(stage, item["name"], item["mode"], item["batch"], method,
                 item.get("prompt", "ultra"), item.get("limit"))
            for stage in ("A", "B") for item in plan["jobs"][stage]]


def read_csv(path):
    return fast.legacy.csv_dicts(path.read_bytes(), fast.FIELDS, path.name)


def compare(reference, candidate):
    ref = {row["annotation_id"]: row for row in reference}
    cand = {row["annotation_id"]: row for row in candidate}
    if ref.keys() != cand.keys() or not ref or len(ref) != len(reference) or len(cand) != len(candidate):
        raise ValueError("Comparison needs identical unique review IDs")
    valid = [(ref[k], cand[k]) for k in ref if ref[k]["validation_status"] == cand[k]["validation_status"] == "valid"]
    polarity = fast.legacy.OUTCOMES[:3]
    def equality(pairs, key):
        return sum(a[key] == b[key] for a, b in pairs) / len(pairs) if pairs else None
    overall = equality(valid, "predicted_sentiment")
    mixed = [(a, b) for a, b in valid if a["mixed_sentiment"] != "null" and b["mixed_sentiment"] != "null"]
    matched_polarity = [(a, b) for a, b in valid if a["predicted_sentiment"] in polarity
                        and b["predicted_sentiment"] in polarity]
    abstention = [(a, b) for a, b in valid if a["predicted_sentiment"] not in polarity
                  or b["predicted_sentiment"] not in polarity]
    def coverage(rows):
        return sum(r["validation_status"] == "valid" and r["predicted_sentiment"] in polarity for r in rows) / len(ref)
    return dict(n=len(ref), both_valid=len(valid), polarity_n=len(matched_polarity),
                polarity_agreement=equality(matched_polarity, "predicted_sentiment"),
                label_change_rate=None if overall is None else 1 - overall,
                mixed_n=len(mixed), mixed_agreement=equality(mixed, "mixed_sentiment"),
                uncertain_exclude_n=len(abstention), uncertain_exclude_agreement=equality(abstention, "predicted_sentiment"),
                reference_coverage=coverage(reference), candidate_coverage=coverage(candidate),
                disagreements=[dict(annotation_id=k, reference=ref[k]["predicted_sentiment"],
                                    candidate=cand[k]["predicted_sentiment"],
                                    reference_status=ref[k]["validation_status"], candidate_status=cand[k]["validation_status"])
                               for k in ref if any(ref[k][field] != cand[k][field]
                                   for field in ("predicted_sentiment", "validation_status", "mixed_sentiment"))])


def _artifacts(folder, report):
    return dict(run_id=report["run_id"], files={
        name: fast.legacy.sha256((folder / name).read_bytes())
        for name in ("predictions.csv", "report.json", "run_manifest.json", "export_cursor.json")})


def _folder(output, job):
    attempt = job["attempts"][-1]
    return output / f"benchmark_{job['stage']}" / attempt["run_id"]


def _check_artifacts(output, job):
    attempt = job["attempts"][-1]
    folder = _folder(output, job)
    for name, expected in attempt["files"].items():
        if fast.legacy.sha256((folder / name).read_bytes()) != expected:
            raise ValueError(f"Completed benchmark has a checksum mismatch: {job['name']}/{name}")
    cursor = json.loads((folder / "export_cursor.json").read_bytes())
    if cursor["prediction_sha256"] != attempt["files"]["predictions.csv"]:
        raise ValueError(f"Export cursor checksum differs: {job['name']}")
    if cursor["checkpoint"]:
        tip = folder / cursor["checkpoint"]
        if not tip.is_file() or tip.name.split("-", 1)[-1] != fast.legacy.sha256(tip.read_bytes()) + ".chunk":
            raise ValueError(f"Missing or damaged checkpoint: {job['name']}")


def _finish(job, attempt, output, report):
    attempt.update(_artifacts(_folder(output, job), report), report=report)
    if report["timing"].get("oom_batches") or report["inference_errors"]:
        job.update(state="failed", reason="Inference error or CUDA OOM")
    elif report["processed"] != report["total"]:
        job.update(state="interrupted", reason="Time budget or stop marker")
    elif job["stage"] == "A" and report["valid"] != report["total"]:
        job.update(state="failed", reason="Smoke output schema invalid")
    else:
        job.update(state="completed", reason="")
    attempt.update(state=job["state"], ended_at=now(), reason=job["reason"])


def _summaries(folder, output, state):
    rows = []
    for job in state["jobs"]:
        attempt = job["attempts"][-1] if job["attempts"] else {}
        report = attempt.get("report", {})
        rows.append(dict(stage=job["stage"], name=job["name"], state=job["state"],
                         selection=job.get("selection", ""), reason=job.get("reason", ""),
                         run_id=attempt.get("run_id"), mode=job["config"]["mode"], batch=job["config"]["batch"],
                         actual_batch_max=report.get("actual_batch_max"), limit=job["config"]["limit"],
                         **{key: report.get(key) for key in (
                             "total", "processed", "valid", "schema_errors", "inference_errors",
                             "seconds_per_review", "throughput", "wall_seconds", "peak_vram_bytes",
                             "input_tokens", "output_tokens", "token_limit_hits")}))
    comparisons = {}
    for stage in ("B", "C"):
        completed = [job for job in state["jobs"] if job["stage"] == stage and job["state"] == "completed"]
        reference = next((job for job in completed if job["config"]["mode"] == "full"), None)
        # Stage C can compare finalists to each other when the optional Full control has not run.
        if reference is None and stage == "C" and completed:
            reference = completed[0]
        if reference:
            base = read_csv(_folder(output, reference) / "predictions.csv")
            comparisons[stage] = {
                job["name"]: dict(reference=reference["name"], **compare(
                    base, read_csv(_folder(output, job) / "predictions.csv")))
                for job in completed if job is not reference}
    fast.atomic(folder / "benchmark_summary.json", fast.blob(dict(identity=state["identity"], results=rows,
                                                                 comparisons=comparisons)))
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    fast.atomic(folder / "benchmark_summary.csv", buffer.getvalue().encode("utf-8-sig"))


def _finalists(jobs, plan):
    eligible = [j for j in jobs if j["stage"] == "B" and j["config"]["mode"] != "full"
                and j["state"] == "completed"
                and j["attempts"][-1]["report"]["valid"] / j["attempts"][-1]["report"]["total"] >= plan["minimum_screen_validity"]
                and j["attempts"][-1]["report"]["token_limit_hits"] == 0]
    eligible.sort(key=lambda job: (job["attempts"][-1]["report"]["seconds_per_review"], job["name"]))
    return eligible[:2]


def skip_reason(job, jobs, rows, plan):
    if job["stage"] != "B":
        return None
    if job["config"]["batch"] > len(rows):
        return "Eight fixed reviews cannot exercise a full batch of 16"
    by_name = {j["name"]: j for j in jobs}
    smoke = next(j for j in jobs if j["stage"] == "A" and j["config"]["mode"] == job["config"]["mode"])
    if smoke["state"] != "completed" or smoke["attempts"][-1]["report"]["valid"] != len(plan["smoke_ids"]):
        return "Smoke test did not complete with valid output for this mode"
    if job["name"] == "logits_b8":
        previous = by_name["logits_b4"]
        first = by_name["logits_b1"]
        if previous["state"] in ("failed", "skipped"):
            return "Smaller batch failed or was skipped"
        if first["state"] == previous["state"] == "completed":
            a = first["attempts"][-1]["report"]["seconds_per_review"]
            b = previous["attempts"][-1]["report"]["seconds_per_review"]
            if b > a * plan["slowdown_stop_ratio"]:
                return "Batch 4 was clearly slower than batch 1 in this screen"
    return None


def run(engine, package, dev, plan, output, *, method="zero_shot", stage="quick", tag="trial01",
        minutes=20, max_configs=3, control=False, loading=None, root=fast.ROOT, progress=True):
    if (not re.fullmatch(r"[A-Za-z0-9_-]+", tag) or stage not in ("smoke", "quick", "confirm")
            or not 0 < minutes <= 1440 or max_configs < 1):
        raise ValueError("Invalid benchmark tag, stage or limits")
    root, output = Path(root), Path(output)
    deadline = perf_counter() + minutes * 60
    identity = dict(task="11E", environment=engine.info, method=method, tag=tag, plan_sha256=fast.digest(plan),
                    package_sha256=fast.legacy.sha256((root / "manifest.json").read_bytes()))
    folder = output / "benchmark_plans" / fast.digest(identity)[:24]
    if progress:
        print(f"Benchmark plan {folder}", flush=True)
    with fast.previous.run_lock(folder):
        path = folder / "state.json"
        state = json.loads(path.read_bytes()) if path.exists() else dict(identity=identity, jobs=make_jobs(method, plan))
        if state["identity"] != identity:
            raise ValueError("Benchmark environment or plan differs")
        jobs = state["jobs"]
        for job in jobs:
            if job["state"] == "completed":
                _check_artifacts(output, job)
            elif job["state"] == "running":
                attempt = job["attempts"][-1]
                report_path = _folder(output, job) / "report.json"
                report = json.loads(report_path.read_bytes()) if report_path.exists() else {}
                if report.get("measurement_finalized") and report["run_id"] == attempt["run_id"]:
                    _finish(job, attempt, output, report)
                    _check_artifacts(output, job)
                else:
                    job["state"] = "interrupted"
                    attempt.update(state="interrupted", ended_at=now(), reason="Previous session ended before finalization")

        def save():
            fast.atomic(path, fast.blob(state))
            _summaries(folder, output, state)

        if stage == "confirm":
            if any(j["state"] in ("pending", "running", "interrupted") for j in jobs if j["stage"] == "B"):
                raise ValueError("Finish Stage B before confirmation")
            if not any(j["stage"] == "C" for j in jobs):
                finalists = _finalists(jobs, plan)
                if not finalists:
                    raise ValueError("No eligible Stage B candidate")
                jobs.extend(dict(stage="C", name=j["name"], config=j["config"], state="pending", attempts=[])
                            for j in finalists)
                for j in jobs:
                    if j["stage"] == "B" and j["state"] == "completed":
                        j["selection"] = ("finalist" if j in finalists else
                                          "reference" if j["config"]["mode"] == "full" else "pruned")
            if control and not any(j["stage"] == "C" and j["config"]["mode"] == "full" for j in jobs):
                jobs.append(_job("C", "full_reference", "full", 1, method, "original"))
        save()
        allowed = {"smoke": {"A"}, "quick": {"A", "B"}, "confirm": {"C"}}[stage]
        index = {row["annotation_id"]: row for row in dev}
        used = 0
        for job in jobs:
            if job["stage"] not in allowed or job["state"] not in ("pending", "interrupted"):
                continue
            if used >= max_configs or perf_counter() >= deadline or (folder / "STOP").exists():
                break
            rows = ([index[ident] for ident in plan[{"A": "smoke_ids", "B": "screen_ids"}[job["stage"]]]]
                    if job["stage"] != "C" else dev)
            reason = skip_reason(job, jobs, rows, plan)
            if reason:
                job.update(state="skipped", reason=reason)
                save()
                continue
            attempt_tag = f"{folder.name}-{job['name']}-{len(job['attempts']) + 1}"
            scope = f"benchmark_{job['stage']}"
            run_id = fast.run_metadata(engine, rows, job["config"], scope, attempt_tag, root)["run_id"]
            attempt = dict(state="running", started_at=now(), loading=loading, run_id=run_id)
            job["attempts"].append(attempt)
            job["state"] = "running"
            save()
            used += 1
            if progress:
                remaining = sum(j["stage"] == job["stage"] and j["state"] in ("pending", "running", "interrupted") for j in jobs)
                done = sum(j["stage"] == job["stage"] and j["state"] == "completed" for j in jobs)
                print(f"Stage {job['stage']} | {job['name']} | {done} completed | {remaining} remaining", flush=True)
            try:
                cutoff = min(deadline, perf_counter() + plan["smoke_soft_seconds"]) if job["stage"] == "A" else deadline
                _, report, _ = fast.execute(engine, package, rows, job["config"], output,
                                                      scope=scope, tag=attempt_tag, root=root,
                                                      deadline=cutoff, warmup=job["stage"] != "A",
                                                      progress=progress, stop_file=folder / "STOP")
                _finish(job, attempt, output, report)
            except KeyboardInterrupt:
                job.update(state="interrupted", reason="KeyboardInterrupt")
            except (OSError, ValueError, RuntimeError) as exc:
                job.update(state="failed", reason=f"Runner error ({type(exc).__name__})")
                attempt.update(state=job["state"], ended_at=now(), reason=job["reason"])
                save()
                raise
            attempt.update(state=job["state"], ended_at=now(), reason=job["reason"])
            save()
            if job["state"] == "interrupted" or (job["stage"] == "A"
                    and report["inference_errors"] and report["valid"] == 0):
                break
        return folder, state
