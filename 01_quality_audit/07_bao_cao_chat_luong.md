# DATA QUALITY AUDIT — HIGHLANDS COFFEE

- Tool: `01_data_quality_audit.py` v1.0.0
- Input: `F:\XuLy\ket_qua_loc\valid_365_ngay_gan_nhat.csv`
- Dữ liệu đầu vào **chỉ đọc**; toàn bộ file đầu ra là bản sao/báo cáo mới.
- Đây là **kiểm định tự động sơ bộ**, KHÔNG phải chứng nhận chất lượng, KHÔNG tự xóa review và KHÔNG gán nhãn cảm xúc.

## 1. Quy mô dữ liệu

| Chỉ tiêu | Giá trị |
|---|---:|
| Số dòng đầu vào | 21,723 |
| Số `review_id` khác nhau (không rỗng) | 21,723 |
| Số cặp `(place_id, review_id)` khác nhau (không rỗng) | 21,723 |
| Số `place_id` khác nhau | 414 |
| Dòng có comment không rỗng | 21,723 |
| Trung vị độ dài ký tự | 64 |
| Dòng dài tối đa | 2,710 ký tự |
| Dòng có 1–5 từ (thống kê, không tự xóa) | 2,735 |
| Dòng <= 20 ký tự (thống kê, không tự xóa) | 2,072 |

## 2. Trùng lặp và phân biệt duplicate ID / duplicate text

| Chỉ tiêu | Giá trị |
|---|---:|
| ID review lặp vượt lần xuất hiện đầu | 0 |
| Cặp place/review lặp vượt lần xuất hiện đầu | 0 |
| Nhóm văn bản lặp (NFC + casefold + gộp khoảng trắng) | 369 |
| Dòng văn bản lặp vượt lần xuất hiện đầu | 1,224 |
| Nhóm văn bản xuất hiện ở >=2 cửa hàng | 332 |
| Dòng thuộc nhóm văn bản xuất hiện ở >=2 cửa hàng | 1,496 |

**Lưu ý:** review có câu ngắn giống nhau không nhất thiết là spam; không được xóa hàng loạt theo `qa_dup_text`.

## 3. Phân bố rating — KHÔNG PHẢI nhãn cảm xúc

| Rating | Số dòng |
|---|---:|
| 1 | 5,052 |
| 2 | 796 |
| 3 | 753 |
| 4 | 1,194 |
| 5 | 13,928 |

`sentiment_weak_label` (nếu tồn tại) là nhãn suy từ rating; tuyệt đối không dùng thay bộ gold label để chứng minh chất lượng mô hình phân tích **nội dung**.

## 4. Cảnh báo chất lượng dữ liệu

| Cờ cần kiểm tra | Số dòng | Tỷ lệ toàn bộ |
|---|---:|---:|
| `character_repeated_7plus` | 63 | 0.29% |
| `long_duplicate_text_same_place` | 32 | 0.15% |
| `very_long_text_over_2000_chars` | 17 | 0.08% |
| `long_duplicate_text_cross_store` | 10 | 0.05% |
| `hidden_control_characters` | 5 | 0.02% |

- Tổng dòng được gắn trạng thái `needs_manual_review`: **118** (0.54%).
- Tổng dòng có trạng thái `candidate_keep`: **21,605**.
- Các nhóm cờ có thể **giao nhau**; không cộng số lượng cờ rồi coi là tổng số dòng lỗi.
- Một dòng `candidate_keep` **không có nghĩa là đã được xác nhận sạch**.
- Review rất ngắn, chứa emoji, hoặc văn bản phổ biến không bị tự động loại; thống kê riêng để lấy mẫu kiểm tra.

## 5. Thời gian

| Chỉ tiêu | Số dòng |
|---|---:|
| Thiếu/không đọc được `date_min`, `date_max` hoặc `collected_at` | 0 |
| Khoảng ngày đảo thứ tự | 0 |
| Khoảng ngày ngoài cửa sổ 365 ngày, hoặc nằm sau ngày crawl | 0 |
| `review_date` là ngày chính xác (nếu có) | 0 |

`date_min` và `date_max` từ crawler là **khoảng ước lượng**; không được diễn giải chúng như ngày chính xác. Cửa sổ 365 ngày được tính riêng theo `collected_at` của từng review, không dựa vào ngày chạy tool.

## 6. Các cửa hàng có nhiều bản ghi nhất

| Cửa hàng (tên trong nguồn) | Review | Cần kiểm tra |
|---|---:|---:|
| Highlands Coffee Saigon Post Office | 428 | 0 |
| Highlands Coffee 252 Quốc Lộ 55 - Xuyên Mộc | 294 | 1 |
| Highlands Coffee 686 Trường Chinh Tân Bình | 258 | 0 |
| Highlands Coffee Saigon Pavillon D3 | 228 | 2 |
| Highlands Coffee Lũy Bán Bích | 193 | 0 |
| Highlands Coffee | 164 | 4 |
| Highlands Coffee | 157 | 0 |
| Highlands Coffee Bưu Điện Thị Nghè | 150 | 1 |
| Highlands Coffee Hoàng Minh Giám - Phú Nhuận | 150 | 2 |
| Highlands Coffee 150 Hạ Long Vũng Tàu | 146 | 0 |

Tên địa điểm không đủ để xác minh phạm vi hành chính. Nếu đề tài chỉ nghiên cứu TP.HCM, cần đối chiếu danh sách cửa hàng/manifest với tiêu chí địa giới đã công bố.

## 7. Các file đầu ra và cách sử dụng

1. `01_toan_bo_co_qa.csv` — toàn bộ review gốc và các cột bổ sung QA (không sửa `comment`).
2. `02_can_kiem_tra_thu_cong.csv` — các review được flag, **không phải danh sách tự động loại**; có cột trống để ghi quyết định của người kiểm tra.
3. `03_nhom_trung_noi_dung.csv` — các nhóm trùng nội dung, mức độ xuất hiện và số cửa hàng.
4. `04_thong_ke_cua_hang.csv` — thống kê theo `place_id`.
5. `05_mau_kiem_tra_thu_cong.csv` — mẫu kiểm tra ngẫu nhiên có chủ đích theo nhóm review và rating; KHÔNG phải gold label hay mẫu đại diện thống kê tự nhiên.
6. `06_chi_so_chat_luong.json` — toàn bộ chỉ số kiểm định dạng máy đọc.
7. `07_bao_cao_chat_luong.md` — báo cáo này.

## 8. Thứ tự khuyến nghị

- **Bước A:** đọc báo cáo và mẫu 150 dòng; xem các ví dụ có lỗi thực hay chỉ là cảnh báo giả.
- **Bước B:** quyết định quy tắc `keep` / `exclude` / `needs_review` dựa trên bằng chứng, không xóa theo rating, cảm xúc hoặc độ dài văn bản cứng nhắc.
- **Bước C:** mới tạo `02_cleaning/clean_basic.csv` với `raw_comment` và `clean_comment_basic` song song.
- **Bước D:** thử teencode dictionary và mô hình sửa lỗi tiếng Việt có đối chứng trên mẫu, kiểm tra thay đổi nghĩa/phủ định.
- **Bước E:** thiết kế hướng dẫn gán nhãn Positive/Neutral/Negative, nhãn chuẩn dựa trên văn bản, rồi chia train/validation/test chống leakage.

**Giới hạn:** tool chỉ nhận diện **trùng nội dung chính xác sau chuẩn hóa tối thiểu**, chưa tìm trùng gần (near-duplicate), không xác thực địa lý, không xác thực nguồn review và không phát hiện spam bằng mô hình học máy. Cần kiểm tra bằng người trước khi loại bất kỳ nhóm nào.
