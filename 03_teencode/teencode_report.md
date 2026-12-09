# TOOL 03 — CHUẨN HÓA TEENCODE CÓ KIỂM DUYỆT

- Phiên bản: `3.0.0`
- File đầu vào: `F:\XuLy\02_cleaning\clean_basic.csv`
- SHA256 nguồn: `9c18a9296cd021a41c48e757f1ea2688938fb2d70183c154c2b79f4c3bc1e32f`
- Từ điển đang sử dụng: `F:\XuLy\03_teencode\teencode_approvals.csv`
- **Không tự phê duyệt mapping; không sửa `comment`, `raw_comment` hoặc `clean_comment_basic`.**

## Kết quả

| Chỉ tiêu | Số lượng |
|---|---:|
| Review đầu vào / đầu ra | 21605 / 21605 |
| Review có thay đổi | 1932 |
| Số lần thay token | 3262 |
| Mapping an toàn đã được người duyệt | 17 |
| Vị trí đa nghĩa đã được người duyệt | 0 |
| Vị trí đa nghĩa đang được liệt kê để duyệt | 4257 |
| Dòng mẫu kiểm tra trước/sau | 120 |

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
