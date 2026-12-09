# Task 11B · Pilot gợi ý nhãn Highlands Coffee

## Trạng thái bàn giao

Đã kiểm chứng 300 bình luận Task 11A, bản Gold Pilot finalized được khóa trong manifest Task 11A và hướng dẫn v1.1. Workspace chưa cấu hình khóa và model cho Gemini hoặc OpenAI. **0 yêu cầu API thật, 0 dự đoán thật, chi phí phát sinh USD 0.** Phân bố lớp, danh sách ca QA và chỉ số đánh giá thật đang chờ dữ liệu. Bộ kiểm thử dùng phản hồi mô phỏng và quyết định thử trong thư mục tạm.

## Cấu hình và pilot

Từ `F:\XuLy`, sao chép `.env.example` thành `.env` trong thư mục `11b_ai_prelabeling`. Điền `GEMINI_API_KEY` và `GEMINI_MODEL`, hoặc `OPENAI_API_KEY` và `OPENAI_MODEL`. Chọn model của tài khoản có Structured Outputs. Biến môi trường hệ thống được ưu tiên khi trùng tên. Tham số `--env-file` chọn một tệp cấu hình khác.

```powershell
python -B .\11b_ai_prelabeling\11b_ai_prelabeling.py verify
python -B .\11b_ai_prelabeling\11b_ai_prelabeling.py run-small --provider gemini
# Hoặc thay gemini bằng openai
```

Pilot gọi tối đa sáu mẫu mới mỗi lượt từ danh sách cố định, gồm hai mẫu mỗi nhóm A/B/C. Mỗi yêu cầu gửi Raw, Basic và Teencode, hướng dẫn đầy đủ và hai ví dụ Gold đủ điều kiện cho mỗi nhãn polarity. Ví dụ loại mục tên cửa hàng đã gắn cờ. ID nguồn, điểm xếp hạng, nhóm lấy mẫu, rating và weak label nằm ngoài dữ liệu gửi. Nhà cung cấp nhận văn bản cần phân loại và các ví dụ Gold. Adapter dùng schema có năm trường bắt buộc và xác thực lại JSON tại máy trước khi lưu gợi ý. [Gemini Structured Outputs](https://ai.google.dev/gemini-api/docs/structured-output) · [OpenAI Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs)

Mở `runs/<run-id>/report.md`, `predictions.csv`, `needs_review.csv` và `raw/` để kiểm tra đầu ra pilot. Mỗi phản hồi có ID, thời điểm, mã HTTP, checksum prompt và nội dung gốc. Một lỗi HTTP hoặc schema dừng lượt hiện tại sau khi lưu phản hồi. Chạy lại cùng cấu hình tiếp tục từ mẫu chưa có gợi ý hợp lệ. Các tệp gợi ý được lưu trong Task 11B.

Điền đơn giá mỗi triệu token cho input thường, input cache và output nếu muốn tính chi phí. Báo cáo cộng số token nhà cung cấp trả về và ước tính chi phí theo đơn giá cấu hình, bao gồm reasoning của Gemini khi có. Nếu thiếu usage hoặc đơn giá cần thiết, báo cáo ghi số lần chưa xác định được chi phí. Hóa đơn nhà cung cấp là căn cứ đối chiếu chi phí thực tế.

## Sau khi người nghiên cứu đã kiểm tra pilot

Chạy đủ 300 chỉ khi chủ động yêu cầu bằng `run-full --approve-full` và phiên cùng provider, model, prompt, nguồn và đơn giá đã có đủ sáu gợi ý pilot hợp lệ. Sau khi có đủ 300 dự đoán, chuẩn bị đánh giá bằng Run ID mà CLI in ra.

```powershell
python -B .\11b_ai_prelabeling\11b_ai_prelabeling.py run-full --provider gemini --approve-full
python -B .\11b_ai_prelabeling\11b_ai_prelabeling.py prepare-eval --run <run-id>
python -B .\11b_ai_prelabeling\11b_ai_prelabeling.py annotate-eval --run <run-id>
# Chạy sau khi Annotator A lưu đủ 75/75 và đóng cửa sổ
python -B .\11b_ai_prelabeling\11b_ai_prelabeling.py analyze-eval --run <run-id>
```

Sáu mẫu pilot đã dùng để kiểm tra đầu ra được loại khỏi tập đánh giá blind. Tập đánh giá có 30 mẫu ngẫu nhiên trong 148 mẫu A còn lại, 15 mẫu từ B và 10 mẫu từ C lấy theo seed độc lập với dự đoán, cùng 20 mẫu bổ sung ưu tiên dự đoán Neutral, confidence thấp, mixed, phủ định, nghi mỉa mai và các cờ cần xem khác. Khi thiếu ứng viên có cờ, phần còn thiếu lấy theo seed và ghi riêng. Dùng gói `evaluation_packet/blind` cho Annotator A và giữ các báo cáo dự đoán ở phía người kiểm chứng đến khi Annotator A hoàn thành 75/75. GUI đọc riêng gói blind gồm văn bản và trường quyết định trống. Checksum khóa dự đoán trước khi Annotator A gán nhãn.

Phân tích xuất percent agreement, Cohen’s kappa, ma trận nhầm lẫn, hướng sai khác và cờ QA. Kết quả 30 mẫu ngẫu nhiên A được báo riêng, bên cạnh 75 mẫu, từng nhóm nguồn và 20 mẫu ưu tiên. Tập 75 có lấy mẫu theo rủi ro nên tỷ lệ tổng hợp chịu ảnh hưởng của thiết kế. Trường hợp Uncertain và Exclude được giữ là hai trạng thái riêng. Mẫu ít của Neutral và việc chỉ có một người gán nhãn giới hạn khả năng diễn giải.

## Kiểm thử

5/5 kiểm thử Task 11B đạt. Bao gồm bao gói và giải mã Gemini/OpenAI, ràng buộc payload, schema và từ chối, giới hạn sáu mẫu, khôi phục sau HTTP 429, chi phí có cache, khóa chạy lớn và luồng đánh giá blind đến báo cáo trên dữ liệu mô phỏng. Lệnh `verify` đọc nguồn thực thành công. Lệnh `run-small` cho cả hai nhà cung cấp dừng ở bước kiểm tra cấu hình trước khi gọi mạng.

## Task 11B-C · Sáu gợi ý do Codex tạo trực tiếp

Người nghiên cứu yêu cầu thử chính mô hình Codex thay cho API. Sáu ID pilot đã được phân tích trực tiếp bằng `gpt-6-luna` theo guideline v1.1. Không có Gemini/OpenAI API call hay chi phí API. Kết quả lưu ở `runs/codex-gpt-6-luna-pilot6-v1/` với nhãn `provider=codex_direct`, `prediction_origin=native_codex_inference`, JSON gợi ý gốc, prompt, ID Gold tham khảo, thời điểm và SHA-256 nguồn. CSV chỉ chứa dự đoán AI, không ghi vào nhãn Round 1, Round 2 hay Gold.

Gold có bốn ví dụ Neutral. `ann_5c347ff1d811ee7229a11791` (“Highlands CF Hồng Lạc”) chỉ là tên cửa hàng nên không dùng làm ví dụ Neutral chuẩn. Ba mục còn lại cũng cần đọc theo ngữ cảnh. Một mục diễn đạt mong muốn thêm món, một câu so sánh ngắn, và mục mô tả chi tiết có đánh giá nhẹ về không gian và đồ uống. [Audit ví dụ Neutral](neutral_gold_example_audit.md)

Pilot có 4 Positive, 1 Neutral, 1 Negative; 3/6 được gắn cờ xem xét. Sáu mẫu chưa đủ để đánh giá hiệu năng. Mã `llm.prediction` và `pilot.load_run` đọc provenance `codex_direct` riêng; chúng không giả định mã HTTP hoặc usage token API. Bộ đánh giá giữ khóa 300 dự đoán. Nếu mới có sáu mẫu, `prepare-eval` dừng và không tạo gói blind.

Sau khi người nghiên cứu duyệt pilot, phần còn lại của cùng run có thể được bổ sung theo batch Codex trực tiếp và lưu checkpoint JSON theo từng ID. Khi đủ 300 dự đoán hợp lệ, khóa checksum trước khi chuẩn bị 75 mẫu blind. Thiết kế lấy 30 mẫu ngẫu nhiên A, 15 B, 10 C và 20 ca cần xem, đồng thời loại sáu ID pilot khỏi đánh giá người. GUI Annotator A chỉ nhận `evaluation_packet/blind`, không dự đoán. Phân tích ghép theo ID chỉ sau khi 75 quyết định người dùng đã hợp lệ. Chưa sinh tập blind 75 ở lượt này.

Các kiểm thử hiện hành gồm 6/6 kiểm thử 11B, trong đó có kiểm tra load Codex-native, JSON schema và chặn tạo đánh giá trước khi đủ 300, cùng 14/14 hồi quy Tool 09. Workspace không có API key/model và không có run Gemini/OpenAI thật.
