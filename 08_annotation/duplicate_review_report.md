# Kiểm tra nhóm gần trùng · Task 08B

Danh sách gồm 461 cặp gần trùng và 34 nhóm liên thông có ít nhất 10 dòng. Một cặp có thể có nhiều cờ.

| Cờ | Số dòng kiểm tra |
|---|---:|
| `bridge_between_exact_components` | 265 |
| `large_component` | 34 |
| `near_length_floor` | 265 |
| `negation_edit` | 2 |
| `opposing_lexical_cues` | 2 |
| `reused_exact_phrase` | 95 |
| `single_near_evidence` | 259 |

Cầu được tính giữa các thành phần chỉ có liên kết chính xác, trước khi thêm các liên kết gần trùng. Cờ `single_near_evidence` ghi nhận cầu chỉ có một cặp biến thể làm bằng chứng.

Cờ phủ định dựa vào token thay đổi khi căn chỉnh. Cờ trái chiều dựa vào một danh sách tín hiệu từ vựng và phủ định ngay trước cụm từ. Cả hai chỉ phục vụ sàng lọc thủ công.

Câu gần sàn độ dài có biến thể tối đa 32 ký tự. Cụm lặp có thành phần trùng chính xác từ năm dòng. Các dòng giữ nguyên nhóm và không có quyết định kiểm duyệt điền sẵn.
