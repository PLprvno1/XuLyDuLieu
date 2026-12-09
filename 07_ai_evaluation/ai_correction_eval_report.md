# TOOL 07 — ĐÁNH GIÁ CHẤT LƯỢNG SỬA LỖI AI (PILOT)

- Phiên bản Tool: `1.0.0`
- Nguồn: `F:\XuLy\06_human_review\ai_human_review.csv`
- SHA256: `4c003eea562e6aaf534ba1a2bc8e57c7814ee64f2d9aac7b550da49fa699c2f9`
- Thời điểm xuất UTC: `2026-11-17T09:45:22.422205+00:00`

## 1. Phạm vi và mẫu số

- Tổng mẫu thí điểm: **120**.
- AI có thay đổi: **59**; AI không thay đổi/không xử lý: **61**.
- Đã quyết định trong nhóm AI có thay đổi: **59/59** (100.00%).

## 2. Quyết định của người kiểm duyệt

| Quyết định | Số mẫu | Tỷ lệ trên AI có thay đổi |
|---|---:|---:|
| `approve` | 40 | 67.80% |
| `reject` | 15 | 25.42% |
| `hold` | 4 | 6.78% |
| `unreviewed` | 0 | 0.00% |

**Tỷ lệ chấp nhận trong số đã chấp nhận hoặc từ chối (không tính hold): 40/(40+15) = 72.73%.**

Đây **không phải độ chính xác của mô hình**, và không được suy rộng thành tỷ lệ sửa đúng trên toàn bộ 21.605 bình luận.

## 3. Đánh giá bảo toàn ý nghĩa/cảm xúc

- Có **15** mẫu reject được đánh giá `review_meaning_preserved=no`.
- Có **6** mẫu reject được đánh giá `review_polarity_preserved=no`.
- `no` là đánh giá của người kiểm duyệt, không phải nhãn Positive/Neutral/Negative.

## 4. Phân nhóm theo mức cảnh báo

| Ưu tiên | Mẫu thay đổi | Approve | Reject | Hold | Chưa duyệt |
|---|---:|---:|---:|---:|---:|
| high | 10 | 6 | 3 | 1 | 0 |
| medium | 27 | 16 | 10 | 1 | 0 |
| low | 22 | 18 | 2 | 2 | 0 |

## 5. Cờ rủi ro (có thể trùng giữa các nhóm)

| Cờ heuristic | Số mẫu | Approve | Reject | Hold |
|---|---:|---:|---:|---:|
| `ambiguous_abbreviation_changed` | 23 | 12 | 11 | 0 |
| `brand_or_product_changed` | 3 | 1 | 2 | 0 |
| `emoji_changed` | 10 | 8 | 2 | 0 |
| `emphasis_changed` | 4 | 1 | 1 | 2 |
| `large_length_change` | 1 | 0 | 1 | 0 |
| `many_edits` | 2 | 1 | 1 | 0 |
| `negation_changed` | 3 | 3 | 0 | 0 |
| `sentiment_vocabulary_changed` | 5 | 3 | 1 | 1 |
| `tool04_risk_flag` | 9 | 6 | 2 | 1 |

## 6. Kiểm tra chất lượng bản ghi

- Bản ghi approve có cờ heuristic đáng chú ý: **21** (đưa vào danh sách rà soát, **không mặc định là sai**).
- Cảnh báo phát hiện: **29** (có thể nhiều cảnh báo trên một dòng).

- `approve_risk_flag`: 21
- `approved_expression_loss`: 7
- `hold_without_note`: 1

### Đối chiếu báo cáo Tool 06

- Đã đối chiếu: **có**.
- Sai khác số liệu: **0**.

## 7. Kết luận phương pháp

**Chưa có cơ sở đưa AI Correction vào quy trình sửa tự động toàn bộ dữ liệu.** Giữ `clean_comment_basic` và `clean_comment_teencode` làm hai biến thể để đối chứng; AI Correction là nhánh pilot riêng, chưa được sử dụng để gán nhãn cảm xúc hay thay thế văn bản chính.

Lý do: dữ liệu hiện chỉ có kiểm duyệt một người trên mẫu thí điểm; các tỷ lệ mang tính mô tả. Nếu muốn so sánh hiệu quả tiền xử lý, cần dùng cùng tập nhãn gold và cùng train/validation/test chống leakage, đánh giá macro-F1 và kết quả từng lớp cho các mô hình học máy.

### Đề xuất bước tiếp theo

1. Xem `quality_warnings.csv`; đặc biệt là các mẫu approve có từ đa nghĩa, emoji hoặc biểu cảm bị biến đổi.
2. Giữ các mẫu hold chưa quyết định, không tự gộp vào approve.
3. Xây dựng quy tắc gán nhãn Positive/Neutral/Negative và bộ nhãn gold độc lập với kết quả AI sửa văn bản.
4. Nếu có người đánh giá độc lập thứ hai, đo độ nhất quán nhãn (vd. Cohen's kappa); hiện chưa đủ dữ liệu để tính.

## 8. Tài liệu nghiên cứu tham khảo

- Palomino, M. A., & Aider, F. (2022). Evaluating the Effectiveness of Text Pre-Processing in Sentiment Analysis. Applied Sciences, 12(17), 8765. https://doi.org/10.3390/app12178765 — Tham khảo thiết kế so sánh/ablation tiền xử lý.
- Agrawal, S., & Carpuat, M. (2024). Do Text Simplification Systems Preserve Meaning? A Human Evaluation via Reading Comprehension. TACL, 12, 432–448. https://aclanthology.org/2024.tacl-1.24/ — Tham khảo đánh giá bảo toàn nội dung bằng con người (khác tác vụ sửa lỗi).
- Cohen, J. (1960). A Coefficient of Agreement for Nominal Scales. Educational and Psychological Measurement, 20(1), 37–46. https://doi.org/10.1177/001316446002000104 — Độ nhất quán giữa hai người gán nhãn độc lập, chỉ khi có dữ liệu người thứ hai.

*Lưu ý: Nguồn nghiên cứu tham khảo cho thiết kế phương pháp, không phải nguồn của các số liệu Tool 07.*
