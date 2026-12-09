# TOOL 02 — BASIC CLEANING & PREPROCESSING ANALYSIS

- Phiên bản: `2.0.0`
- Input: `F:\XuLy\01_quality_audit\01_toan_bo_co_qa.csv`
- SHA256 input: `9fe20b0ae9be0e2352c49195385ec458a0ab3cbbcc4e6a06ef27b58320c22a33`
- Nguyên tắc: **không sửa file gốc, không tự xóa bình luận, không thay teencode, không gán nhãn**.

## 1. Kết quả phân luồng

| Chỉ tiêu | Số dòng |
|---|---:|
| Dữ liệu đầu vào | 21,723 |
| Ứng viên giữ (`candidate_keep`) | 21,605 |
| Đã xác nhận giữ (`manual_keep`) | 0 |
| Cần kiểm tra (`needs_review`) | 118 (0.54%) |
| Có quyết định loại thủ công | 0 |
| Xung đột quyết định | 0 |

`clean_basic.csv` gồm candidate_keep và manual_keep; KHÔNG mặc định bao gồm needs_review/excluded. 
`all_rows_cleaning.csv` bảo toàn mọi dòng sau khi thêm cột. Candidate_keep KHÔNG phải gold sạch.

## 2. Chuẩn hóa văn bản

| Chỉ số | Số dòng |
|---|---:|
| Văn bản được thay đổi trong bản basic | 5 (0.02%) |
| Unicode NFC | 0 |
| Khoảng trắng | 0 |
| Xóa ký tự vô hình/điều khiển | 5 |
| Chuẩn hóa khoảng trắng ở mép | 0 |

Không chuyển chữ thường, không xóa dấu/emoji, không xóa stopwords, không biến đổi từ phủ định.

## 3. Teencode — chỉ THỐNG KÊ, chưa thay từ

- Có 4,119 bình luận chứa ít nhất một ứng viên teencode không bị chặn.
- `suggested_safe` chỉ có nghĩa là **gợi ý ít mơ hồ hơn**, chưa được phê duyệt tự động.
- `needs_context` phải kiểm tra ngữ cảnh; `blocked` là từ tuyệt đối không được thay (ví dụ thương hiệu Highlands).

| Token | Lượt xuất hiện | Bình luận chứa token | Gợi ý | Mức rủi ro |
|---|---:|---:|---|---|
| `ko` | 2,655 | 1,602 | không | suggested_safe |
| `highlands` | 1,522 | 1,116 |  | blocked |
| `nv` | 1,390 | 1,173 | nhân viên | needs_context |
| `k` | 1,285 | 817 | không | needs_context |
| `highland` | 901 | 737 |  | blocked |
| `cf` | 484 | 370 | cà phê | needs_context |
| `đc` | 388 | 336 | được | suggested_safe |
| `a` | 212 | 91 | anh | needs_context |
| `vs` | 177 | 161 | với | needs_context |
| `dc` | 175 | 149 | được | needs_context |
| `r` | 157 | 136 | rồi | needs_context |
| `e` | 125 | 65 | em | needs_context |
| `mn` | 120 | 109 | mọi người | needs_context |
| `ngta` | 80 | 62 | người ta | suggested_safe |
| `j` | 56 | 48 | gì | needs_context |
| `kg` | 49 | 31 | không | needs_context |
| `mik` | 48 | 29 | mình | suggested_safe |
| `bth` | 44 | 41 | bình thường | needs_context |
| `mng` | 43 | 43 | mọi người | suggested_safe |
| `đt` | 38 | 34 | điện thoại | needs_context |
| `hnay` | 37 | 36 | hôm nay | suggested_safe |
| `mk` | 29 | 18 | mình | needs_context |

Nguồn tham khảo:
- GitHub Gist teencode: https://gist.github.com/behitek/7d9441c10b3c2739499fc5a4d9ea06fb
- Mô hình sửa lỗi tiếng Việt (dự kiến ablation, **không chạy trong Tool 02**): https://huggingface.co/yammdd/vietnamese-error-correction

## 4. Cảnh báo bổ sung (chỉ báo tham khảo)

| Dấu hiệu | Số dòng |
|---|---:|
| promotion_contact_keyword | 226 |
| stretched_letters_4plus | 223 |
| long_text_1500plus | 61 |
| bilingual_marker | 18 |

Đây là các heuristic: có URL/hotline không đồng nghĩa quảng cáo. Không loại tự động.

## 5. Các file đầu ra

- `all_rows_cleaning.csv` — Tất cả review kèm cột cleaning, dùng để truy vết
- `clean_basic.csv` — Ứng viên giữ sau chuẩn hóa cơ bản
- `excluded_reviews.csv` — Chỉ những bản ghi bị loại theo quyết định thủ công
- `needs_review.csv` — Những bản ghi có cờ QA chưa được xác nhận / xung đột
- `cleaning_changes.csv` — Chi tiết review có thay đổi kỹ thuật trước/sau
- `teencode_statistics.csv` — Tần suất token cùng rủi ro và ví dụ
- `teencode_examples.csv` — Ví dụ review thực tế cho từng ứng viên
- `teencode_dictionary_template.csv` — Danh sách từ điển đề nghị kiểm duyệt cho Tool 03
- `preprocessing_review_suggestions.csv` — Các review có dấu hiệu quảng cáo/song ngữ/ký tự kéo dài để xem xét
- `ai_pilot_sample.csv` — Mẫu nghiên cứu thử AI correction, không có nhãn thật
- `decision_conflicts.csv` — Xung đột/giá trị không hợp lệ khi nhập quyết định
- `cleaning_report.json` — Chỉ số tóm tắt và nguồn gốc dữ liệu
- `cleaning_report.md` — Báo cáo này

## 6. Công việc thủ công tiếp theo

1. Kiểm tra `needs_review.csv` và ghi **qa_manual_decision** tại file QA gốc `02_can_kiem_tra_thu_cong.csv` hoặc `05_mau_kiem_tra_thu_cong.csv`.
2. Chạy lại Tool 02; so sánh `cleaning_report.json` giữa các phiên bản.
3. Kiểm tra các đề nghị teencode trong `teencode_dictionary_template.csv`; không bật thay thế hàng loạt trước khi đánh giá.
4. Kiểm tra mẫu `ai_pilot_sample.csv` khi thử mô hình AI; kiểm tra giữ nghĩa/phủ định, không lấy nó làm gold label.
5. Khi gán nhãn, dùng **nội dung** và tránh leakage của các nhóm `qa_duplicate_group_id`; rating chỉ là metadata.

## 7. Những giới hạn cần báo cáo

- Tool **không** phát hiện mọi spam, near-duplicate, lỗi chính tả hay ngôn ngữ.
- Từ điển là gợi ý được biên soạn có chọn lọc dựa trên tài liệu, không phải gold teencode; chưa kiểm định ở quy mô tập dữ liệu.
- Mẫu AI pilot được chọn có chủ đích (60% ứng viên teencode khi đủ mẫu), **không đại diện ngẫu nhiên** cho toàn bộ 21.723 review.
- Không dùng sentiment_weak_label hay rating để tạo nhãn chuẩn.
