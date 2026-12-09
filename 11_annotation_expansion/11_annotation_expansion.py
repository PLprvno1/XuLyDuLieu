"""Tool 11A · Chọn mẫu và mở phiên gán nhãn mở rộng của Annotator A."""

import argparse
import csv
from importlib.util import module_from_spec, spec_from_file_location
import sys

from source_data import GOLD_REVIEW_ID, HERE, load
from protocol import TOOL09, checked_bytes, csv_bytes, index_rows, publish, read_object, storage
from selection import QUOTAS, SEED, name_only, select


SIZE = sum(QUOTAS.values())
BLIND_NAME = "annotator_A_blind.csv"
PROVENANCE = ("annotation_id", "sample_group", "selection_reason", "ranking_score", "group_a_inclusion_probability",
              "eligible_group_members", "qa_row_number", "place_id", "review_id", "business_name",
              "duplicate_group_id", "group_size", "duplicate_evidence", "qa_duplicate_group_id",
              "text_sha256", "clean_text_sha256", "teencode_text_sha256", *storage.TEXT)


def methodology(manifest):
    counts = manifest["sampling"]
    lines = ["# Task 11A · Bàn giao bộ mẫu mở rộng Highlands Coffee", "",
             f"Đã kiểm tra {manifest['source_rows']:,} dòng Tool 02/03 và Gold Pilot finalized {manifest['gold_rows']} mục "
             f"(Neutral {manifest['gold_outcomes']['Neutral']}), guideline v{storage.GUIDELINE}.", "",
             "## Thiết kế lấy mẫu", "",
             f"- **A · 150 ngẫu nhiên.** Xếp hạng các nhóm trùng còn đủ điều kiện bằng SHA-256 với seed `{SEED}`, "
             "chọn 150 nhóm rồi chọn một thành viên ngẫu nhiên trong mỗi nhóm bằng stream độc lập. "
             f"Khung A có {counts['eligible_groups']:,} nhóm và {counts['eligible_rows']:,} dòng. Xác suất dòng trong A là "
             "150 chia số nhóm đủ điều kiện rồi chia số thành viên đủ điều kiện trong nhóm. CSV nội bộ lưu phân số chính xác. "
             f"A có {counts['distinct_places_by_group']['A']} cửa hàng khác nhau.",
             "- **B · 100 ứng viên Neutral.** NLP theo cụm từ và ngữ cảnh mệnh đề. Ưu tiên mô tả địa điểm, bố trí, "
             "quy trình và đánh giá nhẹ. Giảm điểm khi có tín hiệu cảm xúc hoặc đối lập và loại khỏi B các ứng viên "
             "chỉ có tên cửa hàng, có cảm xúc mạnh, dấu hiệu mỉa mai hoặc cùng lúc khen và chê theo từ khóa. "
             "Các tín hiệu chọn người đọc cần xem, có thể bỏ sót hoặc nhận diện nhầm.",
             "- **C · 50 ca khó.** Luân phiên giữa năm danh sách theo tín hiệu mỉa mai, ngữ cảnh đối lập hoặc mixed, "
             "phủ định, teencode và đánh giá yếu hoặc nội dung dài. Thứ tự trong từng danh sách dựa vào điểm tín hiệu, "
             "tổng điểm rồi đến thứ tự seed.", "",
             "A, B và C lấy tuần tự, mỗi nhóm trùng dùng tối đa một lần. B và C lấy có chủ đích. "
             "Chỉ A có xác suất chọn nêu trên, giới hạn trong khung đủ điều kiện của A. Phân bố nhãn của cả 300 mẫu "
             "chịu ảnh hưởng của việc làm giàu ứng viên và chưa thể dùng làm ước lượng cho 21.605 bình luận.", "",
             "## Trùng lặp, nguồn và tiến độ", "",
             "Đối chiếu khóa `qa_row_number`, `place_id`, `review_id`, annotation ID và checksum văn bản giữa nguồn. "
             "Giữ nhóm thành phần của Tool 08, kiểm tra cả Raw, Basic và Teencode sau chuẩn hóa NFC, casefold và khoảng trắng. "
             "Nhóm near-duplicate chỉ là ràng buộc lấy mẫu và thông tin chống rò rỉ về sau. Nội dung, phủ định và quyết định "
             "của từng bình luận được giữ riêng.", "",
             "Trường hợp “Highlands CF Hồng Lạc” vẫn giữ quyết định Neutral của Gold Pilot. Mục này nằm trong "
             "`gold_training_review.csv` để người nghiên cứu cân nhắc khả năng dùng huấn luyện.", "",
             "Tại bàn giao, Annotator A có 0/300 quyết định. GUI đọc gói `blind/` đã đảo thứ tự, hiển thị các bản văn bản và "
             "các trường quyết định trống ban đầu. Nhóm lấy mẫu, điểm, rating, weak label và gợi ý AI nằm ngoài đầu vào GUI. "
             "Giao diện dùng bộ lưu của Tool 09 để ghi nháp, lưu quyết định, sao lưu và tiếp tục.", "",
             "Chạy từ `F:\\XuLy` sau khi kiểm chứng gói.", "", "```powershell",
             "python -B .\\11_annotation_expansion\\11_annotation_expansion.py --annotator A", "```", "",
             "Tệp kết quả và tiến độ ở `results/annotator_A.csv` và `reports/annotator_A_progress.json` dưới thư mục Tool 11A. "
             "Manifest ghi SHA-256 của gói và nguồn. `reports/initial_outputs_sha256.json` ghi dấu vết bàn giao của kết quả trống "
             "và tiến độ ban đầu. Báo cáo tiến độ luôn chứa SHA-256 hiện tại của CSV.", ""]
    return "\n".join(lines).encode("utf-8")


def load_blind(work):
    folder = work / "package" / "blind"
    manifest = read_object((folder / "manifest.json").read_bytes())
    if (manifest["annotator_id"] != "A" or manifest["guideline_version"] != storage.GUIDELINE
            or manifest["rows"] != SIZE):
        raise ValueError("Manifest blind không đúng annotator, số mẫu hoặc hướng dẫn.")
    rows = storage.read_csv(checked_bytes(folder / BLIND_NAME, manifest["template_sha256"]))
    index_rows(rows, SIZE, "Gói blind mở rộng")
    if any(row["annotator_id"] != "A" or row["annotation_guideline_version"] != storage.GUIDELINE
           or any(row[field] for field in storage.FIELDS) for row in rows):
        raise ValueError("Gói blind có quyết định điền sẵn hoặc sai định danh.")
    guide = folder / storage.GUIDE_FILE
    checked_bytes(guide, manifest["guideline_sha256"])
    return storage.Pilot("A", tuple(rows), manifest["template_sha256"], guide)


def prepare(project, work):
    source, gold, master, guide, checksums, distribution, near_count, revision = load(project)
    selected, stats = select(source, gold, master)
    if any(sum(row["sample_group"] == key for row in selected) != quota for key, quota in QUOTAS.items()):
        raise ValueError("Số mẫu của từng nhóm không đúng thiết kế.")
    sample = csv_bytes(({key: row[key] for key in PROVENANCE} for row in selected), PROVENANCE)
    blind = csv_bytes((storage.EMPTY | {"annotation_id": row["annotation_id"], "annotator_id": "A",
                      "annotation_guideline_version": storage.GUIDELINE, **{key: row[key] for key in storage.TEXT}}
                       for row in selected), storage.BLIND)
    blind_manifest = dict(annotator_id="A", guideline_version=storage.GUIDELINE, rows=SIZE,
                          template_sha256=storage.sha(blind), guideline_sha256=storage.sha(guide))
    issue = gold[GOLD_REVIEW_ID]
    if not name_only(issue["raw_comment"], source[master[GOLD_REVIEW_ID]["qa_row_number"]]["business_name"]):
        raise ValueError("Mục Gold cần xem xét không khớp tín hiệu tên cửa hàng.")
    issue_fields = ("annotation_id", "raw_comment", "final_status", "final_sentiment_label", "label_source",
                    "final_reason", "issue", "review_status", "gold_manifest")
    issue_row = {key: issue[key] for key in issue_fields[:-3]} | dict(
        issue="store_name_only_training_suitability", review_status="pending", gold_manifest=revision)
    duplicate = dict(source_rows=len(source), tool08_near_links_verified=near_count,
                     tool08_component_count=len({row["duplicate_group_id"] for row in source.values()}),
                     gold_ids=len(gold), selected_rows=len(selected), selected_unique_ids=len(selected),
                     selected_unique_components=len(selected), overlap_gold_id=0, overlap_gold_component=0,
                     overlap_gold_normalized_text=0, duplicate_normalized_text_between_selected=0,
                     max_selected_per_component=1, **stats)
    files = {
        "selected_300.csv": sample, f"blind/{BLIND_NAME}": blind,
        "blind/manifest.json": storage.json_bytes(blind_manifest), f"blind/{storage.GUIDE_FILE}": guide,
        "duplicate_audit.json": storage.json_bytes(duplicate),
        "gold_training_review.csv": csv_bytes([issue_row], issue_fields),
    }
    manifest = dict(status="awaiting_annotation", guideline_version=storage.GUIDELINE, annotator_id="A", seed=SEED,
                    quotas=QUOTAS, source_rows=len(source), gold_rows=len(gold), gold_outcomes=distribution,
                    gold_manifest=revision, sample_rows=len(selected), sampling=stats,
                    input_sha256=checksums,
                    a_probability="150 / eligible_groups / eligible_members_in_group",
                    b_c_probability="purposive; no probability weights", blind_template_sha256=storage.sha(blind))
    files["sampling_method.md"] = methodology(manifest)
    manifest["output_sha256"] = {name: storage.sha(data) for name, data in files.items()}
    files["manifest.json"] = storage.json_bytes(manifest)
    publish(work / "package", files, readonly=True)
    store = storage.Store(work, load_blind(work))
    with storage.annotator_lock(store.lock):
        store.load()
        receipt = work / "reports" / "initial_outputs_sha256.json"
        if not receipt.exists() and not store.state["records"] and not store.state["drafts"]:
            initial = {path.relative_to(work).as_posix(): storage.sha(path.read_bytes())
                       for path in (store.results, store.progress, store.path)}
            storage.atomic_write(receipt, storage.json_bytes(initial))
    return manifest


def open_window(work, recover=False):
    pilot = load_blind(work)
    import tkinter as tk

    spec = spec_from_file_location("tool09_workbench", TOOL09 / "09_sentiment_annotation_ui.py")
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    store = storage.Store(work, pilot)
    with storage.annotator_lock(store.lock):
        try:
            root = tk.Tk()
        except tk.TclError as error:
            raise OSError(f"Không mở được giao diện gán nhãn. {error}") from error
        root.withdraw()
        try:
            store.load(recover=recover)
            module.Workbench(root, store, title="Tool 11A · Gán nhãn mở rộng")
            root.deiconify()
            root.mainloop()
        finally:
            try:
                root.destroy()
            except tk.TclError:
                pass


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--prepare", action="store_true")
    mode.add_argument("--annotator", choices=("A",))
    parser.add_argument("--recover-backup", action="store_true")
    args = parser.parse_args(argv)
    if args.prepare and args.recover_backup:
        parser.error("--recover-backup chỉ dùng khi mở giao diện.")
    try:
        if args.prepare:
            manifest = prepare(HERE.parent, HERE)
            print(f"Đã xác minh gói {manifest['sample_rows']} mẫu · {HERE / 'package'}")
        else:
            open_window(HERE, args.recover_backup)
    except (OSError, ValueError, TypeError, KeyError, csv.Error) as error:
        print(f"Tool 11A dừng · {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
