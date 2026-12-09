"""Build the adjudicated Gold Pilot and record explicit exception reviews."""

import argparse
from collections import Counter
import csv
from datetime import UTC, datetime
import sys

from adjudication import Decisions
from analysis import release
from protocol import (BLIND_NAME, CSV_NAME, HERE, OUTCOMES, PROGRESS_NAME, csv_bytes, outcome,
                      parse_time, publish, read_object, storage)


VERSION = "1"
EXCEPTIONS = {
    "ann_5c347ff1d811ee7229a11791": "Xem xét Exclude thay cho Neutral.",
    "ann_b4ddc15c835a5293e1a2c389": "Xem lại cờ mixed true và bằng chứng cho hai chiều.",
    "ann_23e926abd138fe9782f0ad8d": "Xem lại cờ mixed true và bằng chứng cho hai chiều.",
    "ann_a4b2c47895bdf6ce657468a5": "Xem lại cờ mixed false và bằng chứng cho hai chiều.",
}
PROTECTED = "ann_41e76600a7a6b243f57737b1"
LABEL_FIELDS = ("final_status", "final_sentiment_label", "final_mixed_sentiment", "final_confidence")
ADJ_FIELDS = ("final_status", "final_sentiment_label", "decision_source", "reason", "decided_at_utc", "review_status")
FIELDS = (
    "annotation_id", *storage.TEXT, *LABEL_FIELDS, "final_reason", "label_source", "metadata_source",
    "exception_review_status", "exception_revision", "exception_decided_at_utc", "supervised_eligible",
    "annotator_id", "annotation_guideline_version", *(f"{key}_sha256" for key in storage.TEXT),
    *(f"{prefix}_{key}" for prefix in ("round1", "round2") for key in storage.FIELDS),
    *(f"adjudication_{key}" for key in ADJ_FIELDS),
)
ISSUE_FIELDS = ("annotation_id", "issue", "review_status", *LABEL_FIELDS, "reason", "decision_source",
                "revision", "decided_at_utc", "supervised_eligible")


def final_outcome(row):
    return row["final_sentiment_label"] or row["final_status"]


def base_rows(first, second, decisions):
    rows = {}
    for ident, row in first.items():
        review = decisions.get(ident, {})
        again = second.get(ident, {})
        rows[ident] = {
            "annotation_id": ident, **{key: row[key] for key in storage.TEXT},
            "final_status": review.get("final_status", row["annotation_status"]),
            "final_sentiment_label": review.get("final_sentiment_label", row["sentiment_label"]),
            "final_mixed_sentiment": row["mixed_sentiment"], "final_confidence": row["annotation_confidence"],
            "final_reason": review.get("reason", row["uncertainty_reason"]),
            "label_source": "adjudication" if review else "round1", "metadata_source": "round1",
            "exception_review_status": "pending" if ident in EXCEPTIONS else "not_required",
            "exception_revision": "", "exception_decided_at_utc": "",
            "annotator_id": row["annotator_id"],
            "annotation_guideline_version": row["annotation_guideline_version"],
            **{f"{key}_sha256": storage.sha(row[key].encode("utf-8")) for key in storage.TEXT},
            **{f"round1_{key}": row[key] for key in storage.FIELDS},
            **{f"round2_{key}": again.get(key, "") for key in storage.FIELDS},
            **{f"adjudication_{key}": review.get(key, "") for key in ADJ_FIELDS},
        }
    return rows


def verify_baseline(review, decisions, rows):
    changed = [ident for ident, row in rows.items() if final_outcome(row) != outcome(review.first[ident])]
    if (len(rows) != 200 or len(review.second) != 50 or len(decisions) != 120
            or decisions.keys() != review.queue.keys() or len(changed) != 3
            or Counter(map(final_outcome, rows.values())) != Counter(Positive=108, Negative=87, Neutral=4, uncertain=1)):
        raise ValueError("Dữ liệu không khớp mốc đã xác nhận: 200 / 50 / 120, 3 thay đổi và phân bố sau phân xử.")
    protected = decisions.get(PROTECTED, {})
    if (protected.get("final_status") != "uncertain" or not protected.get("reason", "").strip()
            or not EXCEPTIONS.keys() <= rows.keys()):
        raise ValueError("Thiếu ngoại lệ cần kiểm tra hoặc quyết định Uncertain đã xác nhận.")
    return changed


def load_baseline(work):
    review = release(work, allow_early=True)
    reports = review.path / "reports"
    reliability = read_object((reports / "reliability.json").read_bytes())
    if reliability["interval_type"] != "same_day":
        raise ValueError("Báo cáo nguồn phải thuộc phiên Round 2 cùng ngày đã xác nhận.")
    with storage.annotator_lock(review.path / "adjudication.lock"):
        decisions = Decisions(review)
        rows = base_rows(review.first, review.second, decisions.records)
        changed = verify_baseline(review, decisions.records, rows)
        frozen = work / "protocol" / "round1_frozen"
        blind = work / "protocol" / "round2_blind"
        early = work / "round2_early"
        paths = (frozen / CSV_NAME, frozen / PROGRESS_NAME, frozen / "freeze_manifest.json",
                 blind / BLIND_NAME, blind / "manifest.json", blind / storage.GUIDE_FILE,
                 early / "results" / CSV_NAME, early / "reports" / PROGRESS_NAME, decisions.path,
                 reports / "reliability.json", reports / "reliability.md", reports / "adjudication_queue.csv")
        checksums = {path.relative_to(work).as_posix(): storage.sha(path.read_bytes()) for path in paths}
        if checksums[(early / "results" / CSV_NAME).relative_to(work).as_posix()] != reliability["round2_sha256"]:
            raise ValueError("Round 2 đã thay đổi sau khi xác minh báo cáo nguồn.")
    return rows, changed, reliability, checksums


class ExceptionLog:
    def __init__(self, folder, baseline_sha):
        self.path = folder / "exception_decisions.json"
        self.baseline_sha = baseline_sha
        self.latest = {}
        self.events = []
        if self.path.exists():
            data = read_object(self.path.read_bytes())
            if data["gold_pilot_version"] != VERSION or data["baseline_sha256"] != baseline_sha:
                raise ValueError("Nhật ký ngoại lệ không khớp bản nguồn Gold Pilot.")
            for event in data["events"]:
                ident = event["annotation_id"]
                expected = self.event(ident, {key: event[key] for key in LABEL_FIELDS},
                                      event["reason"], event["decided_at_utc"])
                if event != expected:
                    raise ValueError(f"Dòng lịch sử ngoại lệ không hợp lệ tại {ident}.")
                self.events.append(event)
                self.latest[ident] = event

    def validate(self, ident, values, reason):
        if ident not in EXCEPTIONS or not reason.strip():
            raise ValueError("Chọn đúng ngoại lệ và nhập lý do xác nhận.")
        storage.validate_fields(dict(zip(storage.FIELDS, (
            values["final_status"], values["final_sentiment_label"], values["final_confidence"],
            values["final_mixed_sentiment"], reason, ""))))
        if not values["final_status"]:
            raise ValueError("Hãy chọn trạng thái cuối.")

    def event(self, ident, values, reason, timestamp):
        self.validate(ident, values, reason)
        parse_time(timestamp)
        return dict(annotation_id=ident, **values, reason=reason.strip(), decided_at_utc=timestamp,
                    revision=len(self.events) + 1, decision_source="human_exception_review",
                    review_status="human_reviewed")

    def bytes(self, events):
        return storage.json_bytes(dict(gold_pilot_version=VERSION, baseline_sha256=self.baseline_sha, events=events))

    def save(self, ident, values, reason):
        event = self.event(ident, values, reason, datetime.now(UTC).isoformat())
        events = [*self.events, event]
        storage.atomic_write(self.path, self.bytes(events))
        self.events = events
        self.latest[ident] = event


def apply_exceptions(baseline, decisions):
    rows = {}
    for ident, original in baseline.items():
        row = original.copy()
        event = decisions.get(ident)
        if event:
            row.update({key: event[key] for key in LABEL_FIELDS}, final_reason=event["reason"],
                       label_source=event["decision_source"], metadata_source=event["decision_source"],
                       exception_review_status=event["review_status"], exception_revision=event["revision"],
                       exception_decided_at_utc=event["decided_at_utc"])
        eligible = row["final_status"] == "labeled" and row["exception_review_status"] != "pending"
        row["supervised_eligible"] = str(eligible).lower()
        rows[ident] = row
    return rows


def issue_rows(rows):
    for ident, issue in {**EXCEPTIONS, PROTECTED: "Giữ Uncertain đã phân xử. Loại khỏi dữ liệu supervised."}.items():
        row = rows[ident]
        yield dict(annotation_id=ident, issue=issue, review_status=row["exception_review_status"],
                   **{key: row[key] for key in LABEL_FIELDS}, reason=row["final_reason"],
                   decision_source=row["label_source"], revision=row["exception_revision"],
                   decided_at_utc=row["exception_decided_at_utc"], supervised_eligible=row["supervised_eligible"])


def report_markdown(manifest):
    lines = ["# Gold Pilot v1 · Highlands Coffee", "", f"Trạng thái `{manifest['status']}`. "
             f"Đã xác nhận {manifest['exceptions_confirmed']}/4 ngoại lệ. Hướng dẫn v{storage.GUIDELINE}.", "",
             "| Hạng mục | Số mẫu |", "|---|---:|"]
    for key in ("row_count", "by_status", "by_outcome", "by_label_source", "supervised_eligible"):
        value = manifest[key]
        for label, count in (value.items() if isinstance(value, dict) else ((key, value),)):
            lines.append(f"| {label} | {count} |")
    lines += ["", "Trong 120 mục đã phân xử, 117 mục giữ polarity hoặc trạng thái Round 1 và 3 mục thay đổi. "
              "80 mục ngoài hàng đợi dùng quyết định Round 1.", "",
              "| ID | Round 1 | Sau phân xử | Nguồn |", "|---|---|---|---|"]
    for change in manifest["adjudication_changes"]:
        lines.append(f"| {change['annotation_id']} | {change['before']} | {change['after']} | {change['decision_source']} |")
    lines += ["", "Nguồn trong 120 quyết định phân xử · " + ", ".join(
        f"`{source}` {count}" for source, count in manifest["by_adjudication_source"].items()) + "."]
    if manifest["exception_review_revisions"]:
        lines += ["", "Lần lưu ngoại lệ đang áp dụng theo ID.", ""]
        lines.extend(f"- `{ident}` · lần lưu {revision}."
                     for ident, revision in manifest["exception_review_revisions"].items())
    lines += ["", "Confidence và mixed của bản cơ sở giữ giá trị Round 1 vì tệp phân xử chỉ chốt polarity hoặc trạng thái. "
              "Các giá trị Round 2 và lịch sử phân xử được giữ riêng trong CSV. Phiên duyệt ngoại lệ chỉ áp dụng "
              "confidence, mixed, nhãn và lý do mới sau xác nhận của người nghiên cứu.", "",
              f"`{PROTECTED}` giữ nguyên trạng thái Uncertain và lý do phân xử. Cột `supervised_eligible` "
              "yêu cầu nhãn polarity hợp lệ và ngoại lệ đã xử lý nếu có. CSV lưu toàn bộ 200 hồ sơ để kiểm toán. "
              "Chưa tạo tập huấn luyện hoặc chia train/test. Cần kiểm tra nhóm trùng nội dung trước khi chia.", "",
              "## Độ nhất trí nội tại", ""]
    reliability = manifest["intra_annotator_agreement"]
    for key, title in (("random_40", "40 mẫu ngẫu nhiên"), ("all_50", "Toàn bộ 50 mẫu")):
        score = reliability[key]
        lines.append(f"- {title} · {score['agreement_count']}/{score['n']} nhất trí "
                     f"({score['percent_agreement']:.1f}%), Cohen’s kappa {score['cohens_kappa']:.4f}.")
    lines += ["", f"Round 2 bắt đầu cùng ngày, sau checkpoint Round 1 {reliability['start_interval_seconds']:.1f} giây, "
              f"và hoàn tất sau {reliability['completion_interval_seconds']:.1f} giây. Khoảng cách ngắn tạo nguy cơ "
              "thiên lệch do ghi nhớ. Nhóm 50 có thêm 10 ca khó chọn có chủ đích. Kết quả riêng cho Neutral "
              "có ít quan sát. Pilot đo tính nhất quán của một người gán nhãn và không đại diện cho toàn bộ "
              "21.605 bình luận.", "", "## SHA-256", ""]
    for name, digest in (manifest["input_sha256"] | manifest["output_sha256"]).items():
        lines.append(f"- `{name}` · `{digest}`")
    return "\n".join([*lines, ""]).encode("utf-8")


def export(work, baseline, changed, reliability, checksums, log):
    rows = apply_exceptions(baseline, log.latest)
    status = "finalized" if log.latest.keys() == EXCEPTIONS.keys() else "provisional"
    csv_data, issues = csv_bytes(rows.values(), FIELDS), csv_bytes(issue_rows(rows), ISSUE_FIELDS)
    manifest = {
        "gold_pilot_version": VERSION, "status": status, "guideline_version": storage.GUIDELINE,
        "row_count": len(rows), "exceptions_required": len(EXCEPTIONS), "exceptions_confirmed": len(log.latest),
        "by_status": dict.fromkeys(storage.STATUSES, 0) | dict(Counter(row["final_status"] for row in rows.values())),
        "by_outcome": dict.fromkeys(OUTCOMES, 0) | dict(Counter(map(final_outcome, rows.values()))),
        "by_label_source": dict(Counter(row["label_source"] for row in rows.values())),
        "by_adjudication_source": dict(Counter(row["adjudication_decision_source"] for row in rows.values()
                                                if row["adjudication_decision_source"])),
        "supervised_eligible": sum(row["supervised_eligible"] == "true" for row in rows.values()),
        "adjudication_changes": [dict(annotation_id=ident, before=baseline[ident]["round1_sentiment_label"]
                                       or baseline[ident]["round1_annotation_status"], after=final_outcome(baseline[ident]),
                                       decision_source=baseline[ident]["adjudication_decision_source"]) for ident in changed],
        "exception_review_revisions": {ident: event["revision"] for ident, event in log.latest.items()},
        "intra_annotator_agreement": {
            "interval_type": reliability["interval_type"],
            "start_interval_seconds": reliability["round1_to_round2_start_seconds"],
            "completion_interval_seconds": reliability["round1_to_round2_completion_seconds"],
            **{key: value["decisions"] for key, value in reliability["subsets"].items()},
        },
        "baseline_sha256": log.baseline_sha, "input_sha256": checksums.copy(),
        "output_sha256": {"gold_pilot_v1.csv": storage.sha(csv_data), "gold_pilot_v1_issues.csv": storage.sha(issues)},
    }
    folder = work / "gold_pilot_v1"
    if log.events:
        digest = storage.sha(log.bytes(log.events))
        manifest["input_sha256"][log.path.relative_to(work).as_posix()] = digest
        folder = work / "gold_pilot_v1_revisions" / f"{len(log.events):04d}-{status}-{digest[:12]}"
    report = report_markdown(manifest)
    manifest["output_sha256"]["gold_pilot_v1_report.md"] = storage.sha(report)
    publish(folder, {"gold_pilot_v1.csv": csv_data, "gold_pilot_v1_issues.csv": issues,
                     "gold_pilot_v1_report.md": report,
                     "gold_pilot_v1_manifest.json": storage.json_bytes(manifest)}, readonly=True)
    return folder, manifest


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("build", "review"))
    args = parser.parse_args(argv)
    try:
        rows, changed, reliability, checksums = load_baseline(HERE)
        folder = HERE / "gold_pilot_v1_review"
        baseline_sha = storage.sha(storage.json_bytes(dict(sorted(checksums.items()))))
        if args.command == "review" or folder.exists():
            folder.mkdir(exist_ok=True)
            with storage.annotator_lock(folder / "exception_review.lock"):
                log = ExceptionLog(folder, baseline_sha)
                if args.command == "review":
                    from gold_review_ui import open_window

                    open_window(rows, log)
                destination, manifest = export(HERE, rows, changed, reliability, checksums, log)
        else:
            destination, manifest = export(HERE, rows, changed, reliability, checksums, ExceptionLog(folder, baseline_sha))
        print(f"Gold Pilot v1 · {manifest['status']} · {destination}")
        return 0
    except (OSError, ValueError, TypeError, KeyError, csv.Error) as error:
        print(f"Gold Pilot dừng · {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
