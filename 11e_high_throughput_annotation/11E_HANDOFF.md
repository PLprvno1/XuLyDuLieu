# Bàn giao Task 11E

Nhập môn ở README tương ứng. Một runtime dùng chung cho Windows và Colab. Qwen3-8B đã cấu hình commit của phép đo cũ. Gemma 3 12B cần commit do người nghiên cứu chọn. Bản ZIP chứa văn bản thô của tập development và tập 300. Chỉ giải nén lên Drive riêng sau khi xác minh quyền dữ liệu và rà thông tin nhận diện.

Stage A dùng 3 mẫu. Stage B dùng 8 mẫu cố định và sàng lọc tuần tự. Stage C dùng 36 mẫu với tối đa hai ứng viên và một Full JSON control tùy chọn. Mỗi ứng viên phải hợp lệ 8/8 và không chạm giới hạn token khi vào danh sách xét Stage C. Đây là ngưỡng kiểm thử vận hành trên tập nhỏ. Điểm ứng viên từ logits được chuẩn hóa trong năm mã, chưa hiệu chuẩn. Confidence, mixed, lý do và cờ review ở Label-only/Logits có giá trị null. Compact có confidence và hai cờ, lý do null.

Benchmark lưu checksum mỗi cấu hình. Khi bị gián đoạn, attempt cũ được giữ lại và cấu hình dở được đo lại từ đầu với attempt mới. Annotation khôi phục từ chunk đã commit. Thay đổi model, revision, backend, dtype, prompt, limit hoặc phần cứng tạo run khác. Chỉ các notebook được chỉnh thông số ngoài manifest bất biến.

## Stage D và tập blind

- Nếu session 75 đã khóa, dùng nguyên danh sách ID và thứ tự đã khóa. Khóa CSV dự đoán Task 11E bằng SHA-256 trước khi đối chiếu nhãn người. Giữ kế hoạch core55 và phiên cũ.
- Nếu risk20 còn mở, xác minh đủ 300 ID cho từng cấu hình thực tế đã chọn và khóa checksum các dự đoán. Dùng union dự đoán của các cấu hình đó, kể cả khi chỉ có một, để chấm rủi ro trên các ID ngoài core55 và ngoài sáu pilot. Cộng 5 điểm nếu có bất đồng trạng thái giữa ít nhất hai cấu hình hợp lệ, 3 nếu có Neutral, 2 nếu có mixed=true, 2 nếu có lỗi đầu ra, 1 nếu có Uncertain/Exclude và 1 nếu có tín hiệu phủ định, tương phản hoặc mỉa mai theo `qa_rules.signals` của Tool 10. Trường null đóng góp 0. Xếp điểm giảm dần, phá hòa theo SHA-256 của UTF-8 `20261123|11E_risk20|annotation_id` theo thứ tự tăng dần. Chọn 20 ID đầu, khai báo các checksum và cố định danh sách trước khi mở bất kỳ nhãn người nào.
- Dựng một packet text only từ template blind Task 11A theo 75 ID đã khóa. Dùng GUI Tool 09, giữ nhãn trống, ẩn nguồn chọn mẫu, rating và toàn bộ dự đoán. Đánh giá trên cùng nhãn Annotator A sau khi đủ 75/75. Báo riêng nhóm 30 ngẫu nhiên A và risk20, kèm coverage, lỗi schema, trạng thái, hỗ trợ từng lớp và nhãn người. Tệp dự đoán 11E giữ run ID riêng và đi vào đánh giá qua ánh xạ ID có kiểm tra checksum. Không dùng các mode có trường null như định dạng bốn CSV của importer 11C.

Tập development dùng để chọn cấu hình kỹ thuật. Agreement với Full JSON không phải accuracy. Cần kiểm chứng nhãn người trước khi mở rộng ra 21.605 bình luận. Gold Pilot, Gold Test và dữ liệu gợi ý AI có provenance riêng.
