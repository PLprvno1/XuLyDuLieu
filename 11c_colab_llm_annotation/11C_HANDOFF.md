# Task 11C · Bàn giao

Đã chuẩn bị hai notebook Colab cho Qwen3-8B và Gemma3-12B-it, hai phương pháp Zero-shot/Few-shot, gói dữ liệu đã loại cột rating/weak label/nhóm lấy mẫu/nhãn Gold, schema, manifest, checksum, checkpoint và công cụ đánh giá 75 mẫu chung. Sáu pilot được cố định theo Task 11B. Không có nhãn AI hoặc nhãn người nào được tạo trong lượt này.

Few-shot dùng 2 ví dụ mỗi polarity. Với Neutral, đã loại trường hợp chỉ có tên cửa hàng; dùng hai ví dụ Gold không phải name-only và kèm audit riêng. Vì Gold chỉ có 4 Neutral, phần ví dụ Neutral cần được xem là hạn chế, không phải định nghĩa đầy đủ.

Lượt đánh giá tương lai dùng cùng 75 ID: core55 A=30/B=15/C=10 đã cố định độc lập dự đoán; risk20 chỉ được xếp hạng sau khi nhập đủ bốn file 300 mẫu. Annotator A sẽ dùng GUI Tool 09 trên CSV blind mới; dự đoán bị giữ ở thư mục private khác. Báo cáo phân biệt core, random A, nhóm rủi ro, coverage, abstention, schema errors, từng lớp, kappa, confusion matrix và thỏa thuận liên model. Không dùng 75 làm Gold Test cuối.

## Bắt đầu

1. Xem README_COLAB.md; xác minh quyền/riêng tư trước khi upload lên Drive.
2. Mở một notebook, chạy pilot 6 cho Zero-shot và Few-shot; chưa bật APPROVE_300.
3. Sau khi kiểm tra pilot, chủ động bật APPROVE_300 trong notebook đó; chạy tương tự cho model còn lại.
4. Trên Windows, tạo/nhập bộ bốn kết quả 300 mẫu bằng CLI trong README bàn giao. Tạo session blind, chạy GUI Annotator A, rồi mới phân tích khi đủ 75.

## Lệnh Windows sau khi có bốn CSV 300 mẫu

Chạy từ F:\XuLy. Đường dẫn dưới đây là ví dụ; thay bằng đường dẫn CSV tải từ Drive.

    python -B .\11c_colab_llm_annotation\11c_colab_llm_annotation.py plan-core

    python -B .\11c_colab_llm_annotation\11c_colab_llm_annotation.py import-results --qwen-zero "F:\results\qwen_zero.csv" --qwen-few "F:\results\qwen_few.csv" --gemma-zero "F:\results\gemma_zero.csv" --gemma-few "F:\results\gemma_few.csv"

Lệnh import trả về import-set SHA. Dùng ID đó cho hai lệnh sau:

    python -B .\11c_colab_llm_annotation\11c_colab_llm_annotation.py prepare-blind --import-set <IMPORT_SET_SHA>
    python -B .\11c_colab_llm_annotation\11c_colab_llm_annotation.py open-blind --session <SESSION_SHA>
    python -B .\11c_colab_llm_annotation\11c_colab_llm_annotation.py analyze --session <SESSION_SHA>

analyze chỉ chạy khi GUI Tool 09 đã lưu đủ 75/75, không còn bản nháp. Gói import và dự đoán nằm trong evaluation/import_sets; private plan chứa ID/risk reasons; GUI chỉ đọc CSV blind không có dự đoán.

Không tuyên bố đã chạy thành công GPU. Chi phí inference API là 0; chi phí compute của Colab/Drive tùy tài khoản.
