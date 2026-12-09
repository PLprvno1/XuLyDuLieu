# Tool 08 · Kiểm toán và chuẩn bị gán nhãn

- Trạng thái `success`
- Phiên bản `1.0.0`, seed `20261120`, Python `3.12.10`
- Thời điểm chạy `2026-11-20T12:13:57.094400+00:00` (UTC)
- Thời gian xử lý 13.453 giây

## Nguồn và SHA256

| Tệp | Dòng dữ liệu | SHA256 |
|---|---:|---|
| `F:\XuLy\01_quality_audit\01_toan_bo_co_qa.csv` | 21723 | `9fe20b0ae9be0e2352c49195385ec458a0ab3cbbcc4e6a06ef27b58320c22a33` |
| `F:\XuLy\02_cleaning\clean_basic.csv` | 21605 | `9c18a9296cd021a41c48e757f1ea2688938fb2d70183c154c2b79f4c3bc1e32f` |
| `F:\XuLy\02_cleaning\needs_review.csv` | 118 | `59d17f355bb5cfe990c524226cbeca2dd28e0ccf90ad24bbf66f8a5875f292df` |
| `F:\XuLy\02_cleaning\cleaning_report.json` | — | `eeec28987b01457c3b9dc2d1cef9b70f7d64903b5d86384d76ac7b439c1fc91d` |
| `F:\XuLy\03_teencode\clean_teencode.csv` | 21605 | `332783ad4b5139104cedfefeb0f4b40be1579be15260d3748c934b3adce195d2` |
| `F:\XuLy\03_teencode\teencode_change_log.csv` | 3262 | `8db9f58c4f350b0e36f9e6e3e454fc539f5217726d103dd560a71a7ef324cec5` |
| `F:\XuLy\03_teencode\teencode_approvals.csv` | 44 | `945a4a76dc341ca29f93687e18397815fbd55d1b6700928b35e0a71dab53c308` |
| `F:\XuLy\03_teencode\context_approvals.csv` | 4257 | `e51573774ca8207ab205ee43ffd39985e049678f49ffc151cfb0aaaf03577f2b` |
| `F:\XuLy\03_teencode\teencode_report.json` | — | `6ac510c0f0c7bba6be3639cd6e9cbc4c4c65251d4528e3ec003741caa514a1b6` |
| `F:\XuLy\04_ai_pilot\ai_pilot_review.csv` | 120 | `19aa73dacae20152b57770a0d5a2e2e0c29e01ef30c9d922f7e80debda0f1727` |
| `F:\XuLy\04_ai_pilot\ai_pilot_report.json` | — | `cf291c943d252063922c7e87969686d0f75b0e8d70124c2438e42b01d57d7e8a` |
| `F:\XuLy\05_ai_audit\ai_audit_review.csv` | 120 | `7a5550311d4a70addef455983bdcacf2b2c7ec828d5bf1b8fa27cee17724c332` |
| `F:\XuLy\05_ai_audit\ai_audit_report.json` | — | `326206ff14f4997c1c9acd3676d7bfaf81894d528d2eef1e43005542cd590159` |
| `F:\XuLy\06_human_review\ai_human_review.csv` | 120 | `4c003eea562e6aaf534ba1a2bc8e57c7814ee64f2d9aac7b550da49fa699c2f9` |
| `F:\XuLy\06_human_review\human_review_report.json` | — | `975fea3ccf8cbdf2c1d1cfecadef5f5a47acdea2c67fed4305a6b4801d1a98d3` |
| `F:\XuLy\07_ai_evaluation\ai_correction_eval_report.json` | — | `a9239b2342982959c08f4d4830da4da42f9006964937390496ca38a6ac08f423` |
| `F:\XuLy\07_ai_evaluation\ai_correction_eval_report.md` | — | `7af044cdc1622ee14608dbb03dd62f94cd623730ea1eae551c5ea1ed94168cf0` |

## Đối chiếu nguồn

| Phép kiểm | Thực tế | Đối chiếu | Đạt |
|---|---|---|---|
| `02_input_sha256` | "9fe20b0ae9be0e2352c49195385ec458a0ab3cbbcc4e6a06ef27b58320c22a33" | "9fe20b0ae9be0e2352c49195385ec458a0ab3cbbcc4e6a06ef27b58320c22a33" | Có |
| `02_input_rows` | 21723 | 21723 | Có |
| `02_basic_rows` | 21605 | 21605 | Có |
| `02_pending_rows` | 118 | 118 | Có |
| `02_pending_in_tee` | 0 | 0 | Có |
| `03_basic_sha256` | "9c18a9296cd021a41c48e757f1ea2688938fb2d70183c154c2b79f4c3bc1e32f" | "9c18a9296cd021a41c48e757f1ea2688938fb2d70183c154c2b79f4c3bc1e32f" | Có |
| `03_dictionary_sha256` | "945a4a76dc341ca29f93687e18397815fbd55d1b6700928b35e0a71dab53c308" | "945a4a76dc341ca29f93687e18397815fbd55d1b6700928b35e0a71dab53c308" | Có |
| `03_context_sha256` | "e51573774ca8207ab205ee43ffd39985e049678f49ffc151cfb0aaaf03577f2b" | "e51573774ca8207ab205ee43ffd39985e049678f49ffc151cfb0aaaf03577f2b" | Có |
| `03_input_rows` | 21605 | 21605 | Có |
| `03_output_rows` | 21605 | 21605 | Có |
| `03_retained_columns` | [] | [] | Có |
| `04_tee_sha256` | "332783ad4b5139104cedfefeb0f4b40be1579be15260d3748c934b3adce195d2" | "332783ad4b5139104cedfefeb0f4b40be1579be15260d3748c934b3adce195d2" | Có |
| `04_rows` | 120 | 120 | Có |
| `05_ai04_sha256` | "19aa73dacae20152b57770a0d5a2e2e0c29e01ef30c9d922f7e80debda0f1727" | "19aa73dacae20152b57770a0d5a2e2e0c29e01ef30c9d922f7e80debda0f1727" | Có |
| `05_rows` | 120 | 120 | Có |
| `06_rows` | 120 | 120 | Có |
| `07_ai06_sha256` | "4c003eea562e6aaf534ba1a2bc8e57c7814ee64f2d9aac7b550da49fa699c2f9" | "4c003eea562e6aaf534ba1a2bc8e57c7814ee64f2d9aac7b550da49fa699c2f9" | Có |
| `07_rows` | 120 | 120 | Có |
| `02_source_key_mismatches` | 0 | 0 | Có |
| `03_inherited_rows` | 0 | 0 | Có |
| `03_same_row_keys` | true | true | Có |
| `04_current_text` | 0 | 0 | Có |
| `05_pilot_lineage` | 0 | 0 | Có |
| `06_pilot_lineage` | 0 | 0 | Có |
| `06_same_pilot_keys` | true | true | Có |
| `03_log_unknown_rows` | 0 | 0 | Có |
| `03_changed_rows` | 1932 | 1932 | Có |
| `03_change_flag_disagreements` | 0 | 0 | Có |
| `03_text_hash_disagreements` | 0 | 0 | Có |
| `03_log_replay_disagreements` | 0 | 0 | Có |
| `03_replacement_occurrences` | 3262 | 3262 | Có |
| `03_replacements_by_approval` | {"dictionary_human_approved": 3262} | {"dictionary_human_approved": 3262} | Có |
| `04_pilot_teencode_changed` | 60 | 60 | Có |
| `07_ai_change_flag_disagreements` | 0 | 0 | Có |
| `04_ai_changed` | 59 | 59 | Có |
| `05_ai_changed` | 59 | 59 | Có |
| `06_ai_changed` | 59 | 59 | Có |
| `07_ai_changed` | 59 | 59 | Có |
| `06_decisions` | {"approve": 40, "hold": 4, "reject": 15} | {"approve": 40, "hold": 4, "reject": 15} | Có |
| `07_decisions` | {"approve": 40, "hold": 4, "reject": 15, "unreviewed": 0} | {"approve": 40, "hold": 4, "reject": 15, "unreviewed": 0} | Có |
| `07_statuses` | {"ok": 115, "skipped_long_input": 5} | {"ok": 115, "skipped_long_input": 5} | Có |
| `07_review_meaning_preserved` | {"no": 17, "yes": 42} | {"no": 17, "yes": 42} | Có |
| `07_review_polarity_preserved` | {"no": 7, "yes": 52} | {"no": 7, "yes": 52} | Có |
| `07_markdown_sha256` | true | true | Có |
| `ratings_outside_1_to_5` | 0 | 0 | Có |
| `protected_source_changes` | [] | [] | Có |

## Văn bản, rating, địa điểm và thời gian

- `rating` · {"1": 5017, "2": 795, "3": 751, "4": 1191, "5": 13851}
- `language` · {"vi": 21605}
- `review_date_status` · {"relative": 21605}
- `qa_status` · {"candidate_keep": 21605}
- `qa_dup_text` · {"False": 20054, "True": 1551}
- `qa_cross_store_same_text` · {"False": 20119, "True": 1486}
- `possibly_truncated` · {"False": 21605}
- `text` · {"clean_comment_basic": {"characters_min_p25_median_p75_p95_max": [8, 34, 63, 136, 426, 1998], "text_state": {"has_letters_or_numbers": 21605}, "word_bands": {"01_1-5": 2733, "02_6-20": 10988, "03_21-60": 5556, "04_61+": 2328}}, "clean_comment_teencode": {"characters_min_p25_median_p75_p95_max": [8, 35, 63, 137, 427, 1998], "text_state": {"has_letters_or_numbers": 21605}, "word_bands": {"01_1-5": 2733, "02_6-20": 10986, "03_21-60": 5557, "04_61+": 2329}}, "raw_comment": {"characters_min_p25_median_p75_p95_max": [8, 34, 63, 136, 426, 1998], "text_state": {"has_letters_or_numbers": 21605}, "word_bands": {"01_1-5": 2733, "02_6-20": 10988, "03_21-60": 5556, "04_61+": 2328}}}
- `place_ids` · 414
- `business_names` · 357
- `date_precision` · {"bounded_interval": 21605}
- `qa_flag_counts` · {}
- `preprocessing_flag_counts` · {"bilingual_marker": 4, "long_text_1500plus": 40, "promotion_contact_keyword": 224, "stretched_letters_4plus": 201}
- `rows_with_unresolved_teencode` · 2735
- `rows_with_missing_review_id` · 0
- `rows_with_missing_place_id` · 0

## Nhóm review và nội dung

- `review_id` · {"cross_place_groups": 0, "groups": 0, "rows": 0}
- `qa_duplicate_group_id` · {"cross_place_groups": 328, "groups": 352, "rows": 1551}
- `raw_comment` · {"cross_place_groups": 328, "groups": 352, "rows": 1551}
- `clean_comment_basic` · {"cross_place_groups": 328, "groups": 352, "rows": 1551}
- `clean_comment_teencode` · {"cross_place_groups": 327, "groups": 351, "rows": 1557}
- `literal_raw` · {"groups": 324, "rows": 1341}
- `exact_across_variants` · {"distinct_rows": 1557, "normalized_keys": 353}
- `components_total` · 20033
- `non_singleton_components` · 456
- `rows_in_non_singleton_components` · 2028
- `max_component_size` · 127
- `near_matching_variant_pairs` · 461
- `near_evidence_distinct_rows` · 1081

## Mẫu pilot

- `eligible_rows` · 21605
- `eligible_groups` · 20033
- `counts` · {"enriched_challenge": 30, "enriched_coverage": 30, "representative_groups": 140}
- `rating` · {"1": 41, "2": 17, "3": 21, "4": 22, "5": 99}
- `length_bands` · {"01_1-5": 29, "02_6-20": 87, "03_21-60": 53, "04_61+": 31}
- `place_ids` · 173
- `challenge_proxy_rows` · 66
- `overlap_with_prior_ai_pilot` · 3
- `by_sample_group` · {"enriched_challenge": {"length_bands": {"01_1-5": 7, "02_6-20": 8, "03_21-60": 9, "04_61+": 6}, "rating": {"1": 6, "2": 5, "3": 7, "4": 6, "5": 6}}, "enriched_coverage": {"length_bands": {"01_1-5": 8, "02_6-20": 7, "03_21-60": 7, "04_61+": 8}, "rating": {"1": 4, "2": 7, "3": 7, "4": 7, "5": 5}}, "representative_groups": {"length_bands": {"01_1-5": 14, "02_6-20": 72, "03_21-60": 37, "04_61+": 17}, "rating": {"1": 31, "2": 5, "3": 7, "4": 9, "5": 88}}}

Các cột đầy đủ, số dòng theo từng Place ID, phân tầng và thông tin phiên bản có trong tệp JSON tương ứng.

Các khoảng ngày chỉ thể hiện giới hạn của ngày đăng. Nhóm gần trùng là kết quả so khớp ký tự và cần thẩm tra ý nghĩa nếu sử dụng để chia tập.
