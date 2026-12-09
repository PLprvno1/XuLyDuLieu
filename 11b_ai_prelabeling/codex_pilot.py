"""Persist Codex-native six-row pilot results without an API-shaped response."""

from collections import Counter
from datetime import UTC, datetime
import json
from pathlib import Path
import sys

import llm
from pilot import HERE, PROMPT_VERSION, load_run, pilot_ids, prompt, report, run_path, sources
from protocol import csv_bytes, storage


RUN_ID = "codex-gpt-6-luna-pilot6-v1"
MODEL = "gpt-6-luna"
PROMPT_VERSION = "11B-C.1"
PROMPT_TEXT = """Task 11B-C pilot v1

Đọc raw_comment trước, đối chiếu clean_comment_basic và clean_comment_teencode. Theo guideline sentiment v1.1, gán thái độ tổng thể mà người viết thể hiện. Không dùng rating hoặc weak label. Neutral cần nội dung mô tả, câu hỏi hoặc đánh giá thông thường đủ ngữ cảnh, không lấy câu chỉ ghi tên cửa hàng làm ví dụ. Mixed=true khi có cả bằng chứng khen và chê từ người viết. Uncertain khi có đánh giá nhưng chưa xác định chiều đáng tin cậy hoặc hai chiều khó phân xử. Exclude khi nội dung không thể dùng. Trả đúng schema năm trường. Confidence phản ánh độ chắc chắn. needs_human_review=true khi cần người kiểm tra thêm.

Phân tích sáu mẫu pilot cố định A=2, B=2, C=2 bằng suy luận Codex trực tiếp. Không gọi API."""

PREDICTIONS = {
    "ann_0afba55e692eeaa64fc06f9b": dict(predicted_sentiment="Positive", confidence="high", mixed_sentiment=False,
        reason="Bản gốc viết tắt nhưng ‘ngon’ khen đồ uống và ‘dễ thương’ khen nhân viên. Hai tín hiệu cùng chiều.",
        needs_human_review=False),
    "ann_7469aff967a4dc44780d11bd": dict(predicted_sentiment="Positive", confidence="high", mixed_sentiment=False,
        reason="Khen rõ nhân viên thân thiện, nhiệt tình, vui vẻ và nói sẽ quay lại nhiều lần.",
        needs_human_review=False),
    "ann_efb281893007fcd4d4d627e3": dict(predicted_sentiment="Positive", confidence="high", mixed_sentiment=False,
        reason="Có thông tin về tầng, tầm nhìn và giờ đóng cửa, đồng thời đánh giá tầm nhìn ‘rất tuyệt’. Thái độ tích cực rõ, không có lời chê.",
        needs_human_review=False),
    "ann_ab0776b937153f4afd943b09": dict(predicted_sentiment="Neutral", confidence="medium", mixed_sentiment=False,
        reason="Chủ yếu nêu không khí, vị cà phê đậm và vị trí đậu xe. ‘Ok’ là đánh giá nhẹ, chưa đủ căn cứ cho thái độ tổng thể rõ ràng.",
        needs_human_review=True),
    "ann_6f17511d3a80c24544a7d5c1": dict(predicted_sentiment="Negative", confidence="high", mixed_sentiment=True,
        reason="Người viết nói ‘vô cùng khó chịu’ về thái độ phục vụ, rồi nêu ‘Trừ bạn này’. Có khen nhân viên khác dễ thương, nhưng phàn nàn về người và sự việc cụ thể chi phối kết luận.",
        needs_human_review=True),
    "ann_3d213ace8d13ffc7abae755d": dict(predicted_sentiment="Positive", confidence="high", mixed_sentiment=False,
        reason="Ly nước rơi do sự cố khi mang đi. Người viết hài lòng vì nhân viên vui vẻ làm lại miễn phí, không đổ lỗi và giúp họ tiếp tục dùng sản phẩm.",
        needs_human_review=False),
}


def create(project):
    source = sources(project)
    ids = pilot_ids(source)
    if set(ids) != PREDICTIONS.keys():
        raise ValueError("Các ID pilot cố định đã đổi. Không tạo dự đoán cho tập khác.")
    for prediction in PREDICTIONS.values():
        llm.validate(prediction)
    folder = run_path(HERE, RUN_ID)
    if folder.exists():
        raise FileExistsError(f"Giữ nguyên run đã có: {folder}")
    raw_folder = folder / "raw"
    raw_folder.mkdir(parents=True)
    created = datetime.now(UTC).isoformat()
    prompt_path = folder / "prompt.md"
    prompt_path.write_text(PROMPT_TEXT + "\n", encoding="utf-8", newline="\n")
    prompt_sha = storage.sha(prompt_path.read_bytes())
    meta = dict(run_id=RUN_ID, provider="codex_direct", model=MODEL, model_version=MODEL,
        prompt_version=PROMPT_VERSION, created_at_utc=created, source_sha256=source.hashes,
        guideline_version="1.1", guideline_sha256=storage.sha(source.guide), prompt_sha256=prompt_sha,
        schema=llm.SCHEMA, schema_sha256=storage.sha(storage.json_bytes(llm.SCHEMA)),
        example_annotation_ids=[row["annotation_id"] for row in source.examples], pilot_ids=ids,
        prediction_origin="native_codex_inference", api_calls=0,
        prices_usd_per_million=dict(INPUT=None, CACHED_INPUT=None, OUTPUT=None),
        decision_inputs=["raw_comment", "clean_comment_basic", "clean_comment_teencode",
                         "annotation_guidelines_v1.1", "eligible_gold_examples"],
        excluded_decision_inputs=["rating", "sentiment_weak_label", "sample_group", "selection_score"])
    storage.atomic_write(folder / "manifest.json", storage.json_bytes(meta))
    for number, ident in enumerate(ids, 1):
        pair = prompt(source, source.rows[ident])
        prediction = PREDICTIONS[ident]
        record = dict(annotation_id=ident, sample_group=source.groups[ident], response_origin="native_codex",
            provider="codex_direct", model=MODEL, model_version=MODEL, prompt_version=PROMPT_VERSION,
            prompt_sha256=prompt_sha, guideline_version="1.1", guideline_sha256=meta["guideline_sha256"],
            created_at_utc=created, received_at_utc=created, prediction=prediction,
            raw_response=json.dumps(prediction, ensure_ascii=False, separators=(",", ":")), usage=None,
            external_api_call=False, source_row_prompt_sha256=storage.sha(storage.json_bytes(pair)))
        storage.atomic_write(raw_folder / f"{number:04d}-{ident}.json", storage.json_bytes(record))
    _, results, attempts = load_run(folder, source)
    summary = report(folder, source, meta, results, attempts)
    meta["predictions_csv_sha256"] = storage.sha((folder / "predictions.csv").read_bytes())
    storage.atomic_write(folder / "manifest.json", storage.json_bytes(meta))
    lines = ["# Task 11B-C · Codex trực tiếp · Pilot sáu mẫu", "",
        f"Model Codex `{MODEL}`. Tạo lúc `{created}`. Sáu ID cố định, hai mẫu mỗi nhóm A/B/C.", "",
        "| ID | Nhóm | Dự đoán | Confidence | Mixed | Cần người xem | Lý do |",
        "|---|---|---|---|---|---|---|"]
    for ident in ids:
        prediction = PREDICTIONS[ident]
        lines.append(f"| {ident} | {source.groups[ident]} | {prediction['predicted_sentiment']} | "
                     f"{prediction['confidence']} | {str(prediction['mixed_sentiment']).lower()} | "
                     f"{str(prediction['needs_human_review']).lower()} | {prediction['reason']} |")
    lines += ["", "## Kiểm tra pilot", "",
        "- Phân bố gợi ý · " + ", ".join(f"{key} {value}" for key, value in summary["outcome_counts"].items()) + ".",
        f"- Cần người xem · {summary['flagged']}/6.", f"- Schema hợp lệ · {len(results)}/6.",
        "- Gemini/OpenAI API và dịch vụ tính phí khác · 0 cuộc gọi. Chi phí API · USD 0. Không có usage token API để ước tính.",
        "- Codex trực tiếp không cung cấp usage hoặc phản hồi HTTP nhà cung cấp. CSV và JSON thô lưu kết quả Codex cùng provenance, không dựng giả dữ liệu API.",
        "- Gold chỉ có bốn mục Neutral. ‘Highlands CF Hồng Lạc’ chỉ ghi tên cửa hàng nên bị loại khỏi ví dụ chuẩn. Hai mẫu còn lại cũng có giới hạn: một câu đề nghị nhẹ, một câu so sánh rất ngắn; ví dụ mô tả chi tiết có sắc thái đánh giá nhẹ. Xem `neutral_gold_example_audit.md`.",
        "- Chưa tạo đánh giá blind 75 mẫu. Khi có dự đoán đủ 300, sáu mẫu pilot sẽ bị loại khỏi tập human blind. Khóa checksum cả 300 gợi ý trước khi Annotator A bắt đầu. Giao diện đánh giá chỉ đọc gói blind văn bản, không đọc dự đoán. Chỉ ghép kết quả sau khi có 75 quyết định người dùng đã lưu.",
        "", "## Provenance", "", f"- Prompt Codex · `{prompt_sha}`.",
        f"- Schema · `{meta['schema_sha256']}`.", f"- CSV · `{meta['predictions_csv_sha256']}`.",
        f"- Guideline · `{meta['guideline_sha256']}`.", ""]
    (folder / "pilot_report.md").write_text("\n".join(lines), encoding="utf-8", newline="\n")
    meta["output_sha256"] = {path.relative_to(folder).as_posix(): storage.sha(path.read_bytes())
                             for path in folder.rglob("*") if path.is_file() and path.name != "manifest.json"}
    storage.atomic_write(folder / "manifest.json", storage.json_bytes(meta))
    return folder, meta, summary


def main():
    folder, meta, summary = create(HERE.parent)
    print(f"Codex pilot · 6/6 · {folder}")
    print(json.dumps(dict(outcomes=summary["outcome_counts"], flags=summary["flagged"],
                          csv_sha256=meta["predictions_csv_sha256"]), ensure_ascii=False))


if __name__ == "__main__":
    main()
