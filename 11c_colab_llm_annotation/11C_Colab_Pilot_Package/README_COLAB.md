# Task 11C · Google Colab pilot

Gói gồm hai notebook và colab_package. Hãy giải nén ZIP trên máy nghiên cứu trước khi tải thư mục lên Google Drive riêng tư. Chưa có suy luận nào được chạy; đầu ra sẽ phát sinh sau khi người nghiên cứu xác nhận quyền/riêng tư và chủ động chạy Colab.

## Quyền dữ liệu và riêng tư

Không thể kết luận quyền dùng 21.605 review chỉ từ bản dữ liệu cục bộ. Trước khi upload, hãy xác minh điều khoản nền tảng/nguồn review, thông báo thu thập, quy định của trường/đơn vị và cơ sở xử lý dữ liệu cá nhân. Regex scan trên 300 mẫu cùng sáu ví dụ Gold không phát hiện email, số điện thoại hay URL; scan không phát hiện đáng tin cậy tên người, định danh gián tiếp hoặc thông tin nhạy cảm theo ngữ cảnh. Không chia sẻ ZIP/Drive hoặc notebook; Colab Drive mount có quyền truy cập tệp Drive mà người dùng cấp. Đặt notebook không lưu cell outputs trước khi chạy vì notebook được chia sẻ có thể làm lộ code và outputs. Tham khảo Colab FAQ: https://research.google.com/colaboratory/faq.html

Hai gate CONFIRM_DATA_RIGHTS và CONFIRM_PRIVACY_REVIEW mặc định False. Chỉ đổi sau khi đã tự kiểm tra. Gemma có điều khoản sử dụng riêng và gated access; cần chấp thuận điều khoản tại Hugging Face trước khi nạp model. Qwen3-8B có license Apache-2.0 theo model card. Xem model cards và terms trước khi dùng.

## Chạy pilot

Mở notebook tương ứng trong Colab, chọn runtime GPU, xem toàn bộ cell, hoàn tất gate quyền dữ liệu/riêng tư, chấp thuận điều khoản Gemma nếu dùng model đó, rồi chạy các cell đến hết pilot. Mỗi notebook chỉ tải một model. Notebook chạy pilot sáu mẫu Zero-shot và Few-shot, lưu checkpoint riêng trên Drive. Không hiển thị comment hoặc raw model response ở cell output. Confidence là đánh giá định tính tự khai báo, không phải xác suất đã hiệu chuẩn; greedy decoding là cấu hình thử nghiệm cố định, không phải cấu hình tối ưu đã chứng minh.

Chỉ sau khi xem xét pilot, đặt APPROVE_300=True ở cell cuối và chạy riêng cell đó để tiếp tục. Lỗi schema hoặc inference được giữ cùng raw response và attempt history; không tự sửa JSON; retry mặc định tắt. Kết quả và checkpoint tách theo model, method, revision, prompt, dữ liệu, GPU và cấu hình.

## Tài liệu chính thức

- Qwen3-8B: https://huggingface.co/Qwen/Qwen3-8B
- Gemma 3 12B: https://huggingface.co/google/gemma-3-12b-it
- Gemma terms: https://ai.google.dev/gemma/terms
- Transformers 4-bit NF4: https://huggingface.co/docs/transformers/quantization/bitsandbytes
- Colab privacy and Drive: https://research.google.com/colaboratory/faq.html
