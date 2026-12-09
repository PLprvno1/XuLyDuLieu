# TOOL 05 — AI Correction Quality Audit

- Đầu vào: `F:\XuLy\04_ai_pilot\ai_pilot_review.csv`
- Tổng mẫu: **120**
- AI có thay đổi: **59**
- Cảnh báo ưu tiên cao: **10**; trung bình: **27**; thấp: **22**; không xử lý/không đổi: **61**

## Thống kê cờ rủi ro

- `ambiguous_abbreviation_changed`: 23
- `emoji_changed`: 10
- `tool04_risk_flag`: 9
- `sentiment_vocabulary_changed`: 5
- `ai_not_processed`: 5
- `emphasis_changed`: 4
- `brand_or_product_changed`: 3
- `negation_changed`: 3
- `many_edits`: 2
- `large_length_change`: 1

## Hướng dẫn duyệt

1. Mở `ai_audit_review.csv`, ưu tiên các dòng `high`, sau đó `medium`, `low`.
2. Điền `review_meaning_preserved` và `review_polarity_preserved` bằng `yes`/`no`/`uncertain`.
3. Điền `review_decision` bằng `approve`/`reject`/`hold`; thêm lý do vào `review_note`.
4. Chỉ `approve` khi bảo toàn cả nghĩa lẫn sắc thái cảm xúc; không được coi cờ rủi ro là nhãn thật.
5. Nếu chạy lại, dùng `--review-file` trỏ tới file đã duyệt và `--outdir` mới, để giữ nguyên đánh giá.
6. Các tỷ lệ trên tập con do người chọn duyệt không phải độ chính xác đại diện cho toàn bộ dữ liệu.

**Không tự động áp dụng sửa lỗi AI vào 21.605 bình luận.**
