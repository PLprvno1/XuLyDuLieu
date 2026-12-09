"""Measure repeat annotation and build the review queue after Round 2 closes."""

from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from protocol import (CSV_NAME, OUTCOMES, ROUND2_SIZE, EarlyStore, completed_round2, csv_bytes,
                      load_frozen, load_round2_pilot, local_time, outcome, parse_time, publish,
                      require_wait, storage)
from qa_rules import FLAG_DESCRIPTIONS, review_flags


NEUTRAL_REVIEW_MAX = 5
QUEUE_FIELDS = ("annotation_id", "sample_type", "round1_outcome", "round2_outcome",
                "outcome_changed", "confidence_changed", "mixed_changed", "qa_flags", "qa_evidence")


def ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def score_outcomes(pairs, categories):
    matrix = {first: dict.fromkeys(categories, 0) for first in categories}
    for first, second in pairs:
        matrix[first][second] += 1
    left = {key: sum(row.values()) for key, row in matrix.items()}
    right = {key: sum(row[key] for row in matrix.values()) for key in categories}
    matched = sum(matrix[key][key] for key in categories)
    n = sum(left.values())
    expected = sum(left[key] * right[key] for key in categories)
    return {
        "n": n, "agreement_count": matched, "percent_agreement": ratio(100 * matched, n),
        "cohens_kappa": ratio(n * matched - expected, n * n - expected),
        "confusion_matrix_round1_by_round2": matrix,
        "per_label": {key: {
            "round1": left[key], "round2": right[key], "matched": matrix[key][key],
            "agreement_given_round1": ratio(matrix[key][key], left[key]),
            "symmetric_agreement": ratio(2 * matrix[key][key], left[key] + right[key]),
        } for key in categories},
        "neutral_sparse": min(left["Neutral"], right["Neutral"]) <= NEUTRAL_REVIEW_MAX,
    }


def change_rate(results):
    n = len(results)
    changed = sum(results)
    return {"changed": changed, "comparable": n, "rate": ratio(changed, n)}


def metadata_change(first, second, key):
    if first[key] and second[key]:
        return first[key] != second[key]
    return None


def summarize(first, second, ids):
    pairs = [(outcome(first[ident]), outcome(second[ident])) for ident in ids]
    polarity = [pair for pair in pairs if all(key in storage.LABELS for key in pair)]
    change_counts = Counter((left, right) for left, right in pairs if left != right)
    total_changes = sum(change_counts.values())
    mixed = [metadata_change(first[ident], second[ident], "mixed_sentiment") for ident in ids]
    return {
        "decisions": score_outcomes(pairs, OUTCOMES),
        "polarity_when_both_labeled": score_outcomes(polarity, storage.LABELS),
        "label_changes": [dict(round1=left, round2=right, count=count,
                              share_of_changes=ratio(count, total_changes))
                          for (left, right), count in sorted(change_counts.items())],
        "confidence_changes": change_rate([first[ident]["annotation_confidence"]
                                           != second[ident]["annotation_confidence"] for ident in ids]),
        "mixed_changes": change_rate([value for value in mixed if value is not None])
        | {"missing_either_round": mixed.count(None)},
    }


def comparison_value(value):
    return "" if value is None else str(value).lower()


def build_queue(first, second, groups):
    # Use an explicit pilot-level criterion independently of the per-subset warning.
    rare_neutral = sum(outcome(row) == "Neutral" for row in first.values()) <= NEUTRAL_REVIEW_MAX
    queue = {}
    flagged = Counter()
    for ident, row in first.items():
        again = second.get(ident)
        flags = review_flags(row, rare_neutral=rare_neutral)
        flagged.update(flags.keys())
        label_changed = outcome(row) != outcome(again) if again is not None else None
        confidence_changed = metadata_change(row, again, "annotation_confidence") if again else None
        mixed_changed = metadata_change(row, again, "mixed_sentiment") if again else None
        if not (flags or label_changed or confidence_changed or mixed_changed):
            continue
        queue[ident] = {
            "annotation_id": ident, "sample_type": groups.get(ident, "not_sampled"),
            "round1_outcome": outcome(row), "round2_outcome": outcome(again) if again else "",
            "outcome_changed": comparison_value(label_changed),
            "confidence_changed": comparison_value(confidence_changed),
            "mixed_changed": comparison_value(mixed_changed), "qa_flags": "|".join(flags),
            "qa_evidence": "\n".join(f"{key} · {value}" for key, value in flags.items()),
        }
    return queue, dict.fromkeys(FLAG_DESCRIPTIONS, 0) | dict(flagged)


def formatted(value, suffix="", decimals=2):
    return "Không xác định" if value is None else f"{value:.{decimals}f}{suffix}"


def percent(value):
    return formatted(None if value is None else 100 * value, "%")


def metric_table(title, result):
    matrix = result["confusion_matrix_round1_by_round2"]
    keys = list(matrix)
    lines = [f"### {title}", "",
             f"Nhất trí **{result['agreement_count']}/{result['n']}** "
             f"({formatted(result['percent_agreement'], '%')}). "
             f"Cohen's kappa **{formatted(result['cohens_kappa'], decimals=4)}**.", "",
             "| Round 1 ↓ / Round 2 → | " + " | ".join(keys) + " |",
             "|" + "---|" * (len(keys) + 1)]
    for key in keys:
        lines.append(f"| {key} | " + " | ".join(str(matrix[key][other]) for other in keys) + " |")
    lines += ["", "| Nhãn hoặc trạng thái | Round 1 | Round 2 | Khớp | Nhất trí theo Round 1 | Nhất trí đối xứng |",
              "|---|---:|---:|---:|---:|---:|"]
    for key, value in result["per_label"].items():
        lines.append(f"| {key} | {value['round1']} | {value['round2']} | {value['matched']} | "
                     f"{percent(value['agreement_given_round1'])} | {percent(value['symmetric_agreement'])} |")
    if result["neutral_sparse"]:
        lines += ["", "**Neutral có quá ít quan sát.** Ít nhất một lượt có không quá 5 mẫu Neutral "
                  "trong nhóm này, nên kết quả riêng cho lớp này chưa đáng tin cậy."]
    return lines


def research_markdown(report):
    lines = ["# Task 10 · Độ nhất trí nội tại của Annotator A", "",
             "Kết quả đo độ nhất trí giữa hai lượt của cùng một người. Thiên lệch của người gán nhãn "
             "có thể lặp lại ở cả hai lượt. Cần kiểm duyệt và phân xử để đánh giá chất lượng gold pilot.", "",
             "Nhóm 40 được chọn ngẫu nhiên trong 200 mẫu pilot. Nhóm 50 có thêm 10 ca khó chọn có chủ đích, "
             "nên kết quả 50 chịu ảnh hưởng của cách làm giàu và kém đại diện hơn cho pilot.", "",
             "Bảng quyết định dùng năm kết quả, gồm hai trạng thái xử lý Uncertain và Exclude. "
             "Bảng polarity chỉ dùng các cặp có nhãn Positive, Neutral hoặc Negative ở cả hai lượt. "
             "Nhất trí theo Round 1 là số khớp chia số mẫu có nhãn đó ở Round 1. "
             "Nhất trí đối xứng chia hai lần số khớp cho tổng số mẫu có nhãn đó ở hai lượt. "
             "Kappa không xác định khi mức nhất trí kỳ vọng là 1 hoặc khi không có cặp.", ""]
    if report.get("interval_type") in ("same_day", "early_reannotation"):
        checkpoint = parse_time(report["round1_checkpoint_utc"])
        opened = parse_time(report["round2_started_at_utc"])
        completed = parse_time(report["round2_completed_at_utc"])
        lines += ["## Khoảng cách thực tế của phiên gán lại sớm", "",
                  f"`interval_type = {report['interval_type']}`", "",
                  f"- Checkpoint Round 1 · {local_time(checkpoint)}.",
                  f"- Mở Round 2 · {local_time(opened)}. Cách checkpoint Round 1 **{opened - checkpoint}**.",
                  f"- Hoàn tất bộ quyết định Round 2 · {local_time(completed)}. "
                  f"Cách checkpoint Round 1 **{completed - checkpoint}**.", "",
                  "**Thiên lệch do ghi nhớ (memory bias).** Khoảng cách ngắn, đặc biệt khi bắt đầu gán lại "
                  "cùng ngày, có thể khiến người gán nhãn nhớ nội dung và quyết định cũ. "
                  "Kết quả phản ánh độ nhất trí nội tại trong điều kiện gán lại sớm và "
                  "chưa đủ để xác nhận độ tin cậy của Gold Dataset.", ""]
    for key, title in (("random_40", "40 mẫu ngẫu nhiên"), ("all_50", "Toàn bộ 50 mẫu")):
        subset = report["subsets"][key]
        lines += [f"## {title}", ""]
        lines += metric_table("Nhất trí theo quyết định", subset["decisions"]) + [""]
        lines += metric_table("Nhất trí polarity khi cả hai lượt có nhãn", subset["polarity_when_both_labeled"]) + [""]
        lines += ["### Phân bố thay đổi quyết định", "",
                  "| Round 1 | Round 2 | Số mẫu | Tỷ trọng trong số mẫu đổi |", "|---|---|---:|---:|"]
        for change in subset["label_changes"]:
            lines.append(f"| {change['round1']} | {change['round2']} | {change['count']} | "
                         f"{percent(change['share_of_changes'])} |")
        if not subset["label_changes"]:
            lines.append("| — | — | 0 | — |")
        lines.append("")
        for field, label in (("confidence_changes", "Confidence"), ("mixed_changes", "Cờ mixed")):
            value = subset[field]
            lines.append(f"- {label} đổi ở {value['changed']}/{value['comparable']} cặp chấm được "
                         f"({percent(value['rate'])}).")
        lines += [f"- Có {subset['mixed_changes']['missing_either_round']} cặp thiếu cờ mixed ở ít nhất một lượt.", ""]
    lines += ["## Kiểm toán và phân xử", "",
              f"Có {report['queue_rows']} mục cần xem trong hàng đợi phân xử. "
              "Cờ tự động dựa trên từ khóa và chênh lệch văn bản, cần người đọc xác nhận.", ""]
    for flag, description in FLAG_DESCRIPTIONS.items():
        lines.append(f"- `{flag}` · {report['qa_flag_counts'][flag]} mẫu. {description}")
    return "\n".join([*lines, ""]).encode("utf-8")


@dataclass(frozen=True)
class Review:
    path: Path
    first: dict
    second: dict
    queue: dict


def release(work, *, allow_early=False):
    pilot, starts = load_round2_pilot(work)
    if not allow_early:
        require_wait(starts)
    base = work / ("round2_early" if allow_early else "round2")
    if not (base / "state" / CSV_NAME.replace(".csv", ".json")).is_file():
        raise ValueError(f"Chưa có hồ sơ Round 2 trong {base.name}. "
                         f"Cần đủ {ROUND2_SIZE} quyết định để phân tích hoặc phân xử.")
    store = EarlyStore(base, pilot, starts) if allow_early else storage.Store(base, pilot)
    with storage.annotator_lock(store.lock):
        earliest_checkpoint = store.round1_checkpoint if allow_early else starts
        second, second_sha, state = completed_round2(store, earliest_checkpoint)
        first, groups, first_sha = load_frozen(work, pilot, starts)
        queue, flag_counts = build_queue(first, second, groups)
        random_ids = [ident for ident, group in groups.items() if group == "random"]
        report = {
            "status": "round2_complete", "design": "intra_annotator", "annotator": pilot.person,
            "guideline_version": storage.GUIDELINE, "round1_sha256": first_sha, "round2_sha256": second_sha,
            "round2_template_sha256": pilot.template_sha,
            "subsets": {"random_40": summarize(first, second, random_ids),
                        "all_50": summarize(first, second, groups)},
            "queue_rows": len(queue), "qa_flag_counts": flag_counts,
        }
        path = work / "post_round2" / second_sha
        if allow_early:
            opened = parse_time(state["round2_started_at_utc"])
            completed = parse_time(state["round2_completed_at_utc"])
            report.update(
                interval_type=state["interval_type"],
                round1_checkpoint_utc=store.round1_checkpoint.isoformat(),
                round2_started_at_utc=opened.isoformat(), round2_completed_at_utc=completed.isoformat(),
                round1_to_round2_start_seconds=(opened - store.round1_checkpoint).total_seconds(),
                round1_to_round2_completion_seconds=(completed - store.round1_checkpoint).total_seconds(),
            )
            path = work / "post_round2_early" / completed.strftime("%Y%m%dT%H%M%S%fZ") / second_sha
        publish(path / "reports", {
            "reliability.json": storage.json_bytes(report),
            "reliability.md": research_markdown(report),
            "adjudication_queue.csv": csv_bytes(queue.values(), QUEUE_FIELDS),
        }, readonly=True)
    return Review(path, first, second, queue)
