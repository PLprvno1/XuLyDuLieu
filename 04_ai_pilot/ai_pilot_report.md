# TOOL 04 — AI Error Correction Pilot

- Mode: `infer`
- Model: `yammdd/vietnamese-error-correction`
- Input: `F:\XuLy\03_teencode\clean_teencode.csv`
- SHA256: `332783ad4b5139104cedfefeb0f4b40be1579be15260d3748c934b3adce195d2`
- Rows input: **21605**
- Pilot rows: **120** (seed 20261116)
- Teencode changed in sample: **60**
- AI changed: **59**
- Risk flagged: **9**
- Status counts: `{'ok': 115, 'skipped_long_input': 5}`

## Important

AI output is a **suggestion only**. Review `ai_pilot_review.csv` and fill `review_meaning_preserved`, `review_polarity_preserved`, `review_decision`, `review_note` manually. Do not overwrite raw/basic/teencode columns. No claim of accuracy or sentiment preservation without manual labels.
