# Task 10 · Bàn giao kiểm chứng độ nhất trí nội tại và QA pilot

Ngày bàn giao **23/11/2026** (UTC+7). Pilot có một người gán nhãn là Annotator A. Khi bàn giao Task 10, Round 1 đã đóng băng và Round 2 đang chờ thực hiện. Phiên sớm sau đó đã hoàn tất.

## Task 10.2 · Phân xử hàng đợi phiên sớm

Hàng đợi đã xuất có 120 mục và 3 bất đồng về quyết định. Giao diện mặc định hiển thị các mục chưa phân xử theo thứ tự bất đồng, Neutral, cờ mixed bất thường, QA ưu tiên cao và các mục còn lại. QA ưu tiên cao gồm dấu hiệu mỉa mai, confidence high đi kèm nhiều sắc thái, hoặc khác biệt đáng chú ý giữa Raw và Basic/Teencode. Các mức ưu tiên dùng dấu hiệu trong hàng đợi hiện có để sắp thứ tự xem xét.

Mở phiên sớm từ `F:\XuLy`.

```powershell
python -B .\10_single_annotator_qa\10_single_annotator_qa.py adjudicate --allow-early
```

Dùng hai bộ lọc để chọn loại cờ và trạng thái. Sau khi kiểm tra từng mục, dùng Ctrl hoặc Shift để chọn nhiều mục chưa phân xử, rồi bấm **Giữ nguyên nhãn Round 1**, nhập lý do chung và xác nhận. Mỗi ID đã xác nhận có một dòng riêng với quyết định cuối, nguồn `round1`, lý do, thời điểm UTC và `review_status=human_reviewed`. Có thể xem lại các dòng đã lưu bằng bộ lọc **Đã phân xử**. Tệp phân xử đời trước vẫn đọc được. Tiến độ chỉ chuyển trạng thái khi có quyết định được người dùng lưu.

## Task 10.1 · Gán lại sớm theo yêu cầu ngày 23/11/2026

Tùy chọn `--allow-early` chọn phiên riêng `round2_early/` và dùng lại đúng gói blind 50 mẫu đã đóng băng. Có thể khởi tạo phiên sớm từ checkpoint Round 1 đến trước mốc chờ 7 ngày, rồi mở lại với cùng tùy chọn để tiếp tục. Phiên mặc định vẫn dùng `round2/` và mở từ **10:45:46 ngày 30/11/2026 (UTC+7)**.

```powershell
# Mở hoặc tiếp tục phiên sớm từ F:\XuLy
python -B .\10_single_annotator_qa\10_single_annotator_qa.py --round 2 --annotator A --allow-early

# Sau khi lưu đủ 50/50 và đóng cửa sổ phiên sớm
python -B .\10_single_annotator_qa\10_single_annotator_qa.py analyze --allow-early
python -B .\10_single_annotator_qa\10_single_annotator_qa.py adjudicate --allow-early
```

Phiên sớm ghi thời điểm khởi tạo hồ sơ và thời điểm lưu đủ bộ 50 quyết định. Báo cáo ghi khoảng cách từ checkpoint Round 1 đến cả hai mốc. `interval_type` là `same_day` nếu phiên bắt đầu trong cùng ngày theo UTC+7, hoặc `early_reannotation` nếu bắt đầu vào ngày sau và trước mốc 7 ngày. Báo cáo nêu nguy cơ thiên lệch do ghi nhớ và giới hạn khi dùng kết quả để đánh giá gold pilot. Nếu sau này dùng tiếp 50 mẫu này ở phiên theo lịch, việc đã gặp lại chúng trong phiên sớm cũng cần được tính đến khi diễn giải.

Các báo cáo và quyết định phân xử của phiên sớm nằm dưới `post_round2_early/<thời-điểm-hoàn-tất>/<sha256-csv-round2>/`. Phiên mặc định xuất vào `post_round2/`. Cả hai cần 50 quyết định hợp lệ và xử lý hết bản nháp trước khi phân tích hoặc phân xử.

## Round 1 đã đóng băng

Tool đọc lại từng quyết định theo schema v1.1, xác nhận đủ **200/200** quyết định hợp lệ với 200 ID duy nhất. Tập ID và ba phiên bản văn bản khớp cả mẫu riêng của Annotator A lẫn master Task 08. SHA-256 của CSV khớp trường `results_sha256` trong báo cáo tiến độ Tool 09. SHA-256 của hướng dẫn, mẫu A và master khớp manifest Task 08.

| Hạng mục | Kết quả |
|---|---|
| Quyết định | Positive 106, Neutral 5, Negative 89, Uncertain 0, Exclude 0 |
| Confidence | High 178, medium 12, low 10 |
| Mixed sentiment | True 19, false 181 |
| Checkpoint hoàn tất Round 1 dùng để tính thời gian chờ | `2026-11-23T03:45:46.390591+00:00` |
| Thời điểm sao lưu | `2026-11-23T03:56:48.512371+00:00` |
| Phiên bản hướng dẫn | 1.1 |
| SHA-256 CSV Round 1 | `a91f4865683963689943a5b905ada1a765ff9c8d06d02d601cd96c2d88e30263` |
| SHA-256 báo cáo tiến độ Round 1 | `94a264c4111579fdab1e644d9706a61fcd6435bf117e2d053ebd18e7e0e1496b` |

Bản sao giữ nguyên từng byte, có thuộc tính chỉ đọc trong Windows và được kiểm tra lại bằng SHA-256. Lệnh `prepare` có thể chạy lại để xác minh gói đã tồn tại. Tệp manifest lưu toàn bộ 200 ID, checksum đầu vào và phân bố. [Manifest đóng băng](protocol/round1_frozen/freeze_manifest.json)

## Thiết kế Round 2

- **40 mẫu ngẫu nhiên** rút từ toàn bộ 200 ID Round 1. Tool xếp hạng bằng SHA-256 của `seed|stream|annotation_id` với seed `20261123` và stream `random`. Nhãn, confidence, mixed, rating và weak label không tham gia bước này.
- **10 ca khó bổ sung** lấy từ các ID còn lại. Thứ tự ưu tiên là confidence thấp, mixed true, confidence trung bình, rồi dấu hiệu văn bản khó. Stream `challenge` phân thứ tự trong cùng mức ưu tiên. Hai nhóm có tổng cộng 50 ID duy nhất. Stream `display` đảo thứ tự hiển thị của cả 50 mẫu. Ánh xạ nhóm chỉ ở dữ liệu nội bộ.
- **Giao diện gán lại** đọc gói blind riêng. Gói chứa cùng ID và nguyên văn Raw, Basic, Teencode, cùng các trường quyết định để trống. Giao diện tự lưu bản nháp, lưu quyết định, khôi phục vị trí và đọc lại những gì đã lưu trong Round 2. Một phiên làm việc tại một thời điểm giữ khóa thư mục `round2/`.
- **Mốc mở mặc định** là **10:45:46 ngày 30/11/2026 (UTC+7)**, tương ứng `2026-11-30T03:45:46.390591+00:00`. Tool tính mốc này từ checkpoint hoàn tất trong báo cáo Tool 09.

SHA-256 của CSV blind là `0186120deaf4cbbc026b364dba6d7f05353b25d395bc6abde1333ab814c0b86e`. [Manifest blind](protocol/round2_blind/manifest.json)

## Kiểm toán, phân tích và phân xử

`analyze` và `adjudicate` kiểm tra 50 quyết định thực trong hồ sơ đã lưu, CSV và báo cáo tiến độ. Các quyết định phải khớp theo ID, văn bản, phiên bản, checkpoint và SHA-256. Tool yêu cầu xử lý hết bản nháp trước khi xuất báo cáo vì mỗi ID cần một quyết định Round 2 đã chốt.

- **Độ nhất trí nội tại** được báo riêng cho 40 mẫu ngẫu nhiên trong pilot và toàn bộ 50 mẫu. Báo cáo có percent agreement, Cohen’s kappa, ma trận Round 1 × Round 2, phân bố chuyển nhãn, mức nhất trí theo từng nhãn, tỷ lệ đổi confidence và tỷ lệ đổi mixed. Chỉ số theo quyết định dùng cả Uncertain và Exclude. Chỉ số polarity dùng các cặp có nhãn ở cả hai lượt. Tỷ lệ đổi mixed dùng các cặp có giá trị mixed ở cả hai lượt, kèm số cặp thiếu.
- **Giới hạn diễn giải** gồm 10 ca khó lấy có chủ đích và thiên lệch có thể lặp lại của cùng một người. Năm mẫu Neutral chiếm 2,5% Round 1. Báo cáo cảnh báo khi một trong hai lượt có tối đa năm mẫu Neutral trong nhóm đang phân tích. Cohen’s kappa tự nó chưa đủ xác nhận chất lượng gold pilot.
- **Kiểm toán Round 1** rà toàn bộ 200 mẫu. Tín hiệu gồm nhóm Neutral ít mẫu, confidence high kèm sắc thái phức tạp, mixed không khớp bằng chứng khen và chê theo từ khóa, dấu hiệu mỉa mai, phủ định, đánh giá yếu và khác biệt Raw với Basic hoặc Teencode. Đây là cờ để người đọc kiểm tra, có thể bỏ sót hoặc báo nhầm theo ngữ cảnh. Hàng đợi chứa cả bất đồng giữa hai lượt và các mục Round 1 có cờ QA, gồm cả mẫu ngoài 50 mẫu gán lại.
- **Phân xử** hiển thị văn bản và hai quyết định khi có đủ hai lượt của ID đó. Người dùng chọn quyết định cuối, lý do và nguồn là Round 1, Round 2 hoặc đánh giá lại. Kết quả lưu vào `adjudication_decisions.csv` riêng, có thể mở lại để tiếp tục. Thư mục `post_round2/<sha256-csv-round2>/` gắn báo cáo và quyết định phân xử với phiên bản Round 2 đã kiểm chứng.

Tại thời điểm bàn giao Task 10 ban đầu, Round 2 và các báo cáo liên quan vẫn đang chờ thực hiện.

## Kết quả kiểm thử

| Kiểm tra | Kết quả |
|---|---|
| Đối chiếu tệp nguồn và bản sao | Đúng từng byte. Mô phỏng sai SHA-256 dừng trước khi tạo gói. Mô phỏng thay đổi bản sao bị phát hiện. |
| Tái lập và blind | 50 ID duy nhất, đúng nhóm 40 + 10, cùng thứ tự khi đảo đầu vào. Nhóm 40 giữ nguyên khi đổi nhãn hoặc metadata Round 1. Bộ nạp gán lại hoạt động với riêng gói blind. |
| GUI Round 2 trên Windows | Tk mở thành công, trường quyết định ban đầu trống. Lưu và mở lại giữ quyết định, ghi chú, bản nháp và vị trí. |
| Phân tích và ghép nối | Trạng thái 49/50 và còn nháp đều dừng. Trạng thái 50/50 trong kiểm thử tạo hai nhóm, tính chỉ số và sinh hàng đợi. Hoán đổi văn bản hoặc quyết định giữa ID bị phát hiện kể cả sau khi cập nhật checksum CSV. |
| QA và phân xử | Kiểm tra cờ trên ví dụ có nhiều sắc thái. GUI phân xử mở được. Lý do và nguồn được lưu và mở lại từ tệp riêng. |
| Dữ liệu dự án | `prepare` xác minh gói thành công. Các lệnh phiên mặc định bị chặn trước mốc mở. Dữ liệu thử chỉ lưu trong thư mục tạm. |
| Task 10.1 | Lệnh mở phiên sớm khởi tạo biểu mẫu trống, rồi lưu và mở lại đúng quyết định. Phiên sớm dừng ở 49/50, xuất hai nhóm ở 50/50 và lưu phân xử riêng. Khoảng cách thực tế và cảnh báo ghi nhớ xuất hiện trong báo cáo. |

**14/14** kiểm thử Task 10 và **14/14** kiểm thử hồi quy Tool 09 đạt trên Python 3.12 và Tk 8.6.15, gồm smoke test GUI. Tool 10 dùng lại bộ lưu và giao diện Tool 09.

## Lệnh từ thư mục `F:\XuLy`

```powershell
# Xác minh lại gói đã đóng băng
python -B .\10_single_annotator_qa\10_single_annotator_qa.py prepare

# Annotator A mở hoặc tiếp tục Round 2 từ mốc cho phép
python -B .\10_single_annotator_qa\10_single_annotator_qa.py --round 2 --annotator A

# Sau khi đã hoàn thành 50/50 và đóng cửa sổ Round 2
python -B .\10_single_annotator_qa\10_single_annotator_qa.py analyze
python -B .\10_single_annotator_qa\10_single_annotator_qa.py adjudicate

# Kiểm thử trong thư mục tạm
python -B -m unittest discover -s .\10_single_annotator_qa -p 'test_*.py' -v
python -B -m unittest discover -s .\09_annotation_ui -p 'test_*.py' -v
```

Khi `analyze` hoàn tất, `reliability.md` và `reliability.json` là báo cáo độ nhất trí, còn `adjudication_queue.csv` chứa các ID cần duyệt. Chốt các mục trong công cụ phân xử trước khi xem xét tạo Gold Dataset.
