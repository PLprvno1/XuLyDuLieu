"""Rebuild 11E from verified 11C/11D assets. Existing working notebooks are kept."""
import hashlib
import json
from pathlib import Path
import shutil
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parent
PREVIOUS = ROOT.parent / "11d_colab_optimization"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def verify_checksums(folder, file):
    source = {}
    for line in (folder / file).read_text(encoding="utf-8-sig").splitlines():
        expected, name = line.split("  ", 1)
        if sha(folder / name) != expected:
            raise ValueError(f"Previous task checksum mismatch: {folder.name}/{name}")
        source[f"{folder.name}/{name}"] = expected
    return source


def plan():
    audit = json.loads((PREVIOUS / "development_selection_audit.json").read_bytes())
    chosen = []
    for band in ("short", "medium", "long"):
        for hard in (True, False):
            ordered = sorted((row["annotation_id"] for row in audit
                              if row["length"] == band and row["difficult"] == hard),
                             key=lambda ident: hashlib.sha256(f"20261123|11E|{ident}".encode()).hexdigest())
            chosen.extend(ordered[:2 if hard and band != "medium" else 1])
    def job(name, mode, batch, **other):
        return dict(name=name, mode=mode, batch=batch, **other)
    return dict(plan_version="11E.1", seed=20261123, smoke_ids=[chosen[0], chosen[3], chosen[5]],
                screen_ids=chosen, confirmation_rows=36, smoke_soft_seconds=180,
                minimum_screen_validity=1.0, slowdown_stop_ratio=1.25,
                historical_reference=dict(source="researcher supplied", qwen_revision="b968826d9c46dd6066d109eabc6255188de91218",
                    task11c_zero_seconds_per_review=37.30, task11c_few_seconds_per_review=42.61,
                    task11d_baseline_seconds=1223, n=36, valid=35, schema_errors=1, inference_errors=0),
                jobs={
                    "A": [job("smoke_logits", "logits", 2), job("smoke_compact", "compact", 2),
                          job("smoke_label", "label", 2), job("smoke_full", "full", 1, prompt="original")],
                    "B": [job("logits_b1", "logits", 1), job("logits_b4", "logits", 4), job("logits_b8", "logits", 8),
                          job("logits_b16", "logits", 16), job("compact_32", "compact", 4, limit=32),
                          job("compact_64", "compact", 4, limit=64), job("label_b4", "label", 4),
                          job("full_reference", "full", 1, prompt="original")]})


def notebook(kind, revision):
    cells = []
    def add(title, code=None):
        cells.append(dict(cell_type="markdown", source=title, id=f"md-{len(cells)}", metadata={}))
        if code:
            cells.append(dict(cell_type="code", source=code, id=f"code-{len(cells)}",
                              execution_count=None, outputs=[], metadata={}))
    add("# Task 11E · " + kind.upper() + "\n\nĐọc README. Xác nhận quyền và riêng tư trước khi giải nén gói lên Drive.")
    add("## Drive và cấu hình ban đầu", f"""from pathlib import Path
import sys
from google.colab import drive, userdata

CONFIRM_DATA_RIGHTS = False
CONFIRM_PRIVACY_REVIEW = False
ACCEPT_GEMMA_TERMS = False
KIND = {kind!r}
REVISION = {revision!r}  # Gemma requires a fixed 40-character model commit.
if not (CONFIRM_DATA_RIGHTS and CONFIRM_PRIVACY_REVIEW):
    raise RuntimeError("Confirm data rights and privacy review first.")
if KIND == "gemma" and not ACCEPT_GEMMA_TERMS:
    raise RuntimeError("Accept Gemma terms before continuing.")
drive.mount("/content/drive")
BASE = Path("/content/drive/MyDrive/Highlands_NCKH")
ROOT = BASE / "11E_Fast_Annotation_Package"
OUTPUT = BASE / "outputs_11e"
""")
    add("## Cài dependencies\n\nSau lần cài đầu, restart phiên nếu PyTorch đã được import. Chạy lại cell Drive rồi bỏ qua cell cài.",
        """import subprocess
subprocess.run(["nvidia-smi"], check=True)
subprocess.check_call([sys.executable, "-m", "pip", "install", "-r", str(ROOT / "requirements_colab.txt")])
""")
    add("## Xác minh gói và tải một model", """import gc
sys.path.insert(0, str(ROOT))
import runtime_fast as fast
import benchmark_runner as bench
PACKAGE, DEV, PLAN = fast.verify_package(ROOT)

LOAD_MODEL = False
ALLOW_MODEL_DOWNLOAD = False
CACHE_DIR = None  # Default HF cache in the VM. Optional path with enough space.
DTYPE = "fp16"
if LOAD_MODEL:
    if "ENGINE" in globals():
        old_torch = ENGINE.torch
        del ENGINE
        gc.collect()
        old_torch.cuda.empty_cache()
    try:
        token = userdata.get("HF_TOKEN")
    except Exception:
        token = None
    try:
        ENGINE, LOADING = fast.load_engine(
            KIND, REVISION, rights=CONFIRM_DATA_RIGHTS, privacy=CONFIRM_PRIVACY_REVIEW,
            gemma_terms=ACCEPT_GEMMA_TERMS, allow_download=ALLOW_MODEL_DOWNLOAD, token=token,
            cache_dir=CACHE_DIR, dtype=DTYPE)
    finally:
        del token
    print(ENGINE.info, LOADING)
    if ENGINE.info["offload"]:
        print("CPU/disk offload detected. Interpret throughput accordingly.")
""")
    add("## Smoke, Quick và Confirmation\n\nGiữ cùng tag, model và môi trường để tiếp tục. QUICK_BENCHMARK=False chạy confirmation nếu Stage B đã xong. Bật SMOKE_ONLY để dừng ở Stage A.",
        """RUN_BENCHMARK = False
SESSION_BUDGET_MINUTES = 20
QUICK_BENCHMARK = True
MAX_CONFIGS_PER_SESSION = 3
SMOKE_ONLY = False
FULL_CONTROL = False
METHOD = "zero_shot"
BENCHMARK_TAG = "trial01"
if RUN_BENCHMARK:
    PHASE = "smoke" if SMOKE_ONLY else "quick" if QUICK_BENCHMARK else "confirm"
    path, state = bench.run(
        ENGINE, PACKAGE, DEV, PLAN, OUTPUT, method=METHOD, stage=PHASE, tag=BENCHMARK_TAG,
        minutes=SESSION_BUDGET_MINUTES, max_configs=MAX_CONFIGS_PER_SESSION,
        control=FULL_CONTROL, loading=LOADING, root=ROOT)
    print(path / "benchmark_summary.csv")
""")
    add("## Profiling tùy chọn trên 3 mẫu", """from time import perf_counter
RUN_DIAGNOSTIC = False
if RUN_DIAGNOSTIC:
    dev_by_id = {row["annotation_id"]: row for row in DEV}
    config = fast.configuration(mode="full", prompt="original", method=METHOD, batch=1, diagnostic=True)
    path, report, _ = fast.execute(ENGINE, PACKAGE, [dev_by_id[i] for i in PLAN["smoke_ids"]],
        config, OUTPUT, scope="diagnostic", tag=BENCHMARK_TAG, root=ROOT, deadline=perf_counter() + 180)
    print(path / "report.json")
""")
    add("## Annotation và resume\n\nSau khi chọn cấu hình, nhập batch cố định từ benchmark và giữ nguyên các tùy chọn. Có thể tiếp tục theo RUN ID đã in. File STOP trong thư mục run dừng ở ranh giới batch.",
        """from time import perf_counter
import json
APPROVE_300 = False
MODE, PROMPT, BATCH = "logits", "ultra", 4
ANNOTATION_METHOD = "zero_shot"
MAX_OUTPUT_TOKENS = None
ANNOTATION_TAG = "annotation01"
RESUME_RUN_ID = ""  # Existing 24-character run ID, or leave empty for a new run.
MAX_ROWS_PER_SESSION = 48
RETRY_FAILED = False
if APPROVE_300:
    if RESUME_RUN_ID:
        import re
        if not re.fullmatch(r"[a-f0-9]{24}", RESUME_RUN_ID):
            raise ValueError("Invalid resume run ID")
        saved = json.loads((OUTPUT / "annotation" / RESUME_RUN_ID / "run_manifest.json").read_bytes())
        config, tag = saved["config"], saved["tag"]
    else:
        config = fast.configuration(mode=MODE, prompt=PROMPT, method=ANNOTATION_METHOD,
                                    batch=BATCH, limit=MAX_OUTPUT_TOKENS)
        tag = ANNOTATION_TAG
    path, report, _ = fast.execute(
        ENGINE, PACKAGE, PACKAGE["samples"], config, OUTPUT, scope="annotation", tag=tag,
        root=ROOT, approve_annotate=True, max_rows=MAX_ROWS_PER_SESSION,
        retry_failed=RETRY_FAILED, expected_run=RESUME_RUN_ID or None,
        deadline=perf_counter() + SESSION_BUDGET_MINUTES * 60)
    print(path, report["processed"], report["valid"])
""")
    return dict(cells=cells, metadata=dict(accelerator="GPU",
                kernelspec=dict(name="python3", display_name="Python 3", language="python")),
                nbformat=4, nbformat_minor=5)


def build():
    sources = verify_checksums(ROOT.parent / "11c_colab_llm_annotation", "11C_SHA256SUMS.txt")
    sources.update(verify_checksums(PREVIOUS, "11D_SHA256SUMS.txt"))
    (ROOT / "colab_package").mkdir(exist_ok=True)
    assets = []
    for source in sorted((PREVIOUS / "colab_package").iterdir()):
        if source.is_file():
            dest = ROOT / "colab_package" / source.name
            shutil.copyfile(source, dest)
            assets.append(dest.relative_to(ROOT).as_posix())
    for name in ("colab_runtime_optimized.py", "benchmark_dev.csv", "prompt_compact_v1.txt"):
        shutil.copyfile(PREVIOUS / name, ROOT / name)
        assets.append(name)
    save(ROOT / "benchmark_plan.json", plan())
    notebooks = ["01_Qwen3_Fast_Annotation.ipynb", "02_Gemma_Fast_Annotation.ipynb"]
    for name, kind, revision in zip(notebooks, ("qwen", "gemma"),
                                   ("b968826d9c46dd6066d109eabc6255188de91218", ""), strict=True):
        if not (ROOT / name).exists():
            save(ROOT / name, notebook(kind, revision))
    assets += ["runtime_fast.py", "benchmark_runner.py", "local_runner.py", "benchmark_plan.json",
               "output_schema_compact.json", "output_schema_label_only.json", "prompt_ultra_compact.txt",
               "requirements_colab.txt", "requirements_windows.txt"]
    save(ROOT / "manifest.json", dict(task="11E", schema="11E-prediction-v1", guideline="1.1",
         editable_notebooks=notebooks, files={name: sha(ROOT / name) for name in sorted(assets)},
         previous_task_sha256=sources))
    delivery = ["README_COLAB_FAST.md", "README_WINDOWS_LOCAL.md", "11E_HANDOFF.md",
                "11E_PERFORMANCE_AUDIT.md", "11E_TEST_REPORT.md"]
    files = [*assets, *notebooks, *delivery, "manifest.json"]
    zip_name = "11E_Fast_Annotation_Package.zip"
    with ZipFile(ROOT / zip_name, "w", ZIP_DEFLATED) as archive:
        for name in files:
            archive.write(ROOT / name, f"11E_Fast_Annotation_Package/{name}")
    files += [zip_name, "build_package.py", "test_11e.py"]
    (ROOT / "11E_SHA256SUMS.txt").write_text("".join(
        f"{sha(ROOT / name)}  {name}\n" for name in sorted(files)), encoding="utf-8")


if __name__ == "__main__":
    build()
