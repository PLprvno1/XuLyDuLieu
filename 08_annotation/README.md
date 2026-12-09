# Tool 08 · Kiểm toán và lấy mẫu gán nhãn

Pilot đang dùng **hướng dẫn v1.1** đã được chốt bằng `08b_finalize_pilot.py`. [Hướng dẫn v1.1](annotation_guidelines_v1.1.md) và manifest A/B đi cùng file mẫu tương ứng. `sampling_manifest_v1.0.json` ghi nhận pilot ban đầu để tái lập. Các lệnh Tool 08 bên dưới dùng cho kiểm toán hoặc tái lập pilot ban đầu trong thư mục kết quả riêng. Quy trình chuẩn bị gói và mở v1.1 nằm trong [README Tool 09](../09_annotation_ui/README.md).

Chạy tại `F:\XuLy` với Python 3.12. Tool dùng thư viện chuẩn Python.

```powershell
python -X utf8 08_annotation/08_annotation_prepare.py --help
python -X utf8 08_annotation/08_annotation_prepare.py --dry-run
python -X utf8 -B -m unittest discover -s 08_annotation -p "test_*.py" -v
python -X utf8 08_annotation/08_annotation_prepare.py --seed 20261120
```

`--root` trỏ đến thư mục chứa dữ liệu và báo cáo Tool 01–07 theo cấu trúc dự án. `--output-dir` chọn thư mục kết quả riêng. Nếu A hoặc B đã có nội dung khác bản trống, lần chạy lại sẽ dừng trước khi ghi mẫu. Dùng thư mục riêng khi thử seed khác. Khi kiểm toán phát hiện sai khác, CLI trả mã 1 và ghi chi tiết vào báo cáo.

## Thiết kế mẫu

- Khung mẫu gồm các dòng Tool 03 có nội dung gốc hiển thị được. Giữ các câu ngắn, dấu câu, emoji và tín hiệu khó. 118 dòng chờ duyệt của Tool 02 nằm ngoài khung Tool 03.
- **140 mẫu từ các nhóm ngẫu nhiên.** Mỗi nhóm có cùng xác suất được chọn và mỗi dòng đủ điều kiện trong nhóm đã chọn có cơ hội như nhau. Xác suất một dòng thuộc nhánh này bằng `140 / số nhóm đủ điều kiện / số dòng đủ điều kiện trong nhóm`. Kết quả phản ánh khung nhóm, với trọng số thấp hơn cho từng dòng ở các nhóm lớn.
- **30 mẫu bổ sung theo tín hiệu khó.** Ưu tiên kiểm tra các trường hợp có chữ viết tắt, thay đổi Teencode, câu tối đa hai token cách trắng, emoji/ký hiệu, dấu câu hoặc cờ tiền xử lý. Các tín hiệu này chỉ hướng dẫn lấy mẫu.
- **30 mẫu bổ sung độ phủ.** Hai nhánh bổ sung lần lượt duyệt các tầng rating 1–5 × độ dài (1–5, 6–20, 21–60, trên 60 token cách trắng; tầng 0 nếu phát sinh mẫu đủ điều kiện). Bên trong tầng, ưu tiên Place ID ít xuất hiện trong mẫu hiện tại, sau đó dùng thứ tự SHA256 theo seed.
- Pilot lấy tối đa một review mỗi nhóm liên thông. Nhánh bổ sung thay đổi phân bố mẫu. Dùng toàn bộ pilot để hiệu chỉnh hướng dẫn; khi cần ước lượng phân bố tự nhiên, thiết kế một mẫu đánh giá riêng và chọn đơn vị ước lượng rõ ràng.

## Truy vết

ID gán nhãn là 24 ký tự đầu của SHA256 trên định danh review đã được mã hóa thành JSON có namespace. Khi thiếu review ID, dùng Place ID và số dòng QA. Phạm vi ổn định của khóa dự phòng là ảnh chụp dữ liệu nguồn hiện tại. Mã nhóm lấy theo ID nhỏ nhất trong thành phần liên thông. Mã nhóm có thể đổi nếu khung dữ liệu hoặc phương pháp so khớp đổi.

Tool liên kết những dòng có cùng review ID, nhóm QA hoặc nội dung khớp trên bất kỳ biến thể Raw, Basic, Teencode sau khi casefold, chuẩn Unicode NFC và gộp khoảng trắng. So khớp gần dùng Jaccard từ các bộ 4-gram ký tự (ngưỡng 0,80) cho chuỗi từ 20 ký tự có chữ hoặc số. Dấu tiếng Việt, dấu câu và emoji được giữ trong khóa so khớp. Văn bản trong file gán nhãn giữ nguyên chuỗi nguồn.

Một nhóm có thể nối bắc cầu qua nhiều cặp và có thể chứa hai bình luận khác ý. Chuỗi rất ngắn, paraphrase hoặc cặp dưới ngưỡng có thể bị bỏ sót. Kiểm tra các giới hạn này trước khi dùng nhóm để chia train/test. Các cặp gần trùng có thể tra theo số dòng QA và SHA256 của biến thể đã chuẩn hóa.

## Phân phối tệp

Gửi riêng `pilot_annotator_A.csv` hoặc `pilot_annotator_B.csv` cùng `annotation_guidelines_v1.md` cho mỗi annotator. Hai file có cùng 200 ID, cùng thứ tự và nội dung. Chỉ cột định danh người gán nhãn khác nhau. Bảng master, audit và báo cáo chứa phân tầng rating và metadata nên dùng ở phía điều phối nghiên cứu.

`preflight_report.json` chứa đầy đủ schema nguồn, SHA256, thống kê từng Place ID, kết quả đối chiếu và hash tệp nguồn được bảo vệ. `sampling_manifest.json` chứa cấu hình, dấu vết và SHA256 đầu ra. `duplicate_groups.csv` và `sampling_audit.csv` giữ toàn bộ dòng Tool 03 dưới dạng chỉ mục. Pilot có thể chứa lại một số review từng được xem trong Tool 04–07. Số lượng được ghi trong manifest để điều phối viên cân nhắc việc phân công. Văn bản AI và quyết định sửa lỗi nằm trong dữ liệu nguồn riêng.
