# Task 08 · Báo cáo nghiệm thu Annotation Preparation & Sampling

## A. Công việc đã hoàn thành

- Xây Tool 08 v1.0.0 để kiểm toán chuỗi nguồn, phát lại các thay thế Teencode, phát hiện dữ liệu trùng và tạo pilot hai người gán nhãn độc lập.
- Soạn hướng dẫn gán nhãn tiếng Việt v1.0, schema các trường và hướng dẫn sử dụng CLI. Hướng dẫn bao gồm câu ngắn, emoji, phủ định, mỉa mai, teencode, nhiều khía cạnh, khen chê hỗn hợp, dẫn lời và xung đột giữa rating với nội dung.
- Cấp mã gán nhãn theo review ID và lập bảng truy vết đầy đủ theo số dòng QA, ID nguồn, dấu vân tay văn bản và nhóm liên thông.

## B. Dữ liệu đầu vào

Các đường dẫn dưới đây tương đối với `F:\XuLy`. [Preflight JSON](preflight_report.json) có đầy đủ schema, SHA256 và số dòng cho từng nguồn.

| Tệp | Dòng | Cột | SHA256 |
|---|---:|---:|---|
| `02_cleaning/clean_basic.csv` | 21.605 | 48 | `9c18a9296cd021a41c48e757f1ea2688938fb2d70183c154c2b79f4c3bc1e32f` |
| `03_teencode/clean_teencode.csv` | 21.605 | 54 | `332783ad4b5139104cedfefeb0f4b40be1579be15260d3748c934b3adce195d2` |
| `03_teencode/teencode_change_log.csv` | 3.262 | 11 | `8db9f58c4f350b0e36f9e6e3e454fc539f5217726d103dd560a71a7ef324cec5` |
| `06_human_review/ai_human_review.csv` | 120 | 18 | `4c003eea562e6aaf534ba1a2bc8e57c7814ee64f2d9aac7b550da49fa699c2f9` |
| `07_ai_evaluation/ai_correction_eval_report.json` | — | — | `a9239b2342982959c08f4d4830da4da42f9006964937390496ca38a6ac08f423` |
| `07_ai_evaluation/ai_correction_eval_report.md` | — | — | `7af044cdc1622ee14608dbb03dd62f94cd623730ea1eae551c5ea1ed94168cf0` |

Các trường chính gồm `qa_row_number`, `review_id`, `place_id`, `business_name`, `rating`, `language`, `sentiment_weak_label`, `raw_comment`, `clean_comment_basic`, `clean_comment_teencode`, `teencode_changed`, `qa_duplicate_group_id`, `qa_dup_text`, `qa_cross_store_same_text`, `review_date`, `date_label`, `date_min`, `date_max` và `review_date_status`.

- Basic và Teencode khớp toàn bộ 48 cột kế thừa. SHA256 của Basic khớp báo cáo Tool 03. SHA256 của Teencode khớp nguồn được Tool 04 ghi nhận. Phát lại toàn bộ nhật ký cho đúng văn bản Teencode và số thay thế của từng dòng.
- Cả 21.605 dòng có chữ hoặc số và không có review ID hoặc Place ID bị thiếu. Có 414 Place ID và 357 tên hiển thị khác nhau. Độ dài Raw có min, P25, median, P75, P95 và max lần lượt là 8, 34, 63, 136, 426 và 1.998 ký tự. Theo rating 1 đến 5, số dòng là 5.017, 795, 751, 1.191 và 13.851.
- Toàn bộ 21.605 ngày đăng được biểu diễn bằng khoảng ước lượng. Có 118 dòng chờ duyệt trong Tool 02 nằm ngoài khung Tool 03. Cột `qa_flags` trong khung hiện tại trống, nhưng 1.551 dòng vẫn có cờ trùng nội dung. Trong đó, 1.486 dòng mang cờ trùng giữa cửa hàng. Còn 2.735 dòng có token Teencode chưa được giải quyết.

## C. Kết quả chạy thực tế

```powershell
python -X utf8 08_annotation/08_annotation_prepare.py --help
python -X utf8 08_annotation/08_annotation_prepare.py --dry-run
python -X utf8 -B -m unittest discover -s 08_annotation -p "test_*.py" -v
python -X utf8 08_annotation/08_annotation_prepare.py
python -X utf8 08_annotation/08_annotation_prepare.py --seed 20261120 --output-dir <thu_muc_kiem_thu>
```

Lượt xuất chính thành công trong 13,453 giây theo bộ đếm trong chương trình. Lượt này bắt đầu lúc 19:13:57 ngày 20/11/2026 (UTC+7), với Python 3.12.10 và seed `20261120`. Có 46 phép kiểm nguồn và bảo toàn dữ liệu đạt. Đối chiếu thực tế xác nhận **1.932 dòng Teencode thay đổi và 3.262 lượt thay thế**. Trên pilot sửa lỗi AI, **59/120 dòng thay đổi**, gồm **40 approve, 15 reject và 4 hold**.

| Chỉ số | Kết quả |
|---|---:|
| Review ID trùng nguồn | 0 |
| Nhóm trùng Raw nguyên văn | 324 nhóm, 1.341 dòng |
| Khóa văn bản trùng sau chuẩn hóa trên ba biến thể | 353 khóa, 1.557 dòng |
| Cặp biến thể gần trùng có bằng chứng giữa các dòng | 461 |
| Thành phần liên thông | 20.033, gồm 456 nhóm có từ hai dòng |
| Nhóm lớn nhất | 127 dòng |
| Pilot | 200 dòng, 200 review ID, 200 annotation ID, 200 nhóm |
| Độ phủ pilot | 173 Place ID |
| Thành phần pilot | 140 nhóm ngẫu nhiên, 30 bổ sung ca khó, 30 bổ sung độ phủ |
| Rating pilot từ 1 đến 5, chỉ lưu nội bộ | 41, 17, 21, 22, 99 |
| Độ dài pilot từ ngắn đến dài | 29, 87, 53, 31 theo bốn dải token cách trắng |
| Giao với pilot sửa lỗi AI trước đây | 3 review |

Hai file A/B mỗi file có 200 dòng. ID, thứ tự và văn bản giống nhau. Ngoài mã annotator và phiên bản hướng dẫn, file chỉ có ID gán nhãn, ba bản văn bản và các trường gán nhãn trống. Điều phối viên chỉ nên gửi đúng file riêng và hướng dẫn cho từng người.

## D. Kiểm thử

**10 đạt, 0 lỗi**. Các test bao phủ ID ổn định, liên kết qua ID và qua biến thể, kiểm tra so khớp gần với đối chiếu vét cạn, loại bằng chứng từ hai biến thể cùng dòng, phát lại nhật ký và bắt sai offset, giữ emoji và câu ngắn đủ điều kiện, tính ổn định khi đảo thứ tự dòng, schema xuất mù, CSV Unicode nhiều dòng và chặn xuất pilot khi thiếu tệp nguồn.

Đọc lại toàn bộ CSV đầu ra sau khi ghi. Kiểm tra độc lập 11 hash trong manifest và 59 hash tệp nguồn, đối chiếu A/B với master, xác nhận ba loại ID đều duy nhất trong mẫu và mọi trường gán nhãn đều trống. Lặp lại trên dữ liệu thật trong một thư mục riêng với seed cũ cho **6 CSV giống từng byte**.

## E. Tệp đầu ra

Tất cả nằm tại `F:\XuLy\08_annotation`.

| Tệp | Vai trò |
|---|---|
| [08_annotation_prepare.py](08_annotation_prepare.py) | Tool 08 v1.0.0 |
| [README.md](README.md), [test_annotation_prepare.py](test_annotation_prepare.py) | Cách chạy và kiểm thử |
| [annotation_guidelines_v1.md](annotation_guidelines_v1.md), [annotation_schema.json](annotation_schema.json) | Hướng dẫn và schema |
| [preflight_report.md](preflight_report.md), [preflight_report.json](preflight_report.json) | Kiểm toán lượt xuất chính |
| [preflight_dry_run_report.md](preflight_dry_run_report.md), [preflight_dry_run_report.json](preflight_dry_run_report.json) | Báo cáo chạy chỉ kiểm toán |
| [sampling_manifest.json](sampling_manifest.json) | Cấu hình, quy mô, phiên bản và hash |
| [sampling_audit.csv](sampling_audit.csv), [duplicate_groups.csv](duplicate_groups.csv) | Chỉ mục 21.605 dòng nguồn và nhóm |
| [near_duplicate_links.csv](near_duplicate_links.csv) | 461 cặp gần trùng có điểm Jaccard và khóa truy vết |
| [pilot_annotation_master.csv](pilot_annotation_master.csv) | Bảng nội bộ 200 dòng có metadata |
| [pilot_annotator_A.csv](pilot_annotator_A.csv), [pilot_annotator_B.csv](pilot_annotator_B.csv) | Hai bản trống riêng cho người gán nhãn |

## F. Kiểm định phương pháp

- **Bảo toàn dữ liệu.** Toàn bộ 21.605 dòng Tool 03 có trong chỉ mục. Lượt chạy đối chiếu 59 SHA256 của tệp được bảo vệ trước và sau xử lý với kết quả khớp. File A/B đã có chỉnh sửa sẽ được giữ nguyên khi chạy lại.
- **Tính độc lập của nhãn.** Nhãn và quyết định gán nhãn đều để trống. Rating chỉ tham gia phân tầng phía điều phối. Weak label, văn bản gợi ý AI và quyết định sửa lỗi vắng mặt trong file A/B. Rating do chính người đánh giá tự viết trong câu có thể xuất hiện vì văn bản được bảo toàn.
- **Trùng lặp và leakage.** Pilot lấy tối đa một review mỗi nhóm. Nhóm kế thừa ID nguồn và nhóm QA, kết hợp trùng sau chuẩn hóa và Jaccard 4-gram từ 0,80 trên chuỗi tối thiểu 20 ký tự. Chuỗi ngắn, cặp diễn đạt lại và cặp dưới ngưỡng có thể bị bỏ sót. Một từ phủ định có thể đổi sắc thái ở hai câu được nhóm gần trùng. Liên kết bắc cầu có thể tạo nhóm lớn. Cần thẩm tra trước khi xây split.
- **Tính tái lập.** Mẫu 140 nhóm có xác suất chọn đều theo nhóm, sau đó chọn đều một dòng trong nhóm. Xác suất mỗi dòng do đó phụ thuộc kích thước nhóm. Hai nhánh bổ sung cố ý tăng độ phủ và tỷ lệ ca cần xem kỹ. Pilot phục vụ hiệu chỉnh và có thể giữ một số ca từng xuất hiện ở Tool 04–07.
- **Nguồn phương pháp.** Tham khảo Le và cộng sự (2026) cho quy trình kiểm toán, tiền xử lý và tách các lựa chọn thực nghiệm. Bài báo dùng rating để suy nhãn theo mô tả phương pháp được cung cấp. Highlands dùng rating để lấy mẫu và dành việc xác định polarity cho hai người đọc độc lập, phục vụ phân tích sentiment–rating về sau. Thư mục dự án thiếu PDF được nêu trong yêu cầu. Đã xác minh trang bài báo và phần tóm tắt; các chi tiết phương pháp ngoài tóm tắt dựa trên đề bài. [Le và cộng sự, Asia Pacific Management Review 31, 100450](https://www.sciencedirect.com/science/article/pii/S102931322600031X)

## G. Điểm cần ChatGPT kiểm chứng

1. Thiết kế 140/30/30 có cân bằng được hiệu chỉnh hướng dẫn và độ phủ hay cần đổi tỷ lệ sau pilot? Dùng nhóm nội dung làm đơn vị lấy mẫu có phù hợp khi câu ngắn phổ biến tập trung vào các nhóm lớn?
2. Ngưỡng Jaccard 0,80, sàn 20 ký tự và cách liên kết bắc cầu có giữ được các bản sao cần chặn leakage mà vẫn hạn chế gộp nhầm câu có phủ định hoặc khác sắc thái?
3. Các ranh giới giữa Neutral, Uncertain và Exclude có đủ rõ cho emoji, mỉa mai yếu, nội dung chỉ có điểm do người viết ghi, và câu vừa khen vừa chê?
4. Nếu người duyệt Tool 06 tham gia gán nhãn, xử lý 3 review đã thấy trước đây thế nào để giữ lượt đọc độc lập và đánh giá ảnh hưởng của việc từng xem gợi ý AI?

## H. Giai đoạn kế tiếp

Sau khi duyệt Task 08, có thể chuyển sang Task 09 để tạo workbench gán nhãn độc lập theo schema đã chốt. Công việc hiện dừng ở Task 08.
