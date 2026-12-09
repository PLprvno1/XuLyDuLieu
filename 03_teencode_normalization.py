#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""Tool 03 - auditable, human-approved Vietnamese teencode normalization.

Python >= 3.9; standard library only. The input CSV is read only.

Default Windows usage (script placed in F:\XuLy):
    py .\03_teencode_normalization.py

First run creates 03_teencode/teencode_approvals.csv and
03_teencode/context_approvals.csv. Only approved decisions are applied.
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
from datetime import datetime, timezone
from pathlib import Path

VERSION = "3.0.0"
TOKEN_RE = re.compile(r"[^\W_]+(?:['’][^\W_]+)*", re.UNICODE)
PROTECTED_RE = re.compile(
    r"(?:https?://|www\.)\S+|\b[\w.+-]+@[\w.-]+\.[a-z]{2,}\b|(?<!\w)[@#][\w_]+|\b[\w.-]+\.(?:com|vn|net|org|io|edu)(?:/\S*)?",
    re.IGNORECASE | re.UNICODE,
)
RISK_LEVELS = {"suggested_safe", "needs_context", "blocked"}
DECISIONS = {"", "approve", "reject", "hold"}
APPROVAL_FIELDS = [
    "place_id", "review_id", "text_sha256", "start", "end", "token",
    "suggested_replacement", "context_excerpt", "review_decision", "review_note",
]
CHANGE_FIELDS = [
    "place_id", "review_id", "qa_row_number", "start", "end", "original_token",
    "replacement", "approval_type", "context_before", "context_after", "text_sha256",
]
STATS_FIELDS = [
    "token", "replacement", "risk_level", "review_decision", "occurrences", "review_count",
    "applied_occurrences", "skipped_occurrences", "example_context",
]
PREVIEW_FIELDS = ["token", "suggested_replacement", "risk_level", "review_decision", "review_id", "place_id", "before_example", "after_example_one_token", "notice"]
PILOT_FIELDS = ["review_id", "place_id", "raw_comment", "clean_comment_basic", "clean_comment_teencode", "teencode_changed", "teencode_change_count", "review_meaning_preserved", "review_polarity_preserved", "review_note"]


def sha256_bytes(path: Path) -> str:
    dig = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            dig.update(chunk)
    return dig.hexdigest()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def read_csv(path: Path, required=()):
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        columns = reader.fieldnames or []
        missing = [x for x in required if x not in columns]
        if missing:
            raise ValueError(f"File {path.name} thiếu các cột: {', '.join(missing)}")
        data = list(reader)
    return columns, data


def write_csv(path: Path, headers, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=headers, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def locate_file(candidates, description):
    for path in candidates:
        if path.is_file():
            return path
    raise FileNotFoundError(f"Không tìm thấy {description}. Đã tìm ở: " + "; ".join(map(str, candidates)))


def prep_dictionary(template: Path, work: Path, explicit: bool):
    if explicit:
        if not template.is_file():
            raise FileNotFoundError(f"Không thấy file từ điển: {template}")
        return template, False
    if work.is_file():
        return work, False
    cols, rows = read_csv(template, ("token", "suggested_replacement", "risk_level"))
    if "review_decision" not in cols:
        cols.append("review_decision")
    if "review_note" not in cols:
        cols.append("review_note")
    for row in rows:
        row["review_decision"] = ""  # always start with no human approvals
        row.setdefault("review_note", "")
    write_csv(work, cols, rows)
    return work, True


def load_rules(path: Path):
    cols, rows = read_csv(path, ("token", "suggested_replacement", "risk_level", "review_decision"))
    rules = {}
    errors = []
    for line, row in enumerate(rows, 2):
        token = unicodedata.normalize("NFC", row["token"].strip()).casefold()
        replacement = unicodedata.normalize("NFC", row["suggested_replacement"].strip())
        risk = row["risk_level"].strip().lower()
        decision = row["review_decision"].strip().lower()
        if not token or not TOKEN_RE.fullmatch(token) or " " in token:
            errors.append(f"dòng {line}: token không hợp lệ ({token!r})")
        if token in rules:
            errors.append(f"dòng {line}: token trùng ({token!r})")
        if risk not in RISK_LEVELS:
            errors.append(f"dòng {line}: risk_level không hợp lệ ({risk!r})")
        if decision not in DECISIONS:
            errors.append(f"dòng {line}: review_decision chỉ nhận approve/reject/hold/để trống")
        if decision == "approve" and risk == "blocked":
            errors.append(f"dòng {line}: từ '{token}' bị khóa, không thể duyệt thay thế")
        if decision == "approve" and not replacement:
            errors.append(f"dòng {line}: từ '{token}' không có suggested_replacement")
        if replacement and "\n" in replacement:
            errors.append(f"dòng {line}: replacement chứa xuống dòng")
        rules[token] = {"token": token, "replacement": replacement, "risk": risk, "decision": decision, "row": row}
    if errors:
        raise ValueError("Từ điển không hợp lệ:\n  - " + "\n  - ".join(errors[:20]))
    return rules


def protected_intervals(text: str):
    return [(m.start(), m.end()) for m in PROTECTED_RE.finditer(text)]


def protected_token(start, end, intervals):
    return any(start < high and end > low for low, high in intervals)


def excerpt(text: str, start: int, end: int, radius=62):
    left = max(0, start - radius)
    right = min(len(text), end + radius)
    return ("…" if left else "") + text[left:right].replace("\n", " ") + ("…" if right < len(text) else "")


def format_replacement(original: str, replacement: str):
    if original.isupper() and len(original) > 1:
        return replacement.upper()
    if original[:1].isupper():
        return replacement[:1].upper() + replacement[1:]
    return replacement


def key_for_occurrence(place_id, review_id, text_hash, start, end, token):
    return (place_id, review_id, text_hash, str(start), str(end), token.casefold())


def load_context_approvals(path: Path, candidates: dict):
    if not path.exists():
        return {}, [], False
    _, entries = read_csv(path, APPROVAL_FIELDS)
    approved = {}
    errors = []
    for n, item in enumerate(entries, 2):
        choice = (item["review_decision"] or "").strip().lower()
        if choice not in DECISIONS:
            errors.append(f"dòng {n}: quyết định '{choice}' không hợp lệ")
            continue
        if choice != "approve":
            continue
        key = key_for_occurrence(item["place_id"], item["review_id"], item["text_sha256"], item["start"], item["end"], item["token"])
        found = candidates.get(key)
        if found is None:
            errors.append(f"dòng {n}: duyệt không khớp dữ liệu hiện hành: {item['review_id']} / {item['token']}")
            continue
        if item["suggested_replacement"] != found["suggested_replacement"]:
            errors.append(f"dòng {n}: replacement khác từ điển: {item['token']}")
            continue
        if key in approved:
            errors.append(f"dòng {n}: một vị trí được duyệt hai lần")
            continue
        approved[key] = found
    return approved, errors, True


def main():
    cli = argparse.ArgumentParser(description="Tool 03: duyệt và thay teencode an toàn, không sửa dữ liệu nguồn")
    cli.add_argument("--input", type=Path, help="clean_basic.csv của Tool 02")
    cli.add_argument("--dictionary", type=Path, help="File dictionary đã chỉnh, chỉ cần khi dùng đường dẫn tùy chỉnh")
    cli.add_argument("--output", type=Path, help="Thư mục xuất, mặc định 03_teencode cạnh script")
    cli.add_argument("--pilot-size", type=int, default=120, help="Số review lấy mẫu đối chứng (mặc định 120)")
    cli.add_argument("--seed", type=int, default=42)
    args = cli.parse_args()
    if args.pilot_size < 0:
        cli.error("--pilot-size phải >= 0")
    base = Path(__file__).resolve().parent
    source = args.input or locate_file([
        base / "02_cleaning" / "clean_basic.csv",
        base / "clean_basic.csv",
    ], "clean_basic.csv")
    output = args.output or base / "03_teencode"
    if output.resolve() == source.resolve() or output.resolve() == source.parent.resolve():
        raise ValueError("Thư mục đầu ra phải riêng, không ghi chung thư mục đầu vào")
    output.mkdir(parents=True, exist_ok=True)
    if args.dictionary:
        dict_template = args.dictionary
    else:
        dict_template = locate_file([
            base / "02_cleaning" / "teencode_dictionary_template.csv",
            base / "teencode_dictionary_template.csv",
            base / "teencode_dictionary_seed.csv",
        ], "teencode_dictionary_template.csv (lần đầu)") if not (output / "teencode_approvals.csv").is_file() else output / "teencode_approvals.csv"
    dic, dict_created = prep_dictionary(dict_template, output / "teencode_approvals.csv", args.dictionary is not None)
    rules = load_rules(dic)
    fields, rows = read_csv(source, ("place_id", "review_id", "raw_comment", "clean_comment_basic"))
    ids = [(r["place_id"], r["review_id"]) for r in rows]
    if len(set(ids)) != len(ids):
        raise ValueError("Input có cặp place_id / review_id trùng; cần xử lý trước")
    if any(not r["review_id"] for r in rows):
        raise ValueError("Có dòng thiếu review_id")
    # First pass: build a stable token-level candidate index against *unmodified basic text*.
    scan = []
    context_candidates = {}
    token_hits = collections.Counter()
    token_row_hits = collections.Counter()
    token_examples = {}
    candidate_context_rows = []
    safe_previews = []
    safe_preview_counts = collections.Counter()
    for record in rows:
        text = record["clean_comment_basic"]
        protected = protected_intervals(text)
        matches = []
        seen_tokens = set()
        fingerprint = sha256_text(text)
        for m in TOKEN_RE.finditer(text):
            token = m.group(0).casefold()
            rule = rules.get(token)
            if not rule or protected_token(m.start(), m.end(), protected):
                continue
            token_hits[token] += 1
            seen_tokens.add(token)
            token_examples.setdefault(token, excerpt(text, m.start(), m.end()))
            match = {"token": token, "original": m.group(0), "start": m.start(), "end": m.end(), "rule": rule, "hash": fingerprint}
            matches.append(match)
            if rule["risk"] == "needs_context" and rule["replacement"]:
                candidate = {
                    "place_id": record["place_id"], "review_id": record["review_id"],
                    "text_sha256": fingerprint, "start": str(m.start()), "end": str(m.end()),
                    "token": m.group(0), "suggested_replacement": rule["replacement"],
                    "context_excerpt": excerpt(text, m.start(), m.end()),
                    "review_decision": "", "review_note": "",
                }
                key = key_for_occurrence(candidate["place_id"], candidate["review_id"], fingerprint, m.start(), m.end(), m.group(0))
                if key in context_candidates:
                    raise AssertionError("Candidate position duplicate")
                context_candidates[key] = candidate
                candidate_context_rows.append(candidate)
            elif rule["risk"] == "suggested_safe" and rule["replacement"] and safe_preview_counts[token] < 3:
                preview_text = text[:m.start()] + format_replacement(m.group(0), rule["replacement"]) + text[m.end():]
                safe_preview_counts[token] += 1
                safe_previews.append({
                    "token": token, "suggested_replacement": rule["replacement"],
                    "risk_level": rule["risk"], "review_decision": rule["decision"],
                    "review_id": record["review_id"], "place_id": record["place_id"],
                    "before_example": excerpt(text, m.start(), m.end(), 90),
                    "after_example_one_token": excerpt(preview_text, m.start(), m.start()+len(rule["replacement"]), 90),
                    "notice": "Chỉ xem trước MỘT lần thay, không tự động áp dụng",
                })
        for token in seen_tokens:
            token_row_hits[token] += 1
        scan.append((record, matches))
    context_path = output / "context_approvals.csv"
    selected_context, approval_errors, existing_context = load_context_approvals(context_path, context_candidates)
    if approval_errors:
        raise ValueError("File duyệt theo vị trí có lỗi; chưa thay đổi dữ liệu đầu ra:\n  - " + "\n  - ".join(approval_errors[:20]))
    if not existing_context:
        write_csv(context_path, APPROVAL_FIELDS, candidate_context_rows)
    else:
        known_keys = set()
        _, old_items = read_csv(context_path, APPROVAL_FIELDS)
        for item in old_items:
            known_keys.add(key_for_occurrence(item["place_id"], item["review_id"], item["text_sha256"], item["start"], item["end"], item["token"]))
        new_candidates = [x for key, x in context_candidates.items() if key not in known_keys]
        write_csv(output / "context_new_candidates.csv", APPROVAL_FIELDS, new_candidates)
    # Second pass: apply only explicitly authorized rules; rebuild strings once from original offsets.
    cleaned = []
    changed_rows = 0
    applied = collections.Counter()
    applied_type = collections.Counter()
    change_log = []
    change_tokens = set()
    for record, matches in scan:
        text = record["clean_comment_basic"]
        pieces = []
        changes = []
        cursor = 0
        shift = 0
        row_log_start = len(change_log)
        unresolved_tokens = set()
        for m in matches:
            rule = m["rule"]
            allowed = False
            approval_type = ""
            if rule["risk"] == "suggested_safe" and rule["decision"] == "approve":
                allowed = True
                approval_type = "dictionary_human_approved"
            elif rule["risk"] == "needs_context":
                key = key_for_occurrence(record["place_id"], record["review_id"], m["hash"], m["start"], m["end"], m["original"])
                if key in selected_context:
                    allowed = True
                    approval_type = "specific_position_human_approved"
            replacement = format_replacement(m["original"], rule["replacement"])
            if not allowed or replacement == m["original"]:
                if rule["risk"] != "blocked" and rule["decision"] != "reject":
                    unresolved_tokens.add(m["token"])
                continue
            assert m["start"] >= cursor
            pieces.append(text[cursor:m["start"]])
            pieces.append(replacement)
            cursor = m["end"]
            applied[m["token"]] += 1
            applied_type[approval_type] += 1
            change_tokens.add(m["token"])
            changes.append(m["token"])
            new_start = m["start"] + shift
            shift += len(replacement) - (m["end"] - m["start"])
            change_log.append({
                "place_id": record["place_id"], "review_id": record["review_id"],
                "qa_row_number": record.get("qa_row_number", ""), "start": m["start"], "end": m["end"],
                "original_token": m["original"], "replacement": replacement, "approval_type": approval_type,
                "context_before": excerpt(text, m["start"], m["end"]),
                "context_after": str(new_start), "text_sha256": m["hash"],
            })
        pieces.append(text[cursor:])
        new_text = "".join(pieces)
        for log_entry in change_log[row_log_start:]:
            new_start = int(log_entry["context_after"])
            log_entry["context_after"] = excerpt(new_text, new_start, new_start + len(log_entry["replacement"]))
        result = dict(record)
        result.update({
            "clean_comment_teencode": new_text,
            "teencode_changed": str(new_text != text),
            "teencode_change_count": str(len(changes)),
            "teencode_applied_tokens": ";".join(sorted(set(changes))),
            "teencode_unresolved_tokens": ";".join(sorted(unresolved_tokens)),
            "teencode_text_sha256": sha256_text(new_text),
        })
        cleaned.append(result)
        if new_text != text:
            changed_rows += 1
    if len(rows) != len(cleaned):
        raise AssertionError("Mất dòng dữ liệu")
    for a, b in zip(rows, cleaned):
        for field in fields:
            if a[field] != b[field]:
                raise AssertionError("Một cột gốc đã bị thay đổi: " + field)
    if sum(int(row["teencode_change_count"]) for row in cleaned) != len(change_log):
        raise AssertionError("Số thay thế không đồng nhất")
    out_fields = fields + [
        "clean_comment_teencode", "teencode_changed", "teencode_change_count",
        "teencode_applied_tokens", "teencode_unresolved_tokens", "teencode_text_sha256",
    ]
    write_csv(output / "clean_teencode.csv", out_fields, cleaned)
    write_csv(output / "teencode_change_log.csv", CHANGE_FIELDS, change_log)
    token_summary = []
    for token, rule in sorted(rules.items(), key=lambda x: (-token_hits[x[0]], x[0])):
        token_summary.append({
            "token": token, "replacement": rule["replacement"], "risk_level": rule["risk"],
            "review_decision": rule["decision"], "occurrences": token_hits[token],
            "review_count": token_row_hits[token], "applied_occurrences": applied[token],
            "skipped_occurrences": token_hits[token]-applied[token],
            "example_context": token_examples.get(token, ""),
        })
    write_csv(output / "teencode_token_summary.csv", STATS_FIELDS, token_summary)
    write_csv(output / "teencode_preview_not_applied.csv", PREVIEW_FIELDS, safe_previews)
    # Deterministic pilot: separate changed and unchanged strata, not population representative.
    rnd = random.Random(args.seed)
    changed = [r for r in cleaned if r["teencode_changed"] == "True"]
    unchanged = [r for r in cleaned if r["teencode_changed"] == "False"]
    rnd.shuffle(changed)
    rnd.shuffle(unchanged)
    n_a = min(len(changed), args.pilot_size // 2)
    n_b = min(len(unchanged), args.pilot_size - n_a)
    leftover = args.pilot_size - n_a - n_b
    if leftover > 0:
        extra = min(len(changed)-n_a, leftover)
        n_a += extra
        leftover -= extra
        n_b += min(len(unchanged)-n_b, leftover)
    chosen = changed[:n_a] + unchanged[:n_b]
    rnd.shuffle(chosen)
    pilot_rows = [{
        "review_id": r["review_id"], "place_id": r["place_id"],
        "raw_comment": r["raw_comment"], "clean_comment_basic": r["clean_comment_basic"],
        "clean_comment_teencode": r["clean_comment_teencode"],
        "teencode_changed": r["teencode_changed"], "teencode_change_count": r["teencode_change_count"],
        "review_meaning_preserved": "", "review_polarity_preserved": "", "review_note": "",
    } for r in chosen]
    write_csv(output / "teencode_pilot_validation.csv", PILOT_FIELDS, pilot_rows)
    stats = {
        "tool_version": VERSION, "generated_utc": datetime.now(timezone.utc).isoformat(),
        "input_file": str(source), "input_sha256": sha256_bytes(source),
        "dictionary_file": str(dic), "dictionary_sha256": sha256_bytes(dic),
        "context_approval_file": str(context_path), "context_approval_sha256": sha256_bytes(context_path),
        "input_rows": len(rows), "output_rows": len(cleaned),
        "changed_rows": changed_rows, "changed_rate_percent": round(100*changed_rows/len(rows), 3) if rows else 0,
        "replacement_occurrences": len(change_log), "applied_by_approval_type": dict(applied_type),
        "total_dictionary_tokens": len(rules),
        "dictionary_approved_safe_tokens": sorted(token for token, r in rules.items() if r["decision"] == "approve" and r["risk"] == "suggested_safe"),
        "context_approved_occurrences": len(selected_context),
        "context_candidate_occurrences": len(context_candidates),
        "candidate_teencode_rows": sum(bool(m) for _, m in scan),
        "pilot_rows": len(pilot_rows), "pilot_changed_rows": n_a,
        "qa_pending_outside_clean_basic": "Tool 03 chỉ đọc clean_basic.csv (thường không chứa 118 review chưa duyệt)",
        "no_auto_approval": True,
        "original_columns_unchanged": True,
        "notes": [
            "suggested_safe không đồng nghĩa đã được phê duyệt",
            "needs_context chỉ sửa từng vị trí có quyết định approve và hash khớp",
            "blocked tuyệt đối không sửa",
            "Không gán nhãn cảm xúc; không xóa dữ liệu trùng hoặc review ngắn",
            "Mẫu pilot được chọn có chủ đích, không đại diện toàn bộ tập dữ liệu",
        ],
    }
    (output / "teencode_report.json").write_text(json.dumps(stats, indent=2, ensure_ascii=False), encoding="utf-8")
    report = f"""# TOOL 03 — CHUẨN HÓA TEENCODE CÓ KIỂM DUYỆT

- Phiên bản: `{VERSION}`
- File đầu vào: `{source}`
- SHA256 nguồn: `{stats['input_sha256']}`
- Từ điển đang sử dụng: `{dic}`
- **Không tự phê duyệt mapping; không sửa `comment`, `raw_comment` hoặc `clean_comment_basic`.**

## Kết quả

| Chỉ tiêu | Số lượng |
|---|---:|
| Review đầu vào / đầu ra | {len(rows)} / {len(cleaned)} |
| Review có thay đổi | {changed_rows} |
| Số lần thay token | {len(change_log)} |
| Mapping an toàn đã được người duyệt | {len(stats['dictionary_approved_safe_tokens'])} |
| Vị trí đa nghĩa đã được người duyệt | {len(selected_context)} |
| Vị trí đa nghĩa đang được liệt kê để duyệt | {len(context_candidates)} |
| Dòng mẫu kiểm tra trước/sau | {len(pilot_rows)} |

## Nguyên tắc quan trọng

1. `suggested_safe` là **đề xuất**, không phải phê duyệt. Chỉ thay nếu `review_decision=approve` trong `teencode_approvals.csv`.
2. `needs_context` không được thay toàn cục, **kể cả khi** trong từ điển ghi `approve`. Chỉ áp dụng nếu duyệt đúng dòng và vị trí trong `context_approvals.csv`.
3. `blocked` bị cấm thay thế. URL/email/@mention/#hashtag được bảo vệ; không thay các phần nằm trong chúng.
4. Chỉ sử dụng cột `clean_comment_teencode` làm biến thể thí nghiệm. Không coi dữ liệu này là nhãn cảm xúc chuẩn.
5. `context_approvals.csv` và `teencode_approvals.csv` được tạo trong lần đầu **và không bị ghi đè khi chạy lại**. Nếu dữ liệu đầu vào thay đổi, duyệt theo vị trí có hash cũ sẽ bị từ chối.

## Hướng dẫn tiếp

1. Mở `teencode_approvals.csv`; xem `teencode_token_summary.csv` và `teencode_preview_not_applied.csv`. Chỉ đánh `approve` cho dòng `suggested_safe` đã kiểm tra; các dòng đa nghĩa giữ trống/`hold`.
2. Mở `context_approvals.csv`, lọc `token` (ví dụ `nv`, `vs`, `k`), đánh `approve` **từng vị trí** mà nghĩa đúng. Không sửa cột khóa, offset, checksum hoặc replacement.
3. Chạy lại script để tạo `clean_teencode.csv`. Duyệt thêm mẫu `teencode_pilot_validation.csv` về `review_meaning_preserved` và `review_polarity_preserved` (thủ công); không chép quyết định pilot vào file đầu vào.
4. Kiểm tra `teencode_change_log.csv` và thống kê. Chỉ sau đó mới thử TF-IDF × 4 mô hình so sánh Basic / Teencode trên cùng bộ gold.

## Các file xuất

- `teencode_approvals.csv` — nơi chỉnh quyết định phê duyệt mapping, không ghi đè
- `context_approvals.csv` — nơi phê duyệt từng vị trí trong câu, không ghi đè
- `clean_teencode.csv` — đủ review đầu vào với 6 cột mới
- `teencode_change_log.csv` — từng lần thay thế có vị trí và căn cứ phê duyệt
- `teencode_token_summary.csv` — số lần xuất hiện/được áp dụng/chưa áp dụng
- `teencode_preview_not_applied.csv` — xem trước gợi ý, không phải file đã sửa
- `teencode_pilot_validation.csv` — mẫu kiểm tra bảo toàn nghĩa và cảm xúc
- `teencode_report.json` / `teencode_report.md` — báo cáo tái lập
"""
    (output / "teencode_report.md").write_text(report, encoding="utf-8")
    print("[TOOL 03] INPUT:", source)
    print("[TOOL 03] DICTIONARY:", dic)
    print("[TOOL 03] OUTPUT:", output)
    print(f"[TOOL 03] rows={len(rows)} changed={changed_rows} replacements={len(change_log)} context_pending={len(context_candidates)-len(selected_context)}")
    if dict_created:
        print("[ACTION] Đã tạo teencode_approvals.csv. Hãy duyệt mapping trước khi mong đợi dữ liệu đổi.")
    if not existing_context:
        print("[ACTION] Đã tạo context_approvals.csv. Chỉ duyệt từng vị trí đa nghĩa cần thiết.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, FileNotFoundError, OSError) as exc:
        print("[ERROR]", exc, file=sys.stderr)
        sys.exit(2)
