# Task 10 · Độ nhất trí nội tại của Annotator A

Kết quả đo độ nhất trí giữa hai lượt của cùng một người. Thiên lệch của người gán nhãn có thể lặp lại ở cả hai lượt. Cần kiểm duyệt và phân xử để đánh giá chất lượng gold pilot.

Nhóm 40 được chọn ngẫu nhiên trong 200 mẫu pilot. Nhóm 50 có thêm 10 ca khó chọn có chủ đích, nên kết quả 50 chịu ảnh hưởng của cách làm giàu và kém đại diện hơn cho pilot.

Bảng quyết định dùng năm kết quả, gồm hai trạng thái xử lý Uncertain và Exclude. Bảng polarity chỉ dùng các cặp có nhãn Positive, Neutral hoặc Negative ở cả hai lượt. Nhất trí theo Round 1 là số khớp chia số mẫu có nhãn đó ở Round 1. Nhất trí đối xứng chia hai lần số khớp cho tổng số mẫu có nhãn đó ở hai lượt. Kappa không xác định khi mức nhất trí kỳ vọng là 1 hoặc khi không có cặp.

## Khoảng cách thực tế của phiên gán lại sớm

`interval_type = same_day`

- Checkpoint Round 1 · 10:45:46 ngày 23/11/2026 (UTC+7).
- Mở Round 2 · 11:18:42 ngày 23/11/2026 (UTC+7). Cách checkpoint Round 1 **0:32:56.399339**.
- Hoàn tất bộ quyết định Round 2 · 11:29:56 ngày 23/11/2026 (UTC+7). Cách checkpoint Round 1 **0:44:10.352050**.

**Thiên lệch do ghi nhớ (memory bias).** Khoảng cách ngắn, đặc biệt khi bắt đầu gán lại cùng ngày, có thể khiến người gán nhãn nhớ nội dung và quyết định cũ. Kết quả phản ánh độ nhất trí nội tại trong điều kiện gán lại sớm và chưa đủ để xác nhận độ tin cậy của Gold Dataset.

## 40 mẫu ngẫu nhiên

### Nhất trí theo quyết định

Nhất trí **38/40** (95.00%). Cohen's kappa **0.9085**.

| Round 1 ↓ / Round 2 → | Positive | Neutral | Negative | uncertain | exclude |
|---|---|---|---|---|---|
| Positive | 17 | 0 | 0 | 0 | 0 |
| Neutral | 0 | 2 | 0 | 0 | 0 |
| Negative | 2 | 0 | 19 | 0 | 0 |
| uncertain | 0 | 0 | 0 | 0 | 0 |
| exclude | 0 | 0 | 0 | 0 | 0 |

| Nhãn hoặc trạng thái | Round 1 | Round 2 | Khớp | Nhất trí theo Round 1 | Nhất trí đối xứng |
|---|---:|---:|---:|---:|---:|
| Positive | 17 | 19 | 17 | 100.00% | 94.44% |
| Neutral | 2 | 2 | 2 | 100.00% | 100.00% |
| Negative | 21 | 19 | 19 | 90.48% | 95.00% |
| uncertain | 0 | 0 | 0 | Không xác định | Không xác định |
| exclude | 0 | 0 | 0 | Không xác định | Không xác định |

**Neutral có quá ít quan sát.** Ít nhất một lượt có không quá 5 mẫu Neutral trong nhóm này, nên kết quả riêng cho lớp này chưa đáng tin cậy.

### Nhất trí polarity khi cả hai lượt có nhãn

Nhất trí **38/40** (95.00%). Cohen's kappa **0.9085**.

| Round 1 ↓ / Round 2 → | Positive | Neutral | Negative |
|---|---|---|---|
| Positive | 17 | 0 | 0 |
| Neutral | 0 | 2 | 0 |
| Negative | 2 | 0 | 19 |

| Nhãn hoặc trạng thái | Round 1 | Round 2 | Khớp | Nhất trí theo Round 1 | Nhất trí đối xứng |
|---|---:|---:|---:|---:|---:|
| Positive | 17 | 19 | 17 | 100.00% | 94.44% |
| Neutral | 2 | 2 | 2 | 100.00% | 100.00% |
| Negative | 21 | 19 | 19 | 90.48% | 95.00% |

**Neutral có quá ít quan sát.** Ít nhất một lượt có không quá 5 mẫu Neutral trong nhóm này, nên kết quả riêng cho lớp này chưa đáng tin cậy.

### Phân bố thay đổi quyết định

| Round 1 | Round 2 | Số mẫu | Tỷ trọng trong số mẫu đổi |
|---|---|---:|---:|
| Negative | Positive | 2 | 100.00% |

- Confidence đổi ở 5/40 cặp chấm được (12.50%).
- Cờ mixed đổi ở 7/40 cặp chấm được (17.50%).
- Có 0 cặp thiếu cờ mixed ở ít nhất một lượt.

## Toàn bộ 50 mẫu

### Nhất trí theo quyết định

Nhất trí **47/50** (94.00%). Cohen's kappa **0.8919**.

| Round 1 ↓ / Round 2 → | Positive | Neutral | Negative | uncertain | exclude |
|---|---|---|---|---|---|
| Positive | 21 | 0 | 0 | 0 | 0 |
| Neutral | 0 | 2 | 0 | 1 | 0 |
| Negative | 2 | 0 | 24 | 0 | 0 |
| uncertain | 0 | 0 | 0 | 0 | 0 |
| exclude | 0 | 0 | 0 | 0 | 0 |

| Nhãn hoặc trạng thái | Round 1 | Round 2 | Khớp | Nhất trí theo Round 1 | Nhất trí đối xứng |
|---|---:|---:|---:|---:|---:|
| Positive | 21 | 23 | 21 | 100.00% | 95.45% |
| Neutral | 3 | 2 | 2 | 66.67% | 80.00% |
| Negative | 26 | 24 | 24 | 92.31% | 96.00% |
| uncertain | 0 | 1 | 0 | Không xác định | 0.00% |
| exclude | 0 | 0 | 0 | Không xác định | Không xác định |

**Neutral có quá ít quan sát.** Ít nhất một lượt có không quá 5 mẫu Neutral trong nhóm này, nên kết quả riêng cho lớp này chưa đáng tin cậy.

### Nhất trí polarity khi cả hai lượt có nhãn

Nhất trí **47/49** (95.92%). Cohen's kappa **0.9240**.

| Round 1 ↓ / Round 2 → | Positive | Neutral | Negative |
|---|---|---|---|
| Positive | 21 | 0 | 0 |
| Neutral | 0 | 2 | 0 |
| Negative | 2 | 0 | 24 |

| Nhãn hoặc trạng thái | Round 1 | Round 2 | Khớp | Nhất trí theo Round 1 | Nhất trí đối xứng |
|---|---:|---:|---:|---:|---:|
| Positive | 21 | 23 | 21 | 100.00% | 95.45% |
| Neutral | 2 | 2 | 2 | 100.00% | 100.00% |
| Negative | 26 | 24 | 24 | 92.31% | 96.00% |

**Neutral có quá ít quan sát.** Ít nhất một lượt có không quá 5 mẫu Neutral trong nhóm này, nên kết quả riêng cho lớp này chưa đáng tin cậy.

### Phân bố thay đổi quyết định

| Round 1 | Round 2 | Số mẫu | Tỷ trọng trong số mẫu đổi |
|---|---|---:|---:|
| Negative | Positive | 2 | 66.67% |
| Neutral | uncertain | 1 | 33.33% |

- Confidence đổi ở 13/50 cặp chấm được (26.00%).
- Cờ mixed đổi ở 10/50 cặp chấm được (20.00%).
- Có 0 cặp thiếu cờ mixed ở ít nhất một lượt.

## Kiểm toán và phân xử

Có 120 mục cần xem trong hàng đợi phân xử. Cờ tự động dựa trên từ khóa và chênh lệch văn bản, cần người đọc xác nhận.

- `neutral_review` · 5 mẫu. Rà soát toàn bộ lớp Neutral vì số lượng trong Round 1 thấp.
- `high_confidence_nuance` · 43 mẫu. Confidence high đi kèm dấu hiệu nhiều sắc thái.
- `mixed_true_evidence_unclear` · 14 mẫu. Mixed true nhưng bộ từ khóa chưa tìm được dấu hiệu của cả hai chiều.
- `mixed_false_both_signals` · 5 mẫu. Mixed false đi kèm dấu hiệu từ vựng của cả khen lẫn chê.
- `possible_irony` · 1 mẫu. Tín hiệu mỉa mai, ví dụ một số cụm từ, emoji hoặc ngoặc kép cạnh dấu hiệu trái chiều.
- `negation` · 93 mẫu. Có từ phủ định, cần đọc phạm vi phủ định trong câu.
- `weak_evaluation` · 25 mẫu. Có cụm đánh giá yếu hoặc phụ thuộc ngữ cảnh.
- `basic_difference` · 0 mẫu. Basic thay đổi dấu hiệu ngữ nghĩa hoặc đạt ngưỡng chênh lệch token so với Raw.
- `teencode_difference` · 22 mẫu. Teencode thay đổi dấu hiệu ngữ nghĩa hoặc đạt ngưỡng chênh lệch token so với Raw.
