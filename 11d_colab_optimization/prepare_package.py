"""Prepare the fixed development set and Colab delivery using read-only sources."""
import csv
import hashlib
import io
import json
from pathlib import Path
import re
import sys
from zipfile import ZIP_DEFLATED, ZipFile

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
TASK11C = PROJECT / "11c_colab_llm_annotation"
sys.path.insert(0, str(PROJECT / "11_annotation_expansion"))
from source_data import load, variant_keys
from qa_rules import hard_text


def sha(data):
    return hashlib.sha256(data).hexdigest()


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def development():
    cleaned, gold, master, _, hashes, _, _, _ = load(PROJECT)
    selected_path = PROJECT / "11_annotation_expansion/package/selected_300.csv"
    task11a_manifest = selected_path.with_name("manifest.json")
    manifest = json.loads(task11a_manifest.read_bytes())
    raw = selected_path.read_bytes()
    if sha(raw) != manifest["output_sha256"][selected_path.name]:
        raise ValueError("Task 11A selection checksum differs")
    hashes[selected_path.relative_to(PROJECT).as_posix()] = sha(raw)
    hashes[task11a_manifest.relative_to(PROJECT).as_posix()] = sha(task11a_manifest.read_bytes())
    selected = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline="")))
    blocked = list(gold.values()) + selected
    blocked_ids = {r["annotation_id"] for r in blocked}
    blocked_groups = {r["duplicate_group_id"] for r in [*master.values(), *selected]}
    blocked_groups.update(r["duplicate_group_id"] for r in cleaned.values() if r["in_prior_ai_pilot"] == "True")
    blocked_text = set().union(*(variant_keys(row) for row in blocked))
    pii = re.compile(r"(?i)\b(?:https?://|www\.)|[\w.+-]+@[\w.-]+\.[a-z]{2,}|(?<!\w)(?:\+?84|0)(?:[ .-]?\d){8,10}(?!\w)")
    fields = ("annotation_id", "raw_comment", "clean_comment_basic", "clean_comment_teencode")
    rows, audit = [], []
    ordered = sorted(cleaned.values(), key=lambda r: sha(("20261123|11D|" + r["annotation_id"]).encode()))
    for length, low, high in [("short", 3, 16), ("medium", 16, 51), ("long", 51, 10000)]:
        for hard in (True, False):
            count = 0
            for row in ordered:
                keys = variant_keys(row)
                if (row["annotation_id"] in blocked_ids or row["duplicate_group_id"] in blocked_groups
                        or keys & blocked_text or row["eligible"] != "True"
                        or not low <= len(row["raw_comment"].split()) < high or hard_text(row) != hard
                        or any(pii.search(row[key]) for key in fields[1:])):
                    continue
                rows.append({key: row[key] for key in fields})
                audit.append(dict(annotation_id=row["annotation_id"], length=length, difficult=hard,
                                  duplicate_group_id=row["duplicate_group_id"]))
                blocked_groups.add(row["duplicate_group_id"])
                blocked_text.update(keys)
                count += 1
                if count == 6:
                    break
            if count != 6:
                raise ValueError("Insufficient development candidates")
    rows.sort(key=lambda r: sha(("11D-execution|" + r["annotation_id"]).encode()))
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fields)
    writer.writeheader()
    writer.writerows(rows)
    (HERE / "benchmark_dev.csv").write_bytes(buffer.getvalue().encode("utf-8-sig"))
    write_json(HERE / "development_selection_audit.json", audit)
    return hashes


def make_notebooks(config):
    for kind, model, filename in [
        ("qwen", "Qwen/Qwen3-8B", "01_Qwen3_8B_Optimized.ipynb"),
        ("gemma", "google/gemma-3-12b-it", "02_Gemma3_12B_Optimized.ipynb"),
    ]:
        cells = []
        def add(title, code=None):
            cells.append(dict(cell_type="markdown", id=f"note-{len(cells)}", metadata={}, source=title))
            if code is not None:
                cells.append(dict(cell_type="code", id=f"code-{len(cells)}", metadata={},
                                  source=code, execution_count=None, outputs=[]))

        add(f"# Task 11D · {model}\n\nĐọc README trước khi tải dữ liệu lên Drive. Chạy từng phần theo thứ tự cần dùng.")
        add("## Runtime GPU và dependencies\n\nNếu phiên Colab đã import PyTorch, hãy restart sau khi cài. Sau đó tiếp tục ở phần cấu hình.",
            f"""import subprocess, sys
subprocess.run(["nvidia-smi"], check=True)
subprocess.check_call([sys.executable, "-m", "pip", "install", *{config['dependencies']!r}])
""")
        add("## Drive, quyền sử dụng và revision\n\nLấy đúng model_revision từ run manifest Task 11C. Với Gemma, chấp thuận điều khoản trên Hugging Face và cấp HF_TOKEN qua Colab Secrets.",
            f"""from pathlib import Path
import sys
from google.colab import drive, userdata

CONFIRM_DATA_RIGHTS = False
CONFIRM_PRIVACY_REVIEW = False
GEMMA_TERMS_ACCEPTED = False
MODEL_ID, KIND = {model!r}, {kind!r}
MODEL_REVISION = ""  # Paste the exact 40-character commit from Task 11C.
if not (CONFIRM_DATA_RIGHTS and CONFIRM_PRIVACY_REVIEW):
    raise RuntimeError("Confirm rights and privacy for the development and experiment data first.")
if KIND == "gemma" and not GEMMA_TERMS_ACCEPTED:
    raise RuntimeError("Accept Gemma terms first.")
drive.mount("/content/drive")
BASE = Path("/content/drive/MyDrive/Highlands_NCKH")
ROOT = BASE / "11D_Colab_Optimized_Package"
OUTPUT = BASE / "outputs_11d"
sys.path.insert(0, str(ROOT))
import colab_runtime_optimized as opt
PACKAGE, DEV, CONFIG = opt.verify_package(ROOT)
try:
    HF_TOKEN = userdata.get("HF_TOKEN")
except Exception:
    HF_TOKEN = None
""")
        add("## Tải một model\n\nĐặt PROFILE='baseline' để đo lại cách Task 11C chọn dtype. Sau benchmark baseline, đổi PROFILE thành 'fp16' và chạy lại cell này. Có thể chọn 'native' trên GPU có BF16 phần cứng.",
            """import gc
import torch
PROFILE = "fp16"
ATTENTION = "auto"  # Alternative trials: "sdpa" or "eager", under another benchmark tag.
CACHE_DIR = None  # Optional local runtime cache path. Default uses Hugging Face cache.
if "ENGINE" in globals():
    del ENGINE
    gc.collect()
    torch.cuda.empty_cache()
torch.manual_seed(CONFIG["seed"])
ENGINE, LOAD_TIMING = opt.load_model(MODEL_ID, MODEL_REVISION, KIND, PROFILE, HF_TOKEN, CACHE_DIR, ATTENTION)
print(ENGINE.info)
print(LOAD_TIMING)
""")
        add("## Pilot kỹ thuật 6 mẫu\n\nBật tùy chọn khi muốn smoke test cấu hình.",
            """RUN_PILOT = False
if RUN_PILOT:
    for method in ("zero_shot", "few_shot"):
        path, report, _ = opt.execute(ENGINE, PACKAGE, PACKAGE["pilot"], ROOT, OUTPUT, method,
                                      scope="pilot", batch_size=4)
        print(path, report["valid_predictions"])
""")
        add("## Benchmark development\n\nCùng BENCHMARK_TAG và METHOD cho baseline và FP16. Bật COMPACT sau benchmark kỹ thuật để thử prompt riêng. Chạy lần lượt hai METHOD khi lịch GPU cho phép.",
            """RUN_BENCHMARK = False
BENCHMARK_TAG = "trial01"
METHOD = "zero_shot"
COMPACT = False
if RUN_BENCHMARK:
    path, _ = opt.benchmark(ENGINE, PACKAGE, DEV, ROOT, OUTPUT, METHOD, CONFIG,
                            BENCHMARK_TAG, compact=COMPACT, loading=LOAD_TIMING)
    print(path)
""")
        add("## Lượt 300 tùy chọn và resume\n\nChọn cấu hình đã kiểm chứng. Giữ cài đặt và RUN_TAG để tiếp tục. Tạo file STOP bên trong thư mục run được in lúc bắt đầu để dừng sau batch hiện tại. Xóa STOP trước khi tiếp tục.",
            """APPROVE_300 = False
FULL_METHOD = "zero_shot"
BATCH_SIZE = 4
PROMPT = "original"
MAX_NEW_TOKENS = 256
MAX_ROWS_PER_SESSION = 48  # None allows the entire remaining list.
EXPORT_EVERY = 32
RETRY_FAILED = False
RUN_TAG = "expanded01"
if APPROVE_300:
    folder, report, _ = opt.execute(
        ENGINE, PACKAGE, PACKAGE["samples"], ROOT, OUTPUT, FULL_METHOD, scope="full",
        batch_size=BATCH_SIZE, prompt=PROMPT, limit=MAX_NEW_TOKENS, max_rows=MAX_ROWS_PER_SESSION,
        export_every=EXPORT_EVERY, retry_failed=RETRY_FAILED, approved=True, tag=RUN_TAG)
    print(folder, report["rows_in_export"], report["valid_predictions"])
""")
        write_json(HERE / filename, dict(cells=cells, metadata=dict(accelerator="GPU",
                   kernelspec=dict(name="python3", display_name="Python 3", language="python")),
                   nbformat=4, nbformat_minor=5))


def build():
    hashes = development()
    inputs = sorted(p for p in (TASK11C / "colab_package").iterdir() if p.is_file())
    for source in inputs:
        dest = HERE / "colab_package" / source.name
        dest.parent.mkdir(exist_ok=True)
        dest.write_bytes(source.read_bytes())
        hashes[source.relative_to(PROJECT).as_posix()] = sha(source.read_bytes())
    config = json.loads((HERE / "benchmark_config.json").read_bytes())
    make_notebooks(config)
    files = ["colab_runtime_optimized.py", "benchmark_config.json", "benchmark_dev.csv",
             "prompt_compact_v1.txt", "README_COLAB_OPTIMIZED.md",
             "01_Qwen3_8B_Optimized.ipynb", "02_Gemma3_12B_Optimized.ipynb",
             *(f"colab_package/{p.name}" for p in inputs)]
    write_json(HERE / "manifest.json", dict(task="11D", development_rows=36, rights_status="pending researcher verification",
               files={name: sha((HERE / name).read_bytes()) for name in files}, source_sha256=hashes))
    files.append("manifest.json")
    archive = HERE / "11D_Colab_Optimized_Package.zip"
    with ZipFile(archive, "w", ZIP_DEFLATED) as output:
        for name in files:
            output.write(HERE / name, f"11D_Colab_Optimized_Package/{name}")
    deliverables = [*files, archive.name, "11D_HANDOFF.md", "11D_PERFORMANCE_AUDIT.md",
                    "11D_TEST_REPORT.md", "development_selection_audit.json", "test_11d.py",
                    "prepare_package.py"]
    (HERE / "11D_SHA256SUMS.txt").write_text("".join(
        f"{sha((HERE / name).read_bytes())}  {name}\n" for name in deliverables), encoding="utf-8")


if __name__ == "__main__":
    build()
