# 11C · Báo cáo kiểm thử và nguồn

## Kiểm tra tĩnh nguồn

- Source rows: 21,605; Tool 08 near-duplicate links đã kiểm tra: 461.
- Gold finalized: 200; trạng thái: {'Positive': 108, 'Neutral': 4, 'Negative': 87, 'uncertain': 1, 'exclude': 0}; manifest: 10_single_annotator_qa/gold_pilot_v1_revisions/0009-finalized-1f3ab39972fb/gold_pilot_v1_manifest.json.
- Task 11A: 300 mẫu; A=150, B=100, C=50; 300 duplicate group riêng; 0 trùng Gold theo kiểm tra ID/text của Task 11B.
- Sáu pilot Task 11B cố định: ann_0afba55e692eeaa64fc06f9b, ann_7469aff967a4dc44780d11bd, ann_efb281893007fcd4d4d627e3, ann_ab0776b937153f4afd943b09, ann_6f17511d3a80c24544a7d5c1, ann_3d213ace8d13ffc7abae755d.
- Hai Neutral few-shot: ann_53b9c577a30dd79ef09ec035 và ann_05beb0de75f8fb52f2c9808f. Không dùng ví dụ chỉ có tên cửa hàng ann_5c347ff1d811ee7229a11791. Gold Neutral chỉ có 4 mẫu; các ví dụ là minh họa hạn chế.
- Regex privacy scan trên 306 hàng comment: email=0, phone=0, url=0. Không phải chứng nhận vô danh hoặc chấp thuận quyền dữ liệu.
- Core55 được tạo trước inference, cố định seed 20261123, độc lập dự đoán; không nằm trong ZIP.

- Kiểm tra riêng: không có Tool 08 duplicate-group overlap giữa 300 mẫu Task 11A và 200 ID Gold; builder dừng nếu có.
- Unit/integration test cục bộ: 13/13 passed; gồm kiểm tra schema, prompt, checkpoint-resume, import mapping, risk20, blind 75 và phân tích với fixture tổng hợp trong TemporaryDirectory.
- Notebook JSON và cú pháp toàn bộ code cell: passed; smoke test GUI Tool 09 với cửa sổ ẩn và trạng thái trống: passed.
- Smoke test inference/GPU Colab thật: chưa chạy.

## Trạng thái inference

- Chưa chạy inference Colab/GPU, chưa tải weights, không gọi API suy luận, không tạo dự đoán hoặc nhãn người.
- Kiểm thử runtime và đánh giá sau này dùng fixture tổng hợp trong TemporaryDirectory, không được xuất thành kết quả nghiên cứu.
- Smoke test giao diện Colab/GPU thật chưa chạy vì không có phiên Colab; notebook cấu trúc và cú pháp được kiểm tra cục bộ.
