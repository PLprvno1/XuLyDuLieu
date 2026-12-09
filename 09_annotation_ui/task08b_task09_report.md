# Báo cáo bàn giao · Task 08B và Task 09

## 1. Hướng dẫn và thiết kế pilot

[Hướng dẫn v1.1](../08_annotation/annotation_guidelines_v1.1.md) giữ ba nhãn polarity, hai trạng thái xử lý và nguyên tắc đọc bản gốc trước. Phiên bản này thêm ví dụ đối chiếu mô tả trung tính, khen nhẹ, chê nhẹ và đánh giá mơ hồ. Các cụm “uống cũng được”, “tạm ổn” và “bình thường” được đọc theo ngữ cảnh. Confidence đo độ chắc chắn của quyết định. [Schema v1.1](../08_annotation/annotation_schema_v1.1.json)

Pilot có 200 review và 200 nhóm khác nhau, từ 173 Place ID. Phân bổ giữ nguyên 140 mẫu ngẫu nhiên theo nhóm, 30 bổ sung ca khó và 30 bổ sung độ phủ. Với nhánh ngẫu nhiên, đơn vị lấy mẫu là một nhóm liên thông trong 20.033 nhóm. Mỗi nhóm có xác suất chọn `140/20.033` (khoảng 0,699%). Điều kiện đã chọn nhóm, một dòng đủ điều kiện có xác suất `1/n` với `n` là số dòng đủ điều kiện của nhóm. Nhánh này giữ nguyên 140 mẫu ban đầu. Hai nhánh bổ sung dùng rating × độ dài và ưu tiên Place ID ít xuất hiện tại thời điểm chọn. Toàn bộ pilot dùng để hiệu chỉnh hướng dẫn. Task 11–12 có thể xây mẫu đánh giá độc lập theo đơn vị và phân bố mục tiêu.

## 2. Thay thế ba mẫu từng nằm trong pilot AI

Hai template đều trống trước khi sửa. Tool 08B dùng seed `20261120`, loại các review từng nằm trong pilot AI, tránh tất cả nhóm đã có trong pilot gốc và giữ vị trí của các mẫu bị thay. Khi xếp ứng viên, ưu tiên cùng rating và dải độ dài, sau đó ưu tiên Place ID ít xuất hiện và dùng SHA256 theo seed để giải quyết đồng hạng. Nhánh ca khó tiếp tục yêu cầu tín hiệu ca khó. Cả ba thay thế đều khớp tầng ban đầu.

| Nhánh | Rating | Token cách trắng | Annotation ID cũ | Annotation ID mới |
|---|---:|---|---|---|
| Bổ sung độ phủ | 4 | 61+ | `ann_aebcd411f7941bc2ed1dd57d` | `ann_ed80e608ac42e6f0ce6467f0` |
| Bổ sung ca khó | 2 | 6–20 | `ann_616d0e55ed2efcbb44ba9bd8` | `ann_37112b9a421e059a0977ec9b` |
| Bổ sung ca khó | 3 | 21–60 | `ann_fef9727a9e6f23728d35da11` | `ann_032ce440703534209c1e0e91` |

197 review được giữ nguyên. Danh sách cuối có 0 review giao với pilot AI. Cả hai template dùng cùng danh sách, cùng thứ tự, cùng văn bản. Mọi trường gán nhãn trống. Các cột được giới hạn theo schema mù và chỉ riêng mã annotator khác nhau. 59 hash nguồn được đối chiếu với kết quả Task 08 và khớp. Lượt lặp Task 08B mất 16,121 giây và cho 18 hash đầu ra giống lượt đầu. [Manifest pilot v1.1](../08_annotation/sampling_manifest.json)

| Tệp | Dòng | SHA256 |
|---|---:|---|
| [pilot_annotator_A.csv](../08_annotation/pilot_annotator_A.csv) | 200 | `225020f544ca5b14e6d42a3b2d86af773d667e576a10639eeb5a6c027c3057ee` |
| [pilot_annotator_B.csv](../08_annotation/pilot_annotator_B.csv) | 200 | `1f76c3c85a1ea6422ada8384e2d594919ed5474978b699bfff609b55dbbc083f` |
| [pilot_annotation_master.csv](../08_annotation/pilot_annotation_master.csv) | 200 | `92e38f0ad2c0cc979d2af07edb4e4c6b4644aa6cd0d76bc0ce7983315c0634f7` |
| [duplicate_review_check.csv](../08_annotation/duplicate_review_check.csv) | 495 | `3271ef5d192534df6de26876660f3f1ce3a085b5858ed6eb6b725b53d7493c58` |

## 3. Kiểm toán nhóm gần trùng

Danh sách nội bộ gồm 34 nhóm liên thông có ít nhất 10 dòng và 461 cặp biến thể gần trùng. Trong các cặp, 265 dòng mang cờ cầu giữa các thành phần trùng chính xác, gồm 259 dòng có một cặp làm bằng chứng duy nhất cho liên kết đó. Có 2 cặp có thay đổi token phủ định, 2 cặp có tín hiệu cảm xúc trái chiều, 265 cặp gần sàn độ dài và 95 cặp có cụm văn bản trùng được lặp từ 5 dòng. Các cờ có thể cùng xuất hiện. Giữ nguyên dữ liệu và nhóm. Các tín hiệu từ vựng được dùng để chọn ca cần xem thủ công khi kiểm tra leakage ở Task 12. [Phương pháp và số liệu gắn cờ](../08_annotation/duplicate_review_report.md)

## 4. Tool 09 và cách bàn giao

Ứng dụng dùng [script Tkinter](09_sentiment_annotation_ui.py) và [mô-đun lưu hồ sơ](annotation_storage.py). Khi mở, ứng dụng kiểm tra annotator, phiên bản, schema, SHA256 của file và SHA256 từng bản văn bản trên 200 ID. Vùng trên hiển thị annotator, ID, vị trí và tiến độ. Bên trái là bản gốc lớn hơn, bên dưới là Basic và Teencode, tất cả ở chế độ chỉ đọc. Nhãn, trạng thái, confidence, cờ mixed và ghi chú nằm bên phải. Các nút điều hướng và thông báo lưu nằm dưới.

Mỗi annotator nhận hai script, file CSV và manifest của mình, hướng dẫn v1.1 và schema v1.1. Điều phối viên giữ master, danh sách kiểm toán và kết quả mỗi bên. [Hướng dẫn chạy, phân phối và khôi phục](README.md) · [Manifest A](../08_annotation/pilot_annotator_A_manifest.json) · [Manifest B](../08_annotation/pilot_annotator_B_manifest.json)

### Lệnh đã kiểm tra

```powershell
py -X utf8 -B .\08_annotation\08b_finalize_pilot.py
py -B .\09_annotation_ui\09_sentiment_annotation_ui.py --help
py -X utf8 -B -m unittest discover -s 08_annotation -p "test_*.py" -v
py -X utf8 -B -m unittest discover -s 09_annotation_ui -p "test_*.py" -v
python -X utf8 -B -m unittest discover -s 09_annotation_ui -p "test_*.py" -v
```

Kiểm tra khởi động qua entry point trên Windows 11 bằng `--annotator A` và `--annotator B` với `--work-dir` trỏ đến thư mục tạm. Phát hiện được cửa sổ Windows của từng tiến trình và gửi thao tác đóng bình thường. Cả hai lần trả mã 0 với 0/200 dòng hoàn thành. GUI được kiểm tra với Python 3.14.10/Tk 9.0.4 và Python 3.12.10/Tk 8.6.15.

## 5. Kiểm thử và giới hạn

**Task 08B và hồi quy Task 08 tương ứng 14 đạt, 0 lỗi. Tool 09 tương ứng 14 đạt, 0 lỗi**, gồm 10 test lưu và xác thực cùng 4 test mở cửa sổ. Lượt thử Python 3.12 chạy lại cùng 14 test Tool 09.

| Nhóm kiểm thử | Kết quả |
|---|---|
| Thay thế đúng tầng, loại trùng AI và nhóm cũ, chặn phiên bản đã có ghi chú | Đạt |
| Nhận diện cầu, cờ phủ định và tín hiệu trái chiều | Đạt |
| Mở cả hai pilot thật, 200 dòng, các khung văn bản chỉ đọc, ban đầu chưa chọn nhãn | Đạt |
| Lưu Positive, Neutral, Negative, Uncertain và Exclude trên mẫu minh họa | Đạt |
| Chặn thiếu lý do, confidence hoặc mâu thuẫn status–label. Giữ màn hình khi lưu lỗi | Đạt |
| Giữ ghi chú khi điều hướng, yêu cầu xác nhận khi đổi nhãn, khôi phục vị trí đã mở và bản nháp | Đạt |
| Chặn sai annotator hoặc checksum, bảo toàn cột bất biến và file nguồn, tách lock và đầu ra A/B | Đạt |
| Lỗi thay file, gián đoạn xuất CSV, khôi phục backup có chủ đích và tiến trình thoát đột ngột trước khi thay hồ sơ | Đạt |

Lệnh `--help` ban đầu gặp lỗi mã hóa tiếng Việt khi stdout chuyển hướng trên Windows. Đã đặt đầu ra CLI là UTF-8 và chạy kiểm tra lại thành công. Các kiểm thử ghi trên dữ liệu minh họa hoặc trong thư mục tạm. Hai file pilot thật vẫn còn trống.

Bản nháp được ghi sau khi ngừng chỉnh khoảng 0,4 giây. Việc buộc đóng trong khoảng này có thể làm mất vài ký tự vừa nhập. File hồ sơ, backup, CSV và tiến độ là các tệp riêng. Khi xuất CSV bị gián đoạn, hồ sơ đã ghi cho phép tạo lại CSV trên lần mở sau. Chia gói trên hai máy được hỗ trợ qua đường dẫn cục bộ. Kiểm thử thực tế sử dụng hai phiên trên cùng một máy Windows.

## 6. Các điểm gửi kiểm chứng

1. Bốn ví dụ v1.1 đã phân biệt rõ mô tả, cảm xúc nhẹ và tín hiệu mơ hồ chưa?
2. Việc giữ 140 mẫu ngẫu nhiên theo nhóm và thay ba dòng trong hai nhánh bổ sung có phù hợp với mục đích hiệu chỉnh không?
3. Ở Task 12, các nhóm lớn, cầu đơn và cặp phủ định nào cần được kiểm tra trước khi chia tập?
4. Quy tắc bắt buộc chọn confidence, cờ mixed cho ba nhãn, bản nháp riêng và luồng xác nhận đổi quyết định đã đủ rõ cho hai annotator chưa?

Công việc dừng ở Task 09, chờ hai người gán nhãn thực và kiểm chứng trước khi chuyển sang Task 10.
