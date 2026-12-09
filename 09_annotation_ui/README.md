# Tool 09 · Gán nhãn cảm xúc Highlands Coffee

Ứng dụng Windows dùng Python 3.12 trở lên và Tkinter. Trên máy có dự án, mở PowerShell tại `F:\XuLy` và chạy lệnh tương ứng với người gán nhãn.

```powershell
py .\09_annotation_ui\09_sentiment_annotation_ui.py --annotator A
py .\09_annotation_ui\09_sentiment_annotation_ui.py --annotator B
```

## Bàn giao cho hai máy

Mỗi annotator nhận `09_sentiment_annotation_ui.py` và `annotation_storage.py` trong cùng thư mục. Tạo thư mục `pilot` cạnh hai script. Chép vào đó bốn file nguồn tương ứng từ `08_annotation`.

| Người dùng | Hai file riêng | Hai file dùng chung |
|---|---|---|
| A | `pilot_annotator_A.csv`, `pilot_annotator_A_manifest.json` | `annotation_guidelines_v1.1.md`, `annotation_schema_v1.1.json` |
| B | `pilot_annotator_B.csv`, `pilot_annotator_B_manifest.json` | `annotation_guidelines_v1.1.md`, `annotation_schema_v1.1.json` |

Chạy từ thư mục nhận bàn giao, thay `A` bằng `B` trên máy B.

```powershell
py .\09_sentiment_annotation_ui.py --annotator A --input-dir .\pilot --work-dir .\my_annotations
```

Điều phối viên giữ master, báo cáo nội bộ và file kết quả riêng của từng người. Giữ hai lượt độc lập cho đến khi cả hai đã nộp. Trên máy dùng chung, dùng hai thư mục làm việc dưới tài khoản Windows riêng nếu cần giới hạn truy cập tệp giữa hai người.

## Thao tác

1. Đọc bình luận gốc. Mở hướng dẫn v1.1 ở thanh trên khi cần. Đối chiếu Basic và Teencode trong hai khung đọc bên dưới.
2. Chọn Positive, Neutral hoặc Negative để ghi một nhãn. Chọn Uncertain hoặc Exclude cho trường hợp cần phân xử hoặc loại. Điền lý do cho hai trạng thái này. Chọn confidence cho mọi quyết định và xác nhận cờ cảm xúc hỗn hợp khi gán một nhãn.
3. Bấm **Lưu** hoặc `Ctrl+S`. Khi chuyển mẫu hoặc đóng cửa sổ, ứng dụng tự lưu. Nếu còn lỗi nhập liệu, ứng dụng giữ mẫu hiện tại và báo trường cần hoàn tất. Khi đóng, có thể giữ bản nháp cho mẫu dang dở. Thay đổi nhãn đã lưu cần xác nhận.
4. Dùng **Trước**, **Tiếp**, **Mẫu chưa gán nhãn tiếp theo**, bộ lọc hoặc **Tới ID**. Khi mở lại bằng cùng lệnh và cùng thư mục, ứng dụng khôi phục mẫu, bộ lọc và bản nháp.

Bản nháp tự lưu sau khoảng 0,4 giây kể từ lần chỉnh gần nhất. Bảng tiến độ tính các quyết định đã xác nhận. Để tiếp tục mở trên máy khác, sao chép gói pilot cùng toàn bộ thư mục làm việc sau khi đóng cửa sổ.

## Hồ sơ và khôi phục

Mỗi người có các tệp riêng trong `--work-dir`. Trên máy dự án, mặc định là thư mục Tool 09.

- `results/annotator_A.csv` chứa 200 dòng và các quyết định đã lưu. Các dòng chưa xong có trường gán nhãn trống.
- `reports/annotator_A_progress.json` chứa số quyết định, số nháp tại lần xuất gần nhất và checksum CSV.
- `state/annotator_A.json` là hồ sơ dùng để mở lại. `state/annotator_A.backup.json` giữ ảnh chụp trước lần ghi hồ sơ gần nhất. Tên file B dùng hậu tố B.

Ứng dụng ghi file tạm trên cùng thư mục, đồng bộ nội dung, thay thế nguyên tử và kiểm tra đọc lại. Nếu CSV hoặc báo cáo bị khóa, ví dụ đang mở trong Excel, ứng dụng báo lỗi và giữ màn hình hiện tại. Đóng ứng dụng đang khóa file và bấm **Lưu** lại. Khi mở lại từ hồ sơ hợp lệ, ứng dụng tái tạo bản CSV và báo cáo nếu lần xuất trước bị gián đoạn. Thực hiện chỉnh sửa bằng giao diện để thay đổi đi vào hồ sơ dùng để khôi phục.

Nếu hồ sơ chính lỗi, ứng dụng dừng và giữ nguyên các tệp. Nếu cần khôi phục, sao lưu thư mục làm việc rồi chạy lại lệnh cũ với `--recover-backup`. Công tắc này chỉ dùng backup khi hồ sơ chính thiếu hoặc không hợp lệ. Tệp chính lỗi được lưu riêng và backup có thể thiếu lần chỉnh cuối. Sau khi khôi phục, kiểm tra lại một số mẫu cuối và đối chiếu tiến độ với lần lưu gần nhất.

Nếu tiến trình bị buộc đóng, hồ sơ đã ghi vẫn dùng được. Các phím vừa nhập trong khoảng đợi tự lưu có thể chưa có trên đĩa. Trên hai máy, chạy mỗi người trong một thư mục cục bộ để ứng dụng giữ khóa riêng trong phiên.

## Kiểm thử

```powershell
py -X utf8 -B -m unittest discover -s 08_annotation -p "test_*.py" -v
py -X utf8 -B -m unittest discover -s 09_annotation_ui -p "test_*.py" -v
```

Test mở cửa sổ Tkinter với pilot thật ở thư mục kết quả tạm và kiểm tra thao tác lưu trên dữ liệu minh họa. [Báo cáo Task 08B và 09](task08b_task09_report.md)
