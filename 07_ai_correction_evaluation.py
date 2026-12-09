#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Tool 07 — Evaluation of manually reviewed Vietnamese AI text correction.

Standard library only. This is an OFFLINE, READ-ONLY evaluation of Tool 06 output.
It does not correct text, create sentiment labels, or train classifiers.

Run (Windows):
    py F:\\XuLy\\07_ai_correction_evaluation.py
    py F:\\XuLy\\07_ai_correction_evaluation.py --input "F:\\XuLy\\06_human_review\\ai_human_review.csv"

Outputs UTF-8-SIG CSV files (Excel friendly), Markdown and JSON.
"""
from __future__ import annotations
import argparse
import collections
import csv
import datetime as dt
import hashlib
import json
import re
import sys
from pathlib import Path

VERSION = "1.0.0"
DEFAULT_INPUT = Path(r"F:\XuLy\06_human_review\ai_human_review.csv")
DEFAULT_OUTPUT = Path(r"F:\XuLy\07_ai_evaluation")
DEFAULT_TOOL06_SUMMARY = Path(r"F:\XuLy\06_human_review\human_review_report.json")

REQUIRED = {
    "review_id", "qa_row_number", "ai_input", "ai_suggestion", "ai_status",
    "ai_changed", "audit_priority", "review_meaning_preserved",
    "review_polarity_preserved", "review_decision", "review_note",
}
DECISIONS = {"approve", "reject", "hold", ""}
PRESERVATION = {"yes", "no", "uncertain", ""}
DORDER = ["approve", "reject", "hold", "unreviewed"]
PRIORITY_ORDER = ["high", "medium", "low", "unchanged", "not_processed", "other"]
CRITICAL_FLAGS = {"negation_changed", "brand_or_product_changed", "sentiment_vocabulary_changed",
                  "emphasis_changed", "emoji_changed", "ambiguous_abbreviation_changed"}
OUTPUT_CASE_COLS = ["review_id", "place_id", "qa_row_number", "audit_priority", "audit_flags",
                    "risk_flags", "ai_status", "ai_input", "ai_suggestion", "word_changes_preview",
                    "review_meaning_preserved", "review_polarity_preserved", "review_decision", "review_note"]

REFERENCES = [
    {"citation": "Palomino, M. A., & Aider, F. (2022). Evaluating the Effectiveness of Text Pre-Processing in Sentiment Analysis. Applied Sciences, 12(17), 8765.",
     "url": "https://doi.org/10.3390/app12178765", "purpose": "Tham khảo thiết kế so sánh/ablation tiền xử lý."},
    {"citation": "Agrawal, S., & Carpuat, M. (2024). Do Text Simplification Systems Preserve Meaning? A Human Evaluation via Reading Comprehension. TACL, 12, 432–448.",
     "url": "https://aclanthology.org/2024.tacl-1.24/", "purpose": "Tham khảo đánh giá bảo toàn nội dung bằng con người (khác tác vụ sửa lỗi)."},
    {"citation": "Cohen, J. (1960). A Coefficient of Agreement for Nominal Scales. Educational and Psychological Measurement, 20(1), 37–46.",
     "url": "https://doi.org/10.1177/001316446002000104", "purpose": "Độ nhất quán giữa hai người gán nhãn độc lập, chỉ khi có dữ liệu người thứ hai."},
]


def read_input(path: Path):
    with path.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        if not reader.fieldnames:
            raise ValueError("CSV không có tiêu đề cột.")
        missing = sorted(REQUIRED - set(reader.fieldnames))
        if missing:
            raise ValueError("Thiếu cột bắt buộc: " + ", ".join(missing))
        rows = list(reader)
    if not rows:
        raise ValueError("CSV không có dòng dữ liệu.")
    for idx, row in enumerate(rows, start=2):
        if None in row:  # malformed rows with extra fields
            raise ValueError(f"Dòng CSV {idx} có thừa cột so với tiêu đề.")
        if any(v is None for v in row.values()):
            raise ValueError(f"Dòng CSV {idx} thiếu cột so với tiêu đề.")
        for k in ("review_meaning_preserved", "review_polarity_preserved"):
            if val(row, k) not in PRESERVATION:
                raise ValueError(f"Dòng {idx}: {k} không hợp lệ: {row[k]!r}")
        if val(row, "review_decision") not in DECISIONS:
            raise ValueError(f"Dòng {idx}: review_decision không hợp lệ: {row['review_decision']!r}")
        if val(row, "ai_changed") not in ("true", "false", "1", "0", "yes", "no"):
            raise ValueError(f"Dòng {idx}: ai_changed không hợp lệ: {row['ai_changed']!r}")
    return rows


def val(row: dict, key: str) -> str:
    return (row.get(key) or "").strip().lower()


def changed(row: dict) -> bool:
    return val(row, "ai_status") == "ok" and val(row, "ai_changed") in ("true", "1", "yes")


def flags(row: dict):
    # Two distinct flag vocabularies: heuristic audit and upstream model warnings.
    return sorted(set(x.strip() for x in (row.get("audit_flags") or "").split(";") if x.strip()))


def priority(row: dict) -> str:
    p = val(row, "audit_priority")
    return p if p in PRIORITY_ORDER else "other"


def row_id(row: dict) -> str:
    return "|".join((row.get("review_id") or "", row.get("place_id") or "", row.get("qa_row_number") or ""))


def round_pct(part: int, total: int):
    return round(part / total * 100, 2) if total else None


def pct_text(v):
    return "N/A" if v is None else f"{v:.2f}%"


def write_csv(path: Path, fields: list[str], rows: list[dict]):
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        for r in rows:
            w.writerow({f: r.get(f, "") for f in fields})


def emit_issue(issues: list, row: dict, idx: int, severity: str, code: str, message: str):
    issues.append({"csv_line": idx, "review_id": row.get("review_id", ""),
                   "qa_row_number": row.get("qa_row_number", ""), "severity": severity,
                   "code": code, "message": message, "review_decision": val(row, "review_decision")})


def lost_expression(before: str, after: str) -> bool:
    # Heuristic *only*; false positives possible, so this produces manual recheck warnings.
    emoticon_pattern = r"(?:<3|:\(+|:\)+|;\)+|:[dDpP]|❤|♥|😢|😭|😍|🥰|😡|👍|👎|🙏)"
    before_marks = re.findall(emoticon_pattern, before or "")
    after_marks = re.findall(emoticon_pattern, after or "")
    return bool(before_marks and len(after_marks) < len(before_marks))


def evaluate(rows: list[dict], source: Path, tool06_report: Path | None):
    issues = []
    seen = set()
    status_counts = collections.Counter()
    decision_counts = collections.Counter()
    priority_counts = {p: collections.Counter() for p in PRIORITY_ORDER}
    by_flag = collections.defaultdict(collections.Counter)
    original_flag_counts = collections.Counter()
    meaning = collections.Counter()
    polarity = collections.Counter()
    changed_rows, rejected_held, approved = [], [], []
    approved_critical = []
    review_count = 0
    changed_by_status = collections.Counter()

    for idx, row in enumerate(rows, 2):
        key = row_id(row)
        if key in seen:
            emit_issue(issues, row, idx, "error", "duplicate_key", "Khóa review_id/place_id/qa_row_number bị trùng.")
        seen.add(key)
        status = val(row, "ai_status")
        status_counts[status or "missing"] += 1
        is_changed = changed(row)
        d = val(row, "review_decision") or "unreviewed"
        actual_text_changed = row.get("ai_input", "") != row.get("ai_suggestion", "")
        if status == "ok" and is_changed != actual_text_changed:
            emit_issue(issues, row, idx, "error", "changed_text_mismatch",
                       "ai_changed không khớp với phép so sánh ai_input/ai_suggestion.")
        if status != "ok" and val(row, "ai_changed") in ("true", "1", "yes"):
            emit_issue(issues, row, idx, "error", "changed_but_not_processed",
                       "Dòng không xử lý thành công nhưng vẫn ghi ai_changed=True.")
        if is_changed:
            changed_rows.append(row)
            decision_counts[d] += 1
            changed_by_status[status] += 1
            priority_counts[priority(row)][d] += 1
            fs = flags(row)
            for f in fs:
                by_flag[f][d] += 1
                original_flag_counts[f] += 1
            meaning[val(row, "review_meaning_preserved") or "unreviewed"] += 1
            polarity[val(row, "review_polarity_preserved") or "unreviewed"] += 1
            if d != "unreviewed":
                review_count += 1
            else:
                emit_issue(issues, row, idx, "warning", "changed_not_reviewed", "AI có thay đổi nhưng chưa có quyết định.")
            if d == "approve":
                approved.append(row)
                if val(row, "review_meaning_preserved") != "yes" or val(row, "review_polarity_preserved") != "yes":
                    emit_issue(issues, row, idx, "error", "approve_without_yes_yes",
                               "Approve cần yes cho cả bảo toàn ý nghĩa và cảm xúc.")
                critical = sorted(CRITICAL_FLAGS.intersection(fs))
                if critical:
                    approved_critical.append(row)
                    emit_issue(issues, row, idx, "review", "approve_risk_flag",
                               "Duyệt lại mẫu approve có cảnh báo: " + ", ".join(critical))
                if lost_expression(row.get("ai_input", ""), row.get("ai_suggestion", "")):
                    emit_issue(issues, row, idx, "review", "approved_expression_loss",
                               "Đề xuất AI có thể đã loại biểu tượng/cảm thán; kiểm tra sắc thái cảm xúc.")
            elif d == "reject":
                rejected_held.append(row)
                if not val(row, "review_meaning_preserved") or not val(row, "review_polarity_preserved"):
                    emit_issue(issues, row, idx, "error", "reject_missing_assessment",
                               "Reject cần đánh giá cả ý nghĩa và cảm xúc.")
                if not (row.get("review_note") or "").strip():
                    emit_issue(issues, row, idx, "review", "reject_without_note",
                               "Nên ghi lý do cho mẫu reject để phân tích lỗi.")
            elif d == "hold":
                rejected_held.append(row)
                if not (row.get("review_note") or "").strip():
                    emit_issue(issues, row, idx, "review", "hold_without_note",
                               "Nên ghi lý do mẫu hold để xét lại.")
            elif d == "unreviewed":
                if val(row, "review_meaning_preserved") or val(row, "review_polarity_preserved"):
                    emit_issue(issues, row, idx, "review", "partial_assessment",
                               "Đã đánh giá yes/no nhưng chưa chọn quyết định.")
        else:
            if d != "unreviewed" or val(row, "review_meaning_preserved") or val(row, "review_polarity_preserved"):
                emit_issue(issues, row, idx, "error", "unprocessed_row_reviewed",
                           "Dòng AI không thay đổi/không xử lý nhưng có dữ liệu kiểm duyệt thay đổi.")

    total_changed = len(changed_rows)
    a, r, h, pending = [decision_counts[d] for d in DORDER]
    decided_no_hold = a + r
    # IMPORTANT: denominators always explicit, never label either as 'accuracy'.
    rates = {
        "approval_among_changed_pct": round_pct(a, total_changed),
        "reject_among_changed_pct": round_pct(r, total_changed),
        "hold_among_changed_pct": round_pct(h, total_changed),
        "approval_among_approve_or_reject_pct": round_pct(a, decided_no_hold),
        "review_coverage_of_changed_pct": round_pct(review_count, total_changed),
        "meaning_no_among_changed_pct": round_pct(meaning["no"], total_changed),
        "polarity_no_among_changed_pct": round_pct(polarity["no"], total_changed),
    }
    report_crosscheck = {"checked": False, "path": str(tool06_report) if tool06_report else None, "mismatches": []}
    if tool06_report is not None and tool06_report.exists():
        try:
            old = json.loads(tool06_report.read_text(encoding="utf-8-sig"))
            report_crosscheck["checked"] = True
            for key, expected in (("total", len(rows)), ("ai_changed", total_changed),
                                  ("reviewed_changed", review_count)):
                if key in old and old[key] != expected:
                    report_crosscheck["mismatches"].append({"field": key, "tool06": old[key], "tool07": expected})
            for d in ["approve", "reject", "hold"]:
                oldval = old.get("decisions_changed", {}).get(d, 0)
                if oldval != decision_counts[d]:
                    report_crosscheck["mismatches"].append({"field": "decisions_changed." + d,
                                                             "tool06": oldval, "tool07": decision_counts[d]})
        except (OSError, ValueError, TypeError) as exc:
            report_crosscheck["read_error"] = str(exc)
        for mismatch in report_crosscheck["mismatches"]:
            issues.append({"csv_line": "", "review_id": "", "qa_row_number": "", "severity": "error",
                           "code": "tool06_summary_mismatch", "message": str(mismatch), "review_decision": ""})

    priority_rows = []
    for p in PRIORITY_ORDER:
        c = priority_counts[p]
        total = sum(c.values())
        if not total: continue
        priority_rows.append({"audit_priority": p, "changed_rows": total,
                              **{d: c[d] for d in DORDER},
                              "approval_of_changed_pct": round_pct(c["approve"], total),
                              "reject_of_changed_pct": round_pct(c["reject"], total)})
    flag_rows = []
    for f in sorted(by_flag):
        c = by_flag[f]
        total = sum(c.values())
        flag_rows.append({"audit_flag": f, "changed_rows_with_flag": total,
                          **{d: c[d] for d in DORDER},
                          "reject_of_flagged_pct": round_pct(c["reject"], total)})

    reason_counts = {"human_rejected_meaning_no": sum(val(x, "review_meaning_preserved") == "no" for x in changed_rows if val(x, "review_decision") == "reject"),
                     "human_rejected_polarity_no": sum(val(x, "review_polarity_preserved") == "no" for x in changed_rows if val(x, "review_decision") == "reject"),
                     "human_held_meaning_no": sum(val(x, "review_meaning_preserved") == "no" for x in changed_rows if val(x, "review_decision") == "hold"),
                     "human_held_polarity_no": sum(val(x, "review_polarity_preserved") == "no" for x in changed_rows if val(x, "review_decision") == "hold")}
    sha = hashlib.sha256(source.read_bytes()).hexdigest()
    out = {
        "tool": "07_ai_correction_evaluation", "version": VERSION,
        "generated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "input": {"path": str(source), "sha256": sha, "rows": len(rows)},
        "scope": "human review of an AI text-correction pilot; not a population estimate or sentiment classification evaluation",
        "status_counts_all_rows": dict(sorted(status_counts.items())),
        "changed_rows": total_changed, "unchanged_or_unprocessed_rows": len(rows) - total_changed,
        "reviewed_changed_rows": review_count,
        "decisions_on_changed": {k: decision_counts[k] for k in DORDER},
        "meaning_preservation_assessments_on_changed": dict(sorted(meaning.items())),
        "polarity_preservation_assessments_on_changed": dict(sorted(polarity.items())),
        "rates": rates,
        "rejected_or_held_count": len(rejected_held),
        "approved_risk_flagged_rows_for_recheck": len(approved_critical),
        "reason_counts": reason_counts,
        "decisions_by_priority": priority_rows, "decisions_by_flag": flag_rows,
        "warning_counts_by_severity": dict(sorted(collections.Counter(x["severity"] for x in issues).items())),
        "warning_counts_by_code": dict(sorted(collections.Counter(x["code"] for x in issues).items())),
        "tool06_summary_check": report_crosscheck,
        "methodology_notes": [
            "Approval is a human acceptability decision, NOT model accuracy, WER, or an estimate on all 21,605 reviews.",
            "The pilot sample (120 rows) was selected upstream and intentionally included 60 reviews changed by teencode; it should not be assumed to represent the whole corpus.",
            "Flag counts overlap because one proposal may have multiple heuristic flags; flag categories are NOT gold error classes.",
            "Hold is unresolved; exclude it from approve/(approve+reject) denominator and report separately.",
            "Only one annotator is currently available; no inter-annotator agreement or Cohen's kappa can be computed.",
            "No automatic batch application of AI corrections and no sentiment labels created.",
        ],
        "references": REFERENCES,
    }
    return out, priority_rows, flag_rows, rejected_held, approved, changed_rows, issues


def render_md(s: dict, issue_rows: list[dict]):
    c = s["decisions_on_changed"]
    n = s["changed_rows"]
    rates = s["rates"]
    lines = [
        "# TOOL 07 — ĐÁNH GIÁ CHẤT LƯỢNG SỬA LỖI AI (PILOT)",
        "", f"- Phiên bản Tool: `{VERSION}`",
        f"- Nguồn: `{s['input']['path']}`", f"- SHA256: `{s['input']['sha256']}`",
        f"- Thời điểm xuất UTC: `{s['generated_at_utc']}`", "",
        "## 1. Phạm vi và mẫu số", "",
        f"- Tổng mẫu thí điểm: **{s['input']['rows']}**.",
        f"- AI có thay đổi: **{n}**; AI không thay đổi/không xử lý: **{s['unchanged_or_unprocessed_rows']}**.",
        f"- Đã quyết định trong nhóm AI có thay đổi: **{s['reviewed_changed_rows']}/{n}** ({pct_text(rates['review_coverage_of_changed_pct'])}).",
        "", "## 2. Quyết định của người kiểm duyệt", "",
        "| Quyết định | Số mẫu | Tỷ lệ trên AI có thay đổi |",
        "|---|---:|---:|",
        *[f"| `{d}` | {c[d]} | {pct_text(round_pct(c[d], n))} |" for d in DORDER], "",
        f"**Tỷ lệ chấp nhận trong số đã chấp nhận hoặc từ chối (không tính hold): "
        f"{c['approve']}/({c['approve']}+{c['reject']}) = "
        f"{pct_text(rates['approval_among_approve_or_reject_pct'])}.**", "",
        "Đây **không phải độ chính xác của mô hình**, và không được suy rộng thành tỷ lệ sửa đúng trên toàn bộ 21.605 bình luận.", "",
        "## 3. Đánh giá bảo toàn ý nghĩa/cảm xúc", "",
        f"- Có **{s['reason_counts']['human_rejected_meaning_no']}** mẫu reject được đánh giá `review_meaning_preserved=no`.",
        f"- Có **{s['reason_counts']['human_rejected_polarity_no']}** mẫu reject được đánh giá `review_polarity_preserved=no`.",
        "- `no` là đánh giá của người kiểm duyệt, không phải nhãn Positive/Neutral/Negative.", "",
        "## 4. Phân nhóm theo mức cảnh báo", "",
        "| Ưu tiên | Mẫu thay đổi | Approve | Reject | Hold | Chưa duyệt |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for r in s["decisions_by_priority"]:
        lines.append(f"| {r['audit_priority']} | {r['changed_rows']} | {r['approve']} | {r['reject']} | {r['hold']} | {r['unreviewed']} |")
    lines += ["", "## 5. Cờ rủi ro (có thể trùng giữa các nhóm)", "",
              "| Cờ heuristic | Số mẫu | Approve | Reject | Hold |",
              "|---|---:|---:|---:|---:|"]
    for r in s["decisions_by_flag"]:
        lines.append(f"| `{r['audit_flag']}` | {r['changed_rows_with_flag']} | {r['approve']} | {r['reject']} | {r['hold']} |")
    if not s["decisions_by_flag"]:
        lines.append("| Không có cờ rủi ro | 0 | 0 | 0 | 0 |")
    lines += ["", "## 6. Kiểm tra chất lượng bản ghi", "",
              f"- Bản ghi approve có cờ heuristic đáng chú ý: **{s['approved_risk_flagged_rows_for_recheck']}** (đưa vào danh sách rà soát, **không mặc định là sai**).",
              f"- Cảnh báo phát hiện: **{len(issue_rows)}** (có thể nhiều cảnh báo trên một dòng).", ""]
    for k, v in s["warning_counts_by_code"].items():
        lines.append(f"- `{k}`: {v}")
    cross = s["tool06_summary_check"]
    lines += ["", "### Đối chiếu báo cáo Tool 06", "",
              f"- Đã đối chiếu: **{'có' if cross['checked'] else 'chưa'}**.",
              f"- Sai khác số liệu: **{len(cross['mismatches'])}**.", ""]
    if "read_error" in cross:
        lines.append("- Không đọc được tệp đối chiếu: " + cross["read_error"])
    lines += ["## 7. Kết luận phương pháp", "",
              "**Chưa có cơ sở đưa AI Correction vào quy trình sửa tự động toàn bộ dữ liệu.** "
              "Giữ `clean_comment_basic` và `clean_comment_teencode` làm hai biến thể để đối chứng; "
              "AI Correction là nhánh pilot riêng, chưa được sử dụng để gán nhãn cảm xúc hay thay thế văn bản chính.", "",
              "Lý do: dữ liệu hiện chỉ có kiểm duyệt một người trên mẫu thí điểm; các tỷ lệ mang tính mô tả. "
              "Nếu muốn so sánh hiệu quả tiền xử lý, cần dùng cùng tập nhãn gold và cùng train/validation/test chống leakage, "
              "đánh giá macro-F1 và kết quả từng lớp cho các mô hình học máy.", "",
              "### Đề xuất bước tiếp theo", "",
              "1. Xem `quality_warnings.csv`; đặc biệt là các mẫu approve có từ đa nghĩa, emoji hoặc biểu cảm bị biến đổi.",
              "2. Giữ các mẫu hold chưa quyết định, không tự gộp vào approve.",
              "3. Xây dựng quy tắc gán nhãn Positive/Neutral/Negative và bộ nhãn gold độc lập với kết quả AI sửa văn bản.",
              "4. Nếu có người đánh giá độc lập thứ hai, đo độ nhất quán nhãn (vd. Cohen's kappa); hiện chưa đủ dữ liệu để tính.", "",
              "## 8. Tài liệu nghiên cứu tham khảo", ""]
    for ref in REFERENCES:
        lines.append(f"- {ref['citation']} {ref['url']} — {ref['purpose']}")
    lines += ["", "*Lưu ý: Nguồn nghiên cứu tham khảo cho thiết kế phương pháp, không phải nguồn của các số liệu Tool 07.*", ""]
    return "\n".join(lines)


def main():
    p = argparse.ArgumentParser(description="Tool 07: Đánh giá kiểm duyệt sửa lỗi AI, không sửa dữ liệu")
    p.add_argument("--input", type=Path, default=DEFAULT_INPUT, help="CSV được duyệt từ Tool 06")
    p.add_argument("--outdir", type=Path, default=DEFAULT_OUTPUT, help="Thư mục báo cáo")
    p.add_argument("--tool06-report", type=Path, default=DEFAULT_TOOL06_SUMMARY,
                   help="Báo cáo JSON Tool 06 để đối chiếu; tùy chọn nếu tệp không tồn tại")
    p.add_argument("--fail-on-errors", action="store_true", help="Trả mã lỗi khi xuất hiện kiểm tra severity=error")
    args = p.parse_args()
    if not args.input.is_file():
        p.error("Không tìm thấy CSV: " + str(args.input))
    try:
        rows = read_input(args.input)
        s, priorities, flagrows, flagged_cases, approved, changed_rows, issues = evaluate(rows, args.input, args.tool06_report)
        args.outdir.mkdir(parents=True, exist_ok=True)
        (args.outdir / "ai_correction_eval_report.json").write_text(
            json.dumps(s, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (args.outdir / "ai_correction_eval_report.md").write_text(render_md(s, issues), encoding="utf-8")
        write_csv(args.outdir / "decisions_by_priority.csv",
                  ["audit_priority", "changed_rows", *DORDER, "approval_of_changed_pct", "reject_of_changed_pct"], priorities)
        write_csv(args.outdir / "decisions_by_flag.csv",
                  ["audit_flag", "changed_rows_with_flag", *DORDER, "reject_of_flagged_pct"], flagrows)
        write_csv(args.outdir / "rejected_or_held_cases.csv", OUTPUT_CASE_COLS, flagged_cases)
        write_csv(args.outdir / "approved_candidates_pilot_only.csv", OUTPUT_CASE_COLS, approved)
        write_csv(args.outdir / "reviewed_changed_cases.csv", OUTPUT_CASE_COLS, changed_rows)
        write_csv(args.outdir / "quality_warnings.csv",
                  ["csv_line", "review_id", "qa_row_number", "severity", "code", "message", "review_decision"], issues)
        print("[TOOL 07] INPUT:", args.input)
        print("[TOOL 07] SHA256:", s["input"]["sha256"])
        print("[TOOL 07] rows:", s["input"]["rows"], "changed:", s["changed_rows"],
              "reviewed:", s["reviewed_changed_rows"])
        print("[TOOL 07] approve:", s["decisions_on_changed"]["approve"],
              "reject:", s["decisions_on_changed"]["reject"],
              "hold:", s["decisions_on_changed"]["hold"])
        print("[TOOL 07] approval among approve/reject:",
              pct_text(s["rates"]["approval_among_approve_or_reject_pct"]),
              "(NOT model accuracy)")
        print("[TOOL 07] QC flags:", s["warning_counts_by_severity"])
        print("[TOOL 07] OUTPUT:", args.outdir)
        if args.fail_on_errors and s["warning_counts_by_severity"].get("error", 0):
            return 2
        return 0
    except (OSError, ValueError, csv.Error) as exc:
        print("[ERROR]", exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
