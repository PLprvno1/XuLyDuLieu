# Task 11A · Bàn giao bộ mẫu mở rộng Highlands Coffee

Đã kiểm tra 21,605 dòng Tool 02/03 và Gold Pilot finalized 200 mục (Neutral 4), guideline v1.1.

## Thiết kế lấy mẫu

- **A · 150 ngẫu nhiên.** Xếp hạng các nhóm trùng còn đủ điều kiện bằng SHA-256 với seed `20261123`, chọn 150 nhóm rồi chọn một thành viên ngẫu nhiên trong mỗi nhóm bằng stream độc lập. Khung A có 19,714 nhóm và 21,028 dòng. Xác suất dòng trong A là 150 chia số nhóm đủ điều kiện rồi chia số thành viên đủ điều kiện trong nhóm. CSV nội bộ lưu phân số chính xác. A có 125 cửa hàng khác nhau.
- **B · 100 ứng viên Neutral.** NLP theo cụm từ và ngữ cảnh mệnh đề. Ưu tiên mô tả địa điểm, bố trí, quy trình và đánh giá nhẹ. Giảm điểm khi có tín hiệu cảm xúc hoặc đối lập và loại khỏi B các ứng viên chỉ có tên cửa hàng, có cảm xúc mạnh, dấu hiệu mỉa mai hoặc cùng lúc khen và chê theo từ khóa. Các tín hiệu chọn người đọc cần xem, có thể bỏ sót hoặc nhận diện nhầm.
- **C · 50 ca khó.** Luân phiên giữa năm danh sách theo tín hiệu mỉa mai, ngữ cảnh đối lập hoặc mixed, phủ định, teencode và đánh giá yếu hoặc nội dung dài. Thứ tự trong từng danh sách dựa vào điểm tín hiệu, tổng điểm rồi đến thứ tự seed.

A, B và C lấy tuần tự, mỗi nhóm trùng dùng tối đa một lần. B và C lấy có chủ đích. Chỉ A có xác suất chọn nêu trên, giới hạn trong khung đủ điều kiện của A. Phân bố nhãn của cả 300 mẫu chịu ảnh hưởng của việc làm giàu ứng viên và chưa thể dùng làm ước lượng cho 21.605 bình luận.

## Trùng lặp, nguồn và tiến độ

Đối chiếu khóa `qa_row_number`, `place_id`, `review_id`, annotation ID và checksum văn bản giữa nguồn. Giữ nhóm thành phần của Tool 08, kiểm tra cả Raw, Basic và Teencode sau chuẩn hóa NFC, casefold và khoảng trắng. Nhóm near-duplicate chỉ là ràng buộc lấy mẫu và thông tin chống rò rỉ về sau. Nội dung, phủ định và quyết định của từng bình luận được giữ riêng.

Trường hợp “Highlands CF Hồng Lạc” vẫn giữ quyết định Neutral của Gold Pilot. Mục này nằm trong `gold_training_review.csv` để người nghiên cứu cân nhắc khả năng dùng huấn luyện.

Tại bàn giao, Annotator A có 0/300 quyết định. GUI đọc gói `blind/` đã đảo thứ tự, hiển thị các bản văn bản và các trường quyết định trống ban đầu. Nhóm lấy mẫu, điểm, rating, weak label và gợi ý AI nằm ngoài đầu vào GUI. Giao diện dùng bộ lưu của Tool 09 để ghi nháp, lưu quyết định, sao lưu và tiếp tục.

Chạy từ `F:\XuLy` sau khi kiểm chứng gói.

```powershell
python -B .\11_annotation_expansion\11_annotation_expansion.py --annotator A
```

Tệp kết quả và tiến độ ở `results/annotator_A.csv` và `reports/annotator_A_progress.json` dưới thư mục Tool 11A. Manifest ghi SHA-256 của gói và nguồn. `reports/initial_outputs_sha256.json` ghi dấu vết bàn giao của kết quả trống và tiến độ ban đầu. Báo cáo tiến độ luôn chứa SHA-256 hiện tại của CSV.
