# Audit hiệu năng Task 11D

Số liệu Qwen3 do người nghiên cứu cung cấp là 37,30 giây/mẫu zero-shot và 42,61 giây/mẫu few-shot, mỗi lượt sáu mẫu hợp lệ. Đây là mốc quan sát của pilot. Các phép đo development phải dùng cùng tập, revision và môi trường để so sánh.

| Dấu vết trong 11C | Thay đổi 11D và điều cần đo |
|---|---|
| `generate_raw()` tokenize rồi gọi generate cho từng review | Batch left padding với attention mask, cắt đầu ra theo chiều rộng đã pad. So throughput và p50/p95 thời gian hoàn thành batch. Padding và chuỗi sinh dài nhất có thể làm giảm hiệu quả. |
| Cell nạp model dùng `is_bf16_supported()` mặc định | Baseline lặp lại lựa chọn cũ. FP16 là cấu hình thử trên T4. Chế độ native kiểm tra hỗ trợ BF16 phần cứng hoặc compute capability. Đo theo dtype có ghi nhận, không quy mọi độ chậm cho BF16. |
| `build_messages()` lặp guideline và ví dụ trong mỗi hội thoại | Nhóm A giữ nguyên prompt và schema. Token hóa một lần cho từng lượt review, giữ encoding khi chia lại batch vì OOM. Đo thời gian tokenize, số token gốc/sau padding và prefill. |
| `generate_raw()` phải sinh tuần tự và có trần 256 token | Dùng KV cache trong từng lời gọi. Đo thời gian forward đầu tiên và các forward giải mã qua CUDA events. Kiểm tra JSON, số token sinh và số lần chạm trần. |
| `_append_attempt()` chép lại log và `_write_atomic()` đọc lại để xác minh | Mỗi batch ghi một chunk bất biến có SHA-256, liên kết chunk trước và con trỏ commit. Dựng lại CSV từ journal và đo I/O Drive. |
| `run_method()` xuất lại CSV và báo cáo sau từng review | Xuất định kỳ và cuối phiên. Nhật ký per batch được flush trực tiếp vào Drive. |
| `_run_metadata()` ghi GPU và dtype được chọn, ít chi tiết placement | Ghi model dtype, BnB dtype, capability, device map và CPU/disk offload, VRAM tổng/peak, backend, revision, phiên bản thư viện, batch, prompt checksum, giới hạn token. Theo dõi thời gian snapshot và nạp model riêng. |

Baseline 11D tái hiện batch 1, cách chọn dtype, prompt và kiểu ghi lại toàn bộ log/CSV sau mỗi mẫu của 11C trong harness có đo thời gian. Timer, đường dẫn, phiên bản thư viện và harness đo có thể khác phiên lịch sử. Thời gian generate đồng bộ GPU gồm cả chi phí điều phối bên trong generate, trong khi các số forward chỉ đo khoảng CUDA của các lần forward. p50/p95 tính theo batch hoàn thành, throughput dùng số review chia tổng wall time phiên, gồm ghi checkpoint và xuất CSV. Warm-up một review mỗi cấu hình được loại khỏi thời gian báo cáo. Thời gian mô hình nạp và snapshot được ghi riêng.

Với Gemma, baseline và các cấu hình mới đều giữ câu chữ của hội thoại gốc và chuyển nội dung sang khối text theo API AutoProcessor của Transformers 4.56.2. Đây là phép đo baseline tái dựng cho phiên bản đã ghim. [Gemma model card](https://huggingface.co/google/gemma-3-12b-it), [AutoProcessor trong Transformers 4.56.2](https://github.com/huggingface/transformers/blob/v4.56.2/src/transformers/processing_utils.py)

Prefix KV cache giữa các review được hoãn. Cần kiểm tra token prefix sau template, attention mask, position IDs/cache position và tính độc lập của cache trên cả hai model trước khi bật. Batch hiện dùng thứ tự cố định. Có thể đánh giá gom theo độ dài ở một cấu hình mới nếu số token padding cho thấy đáng thử. [Tài liệu Transformers KV cache](https://huggingface.co/docs/transformers/en/kv_cache)

Development gồm 36 review, mỗi nhóm độ dài 12 review, trong đó sáu có tín hiệu khó theo heuristic văn bản. Tập được lọc theo ID, văn bản chuẩn hóa và nhóm trùng Tool 08, loại toàn bộ 300 mẫu, Gold Pilot và nhóm của AI pilot trước đó. Không có nhãn tham chiếu trong CSV development. Quyền tải dữ liệu lên cloud cần được người nghiên cứu xác minh trước.

Compact là biến thể riêng. So token với prompt gốc và kiểm tra schema/mixed/polarity/Uncertain/Exclude trên cùng review trước khi quyết định. Dtype, padding, attention và thay đổi prompt đều có thể thay đổi đầu ra. Kết quả GPU và tốc độ mục tiêu còn chờ lần chạy thật.
