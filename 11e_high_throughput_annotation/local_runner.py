"""Windows command line. Model downloads and annotation are opt-in."""
import argparse
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
from time import perf_counter

import benchmark_runner as bench
import runtime_fast as fast

ROOT = fast.ROOT
QWEN_COMMIT = "b968826d9c46dd6066d109eabc6255188de91218"


def doctor(cache, output):
    def space(path):
        return shutil.disk_usage(next(p for p in (path, *path.parents) if p.exists())).free // 2**20

    report = dict(python=sys.version.split()[0], executable=sys.executable, platform=platform.platform(),
                  venv=sys.prefix != sys.base_prefix, disk_free_mib={"cache": space(cache), "output": space(output)})
    try:
        import psutil
        report["ram_available_mib"] = psutil.virtual_memory().available // 2**20
    except ImportError:
        if os.name == "nt":
            result = subprocess.run(["powershell", "-NoProfile", "-Command",
                "[math]::Floor((Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory / 1024)"],
                capture_output=True, text=True, timeout=20, check=False)
            if result.returncode == 0 and result.stdout.strip().isdigit():
                report["ram_available_mib"] = int(result.stdout.strip())
    try:
        result = subprocess.run(["nvidia-smi", "--query-gpu=name,driver_version,memory.total,memory.free,compute_cap",
                                 "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=15)
        report["nvidia_smi"] = result.stdout.strip() if result.returncode == 0 else "Query failed"
    except (OSError, subprocess.TimeoutExpired):
        report["nvidia_smi"] = "Unavailable"
    try:
        import torch
        report.update(torch=torch.__version__, torch_cuda=torch.version.cuda, cuda_available=torch.cuda.is_available())
        if report["cuda_available"]:
            free, total = torch.cuda.mem_get_info()
            report.update(gpu=torch.cuda.get_device_name(), capability=list(torch.cuda.get_device_capability()),
                          vram_total_mib=total // 2**20, vram_free_mib=free // 2**20)
    except (ImportError, OSError, RuntimeError) as exc:
        report.update(cuda_available=False, torch_check=type(exc).__name__)
    return report


def status(output):
    plans, runs = [], []
    for path in sorted(output.glob("benchmark_plans/*/state.json")):
        state = json.loads(path.read_bytes())
        plans.append(dict(plan=path.parent.name, tag=state["identity"]["tag"],
                          jobs={f"{j['stage']}/{j['name']}": j["state"] for j in state["jobs"]}))
    for path in sorted(output.glob("annotation/*/run_manifest.json")):
        report = path.with_name("report.json")
        meta = json.loads(path.read_bytes())
        runs.append(dict(run_id=meta["run_id"], model=meta["environment"]["model_id"],
                         config=meta["config"], last_export=json.loads(report.read_bytes()) if report.exists() else None,
                         chunk_count=len(list(path.parent.glob("*.chunk")))))
    return dict(benchmarks=plans, annotations=runs)


def parser():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output", type=Path, default=ROOT / "outputs_11e")
    cli.add_argument("--cache", type=Path, default=ROOT.parent / "model_cache")
    commands = cli.add_subparsers(dest="command", required=True)
    commands.add_parser("doctor")
    commands.add_parser("status")
    for command in ("benchmark", "annotate", "resume"):
        sub = commands.add_parser(command)
        sub.add_argument("--confirm-rights", action="store_true")
        sub.add_argument("--confirm-privacy", action="store_true")
        sub.add_argument("--accept-gemma-terms", action="store_true")
        sub.add_argument("--allow-download", action="store_true")
        sub.add_argument("--minutes", type=float, default=20)
        if command != "resume":
            sub.add_argument("--model", choices=fast.MODEL_IDS, default="qwen")
            sub.add_argument("--revision")
            sub.add_argument("--dtype", choices=("fp16", "native"), default="fp16")
            sub.add_argument("--backend", choices=("auto", "sdpa", "eager"), default="auto")
            sub.add_argument("--method", choices=fast.legacy.METHODS, default="zero_shot")
            sub.add_argument("--tag", default="trial01" if command == "benchmark" else "annotation01")
        if command == "benchmark":
            phase = sub.add_mutually_exclusive_group()
            for step in ("smoke", "quick", "confirm", "diagnostic"):
                phase.add_argument("--" + step, action="store_const", const=step, dest="phase")
            sub.add_argument("--max-configs", type=int, default=3)
            sub.add_argument("--full-control", action="store_true")
        else:
            sub.add_argument("--approve-annotate", action="store_true")
            sub.add_argument("--retry-failed", action="store_true")
            sub.add_argument("--limit", type=int, default=300, help="Maximum rows this session")
        if command == "annotate":
            sub.add_argument("--mode", choices=("full", "compact", "label", "logits"), default="logits")
            sub.add_argument("--prompt", choices=("original", "compact", "ultra"), default="ultra")
            sub.add_argument("--batch", type=int)
            sub.add_argument("--output-tokens", type=int)
            sub.add_argument("--token-budget", type=int, default=8192)
        if command == "resume":
            sub.add_argument("--run-id", required=True)
    return cli


def main(argv=None):
    args = parser().parse_args(argv)
    output, cache = args.output.resolve(), args.cache.resolve()
    if args.command == "doctor":
        print(json.dumps(doctor(cache, output), indent=2))
        return
    if args.command == "status":
        print(json.dumps(status(output), indent=2))
        return
    if not (args.confirm_rights and args.confirm_privacy):
        raise ValueError("Specify --confirm-rights and --confirm-privacy after review")
    if not 0 < args.minutes <= 1440:
        raise ValueError("Invalid session budget")
    if args.command in ("annotate", "resume") and (not args.approve_annotate or not 1 <= args.limit <= 300):
        raise ValueError("Specify --approve-annotate and use a session limit between 1 and 300")
    package, dev, plan = fast.verify_package()
    meta = None
    if args.command == "resume":
        if not re.fullmatch(r"[a-f0-9]{24}", args.run_id):
            raise ValueError("Invalid annotation run ID")
        meta = json.loads((output / "annotation" / args.run_id / "run_manifest.json").read_bytes())
        if meta["run_id"] != args.run_id or meta["scope"] != "annotation":
            raise ValueError("Run manifest identity differs")
        env = meta["environment"]
        model, revision, dtype, backend = (env[k] for k in ("kind", "model_revision", "dtype_profile", "backend_requested"))
    else:
        model, dtype, backend = args.model, args.dtype, args.backend
        revision = args.revision or (QWEN_COMMIT if model == "qwen" else "")
    engine, loading = fast.load_engine(
        model, revision, rights=args.confirm_rights, privacy=args.confirm_privacy,
        gemma_terms=args.accept_gemma_terms, allow_download=args.allow_download,
        token=os.getenv("HF_TOKEN"), cache_dir=str(cache), dtype=dtype, backend=backend)
    print(json.dumps(dict(environment=engine.info, loading=loading), indent=2), flush=True)
    if engine.info["offload"]:
        print("CPU/disk offload detected. Throughput may be lower.", flush=True)
    if args.command == "benchmark":
        if args.phase == "diagnostic":
            settings = fast.configuration(mode="full", prompt="original", method=args.method, batch=1, diagnostic=True)
            rows = [{r["annotation_id"]: r for r in dev}[ident] for ident in plan["smoke_ids"]]
            folder, _, _ = fast.execute(engine, package, rows, settings, output, scope="diagnostic", tag=args.tag,
                                        deadline=perf_counter() + min(args.minutes, 3) * 60)
        else:
            folder, _ = bench.run(engine, package, dev, plan, output, method=args.method, stage=args.phase or "quick",
                                  tag=args.tag, minutes=args.minutes, max_configs=args.max_configs,
                                  control=args.full_control, loading=loading)
    else:
        config = meta["config"] if meta else fast.configuration(
            mode=args.mode, prompt=args.prompt, method=args.method, batch=args.batch or fast.initial_batch(engine),
            limit=args.output_tokens, token_budget=args.token_budget)
        folder, report, _ = fast.execute(
            engine, package, package["samples"], config, output, scope="annotation",
            tag=meta["tag"] if meta else args.tag, expected_run=args.run_id if meta else None,
            max_rows=args.limit, deadline=perf_counter() + args.minutes * 60,
            approve_annotate=True, retry_failed=args.retry_failed)
        print(f"{report['processed']}/300 processed, {report['valid']} schema-valid")
    print(folder)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, ImportError, KeyError) as exc:
        raise SystemExit(f"{type(exc).__name__}: {exc}") from None
