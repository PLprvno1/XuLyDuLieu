# Gold Pilot v1 · Highlands Coffee

Trạng thái `finalized`. Đã xác nhận 4/4 ngoại lệ. Hướng dẫn v1.1.

| Hạng mục | Số mẫu |
|---|---:|
| row_count | 200 |
| labeled | 199 |
| uncertain | 1 |
| exclude | 0 |
| Positive | 108 |
| Neutral | 4 |
| Negative | 87 |
| uncertain | 1 |
| exclude | 0 |
| adjudication | 116 |
| human_exception_review | 4 |
| round1 | 80 |
| supervised_eligible | 199 |

Trong 120 mục đã phân xử, 117 mục giữ polarity hoặc trạng thái Round 1 và 3 mục thay đổi. 80 mục ngoài hàng đợi dùng quyết định Round 1.

| ID | Round 1 | Sau phân xử | Nguồn |
|---|---|---|---|
| ann_fd389abac098eb9fede7a87e | Negative | Positive | reassessment |
| ann_41e76600a7a6b243f57737b1 | Neutral | uncertain | round2 |
| ann_f4963318075a4b107a83458b | Negative | Positive | round2 |

Nguồn trong 120 quyết định phân xử · `round1` 112, `round2` 7, `reassessment` 1.

Lần lưu ngoại lệ đang áp dụng theo ID.

- `ann_b4ddc15c835a5293e1a2c389` · lần lưu 6.
- `ann_5c347ff1d811ee7229a11791` · lần lưu 9.
- `ann_23e926abd138fe9782f0ad8d` · lần lưu 7.
- `ann_a4b2c47895bdf6ce657468a5` · lần lưu 8.

Confidence và mixed của bản cơ sở giữ giá trị Round 1 vì tệp phân xử chỉ chốt polarity hoặc trạng thái. Các giá trị Round 2 và lịch sử phân xử được giữ riêng trong CSV. Phiên duyệt ngoại lệ chỉ áp dụng confidence, mixed, nhãn và lý do mới sau xác nhận của người nghiên cứu.

`ann_41e76600a7a6b243f57737b1` giữ nguyên trạng thái Uncertain và lý do phân xử. Cột `supervised_eligible` yêu cầu nhãn polarity hợp lệ và ngoại lệ đã xử lý nếu có. CSV lưu toàn bộ 200 hồ sơ để kiểm toán. Chưa tạo tập huấn luyện hoặc chia train/test. Cần kiểm tra nhóm trùng nội dung trước khi chia.

## Độ nhất trí nội tại

- 40 mẫu ngẫu nhiên · 38/40 nhất trí (95.0%), Cohen’s kappa 0.9085.
- Toàn bộ 50 mẫu · 47/50 nhất trí (94.0%), Cohen’s kappa 0.8919.

Round 2 bắt đầu cùng ngày, sau checkpoint Round 1 1976.4 giây, và hoàn tất sau 2650.4 giây. Khoảng cách ngắn tạo nguy cơ thiên lệch do ghi nhớ. Nhóm 50 có thêm 10 ca khó chọn có chủ đích. Kết quả riêng cho Neutral có ít quan sát. Pilot đo tính nhất quán của một người gán nhãn và không đại diện cho toàn bộ 21.605 bình luận.

## SHA-256

- `protocol/round1_frozen/annotator_A.csv` · `a91f4865683963689943a5b905ada1a765ff9c8d06d02d601cd96c2d88e30263`
- `protocol/round1_frozen/annotator_A_progress.json` · `94a264c4111579fdab1e644d9706a61fcd6435bf117e2d053ebd18e7e0e1496b`
- `protocol/round1_frozen/freeze_manifest.json` · `3a353a1c7def1798149a61612ea39aae2ec0ce2e495c6792cc7f0973df6bc112`
- `protocol/round2_blind/round2_annotator_A.csv` · `0186120deaf4cbbc026b364dba6d7f05353b25d395bc6abde1333ab814c0b86e`
- `protocol/round2_blind/manifest.json` · `427c15cdbdc603384e20e821d30a4376d200302c159d0bd1e1464042268ef80a`
- `protocol/round2_blind/annotation_guidelines_v1.1.md` · `e410404418ba84adc7b00c2243b31072021ee6cdeb6a4f31ec92c6778ab18bf6`
- `round2_early/results/annotator_A.csv` · `c6067e34fa5960ba9640012cb2c78fd269887471ca7f68494f48ddbc4ef70483`
- `round2_early/reports/annotator_A_progress.json` · `2d8859b2ff7aee54a6bb54516b221f147785326bd49c80c2045b187fb3406089`
- `post_round2_early/20261123T042956742641Z/c6067e34fa5960ba9640012cb2c78fd269887471ca7f68494f48ddbc4ef70483/adjudication_decisions.csv` · `1a6d920f3a808bf7536cc5d1277ac55b1118bc31e2c031e0c58db8d2c7d37e47`
- `post_round2_early/20261123T042956742641Z/c6067e34fa5960ba9640012cb2c78fd269887471ca7f68494f48ddbc4ef70483/reports/reliability.json` · `aff925475e29e63760ce125565260ab008e39862ee8ea43387e57f081bf24163`
- `post_round2_early/20261123T042956742641Z/c6067e34fa5960ba9640012cb2c78fd269887471ca7f68494f48ddbc4ef70483/reports/reliability.md` · `1beba70a0cdf8c969773251a0b4e9f8d78bbb7932ea019e1cd65911627b45f86`
- `post_round2_early/20261123T042956742641Z/c6067e34fa5960ba9640012cb2c78fd269887471ca7f68494f48ddbc4ef70483/reports/adjudication_queue.csv` · `db530de4f1857bc23c12be0d2cefbc127f3e4f4e3e7a63673f24f8706ad692db`
- `gold_pilot_v1_review/exception_decisions.json` · `1f3ab39972fb557085af796b4361417b451dc470aa9ac1e5c8ea0cf83af49018`
- `gold_pilot_v1.csv` · `ec58f9ef9dfb35dbe381e290336610a7bf291c316d03f4b6d6bbdf20927d36a0`
- `gold_pilot_v1_issues.csv` · `239ca95e0c27cea15754b43528862bcdf9ba70c30de4cda1205640eac5088d3f`
