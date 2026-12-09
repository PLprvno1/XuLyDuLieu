#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Highlands Coffee - Tool 02: Basic Cleaning & Preprocessing Analysis.

Python stdlib only. Never changes source CSV, never auto labels sentiment,
never replaces teencode and never runs a language model.

Run: py 02_data_cleaning.py
     py 02_data_cleaning.py --input F:\\XuLy\\01_quality_audit\\01_toan_bo_co_qa.csv
"""
from __future__ import annotations

import argparse
import collections
import csv
import hashlib
import json
import random
import re
import sys
import unicodedata
from datetime import datetime
from pathlib import Path

VERSION = "2.0.0"
SOURCE_GIST = "https://gist.github.com/behitek/7d9441c10b3c2739499fc5a4d9ea06fb"
MODEL_CARD = "https://huggingface.co/yammdd/vietnamese-error-correction"
DEL = "\u200b\u200c\u00ad\ufeff\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069"
INVISIBLE = {ord(c): None for c in DEL}
TOKEN_RE = re.compile(r"[^\W_]+(?:['’][^\W_]+)*", re.UNICODE)
SPACE_RE = re.compile(r"\s+", re.UNICODE)
URL_RE = re.compile(r"(?:https?://|www\.)\S+", re.I)
EMAIL_RE = re.compile(r"\b[A-Z0-9._%+\-]+@[A-Z0-9.\-]+\.[A-Z]{2,}\b", re.I)
ENGLISH_MARKER_RE = re.compile(r"\b(?:english below|english version|in english|bản tiếng anh)\b", re.I)
AD_RE = re.compile(r"(?:\b(?:hotline|zalo|inbox|liên hệ|đặt hàng|giảm giá|khuyến mãi|đặt mua)\b)", re.I)
REPEAT_RE = re.compile(r"([^\W\d_])\1{3,}", re.UNICODE | re.I)

# Suggested mappings curated from the provided gist and from review-specific usage.
# A 'suggested_safe' entry is NOT an approval to replace automatically.
# Status values: suggested_safe / needs_context / blocked.
SEED_ENTRIES = [
 ("ko", "không", "suggested_safe", "Từ phủ định; kiểm tra tên riêng và ngữ cảnh"),
 ("hok", "không", "needs_context", "Có thể là cách nói khác hoặc viết tắt khác"),
 ("khôg", "không", "suggested_safe", "Thiếu ký tự trong từ phủ định"),
 ("hôg", "không", "needs_context", "Có thể là biến thể hội thoại"),
 ("đc", "được", "suggested_safe", "Viết tắt phổ biến"),
 ("dc", "được", "needs_context", "Có thể là ký hiệu khác hoặc tên riêng"),
 ("đag", "đang", "suggested_safe", "Thiếu ký tự"),
 ("cũg", "cũng", "suggested_safe", "Thiếu ký tự"),
 ("mik", "mình", "suggested_safe", "Biến thể không chuẩn"),
 ("mih", "mình", "suggested_safe", "Biến thể thiếu ký tự"),
 ("mìnk", "mình", "suggested_safe", "Biến thể không chuẩn"),
 ("mn", "mọi người", "needs_context", "Viết tắt có nhiều nghĩa"),
 ("mng", "mọi người", "suggested_safe", "Viết tắt phổ biến"),
 ("thik", "thích", "suggested_safe", "Biến thể viết không chuẩn"),
 ("thjk", "thích", "suggested_safe", "Biến thể viết không chuẩn"),
 ("thjc", "thích", "suggested_safe", "Biến thể viết không chuẩn"),
 ("dthương", "dễ thương", "suggested_safe", "Viết tắt phổ biến"),
 ("zui", "vui", "suggested_safe", "Teencode"),
 ("ngta", "người ta", "suggested_safe", "Viết tắt hội thoại"),
 ("nhaa", "nha", "suggested_safe", "Kéo dài biểu cảm; không auto thay"),
 ("cmt", "comment", "needs_context", "Từ vay mượn hợp lệ trong nhiều ngữ cảnh"),
 ("tks", "thanks", "needs_context", "Câu code-switch, không nhất thiết phải Việt hóa"),
 ("bth", "bình thường", "needs_context", "Viết tắt có thể đa nghĩa"),
 ("nv", "nhân viên", "needs_context", "Có thể là nhân viên hoặc nhiệm vụ"),
 ("k", "không", "needs_context", "Có thể là ký hiệu khác; nguy cơ thay đổi phủ định"),
 ("kg", "không", "needs_context", "Có thể là kilôgam"),
 ("hk", "không", "needs_context", "Có thể là học kỳ hoặc viết tắt khác"),
 ("vs", "với", "needs_context", "Có thể là versus"),
 ("mk", "mình", "needs_context", "Viết tắt khác nghĩa theo ngữ cảnh"),
 ("r", "rồi", "needs_context", "Chữ cái đơn có nhiều nghĩa"),
 ("j", "gì", "needs_context", "Ký hiệu hoặc chữ cái"),
 ("e", "em", "needs_context", "Ký hiệu hoặc cách xưng hô"),
 ("a", "anh", "needs_context", "Ký hiệu hoặc cách xưng hô"),
 ("cf", "cà phê", "needs_context", "Có thể là tên sản phẩm hay viết tắt khác"),
 ("đt", "điện thoại", "needs_context", "Viết tắt đa nghĩa"),
 ("hnay", "hôm nay", "suggested_safe", "Viết tắt phổ biến"),
 ("đii", "đi", "suggested_safe", "Kéo dài biểu cảm; cân nhắc giữ sắc thái"),
 ("điiiiiii", "đi", "suggested_safe", "Kéo dài biểu cảm; cân nhắc giữ sắc thái"),
 ("rồii", "rồi", "suggested_safe", "Kéo dài biểu cảm"),
 ("nhiềuuu", "nhiều", "suggested_safe", "Kéo dài biểu cảm"),
 ("đthoại", "điện thoại", "suggested_safe", "Viết tắt phổ biến"),
 ("highland", "", "blocked", "Tên thương hiệu: tuyệt đối không thay bằng mapping slang"),
 ("highlands", "", "blocked", "Tên thương hiệu: giữ nguyên"),
 ("hcm", "", "blocked", "Địa danh: giữ nguyên"),
]

GIST_ATTESTED = {
    "ko", "hok", "khôg", "hôg", "đc", "dc", "đag", "cũg", "mik", "mih", "mìnk", "mn", "mng",
    "thik", "thjk", "thjc", "dthương", "zui", "ngta", "nhaa", "cmt", "tks", "vs", "mk",
    "r", "j", "đt", "hnay", "đii", "điiiiiii", "rồii", "nhiềuuu", "đthoại", "highland",
}

SUGGESTED_FIELDS = ["token", "suggested_replacement", "risk_level", "reason", "source_url", "review_decision", "review_note"]
DECISION_KEYS = ["place_id", "review_id"]
CLEAN_FIELDS = [
 "raw_comment", "clean_comment_basic", "cleaning_status", "cleaning_operations", "cleaning_changed",
 "manual_decision_resolved", "manual_decision_sources", "manual_note_resolved", "teencode_tokens",
 "teencode_token_occurrences", "preprocessing_flags", "clean_text_sha256",
]
ALLOWED_DECISIONS = {
 "keep": "keep", "giữ": "keep", "giu": "keep", "giữ lại": "keep", "giu lai": "keep", "accept": "keep",
 "exclude": "exclude", "loại": "exclude", "loai": "exclude", "loại bỏ": "exclude", "loai bo": "exclude", "drop": "exclude",
 "needs_review": "needs_review", "review": "needs_review", "cần kiểm tra": "needs_review", "can kiem tra": "needs_review", "pending": "needs_review",
}


def autodetect(start: Path) -> Path:
    candidates = [
        start / "01_quality_audit" / "01_toan_bo_co_qa.csv",
        start / "01_toan_bo_co_qa.csv",
        start / "ket_qua_loc" / "valid_365_ngay_gan_nhat.csv",
        start / "input" / "valid_365_ngay_gan_nhat.csv",
        start / "valid_365_ngay_gan_nhat.csv",
    ]
    for f in candidates:
        if f.is_file():
            return f
    raise FileNotFoundError("Không tìm thấy 01_toan_bo_co_qa.csv trong F:\\XuLy hoặc thư mục hiện tại. Dùng --input để chỉ rõ đường dẫn.")


def read_csv(path: Path):
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames:
            raise ValueError(f"File CSV không có tiêu đề: {path}")
        rows = list(reader)
    return list(reader.fieldnames), rows


def csv_writer(path: Path, columns: list[str], rows):
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def normalize(text: str):
    """Minimal meaning-preserving, WITHOUT lowercasing/emoji stripping/teencode replacement."""
    text = text or ""
    ops = []
    normalized = unicodedata.normalize("NFC", text)
    if normalized != text:
        ops.append("unicode_nfc")
    stage = normalized.translate(INVISIBLE)
    # Remove C0/C1 controls except whitespace; whitespace collapsed below.
    stage2 = "".join(" " if (unicodedata.category(ch) == "Cc" and ch not in "\r\n\t") else ch for ch in stage)
    if stage2 != normalized:
        ops.append("remove_invisible_or_controls")
    squeezed = SPACE_RE.sub(" ", stage2)
    if squeezed != stage2:
        ops.append("normalize_whitespace")
    clean = squeezed.strip()
    if clean != squeezed:
        ops.append("trim_edges")
    return clean, ops


def sha256text(text: str):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256file(path: Path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def data_key(row: dict):
    return (str(row.get("place_id", "")).strip(), str(row.get("review_id", "")).strip())


def load_decision_entries(files: list[Path], valid_keys: set):
    found = collections.defaultdict(list)
    ignored = collections.Counter()
    for file in files:
        if not file or not file.is_file():
            continue
        headers, rows = read_csv(file)
        if not all(k in headers for k in DECISION_KEYS):
            raise ValueError(f"Thiếu cột place_id/review_id trong file quyết định: {file}")
        if "qa_manual_decision" not in headers:
            raise ValueError(f"Thiếu cột qa_manual_decision trong file quyết định: {file}")
        for row in rows:
            raw = (row.get("qa_manual_decision") or "").strip()
            note = (row.get("qa_manual_note") or "").strip()
            if not raw and not note:
                continue
            k = data_key(row)
            if k not in valid_keys:
                ignored["decision_key_missing_from_main"] += 1
                continue
            dec = ALLOWED_DECISIONS.get(raw.casefold(), "INVALID" if raw else "")
            found[k].append((dec, note, str(file), raw))
    return found, ignored


def resolve_decisions(key, entries):
    items = entries.get(key, [])
    decisions = set(x[0] for x in items if x[0] not in ("", "INVALID"))
    invalid = [x for x in items if x[0] == "INVALID"]
    conflict = bool(invalid) or len(decisions) > 1
    selected = (next(iter(decisions)) if len(decisions) == 1 and not conflict else "")
    sources = "; ".join(sorted(set(Path(x[2]).name for x in items)))
    notes = " | ".join(dict.fromkeys(note for _, note, _, _ in items if note))
    return selected, sources, notes, conflict, items


def read_dictionary(path: Path | None):
    if path is None:
        rows = [dict(zip(["token", "suggested_replacement", "risk_level", "reason"], rec)) for rec in SEED_ENTRIES]
        for row in rows:
            row["source_url"] = SOURCE_GIST if row["token"] in GIST_ATTESTED else ""
            row["review_decision"] = ""
            row["review_note"] = ""
        return rows
    fields, rows = read_csv(path)
    for mandatory in ("token", "suggested_replacement", "risk_level"):
        if mandatory not in fields:
            raise ValueError(f"Từ điển {path} thiếu cột {mandatory}")
    return rows


def analyze_flags(text: str):
    flags = []
    if URL_RE.search(text): flags.append("contains_url")
    if EMAIL_RE.search(text): flags.append("contains_email")
    if ENGLISH_MARKER_RE.search(text): flags.append("bilingual_marker")
    if AD_RE.search(text): flags.append("promotion_contact_keyword")
    if REPEAT_RE.search(text): flags.append("stretched_letters_4plus")
    if len(text) > 1500: flags.append("long_text_1500plus")
    return flags


def reproducible_sample(rows: list[dict], n: int, seed: int):
    rng = random.Random(seed)
    valid = [r for r in rows if r["cleaning_status"] in ("candidate_keep", "manual_keep")
             and 10 <= len(r["clean_comment_basic"]) <= 500]
    # Avoid identical text in pilot sample across the chosen set.
    unique = {}
    for r in valid:
        key = unicodedata.normalize("NFC", r["clean_comment_basic"]).casefold()
        unique.setdefault(key, r)
    rows = list(unique.values())
    teencode = [r for r in rows if r["teencode_token_occurrences"] != "0"]
    control = [r for r in rows if r["teencode_token_occurrences"] == "0"]
    rng.shuffle(teencode)
    rng.shuffle(control)
    target_tec = min(len(teencode), round(n * 0.6))
    target_ctl = min(len(control), n - target_tec)
    combined = teencode[:target_tec] + control[:target_ctl]
    rest = n - len(combined)
    if rest > 0:
        remaining = teencode[target_tec:] + control[target_ctl:]
        rng.shuffle(remaining)
        combined += remaining[:rest]
    rng.shuffle(combined)
    result = []
    for i, r in enumerate(combined, 1):
        result.append({"sample_no": i, "review_id": r.get("review_id", ""), "place_id": r.get("place_id", ""),
                       "rating_metadata_only": r.get("rating", ""), "raw_comment": r["raw_comment"],
                       "clean_comment_basic": r["clean_comment_basic"],
                       "teencode_tokens": r["teencode_tokens"],
                       "experiment_group": "teencode_candidate" if r["teencode_token_occurrences"] != "0" else "control",
                       "ai_corrected_comment": "", "meaning_preserved": "", "polarity_preserved": "",
                       "human_review_note": ""})
    return result


def markdown_report(stats, paths, token_stats, dictionary, out: Path):
    total = stats["input_rows"]
    pct = lambda n: f"{n / total * 100:.2f}%" if total else "0%"
    most = sorted(token_stats.items(), key=lambda v: (-v[1]["occurrences"], v[0]))[:22]
    lines = [
      "# TOOL 02 — BASIC CLEANING & PREPROCESSING ANALYSIS", "",
      f"- Phiên bản: `{VERSION}`",
      f"- Input: `{paths['input_path']}`",
      f"- SHA256 input: `{paths['input_sha256']}`",
      "- Nguyên tắc: **không sửa file gốc, không tự xóa bình luận, không thay teencode, không gán nhãn**.", "",
      "## 1. Kết quả phân luồng", "",
      "| Chỉ tiêu | Số dòng |", "|---|---:|",
      f"| Dữ liệu đầu vào | {total:,} |",
      f"| Ứng viên giữ (`candidate_keep`) | {stats['candidate_keep']:,} |",
      f"| Đã xác nhận giữ (`manual_keep`) | {stats['manual_keep']:,} |",
      f"| Cần kiểm tra (`needs_review`) | {stats['needs_review']:,} ({pct(stats['needs_review'])}) |",
      f"| Có quyết định loại thủ công | {stats['excluded']:,} |",
      f"| Xung đột quyết định | {stats['decision_conflicts']:,} |",
      "", "`clean_basic.csv` gồm candidate_keep và manual_keep; KHÔNG mặc định bao gồm needs_review/excluded. ",
      "`all_rows_cleaning.csv` bảo toàn mọi dòng sau khi thêm cột. Candidate_keep KHÔNG phải gold sạch.", "",
      "## 2. Chuẩn hóa văn bản", "",
      "| Chỉ số | Số dòng |", "|---|---:|",
      f"| Văn bản được thay đổi trong bản basic | {stats['changed_basic']:,} ({pct(stats['changed_basic'])}) |",
      f"| Unicode NFC | {stats['operations'].get('unicode_nfc', 0):,} |",
      f"| Khoảng trắng | {stats['operations'].get('normalize_whitespace', 0):,} |",
      f"| Xóa ký tự vô hình/điều khiển | {stats['operations'].get('remove_invisible_or_controls', 0):,} |",
      f"| Chuẩn hóa khoảng trắng ở mép | {stats['operations'].get('trim_edges', 0):,} |",
      "", "Không chuyển chữ thường, không xóa dấu/emoji, không xóa stopwords, không biến đổi từ phủ định.", "",
      "## 3. Teencode — chỉ THỐNG KÊ, chưa thay từ", "",
      f"- Có {stats['teencode_rows']:,} bình luận chứa ít nhất một ứng viên teencode không bị chặn.",
      "- `suggested_safe` chỉ có nghĩa là **gợi ý ít mơ hồ hơn**, chưa được phê duyệt tự động.",
      "- `needs_context` phải kiểm tra ngữ cảnh; `blocked` là từ tuyệt đối không được thay (ví dụ thương hiệu Highlands).", "",
      "| Token | Lượt xuất hiện | Bình luận chứa token | Gợi ý | Mức rủi ro |",
      "|---|---:|---:|---|---|",
    ]
    for term, v in most:
        d = dictionary[term]
        lines.append(f"| `{term}` | {v['occurrences']:,} | {v['rows']:,} | {d.get('suggested_replacement', '')} | {d['risk_level']} |")
    lines += [
      "", "Nguồn tham khảo:",
      f"- GitHub Gist teencode: {SOURCE_GIST}",
      f"- Mô hình sửa lỗi tiếng Việt (dự kiến ablation, **không chạy trong Tool 02**): {MODEL_CARD}",
      "", "## 4. Cảnh báo bổ sung (chỉ báo tham khảo)", "",
      "| Dấu hiệu | Số dòng |", "|---|---:|",
    ]
    for f, n in stats["preprocessing_flags"].most_common():
        lines.append(f"| {f} | {n:,} |")
    lines += [
      "", "Đây là các heuristic: có URL/hotline không đồng nghĩa quảng cáo. Không loại tự động.",
      "", "## 5. Các file đầu ra", "",
    ]
    for name, desc in [
      ("all_rows_cleaning.csv", "Tất cả review kèm cột cleaning, dùng để truy vết"),
      ("clean_basic.csv", "Ứng viên giữ sau chuẩn hóa cơ bản"),
      ("excluded_reviews.csv", "Chỉ những bản ghi bị loại theo quyết định thủ công"),
      ("needs_review.csv", "Những bản ghi có cờ QA chưa được xác nhận / xung đột"),
      ("cleaning_changes.csv", "Chi tiết review có thay đổi kỹ thuật trước/sau"),
      ("teencode_statistics.csv", "Tần suất token cùng rủi ro và ví dụ"),
      ("teencode_examples.csv", "Ví dụ review thực tế cho từng ứng viên"),
      ("teencode_dictionary_template.csv", "Danh sách từ điển đề nghị kiểm duyệt cho Tool 03"),
      ("preprocessing_review_suggestions.csv", "Các review có dấu hiệu quảng cáo/song ngữ/ký tự kéo dài để xem xét"),
      ("ai_pilot_sample.csv", "Mẫu nghiên cứu thử AI correction, không có nhãn thật"),
      ("decision_conflicts.csv", "Xung đột/giá trị không hợp lệ khi nhập quyết định"),
      ("cleaning_report.json", "Chỉ số tóm tắt và nguồn gốc dữ liệu"),
      ("cleaning_report.md", "Báo cáo này"),
    ]:
        lines.append(f"- `{name}` — {desc}")
    lines += [
      "", "## 6. Công việc thủ công tiếp theo", "",
      "1. Kiểm tra `needs_review.csv` và ghi **qa_manual_decision** tại file QA gốc `02_can_kiem_tra_thu_cong.csv` hoặc `05_mau_kiem_tra_thu_cong.csv`.",
      "2. Chạy lại Tool 02; so sánh `cleaning_report.json` giữa các phiên bản.",
      "3. Kiểm tra các đề nghị teencode trong `teencode_dictionary_template.csv`; không bật thay thế hàng loạt trước khi đánh giá.",
      "4. Kiểm tra mẫu `ai_pilot_sample.csv` khi thử mô hình AI; kiểm tra giữ nghĩa/phủ định, không lấy nó làm gold label.",
      "5. Khi gán nhãn, dùng **nội dung** và tránh leakage của các nhóm `qa_duplicate_group_id`; rating chỉ là metadata.",
      "", "## 7. Những giới hạn cần báo cáo", "",
      "- Tool **không** phát hiện mọi spam, near-duplicate, lỗi chính tả hay ngôn ngữ.",
      "- Từ điển là gợi ý được biên soạn có chọn lọc dựa trên tài liệu, không phải gold teencode; chưa kiểm định ở quy mô tập dữ liệu.",
      "- Mẫu AI pilot được chọn có chủ đích (60% ứng viên teencode khi đủ mẫu), **không đại diện ngẫu nhiên** cho toàn bộ 21.723 review.",
      "- Không dùng sentiment_weak_label hay rating để tạo nhãn chuẩn.", "",
    ]
    (out / "cleaning_report.md").write_text("\n".join(lines), encoding="utf-8")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Tool 02: làm sạch kỹ thuật và khảo sát teencode (không tự thay từ)")
    parser.add_argument("--input", type=Path, help="Đường dẫn 01_toan_bo_co_qa.csv")
    parser.add_argument("--output", type=Path, help="Thư mục kết quả, mặc định F:\\XuLy\\02_cleaning")
    parser.add_argument("--qa-queue", type=Path, help="File 02_can_kiem_tra_thu_cong.csv nếu đã ghi quyết định")
    parser.add_argument("--qa-sample", type=Path, help="File 05_mau_kiem_tra_thu_cong.csv nếu đã ghi quyết định")
    parser.add_argument("--dictionary", type=Path, help="CSV teencode tự chọn (KHÔNG tự thay từ)")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--pilot-size", type=int, default=120)
    args = parser.parse_args(argv)

    script_dir = Path(__file__).resolve().parent
    cwd = Path.cwd().resolve()
    if args.input is not None:
        input_path = args.input.resolve()
    else:
        roots = [cwd, script_dir]
        input_path = next((autodetect(p) for p in roots if any((p / rel).exists() for rel in
             ("01_quality_audit/01_toan_bo_co_qa.csv", "01_toan_bo_co_qa.csv",
              "ket_qua_loc/valid_365_ngay_gan_nhat.csv", "input/valid_365_ngay_gan_nhat.csv",
              "valid_365_ngay_gan_nhat.csv"))), None)
        if input_path is None:
            raise FileNotFoundError("Không tìm thấy CSV đầu vào. Đặt tool ở F:\\XuLy hoặc sử dụng --input.")
    if not input_path.is_file():
        raise FileNotFoundError(input_path)
    if input_path.name == "01_toan_bo_co_qa.csv" and input_path.parent.name == "01_quality_audit":
        root = input_path.parent.parent
        qa_dir = input_path.parent
    else:
        root = input_path.parent
        qa_dir = root / "01_quality_audit" if (root / "01_quality_audit").is_dir() else root
    output = (args.output.resolve() if args.output else root / "02_cleaning").resolve()
    if input_path.parent == output:
        raise ValueError("Output không được trùng thư mục chứa input để tránh ghi đè nhầm")
    output.mkdir(parents=True, exist_ok=True)
    q = args.qa_queue.resolve() if args.qa_queue else qa_dir / "02_can_kiem_tra_thu_cong.csv"
    s = args.qa_sample.resolve() if args.qa_sample else qa_dir / "05_mau_kiem_tra_thu_cong.csv"
    for p in (input_path, q, s):
        if p.is_file() and p.parent == output:
            raise ValueError(f"Đường dẫn đầu vào nằm trong output: {p}. Không dùng output CSV làm file quyết định.")
    dict_path = (args.dictionary.resolve() if args.dictionary else
                 script_dir / "teencode_dictionary_seed.csv" if (script_dir / "teencode_dictionary_seed.csv").is_file() else None)
    dictionary_rows = read_dictionary(dict_path)
    dictionary = {}
    for r in dictionary_rows:
        term = (r.get("token") or "").strip().casefold()
        if not term or term in dictionary:
            raise ValueError(f"Token teencode trống hoặc trùng: {term!r}")
        if not TOKEN_RE.fullmatch(term):
            raise ValueError(f"Token từ điển không hợp lệ: {term!r}. Chỉ hỗ trợ token đơn.")
        risk = (r.get("risk_level") or "").strip()
        if risk not in ("suggested_safe", "needs_context", "blocked"):
            raise ValueError(f"risk_level không hợp lệ cho token {term}")
        dictionary[term] = {**r, "token": term, "risk_level": risk}

    headers, input_rows = read_csv(input_path)
    required = ("place_id", "review_id", "comment")
    for col in required:
        if col not in headers:
            raise ValueError(f"Thiếu cột bắt buộc {col} trong {input_path}")
    keys = [data_key(row) for row in input_rows]
    if any(not all(key) for key in keys):
        raise ValueError("Có dòng thiếu place_id/review_id. Cần xử lý QA trước")
    if len(set(keys)) != len(keys):
        raise ValueError("Input có khóa (place_id, review_id) trùng. Chạy Tool 01 trước khi cleaning")
    decision_files = [input_path]
    for x in (q, s):
        if x.is_file() and x.resolve() != input_path.resolve():
            decision_files.append(x)
    decisions, ignored = load_decision_entries(decision_files, set(keys))

    full_rows, accepted, excluded, pending, changed, extra_suspects, conflicts = [], [], [], [], [], [], []
    token_stats = collections.defaultdict(lambda: {"occurrences": 0, "rows": 0})
    token_examples = collections.defaultdict(list)
    stat = collections.Counter()
    ops_freq, flags_freq = collections.Counter(), collections.Counter()
    clean_columns = headers + [f for f in CLEAN_FIELDS if f not in headers]

    for i, src in enumerate(input_rows, 1):
        row = dict(src)
        original = row.get("comment", "") or ""
        basic, ops = normalize(original)
        decision, decision_sources, note, conflict, items = resolve_decisions(data_key(row), decisions)
        if conflict:
            conflicts.append({"place_id": row["place_id"], "review_id": row["review_id"],
                              "entries": " | ".join(f"{Path(p).name}:{raw}" for _, _, p, raw in items),
                              "reason": "invalid_choice_or_disagreement"})
        if conflict or decision == "needs_review" or row.get("qa_status") == "needs_manual_review" and not decision:
            status = "needs_review"
        elif decision == "exclude":
            status = "excluded"
        elif decision == "keep":
            status = "manual_keep"
        else:
            status = "candidate_keep"
        if not basic:
            status = "needs_review"  # do not silently discard empty after cleanup
        flags = analyze_flags(original)
        hits = [m.group(0).casefold() for m in TOKEN_RE.finditer(original)]
        found_all = collections.Counter(w for w in hits if w in dictionary)
        found = {k: n for k, n in found_all.items() if dictionary[k]["risk_level"] != "blocked"}
        for token, n in found_all.items():
            token_stats[token]["occurrences"] += n
            token_stats[token]["rows"] += 1
            samples = token_examples[token]
            if len(samples) < 4:
                samples.append({"token": token, "review_id": row["review_id"],
                                "place_id": row["place_id"], "rating_metadata_only": row.get("rating", ""),
                                "comment_excerpt": (original[:220] + "…") if len(original) > 220 else original})
        if found:
            stat["teencode_rows"] += 1
        if basic != original:
            stat["changed_basic"] += 1
            changed.append({"place_id": row["place_id"], "review_id": row["review_id"],
                            "raw_comment": original, "clean_comment_basic": basic,
                            "cleaning_operations": ";".join(ops)})
        ops_freq.update(ops)
        flags_freq.update(flags)
        if flags:
            extra_suspects.append({"place_id": row["place_id"], "review_id": row["review_id"],
                                   "rating_metadata_only": row.get("rating", ""),
                                   "preprocessing_flags": ";".join(flags),
                                   "qa_status": row.get("qa_status", ""),
                                   "cleaning_status": status,
                                   "raw_comment_excerpt": (original[:320] + "…") if len(original) > 320 else original})
        row.update({
            "raw_comment": original,
            "clean_comment_basic": basic,
            "cleaning_status": status,
            "cleaning_operations": ";".join(ops),
            "cleaning_changed": "True" if basic != original else "False",
            "manual_decision_resolved": decision,
            "manual_decision_sources": decision_sources,
            "manual_note_resolved": note,
            "teencode_tokens": ";".join(sorted(found)),
            "teencode_token_occurrences": str(sum(found.values())),
            "preprocessing_flags": ";".join(flags),
            "clean_text_sha256": sha256text(basic),
        })
        full_rows.append(row)
        stat[status] += 1
        if status in ("candidate_keep", "manual_keep"):
            accepted.append(row)
        elif status == "excluded":
            excluded.append(row)
        else:
            pending.append(row)
    stat["input_rows"] = len(input_rows)
    stat["decision_conflicts"] = len(conflicts)
    stat["operations"] = ops_freq
    stat["preprocessing_flags"] = flags_freq

    csv_writer(output / "all_rows_cleaning.csv", clean_columns, full_rows)
    csv_writer(output / "clean_basic.csv", clean_columns, accepted)
    csv_writer(output / "excluded_reviews.csv", clean_columns, excluded)
    csv_writer(output / "needs_review.csv", clean_columns, pending)
    csv_writer(output / "cleaning_changes.csv", ["place_id", "review_id", "raw_comment", "clean_comment_basic", "cleaning_operations"], changed)
    dic_rows = [dictionary[k] for k in sorted(dictionary)]
    csv_writer(output / "teencode_dictionary_template.csv", SUGGESTED_FIELDS, dic_rows)
    token_table = []
    for token, counters in sorted(token_stats.items(), key=lambda x: (-x[1]["occurrences"], x[0])):
        d = dictionary[token]
        token_table.append({"token": token, "occurrences": counters["occurrences"], "rows": counters["rows"],
                            "suggested_replacement": d.get("suggested_replacement", ""),
                            "risk_level": d["risk_level"], "reason": d.get("reason", ""),
                            "source_url": d.get("source_url", "")})
    csv_writer(output / "teencode_statistics.csv", ["token", "occurrences", "rows", "suggested_replacement", "risk_level", "reason", "source_url"], token_table)
    csv_writer(output / "teencode_examples.csv", ["token", "review_id", "place_id", "rating_metadata_only", "comment_excerpt"],
               [x for token in sorted(token_examples) for x in token_examples[token]])
    csv_writer(output / "preprocessing_review_suggestions.csv", ["place_id", "review_id", "rating_metadata_only", "preprocessing_flags", "qa_status", "cleaning_status", "raw_comment_excerpt"], extra_suspects)
    ai_sample = reproducible_sample(full_rows, args.pilot_size, args.seed)
    pilot_cols = ["sample_no", "review_id", "place_id", "rating_metadata_only", "raw_comment", "clean_comment_basic", "teencode_tokens", "experiment_group", "ai_corrected_comment", "meaning_preserved", "polarity_preserved", "human_review_note"]
    csv_writer(output / "ai_pilot_sample.csv", pilot_cols, ai_sample)
    csv_writer(output / "decision_conflicts.csv", ["place_id", "review_id", "entries", "reason"], conflicts)

    report = {
        "tool_version": VERSION,
        "generated_at_local": datetime.now().astimezone().isoformat(timespec="seconds"),
        "input_file": str(input_path), "input_sha256": sha256file(input_path),
        "qa_decision_files_used": [str(p) for p in decision_files],
        "input_rows": stat["input_rows"],
        "candidate_keep": stat["candidate_keep"], "manual_keep": stat["manual_keep"],
        "clean_basic_rows": len(accepted), "excluded": stat["excluded"],
        "needs_review": stat["needs_review"], "decision_conflicts": stat["decision_conflicts"],
        "changed_basic": stat["changed_basic"], "operations": dict(ops_freq),
        "teencode_rows": stat["teencode_rows"], "unique_teencode_tokens_found": len([k for k in token_stats if dictionary[k]["risk_level"] != "blocked"]),
        "preprocessing_flags": dict(flags_freq), "additional_preprocessing_suspicions": len(extra_suspects),
        "pilot_sample_size": len(ai_sample), "ignored_manual_decisions": dict(ignored),
        "token_occurrences": {k: dict(v) for k, v in token_stats.items()},
        "notes": ["No sentiment labeling; rating is metadata only", "No automatic teencode replacement", "No AI model run", "Potential spam flags are informational only", "No deletion of source data"],
        "references": [SOURCE_GIST, MODEL_CARD],
    }
    (output / "cleaning_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    markdown_report(stat, {"input_path": input_path, "input_sha256": report["input_sha256"]}, token_stats, dictionary, output)

    if stat["input_rows"] != len(accepted) + len(excluded) + len(pending):
        raise AssertionError("Lỗi mất dữ liệu trong phân luồng")
    print(f"[TOOL 02] input={stat['input_rows']} | clean_basic={len(accepted)} | pending={len(pending)} | excluded={len(excluded)}")
    print(f"[TOOL 02] changed={stat['changed_basic']} | teencode_rows={stat['teencode_rows']} | conflicts={len(conflicts)} | AI_pilot={len(ai_sample)}")
    print(f"[TOOL 02] output={output}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError, AssertionError) as exc:
        print(f"[TOOL 02 ERROR] {exc}", file=sys.stderr)
        sys.exit(1)
