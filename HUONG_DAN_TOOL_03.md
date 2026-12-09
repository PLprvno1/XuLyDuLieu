# Highlands Coffee — Tool 03: Teencode Normalization (có kiểm duyệt)

**Phiên bản:** 3.0.0 · **Yêu cầu:** Python 3.9+, **chỉ dùng thư viện chuẩn** · **Tính chất:** bản biến thể thực nghiệm, không phải bộ dữ liệu gold.

Tool 03 nhận dữ liệu **sau Tool 02** (`clean_basic.csv`); không gán nhãn cảm xúc, không sửa lỗi bằng AI, không loại trùng, không thay đổi file gốc và không tác động tới 118 review còn ở `needs_review.csv`.

## 1. Cài đặt

Đặt các file theo cấu trúc:

```text
F:\XuLy\
├── 03_teencode_normalization.py           ← script tải về
├── 02_cleaning\
│   ├── clean_basic.csv                  ← đầu vào từ Tool 02
│   └── teencode_dictionary_template.csv ← 44 mapping ứng viên của Tool 02
└── 03_teencode\                         ← tự tạo khi chạy lần đầu
```

Nếu bạn đã để `clean_basic.csv` và `teencode_dictionary_template.csv` ngay ở `F:\XuLy`, script cũng tự tìm được.

Chạy bằng PowerShell:

```powershell
cd F:\XuLy
py .\03_teencode_normalization.py
```

Hoặc chỉ định file/tùy chọn:

```powershell
py .\03_teencode_normalization.py --input "F:\XuLy\02_cleaning\clean_basic.csv" --output "F:\XuLy\03_teencode" --pilot-size 120 --seed 42
```

> **Quan trọng:** Lần chạy đầu dự kiến **0 dòng thay đổi**, vì mọi quyết định phê duyệt còn trống. Đó là chủ ý để tránh sửa sai văn bản nghiên cứu. Tool trước hết tạo file để bạn duyệt.

## 2. Duyệt từ điển một cách an toàn

Mở `F:\XuLy\03_teencode\teencode_approvals.csv` (file tự tạo và **không bị ghi đè khi chạy lại**).

Các cột chính:

- `token`: cách viết tìm thấy, ví dụ `ko`.
- `suggested_replacement`: dạng đề xuất, ví dụ `không`.
- `risk_level`:
  - `suggested_safe`: ít mơ hồ hơn nhưng vẫn **cần bạn quyết định**.
  - `needs_context`: đa nghĩa, **không thể thay toàn cục**.
  - `blocked`: từ bị khóa (ví dụ `highland`, `highlands`).
- `review_decision`: ghi **`approve`**, `reject`, `hold` hoặc để trống.
- `review_note`: ghi lý do hoặc minh chứng sau khi xem ví dụ.

Bắt đầu bằng 1–3 mapping tương đối rõ nghĩa (`ko`, `đc`, `khôg`) sau khi xem `teencode_preview_not_applied.csv`. Chạy lại script để kiểm tra `teencode_change_log.csv`, đặc biệt các trường hợp `Ko`/`KO`, câu phủ định và câu có tên riêng. Không nên mặc định phê duyệt tất cả dòng `suggested_safe`; một số mục là từ kéo dài có tác dụng biểu cảm.

### Phê duyệt từng vị trí cho từ đa nghĩa

Mở `F:\XuLy\03_teencode\context_approvals.csv`, lọc token `nv`, `vs`, `k`, `cf`... Mỗi dòng ứng với **một vị trí cụ thể** của từ trong một review, có `context_excerpt`, `start`, `end`, `text_sha256`. Nhập `approve` ở cột `review_decision` **chỉ khi đã chắc nghĩa đúng**.

Chỉ được sửa `review_decision` và `review_note`; **không sửa** `review_id`, `place_id`, `start`, `end`, `token`, `suggested_replacement`, `text_sha256`. Từ `needs_context` dù được đánh `approve` trong **từ điển**, cũng không bị thay hàng loạt: phải duyệt ở file theo vị trí. Các mục `blocked` tuyệt đối không thay.

Cả hai file quyết định được giữ nguyên khi chạy lại. Nếu thay đổi đầu vào khiến một vị trí đã duyệt không còn khớp checksum/offset, tool dừng với thông báo lỗi, không âm thầm áp dụng quyết định cũ.

**Khi dùng Excel:** import CSV theo UTF-8 và đọc toàn bộ cột ID/checksum như *Text*. Nội dung review người dùng có thể bắt đầu bằng ký tự công thức; tránh mở/chạy công thức trên dữ liệu không đáng tin cậy. Bạn có thể chỉnh bằng VS Code với extension Rainbow CSV.

## 3. Đầu ra

| Tên file trong `03_teencode` | Vai trò |
|---|---|
| `teencode_approvals.csv` | Bảng phê duyệt mapping toàn cục; chỉ áp dụng `suggested_safe` được duyệt. **Giữ quyết định khi chạy lại.** |
| `context_approvals.csv` | Duyệt từng vị trí `needs_context`; **giữ quyết định khi chạy lại.** |
| `clean_teencode.csv` | Tất cả review đầu vào, giữ cột cũ và thêm `clean_comment_teencode`, cờ/thống kê thay thế. |
| `teencode_change_log.csv` | Mỗi lượt thay token được duyệt: vị trí, nguồn duyệt, ngữ cảnh trước/sau. |
| `teencode_token_summary.csv` | Số lần xuất hiện, số review, số lần đã áp dụng/chưa áp dụng theo token. |
| `teencode_preview_not_applied.csv` | Xem trước đề xuất từ nhóm `suggested_safe` (tối đa 3 ví dụ/token), **không phải bản sửa đã duyệt**. |
| `teencode_pilot_validation.csv` | Mẫu đối chứng trước/sau với cột trống để đánh giá giữ nghĩa, giữ cực tính cảm xúc. |
| `teencode_report.json`, `teencode_report.md` | Báo cáo số lượng, SHA256 của nguồn/từ điển và phương pháp. |
| `context_new_candidates.csv` | Chỉ có khi chạy lại với danh sách vị trí khác mới phát sinh; không ghi đè bảng duyệt cũ. |

## 4. Kiểm tra đầu ra trước khi sử dụng

1. Tổng dòng `clean_teencode.csv` phải bằng dòng `clean_basic.csv`.
2. Đối chiếu `raw_comment`, `comment`, `clean_comment_basic` — phải không thay đổi.
3. Kiểm tra `teencode_change_log.csv`; những từ như `highlands` không được phép xuất hiện là token đã thay.
4. Rà soát thủ công mẫu `teencode_pilot_validation.csv`, điền `review_meaning_preserved` / `review_polarity_preserved` = `yes`/`no`/`uncertain`.
5. Nếu tỉ lệ đổi nghĩa hoặc đổi cực tính đáng kể, hủy mapping gây lỗi và chạy lại.
6. Chỉ khi có **gold labels độc lập** mới dùng `clean_comment_basic` và `clean_comment_teencode` để so sánh TF-IDF × 4 mô hình trên cùng train/test.

Không được sử dụng `rating` hoặc `sentiment_weak_label` làm ground truth.

## 5. Thử nhanh một mapping

- Lần 1: chạy tool, xem báo cáo và hai file phê duyệt.
- Trong `teencode_approvals.csv`, tìm `ko` (risk_level `suggested_safe`) và ghi `approve` ở cột `review_decision` nếu đã kiểm tra.
- Lần 2: chạy lại tool. `teencode_change_log.csv` sẽ xuất các trường hợp `ko` đã thay; đối chiếu thủ công một số câu.
- Nếu thấy sai, đổi quyết định thành `hold`/`reject`, chạy lại. Tool dựng biến thể mới trực tiếp từ `clean_comment_basic`, **không sửa nối tiếp** lên bản cũ, nên tránh lỗi sửa lặp.

## 6. Căn cứ tham khảo

- Danh sách mapping khởi tạo: https://gist.github.com/behitek/7d9441c10b3c2739499fc5a4d9ea06fb
- Sửa lỗi tiếng Việt bằng AI (dành cho **pilot tách biệt**, chưa chạy): https://huggingface.co/yammdd/vietnamese-error-correction

Các mapping từ tài liệu là gợi ý, không tự chứng minh giữ nguyên nghĩa cảm xúc trong tập Highlands.
