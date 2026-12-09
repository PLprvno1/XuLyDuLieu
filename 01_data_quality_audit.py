#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Highlands Coffee - Data Quality Audit (read-only input, Python standard library).

Run from F:\\XuLy:
    py .\\01_data_quality_audit.py
or:
    py .\\01_data_quality_audit.py --input "F:\\XuLy\\ket_qua_loc\\valid_365_ngay_gan_nhat.csv"

Only reports and annotated COPIES are written under F:\\XuLy\\01_quality_audit.
No original comments are edited, no reviews are deleted, no labels are assigned.
"""

from __future__ import annotations

import argparse
import csv
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
import hashlib
import json
from pathlib import Path
import random
import re
import sys
import unicodedata

TOOL_VERSION = '1.0.0'
REQUIRED = ('review_id', 'place_id', 'comment')
DATE_COLUMNS = ('date_min', 'date_max', 'collected_at')
BASE_OUTPUTS = (
    '01_toan_bo_co_qa.csv',
    '02_can_kiem_tra_thu_cong.csv',
    '03_nhom_trung_noi_dung.csv',
    '04_thong_ke_cua_hang.csv',
    '05_mau_kiem_tra_thu_cong.csv',
    '06_chi_so_chat_luong.json',
    '07_bao_cao_chat_luong.md',
)
URL_RE = re.compile(r'(?:https?://|www\.)\S+', re.IGNORECASE)
HTML_RE = re.compile(r'<\s*/?\s*[a-z][^>]*>', re.IGNORECASE)
PHONE_RE = re.compile(r'(?<!\d)(?:\+?84|0)[.\s\-]?(?:\d[.\s\-]?){8,10}(?!\d)')
REPEATED_CHAR_RE = re.compile(r'(.)\1{6,}', re.UNICODE)
SPACE_RE = re.compile(r'\s+', re.UNICODE)
DANGEROUS_FORMAT_CHARS = {'\u200b', '\ufeff', '\u202a', '\u202b', '\u202c', '\u202d', '\u202e', '\u2066', '\u2067', '\u2068', '\u2069'}


def csv_limit():
    try:
        csv.field_size_limit(sys.maxsize)
    except OverflowError:
        csv.field_size_limit(2**30)


def find_input(explicit: str | None, script_dir: Path) -> Path:
    if explicit:
        p = Path(explicit).expanduser().resolve()
        if not p.is_file():
            raise FileNotFoundError(f'Khong tim thay file dau vao: {p}')
        return p
    roots = list(dict.fromkeys([Path.cwd(), script_dir]))
    names = ['valid_365_ngay_gan_nhat.csv', 'valid_365_ngay_gan_nhat(2).csv']
    candidates = [root / folder / name for root in roots for folder in ('ket_qua_loc', 'input', '.') for name in names]
    for p in candidates:
        if p.is_file():
            return p.resolve()
    raise FileNotFoundError('Khong tim thay valid_365_ngay_gan_nhat.csv. Hay su dung --input "F:\\XuLy\\...csv".')


def read_csv(path: Path, encoding: str):
    csv_limit()
    with path.open('r', encoding=encoding, newline='') as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames:
            raise ValueError('CSV thieu hang tieu de.')
        columns = list(reader.fieldnames)
        missing = [c for c in REQUIRED if c not in columns]
        if missing:
            raise ValueError('CSV thieu cot bat buoc: ' + ', '.join(missing))
        rows = []
        for line_num, row in enumerate(reader, start=2):
            if None in row:
                raise ValueError(f'CSV dong {line_num}: thua cot, can xem lai dau phan tach va dau ngoac kep.')
            for key, value in row.items():
                row[key] = '' if value is None else value
            rows.append(row)
    return columns, rows


def normalized_text(value: str) -> str:
    # Minimal normalization for exact-content comparison, NOT the preprocessing/training text.
    return SPACE_RE.sub(' ', unicodedata.normalize('NFC', value).casefold()).strip()


def parse_date(value: str) -> date | None:
    try:
        return date.fromisoformat((value or '').strip()[:10]) if value else None
    except (ValueError, TypeError):
        return None


def local_collected_date(value: str) -> date | None:
    try:
        return datetime.fromisoformat(value.strip().replace('Z', '+00:00')).date()
    except (ValueError, TypeError, AttributeError):
        return None


def is_true(value: str) -> bool:
    return str(value).strip().casefold() in {'true', '1', 'yes', 'y', 'co', 'có'}


def numeric(value: str) -> float | None:
    try:
        return float(value)
    except (ValueError, TypeError):
        return None


def has_hidden_chars(value: str) -> bool:
    return any(c in DANGEROUS_FORMAT_CHARS or (unicodedata.category(c) == 'Cc' and c not in ('\n', '\r', '\t')) for c in value)


def sha_id(text: str) -> str:
    return hashlib.sha256(text.encode('utf-8')).hexdigest()[:20]


def write_csv(path: Path, columns: list[str], rows: list[dict]):
    with path.open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=columns, extrasaction='ignore', lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)


def section_table(items: list[tuple[str, int]], limit: int | None = None):
    shown = items if limit is None else items[:limit]
    return '\n'.join(f'| {str(k).replace("|", "/")} | {v:,} |' for k, v in shown) or '| (Khong co) | 0 |'


def percent(count: int, total: int) -> str:
    return f'{count / total * 100:.2f}%' if total else '0.00%'


def format_md(metrics: dict) -> str:
    n = metrics['rows']
    by_rating = metrics['distributions']['rating']
    by_flag = metrics['quality_flags']
    flags = [(k, v) for k, v in sorted(by_flag.items(), key=lambda x: (-x[1], x[0]))]
    flag_table = '\n'.join(f'| `{k}` | {v:,} | {percent(v,n)} |' for k, v in flags) or '| (Khong co) | 0 | 0.00% |'
    by_stores = metrics['top_10_stores']
    store_rows = '\n'.join(f'| {r["business_name"].replace("|", "/")} | {r["review_count"]:,} | {r["needs_manual_review"]:,} |' for r in by_stores)
    return f'''# DATA QUALITY AUDIT — HIGHLANDS COFFEE

- Tool: `01_data_quality_audit.py` v{TOOL_VERSION}
- Input: `{metrics['input_file']}`
- Dữ liệu đầu vào **chỉ đọc**; toàn bộ file đầu ra là bản sao/báo cáo mới.
- Đây là **kiểm định tự động sơ bộ**, KHÔNG phải chứng nhận chất lượng, KHÔNG tự xóa review và KHÔNG gán nhãn cảm xúc.

## 1. Quy mô dữ liệu

| Chỉ tiêu | Giá trị |
|---|---:|
| Số dòng đầu vào | {n:,} |
| Số `review_id` khác nhau (không rỗng) | {metrics['identifiers']['distinct_review_id']:,} |
| Số cặp `(place_id, review_id)` khác nhau (không rỗng) | {metrics['identifiers']['distinct_place_review_key']:,} |
| Số `place_id` khác nhau | {metrics['identifiers']['distinct_place_id']:,} |
| Dòng có comment không rỗng | {metrics['text']['nonempty']:,} |
| Trung vị độ dài ký tự | {metrics['text']['median_chars']} |
| Dòng dài tối đa | {metrics['text']['max_chars']:,} ký tự |
| Dòng có 1–5 từ (thống kê, không tự xóa) | {metrics['text']['short_1_to_5_words']:,} |
| Dòng <= 20 ký tự (thống kê, không tự xóa) | {metrics['text']['short_up_to_20_chars']:,} |

## 2. Trùng lặp và phân biệt duplicate ID / duplicate text

| Chỉ tiêu | Giá trị |
|---|---:|
| ID review lặp vượt lần xuất hiện đầu | {metrics['duplicates']['duplicate_review_id_excess']:,} |
| Cặp place/review lặp vượt lần xuất hiện đầu | {metrics['duplicates']['duplicate_place_review_key_excess']:,} |
| Nhóm văn bản lặp (NFC + casefold + gộp khoảng trắng) | {metrics['duplicates']['duplicate_text_groups']:,} |
| Dòng văn bản lặp vượt lần xuất hiện đầu | {metrics['duplicates']['duplicate_text_excess']:,} |
| Nhóm văn bản xuất hiện ở >=2 cửa hàng | {metrics['duplicates']['cross_store_text_groups']:,} |
| Dòng thuộc nhóm văn bản xuất hiện ở >=2 cửa hàng | {metrics['duplicates']['cross_store_text_rows']:,} |

**Lưu ý:** review có câu ngắn giống nhau không nhất thiết là spam; không được xóa hàng loạt theo `qa_dup_text`.

## 3. Phân bố rating — KHÔNG PHẢI nhãn cảm xúc

| Rating | Số dòng |
|---|---:|
{section_table(sorted(by_rating.items(), key=lambda x: x[0]))}

`sentiment_weak_label` (nếu tồn tại) là nhãn suy từ rating; tuyệt đối không dùng thay bộ gold label để chứng minh chất lượng mô hình phân tích **nội dung**.

## 4. Cảnh báo chất lượng dữ liệu

| Cờ cần kiểm tra | Số dòng | Tỷ lệ toàn bộ |
|---|---:|---:|
{flag_table}

- Tổng dòng được gắn trạng thái `needs_manual_review`: **{metrics['review_queue']['needs_manual_review']:,}** ({percent(metrics['review_queue']['needs_manual_review'], n)}).
- Tổng dòng có trạng thái `candidate_keep`: **{metrics['review_queue']['candidate_keep']:,}**.
- Các nhóm cờ có thể **giao nhau**; không cộng số lượng cờ rồi coi là tổng số dòng lỗi.
- Một dòng `candidate_keep` **không có nghĩa là đã được xác nhận sạch**.
- Review rất ngắn, chứa emoji, hoặc văn bản phổ biến không bị tự động loại; thống kê riêng để lấy mẫu kiểm tra.

## 5. Thời gian

| Chỉ tiêu | Số dòng |
|---|---:|
| Thiếu/không đọc được `date_min`, `date_max` hoặc `collected_at` | {metrics['dates']['missing_or_invalid_date_window']:,} |
| Khoảng ngày đảo thứ tự | {metrics['dates']['date_inverted']:,} |
| Khoảng ngày ngoài cửa sổ 365 ngày, hoặc nằm sau ngày crawl | {metrics['dates']['outside_365_day_window']:,} |
| `review_date` là ngày chính xác (nếu có) | {metrics['dates']['exact_review_date_present']:,} |

`date_min` và `date_max` từ crawler là **khoảng ước lượng**; không được diễn giải chúng như ngày chính xác. Cửa sổ 365 ngày được tính riêng theo `collected_at` của từng review, không dựa vào ngày chạy tool.

## 6. Các cửa hàng có nhiều bản ghi nhất

| Cửa hàng (tên trong nguồn) | Review | Cần kiểm tra |
|---|---:|---:|
{store_rows}

Tên địa điểm không đủ để xác minh phạm vi hành chính. Nếu đề tài chỉ nghiên cứu TP.HCM, cần đối chiếu danh sách cửa hàng/manifest với tiêu chí địa giới đã công bố.

## 7. Các file đầu ra và cách sử dụng

1. `01_toan_bo_co_qa.csv` — toàn bộ review gốc và các cột bổ sung QA (không sửa `comment`).
2. `02_can_kiem_tra_thu_cong.csv` — các review được flag, **không phải danh sách tự động loại**; có cột trống để ghi quyết định của người kiểm tra.
3. `03_nhom_trung_noi_dung.csv` — các nhóm trùng nội dung, mức độ xuất hiện và số cửa hàng.
4. `04_thong_ke_cua_hang.csv` — thống kê theo `place_id`.
5. `05_mau_kiem_tra_thu_cong.csv` — mẫu kiểm tra ngẫu nhiên có chủ đích theo nhóm review và rating; KHÔNG phải gold label hay mẫu đại diện thống kê tự nhiên.
6. `06_chi_so_chat_luong.json` — toàn bộ chỉ số kiểm định dạng máy đọc.
7. `07_bao_cao_chat_luong.md` — báo cáo này.

## 8. Thứ tự khuyến nghị

- **Bước A:** đọc báo cáo và mẫu 150 dòng; xem các ví dụ có lỗi thực hay chỉ là cảnh báo giả.
- **Bước B:** quyết định quy tắc `keep` / `exclude` / `needs_review` dựa trên bằng chứng, không xóa theo rating, cảm xúc hoặc độ dài văn bản cứng nhắc.
- **Bước C:** mới tạo `02_cleaning/clean_basic.csv` với `raw_comment` và `clean_comment_basic` song song.
- **Bước D:** thử teencode dictionary và mô hình sửa lỗi tiếng Việt có đối chứng trên mẫu, kiểm tra thay đổi nghĩa/phủ định.
- **Bước E:** thiết kế hướng dẫn gán nhãn Positive/Neutral/Negative, nhãn chuẩn dựa trên văn bản, rồi chia train/validation/test chống leakage.

**Giới hạn:** tool chỉ nhận diện **trùng nội dung chính xác sau chuẩn hóa tối thiểu**, chưa tìm trùng gần (near-duplicate), không xác thực địa lý, không xác thực nguồn review và không phát hiện spam bằng mô hình học máy. Cần kiểm tra bằng người trước khi loại bất kỳ nhóm nào.
'''


def choose_manual_sample(rows: list[dict], sample_size: int, seed: int) -> list[dict]:
    if sample_size <= 0:
        return []
    rng = random.Random(seed)
    flagged = [r for r in rows if r['qa_status'] == 'needs_manual_review']
    unflagged = [r for r in rows if r['qa_status'] == 'candidate_keep']
    # Balanced inspection by status and rating (not unbiased estimate of data distribution).
    targets = [min(len(flagged), round(sample_size * 0.6)), min(len(unflagged), sample_size - round(sample_size * 0.6))]
    def select(pool, want):
        buckets = defaultdict(list)
        for row in pool:
            buckets[row.get('rating', '').strip()].append(row)
        for v in buckets.values():
            rng.shuffle(v)
        selected = []
        order = sorted(buckets, key=lambda x: (x not in ('1', '2', '3', '4', '5'), x))
        while len(selected) < want and order:
            next_order = []
            for key in order:
                if buckets[key] and len(selected) < want:
                    selected.append(buckets[key].pop())
                if buckets[key]:
                    next_order.append(key)
            order = next_order
        return selected
    output = select(flagged, targets[0]) + select(unflagged, targets[1])
    if len(output) < sample_size:
        used = {id(r) for r in output}
        remainder = [r for r in rows if id(r) not in used]
        output += select(remainder, min(sample_size - len(output), len(remainder)))
    rng.shuffle(output)
    return output


def run(input_path: Path, output_dir: Path, encoding: str, sample_size: int, seed: int):
    src_columns, rows = read_csv(input_path, encoding)
    n = len(rows)
    if not n:
        raise ValueError('CSV trong (khong co dong du lieu).')
    output_dir = output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    if input_path.resolve() in {output_dir / name for name in BASE_OUTPUTS}:
        raise ValueError('Thu muc output trung voi file input; dung lai de bao ve du lieu.')
    # Never erase manual review work from a previous run.
    for previous in ('01_toan_bo_co_qa.csv', '02_can_kiem_tra_thu_cong.csv', '05_mau_kiem_tra_thu_cong.csv'):
        saved = output_dir / previous
        if not saved.exists():
            continue
        with saved.open('r', encoding='utf-8-sig', newline='') as fh:
            existing = csv.DictReader(fh)
            if not existing.fieldnames:
                continue
            if not {'qa_manual_decision', 'qa_manual_note'} & set(existing.fieldnames):
                continue
            for past_row in existing:
                if past_row.get('qa_manual_decision', '').strip() or past_row.get('qa_manual_note', '').strip():
                    raise ValueError(
                        f'Da co ghi chu thu cong trong {saved}. '                         'Khong ghi de! Hay sao luu/doi ten hoac su dung --output-dir khac.'
                    )

    normalized = [normalized_text(r['comment']) for r in rows]
    id_ct = Counter(r['review_id'].strip() for r in rows if r['review_id'].strip())
    key_ct = Counter((r['place_id'].strip(), r['review_id'].strip()) for r in rows if r['place_id'].strip() and r['review_id'].strip())
    text_ct = Counter(s for s in normalized if s)
    txt_places = defaultdict(set)
    txt_place_ct = Counter()
    txt_example = {}
    for r, txt in zip(rows, normalized):
        if txt:
            txt_places[txt].add(r['place_id'].strip())
            txt_place_ct[(txt, r['place_id'].strip())] += 1
            txt_example.setdefault(txt, len(r['comment']))

    source_missing_date_columns = [x for x in DATE_COLUMNS if x not in src_columns]
    if source_missing_date_columns:
        print('CANH BAO: Thieu cot ngay: ' + ', '.join(source_missing_date_columns))

    extra_columns = [
        'qa_row_number', 'qa_text_chars', 'qa_text_words',
        'qa_short_5_words', 'qa_short_20_chars',
        'qa_dup_text', 'qa_duplicate_group_id', 'qa_duplicate_text_count',
        'qa_cross_store_same_text', 'qa_duplicate_same_place',
        'qa_review_id_repeated', 'qa_place_review_key_repeated',
        'qa_status', 'qa_flags', 'qa_manual_decision', 'qa_manual_note',
    ]
    for c in extra_columns:
        if c in src_columns:
            raise ValueError(f'Input da co cot {c} (co the la output cua tool). Hay chon file raw dau vao.')
    out_cols = src_columns + extra_columns

    flag_ct, dist = Counter(), defaultdict(Counter)
    char_sizes = []
    short_words = short_chars = nonempty = max_len = 0
    dt_invalid = dt_reverse = dt_outside = exact_date = 0
    stores = defaultdict(lambda: {'name': '', 'review_count': 0, 'needs_manual_review': 0, 'short_text_5_words': 0, 'duplicate_text': 0, 'ratings': Counter(), 'total_chars': 0})

    for i, (r, txt) in enumerate(zip(rows, normalized), start=1):
        comment = r['comment']
        trimmed = comment.strip()
        chars = len(trimmed)
        words = len(trimmed.split())
        if trimmed:
            nonempty += 1
            char_sizes.append(chars)
        if trimmed and words <= 5:
            short_words += 1
        if trimmed and chars <= 20:
            short_chars += 1
        max_len = max(max_len, chars)
        rating = str(r.get('rating', '')).strip() or '(missing)'
        dist['rating'][rating] += 1
        for name in ('language', 'review_date_status', 'date_label', 'possibly_truncated'):
            dist[name][str(r.get(name, '')).strip() or '(missing)'] += 1
        flags = []
        if not trimmed:
            flags.append('empty_comment')
        elif not any(ch.isalpha() for ch in trimmed):
            flags.append('no_alphabetic_characters')
        if not r['review_id'].strip():
            flags.append('missing_review_id')
        elif id_ct[r['review_id'].strip()] > 1:
            flags.append('repeated_review_id')
        if not r['place_id'].strip():
            flags.append('missing_place_id')
        elif r['review_id'].strip() and key_ct[(r['place_id'].strip(), r['review_id'].strip())] > 1:
            flags.append('repeated_place_review_key')

        dmin = parse_date(r.get('date_min', ''))
        dmax = parse_date(r.get('date_max', ''))
        dcrawl = local_collected_date(r.get('collected_at', ''))
        if r.get('review_date', '').strip() and parse_date(r.get('review_date', '')):
            exact_date += 1
        if dmin is None or dmax is None or dcrawl is None:
            dt_invalid += 1
            flags.append('date_missing_or_invalid')
        elif dmin > dmax:
            dt_reverse += 1
            flags.append('date_range_inverted')
        elif dmin < dcrawl - timedelta(days=365) or dmax > dcrawl + timedelta(days=1):
            dt_outside += 1
            flags.append('outside_365_day_window')

        lang = r.get('language', '').strip().lower()
        if lang and lang != 'vi':
            flags.append('non_vietnamese_language_marked')
        prob = numeric(r.get('language_probability', ''))
        if prob is not None and prob < 0.65:
            flags.append('low_language_probability')
        if is_true(r.get('possibly_truncated', '')):
            flags.append('possibly_truncated')
        reason = r.get('audit_reason', '').lower()
        if 'translated_display' in reason:
            flags.append('translated_display')
        if URL_RE.search(comment):
            flags.append('contains_url')
        if PHONE_RE.search(comment):
            flags.append('possible_phone_number')
        if HTML_RE.search(comment):
            flags.append('html_markup')
        if has_hidden_chars(comment):
            flags.append('hidden_control_characters')
        if REPEATED_CHAR_RE.search(comment):
            flags.append('character_repeated_7plus')
        if chars > 2000:
            flags.append('very_long_text_over_2000_chars')
        # Duplicate content is not automatically an error. Flag only longer repeats for review.
        count = text_ct.get(txt, 0)
        same_place_n = txt_place_ct[(txt, r['place_id'].strip())] if txt else 0
        cross_store = bool(txt and len(txt_places[txt]) >= 2)
        if same_place_n >= 2 and chars >= 40:
            flags.append('long_duplicate_text_same_place')
        if cross_store and chars >= 60:
            flags.append('long_duplicate_text_cross_store')
        for flag in flags:
            flag_ct[flag] += 1
        r.update({
            'qa_row_number': str(i), 'qa_text_chars': str(chars), 'qa_text_words': str(words),
            'qa_short_5_words': str(bool(trimmed and words <= 5)),
            'qa_short_20_chars': str(bool(trimmed and chars <= 20)),
            'qa_dup_text': str(count > 1),
            'qa_duplicate_group_id': sha_id(txt) if count > 1 else '',
            'qa_duplicate_text_count': str(count) if count > 1 else '1',
            'qa_cross_store_same_text': str(cross_store),
            'qa_duplicate_same_place': str(same_place_n > 1),
            'qa_review_id_repeated': str(bool(r['review_id'].strip() and id_ct[r['review_id'].strip()] > 1)),
            'qa_place_review_key_repeated': str(bool(r['place_id'].strip() and r['review_id'].strip() and key_ct[(r['place_id'].strip(), r['review_id'].strip())] > 1)),
            'qa_status': 'needs_manual_review' if flags else 'candidate_keep',
            'qa_flags': ';'.join(sorted(set(flags))),
            'qa_manual_decision': '', 'qa_manual_note': '',
        })
        s = stores[r['place_id'].strip()]
        s['name'] = s['name'] or r.get('business_name', '').strip()
        s['review_count'] += 1
        s['needs_manual_review'] += bool(flags)
        s['short_text_5_words'] += bool(trimmed and words <= 5)
        s['duplicate_text'] += bool(count > 1)
        s['total_chars'] += chars
        s['ratings'][rating] += 1

    duplicates = []
    for txt, c in text_ct.items():
        if c <= 1:
            continue
        duplicates.append({
            'duplicate_group_id': sha_id(txt),
            'review_count': c,
            'distinct_place_count': len(txt_places[txt]),
            'same_text_excess_rows': c - 1,
            'normalized_length_chars': len(txt),
            'same_text_across_stores': str(len(txt_places[txt]) > 1),
            # No raw comment included: inspect source via QA group ID if needed.
        })
    duplicates.sort(key=lambda r: (-r['review_count'], -r['distinct_place_count'], r['duplicate_group_id']))
    duplicate_cols = ['duplicate_group_id', 'review_count', 'distinct_place_count', 'same_text_excess_rows', 'normalized_length_chars', 'same_text_across_stores']

    store_rows = []
    for pid, s in stores.items():
        store_rows.append({
            'place_id': pid, 'business_name': s['name'],
            'review_count': s['review_count'],
            'needs_manual_review': s['needs_manual_review'],
            'candidate_keep': s['review_count'] - s['needs_manual_review'],
            'short_text_5_words': s['short_text_5_words'],
            'duplicate_text_rows': s['duplicate_text'],
            'average_comment_chars': round(s['total_chars'] / s['review_count'], 2),
            **{f'rating_{k}': s['ratings'][k] for k in ('1', '2', '3', '4', '5')},
        })
    store_rows.sort(key=lambda s: (-s['review_count'], s['place_id']))
    store_cols = ['place_id', 'business_name', 'review_count', 'needs_manual_review', 'candidate_keep', 'short_text_5_words', 'duplicate_text_rows', 'average_comment_chars', 'rating_1', 'rating_2', 'rating_3', 'rating_4', 'rating_5']
    flagged = [r for r in rows if r['qa_status'] == 'needs_manual_review']
    sample = choose_manual_sample(rows, min(sample_size, n), seed)
    sized = sorted(char_sizes)
    median_chars = sized[len(sized)//2] if len(sized) % 2 else round((sized[len(sized)//2 - 1] + sized[len(sized)//2]) / 2, 1) if sized else 0
    metrics = {
        'tool_version': TOOL_VERSION,
        'input_file': str(input_path),
        'rows': n,
        'columns': src_columns,
        'identifiers': {
            'distinct_review_id': len(id_ct), 'missing_review_id': sum(not r['review_id'].strip() for r in rows),
            'distinct_place_id': len({r['place_id'].strip() for r in rows if r['place_id'].strip()}),
            'distinct_place_review_key': len(key_ct),
        },
        'text': {
            'nonempty': nonempty, 'empty': n - nonempty, 'median_chars': median_chars,
            'max_chars': max_len, 'short_1_to_5_words': short_words,
            'short_up_to_20_chars': short_chars,
        },
        'duplicates': {
            'duplicate_review_id_excess': sum(max(c-1, 0) for c in id_ct.values()),
            'duplicate_place_review_key_excess': sum(max(c-1, 0) for c in key_ct.values()),
            'duplicate_text_groups': len(duplicates),
            'duplicate_text_excess': sum(c-1 for c in text_ct.values() if c>1),
            'cross_store_text_groups': sum(len(txt_places[t])>1 for t,c in text_ct.items() if c>1),
            'cross_store_text_rows': sum(c for t,c in text_ct.items() if c>1 and len(txt_places[t])>1),
        },
        'dates': {
            'missing_or_invalid_date_window': dt_invalid, 'date_inverted': dt_reverse,
            'outside_365_day_window': dt_outside, 'exact_review_date_present': exact_date,
        },
        'review_queue': {'needs_manual_review': len(flagged), 'candidate_keep': n - len(flagged), 'manual_sample_size': len(sample)},
        'quality_flags': dict(sorted(flag_ct.items())),
        'distributions': {k: dict(sorted(v.items())) for k,v in dist.items()},
        'top_10_stores': store_rows[:10],
        'method': {
            'duplicate_text_normalization': 'Unicode NFC + casefold + collapse whitespace + strip',
            'duplicate_policy': 'mark only, do not remove; long repeats flagged for inspection',
            'time_policy': 'date_min/date_max versus each row collected_at - 365 days',
            'text_policy': 'raw comment never modified',
            'manual_review_policy': 'flags are heuristics, not ground truth; candidates are not certified clean',
            'sample_policy': f'stratified roughly by QA status (60/40) and rating (round-robin), fixed seed {seed}; not a representative prevalence sample',
            'gold_label_policy': 'no sentiment labels are generated',
        },
        'output_files': list(BASE_OUTPUTS),
    }

    write_csv(output_dir/BASE_OUTPUTS[0], out_cols, rows)
    write_csv(output_dir/BASE_OUTPUTS[1], out_cols, flagged)
    write_csv(output_dir/BASE_OUTPUTS[2], duplicate_cols, duplicates)
    write_csv(output_dir/BASE_OUTPUTS[3], store_cols, store_rows)
    write_csv(output_dir/BASE_OUTPUTS[4], out_cols, sample)
    with (output_dir/BASE_OUTPUTS[5]).open('w', encoding='utf-8') as f:
        json.dump(metrics, f, indent=2, ensure_ascii=False)
        f.write('\n')
    (output_dir/BASE_OUTPUTS[6]).write_text(format_md(metrics), encoding='utf-8')

    print('=' * 70)
    print('DATA QUALITY AUDIT — HIGHLANDS COFFEE')
    print('Nguon:', input_path)
    print('Tong review:            {:,}'.format(n))
    print('Can kiem tra thu cong:  {:,}'.format(len(flagged)))
    print('Ung vien giu lai:       {:,}'.format(n-len(flagged)))
    print('Trung van ban du dong:  {:,}'.format(metrics['duplicates']['duplicate_text_excess']))
    print('Mau kiem tra:           {:,}'.format(len(sample)))
    print('Thu muc bao cao:        ', output_dir)
    print('File nguon KHONG thay doi. KHONG review nao bi xoa hoac gan nhan cam xuc.')
    print('=' * 70)
    return metrics


def main():
    parser = argparse.ArgumentParser(description='Highlands Coffee: kiem dinh chat luong du lieu, khong sua CSV goc.')
    parser.add_argument('--input', help='Duong dan file CSV da loc 365 ngay. Neu bo trong se tu tim trong F:\\XuLy.')
    parser.add_argument('--output-dir', help='Thu muc chua cac bao cao, mac dinh: 01_quality_audit nam canh script.')
    parser.add_argument('--encoding', default='utf-8-sig', help='Encoding CSV dau vao (mac dinh utf-8-sig).')
    parser.add_argument('--sample-size', default=150, type=int, help='So review lay de kiem tra thu cong (mac dinh 150).')
    parser.add_argument('--seed', default=42, type=int, help='Seed chon mau de tai lap (mac dinh 42).')
    args = parser.parse_args()
    if args.sample_size < 0:
        parser.error('--sample-size phai >= 0')
    try:
        src = find_input(args.input, Path(__file__).resolve().parent)
        dest = Path(args.output_dir).expanduser() if args.output_dir else Path(__file__).resolve().parent/'01_quality_audit'
        run(src, dest, args.encoding, args.sample_size, args.seed)
    except (ValueError, OSError, UnicodeError, csv.Error) as e:
        print('LOI:', e, file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
