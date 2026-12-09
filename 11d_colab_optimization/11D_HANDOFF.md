# Bàn giao Task 11D

Hai notebook hỗ trợ batch độc lập cho Qwen3 và Gemma 3 trên Colab. Gói ZIP có runtime, manifest, tập development 36 mẫu, bản sao tài nguyên 11C theo checksum, cấu hình benchmark và prompt compact. Các bước chạy trên Drive nằm trong README.

Benchmark chạy lần lượt baseline theo logic 11C và FP16 batch 1, 2, 4, 8, 16. Sau OOM đầu tiên, phép thử hoàn tất bằng batch nhỏ hơn rồi dừng tăng batch. Báo cáo phân biệt cấu hình đã đo, số lỗi và cấu hình nhanh nhất trong số lượt đầy đủ hợp lệ. Sau phần kỹ thuật có thể thử compact. Mục tiêu 10, 5 và 2 giây/mẫu sẽ được đối chiếu với kết quả GPU thật.

## Kiểm chứng nhãn người

Giữ kế hoạch Task 11C và quy tắc risk20 hiện có. Nếu đã có session 75 được khóa, lấy đúng ID và thứ tự của session đó. Khóa dự đoán 11D và SHA-256, xác minh ID và checksum đầu vào trước khi người phụ trách đối chiếu nhãn. Nếu chưa có session, hoàn tất bốn cấu hình 11C và tạo packet 75 bằng quy trình cũ trước. Khóa dự đoán 11D trước khi xem kết quả người gán nhãn. Giữ nguyên packet giao Annotator A với cột quyết định trống. Khi đủ 75, so sánh theo ID trên cùng nhãn người, báo riêng ngẫu nhiên A và risk20, kèm coverage và sai khác. Ghi model revision, prompt, dtype, batch, backend và giới hạn sinh của từng run. Báo cáo kết quả 11D dưới danh tính cấu hình riêng.

Nếu người tinh chỉnh đã xem nhãn của 75 mẫu, cần một vòng đánh giá blind độc lập cho các cấu hình được tinh chỉnh sau đó. Tập 75 chỉ dùng kiểm chứng pilot. Đồng thuận với baseline là phép kiểm tra tính nhất quán. Việc chọn cấu hình để mở rộng cần kiểm chứng nhãn người.
