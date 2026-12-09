# Chạy Task 11E trên Colab

1. Xác minh quyền dùng dữ liệu và quyền đưa dữ liệu lên Colab. Rà tên nhân viên và định danh trong văn bản, giữ Drive và notebook ở chế độ riêng tư. Sau đó giải nén ZIP để có thư mục `Highlands_NCKH/11E_Fast_Annotation_Package` trong MyDrive.
2. Mở notebook Qwen3 trước, chọn GPU và xác nhận quyền cùng riêng tư ở cell Drive. Chạy cell cài dependencies. Nếu phải restart kernel, chạy lại cell Drive rồi bỏ qua cell cài. Dùng notebook Gemma trong phiên riêng, điền commit model và chấp nhận điều khoản Gemma. Dùng Colab Secrets cho `HF_TOKEN`.
3. Đặt `LOAD_MODEL=True`. Nếu snapshot chưa có trong cache và bạn chấp thuận tải trọng số, đặt `ALLOW_MODEL_DOWNLOAD=True`. Qwen dùng commit đã ghi nhận. T4 dùng FP16 mặc định.
4. Bật `RUN_BENCHMARK` và giữ `QUICK_BENCHMARK=True`. Mỗi phiên mặc định 20 phút và tối đa ba cấu hình, bắt đầu với logits, Compact và Label-only trên ba mẫu. Rerun cùng tag, model, phương pháp và môi trường để tiếp tục Full smoke và màn sàng lọc tám mẫu. Xem `benchmark_summary.csv` và `benchmark_summary.json` trong đường dẫn notebook in ra.
5. Sau Stage B, đặt `QUICK_BENCHMARK=False` để đo tối đa hai ứng viên trên 36 mẫu. `FULL_CONTROL=True` thêm tối đa một đối chứng Full JSON 36 mẫu. `RUN_DIAGNOSTIC` là phép đo riêng trên ba mẫu có forward hooks.

Kết quả lưu dưới `Highlands_NCKH/outputs_11e`. Tạo tệp trống `STOP` trong thư mục plan hoặc annotation run để dừng ở ranh giới batch. Xóa tệp trước khi tiếp tục. Budget là giới hạn mềm, và một inference đang chạy có thể vượt budget. Khi bộ CUDA hoặc GPU thay đổi, tạo phép đo riêng.

Cell annotation chỉ chạy khi bật `APPROVE_300`. Điền cấu hình đã chọn từ benchmark và chạy theo giới hạn phiên. Dùng `RESUME_RUN_ID` để kiểm tra đúng danh tính run. Số liệu tổng hợp hiện trong notebook, còn phản hồi gốc nằm trong tệp riêng tư. Bật tùy chọn bỏ lưu cell output khi lưu notebook. Giữ code và dữ liệu nghiên cứu ở chế độ riêng tư. [Colab FAQ](https://research.google.com/colaboratory/faq.html)
