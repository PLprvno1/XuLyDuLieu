"""Lọc review Highlands theo metadata thời gian, không thay đổi dữ liệu gốc.

Chạy trên Windows (Python 3.9+):
    py F:\\XuLy\\loc_binh_luan_1_nam.py
    py F:\\XuLy\\loc_binh_luan_1_nam.py --mode exclude-two-years
    py F:\\XuLy\\loc_binh_luan_1_nam.py --mode one-year-label
    py F:\\XuLy\\loc_binh_luan_1_nam.py --include-audit

Các khoảng date_min/date_max là ước lượng từ nhãn ngày, KHÔNG phải ngày review xác thực.
"""

from __future__ import annotations

import argparse
import csv
import json
import unicodedata
from collections import Counter
from datetime import date, timedelta
from pathlib import Path


DEFAULT_DIR = Path(r"F:\XuLy")
FILE_BY_BUCKET = {
    "valid": "tong_hop_valid.csv",
    "audit": "tong_hop_audit.csv",
}

MODES = {
    "recent": "Toan bo khoang ngay nam trong 365 ngay truoc khi crawl",
    "exclude-two-years": "Giu cac khoang co the nam trong 365 ngay, gom nhan mot nam truoc mo ho",
    "one-year-label": "CHi giu nhan date_label = 'mot nam truoc' (khong phai 365 ngay)",
}


def parse_day(value: str) -> date | None:
    text = (value or "").strip()
    if not text:
        return None
    try:
        # date_min, date_max = YYYY-MM-DD; collected_at = ISO-8601 co timezone
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def normalized_label(label: str) -> str:
    text = unicodedata.normalize("NFC", (label or "")).casefold().strip()
    return " ".join(text.split())


def select_row(row: dict[str, str], mode: str) -> tuple[bool, str]:
    # Du lieu phan tich cam xuc can co noi dung van ban.
    if not (row.get("comment") or "").strip():
        return False, "empty_comment"

    if mode == "one-year-label":
        label = normalized_label(row.get("date_label", ""))
        return (label in {"một năm trước", "1 năm trước", "1 year ago"}, "not_one_year_label")

    collected = parse_day(row.get("collected_at", ""))
    date_min = parse_day(row.get("date_min", ""))
    date_max = parse_day(row.get("date_max", ""))
    if not collected or not date_min or not date_max:
        return False, "missing_or_invalid_date"
    if not (date_min <= date_max <= collected):
        return False, "invalid_date_range"

    cutoff = collected - timedelta(days=365)
    if mode == "recent":
        return (date_min >= cutoff, "outside_recent_365_days_or_ambiguous")
    if mode == "exclude-two-years":
        return (date_max >= cutoff, "older_than_365_days")
    raise ValueError(f"Unknown mode: {mode}")


def export_one(path: Path, output_path: Path, mode: str) -> dict:
    if not path.is_file():
        raise FileNotFoundError(f"Khong tim thay file nguon: {path}")
    if path.resolve() == output_path.resolve():
        raise ValueError("Khong duoc ghi de file nguon!")

    stats = Counter()
    # newline='' cho CSV dung chuan ca khi noi dung co xuong dong
    with path.open("r", encoding="utf-8-sig", newline="") as src:
        reader = csv.DictReader(src)
        if reader.fieldnames is None:
            raise ValueError(f"File rong: {path}")
        required = {"comment", "date_label", "date_min", "date_max", "collected_at"}
        missing = required - set(reader.fieldnames)
        if missing:
            raise ValueError(f"Thieu cot trong {path.name}: {', '.join(sorted(missing))}")

        output_path.parent.mkdir(parents=True, exist_ok=True)
        with output_path.open("w", encoding="utf-8-sig", newline="") as dst:
            writer = csv.DictWriter(dst, fieldnames=reader.fieldnames, extrasaction="ignore")
            writer.writeheader()
            for row in reader:
                stats["input"] += 1
                selected, why = select_row(row, mode)
                if selected:
                    writer.writerow(row)
                    stats["kept"] += 1
                else:
                    stats["excluded"] += 1
                    stats[why] += 1

    return {
        "source": str(path), "output": str(output_path), "mode": mode,
        "input": stats["input"], "kept": stats["kept"],
        "excluded": stats["excluded"],
        "exclusion_reasons": {k: v for k, v in stats.items()
                              if k not in {"input", "kept", "excluded"}},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Loc review Highlands trong mot nam theo metadata; khong sua file goc.")
    parser.add_argument("--folder", type=Path, default=DEFAULT_DIR,
                        help=r"Thu muc chua hai CSV (mac dinh F:\XuLy)")
    parser.add_argument("--mode", choices=list(MODES), default="recent",
                        help="recent = 365 ngay chac chan; exclude-two-years = gom nhom 'mot nam truoc'; one-year-label = chi nhan 'mot nam truoc'")
    parser.add_argument("--include-audit", action="store_true",
                        help="Loc ca audit NHUNG xuat RA FILE RIENG de ra soat, khong tron vao valid")
    args = parser.parse_args()

    names = {
        "recent": "365_ngay_gan_nhat",
        "exclude-two-years": "bo_nhan_2_nam_tro_len",
        "one-year-label": "chi_nhan_mot_nam_truoc",
    }
    buckets = ["valid", "audit"] if args.include_audit else ["valid"]
    reports = []
    for bucket in buckets:
        src = args.folder / FILE_BY_BUCKET[bucket]
        output = args.folder / "ket_qua_loc" / f"{bucket}_{names[args.mode]}.csv"
        report = export_one(src, output, args.mode)
        reports.append(report)
        print(f"[{bucket.upper()}] Dau vao: {report['input']:,} | Giu: {report['kept']:,} | Loai: {report['excluded']:,}")
        print(f"File moi: {output}")

    report_file = args.folder / "ket_qua_loc" / f"thong_ke_{names[args.mode]}.json"
    with report_file.open("w", encoding="utf-8") as out:
        json.dump(reports, out, ensure_ascii=False, indent=2)
    print(f"Thong ke: {report_file}")
    print("Luu y: Du lieu da loc van CHUA co nhan cam xuc gold-standard.")


if __name__ == "__main__":
    main()
