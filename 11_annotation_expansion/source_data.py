"""Load the verified Tool 02, 03, 08 and finalized Task 10 sources."""

from collections import Counter
import csv
import io
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "10_single_annotator_qa"))
from protocol import OUTCOMES, checked_bytes, index_rows, read_object, storage
from qa_rules import normalize


IDENTITY = ("qa_row_number", "place_id", "review_id")
GROUP_FIELDS = ("annotation_id", *IDENTITY, "duplicate_group_id", "group_size", "duplicate_evidence",
                "qa_duplicate_group_id", "text_sha256")
GOLD_REVIEW_ID = "ann_5c347ff1d811ee7229a11791"
GOLD_CSV = "gold_pilot_v1.csv"
GOLD_MANIFEST = "gold_pilot_v1_manifest.json"


def read_rows(data, fields):
    reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
    header = reader.fieldnames or []
    if len(set(header)) != len(header) or not set(fields).issubset(header):
        raise ValueError("CSV thiếu trường nguồn hoặc trùng tiêu đề cột.")
    rows = []
    for row in reader:
        if None in row or None in row.values():
            raise ValueError("CSV có dòng thiếu hoặc thừa cột.")
        rows.append({key: row[key] for key in fields})
    return rows


def index_source(rows, name):
    keyed = {row["qa_row_number"]: row for row in rows}
    if len(keyed) != len(rows) or any(not key.isdecimal() for key in keyed):
        raise ValueError(f"{name} chứa khóa qa_row_number sai hoặc bị trùng.")
    return keyed


def latest_gold(project):
    task10 = project / "10_single_annotator_qa"
    candidates = []
    for path in (task10 / "gold_pilot_v1_revisions").glob(f"*-finalized-*/{GOLD_MANIFEST}"):
        revision = re.fullmatch(r"(\d+)-finalized-[a-f0-9]+", path.parent.name)
        if revision:
            candidates.append((int(revision[1]), path))
    if not candidates:
        return task10 / "gold_pilot_v1" / GOLD_MANIFEST
    revision = max(number for number, _ in candidates)
    latest = [path for number, path in candidates if number == revision]
    if len(latest) != 1:
        raise ValueError("Có nhiều Gold Pilot finalized cùng số revision mới nhất.")
    return latest[0]


def variant_keys(row):
    return {key for field in storage.TEXT if (key := normalize(row[field]))}


def source_id(row):
    identity = ["review", row["review_id"]] if row["review_id"] else [
        "source_row", row["place_id"], row["qa_row_number"]]
    return "ann_" + storage.sha(json.dumps(identity, ensure_ascii=False).encode("utf-8"))[:24]


def load(project):
    checksums = {}

    def snapshot(path, expected=None):
        data = path.read_bytes() if expected is None else checked_bytes(path, expected)
        checksums[path.relative_to(project).as_posix()] = storage.sha(data)
        return data

    tool8 = project / "08_annotation"
    sampling = read_object(snapshot(tool8 / "sampling_manifest.json"))
    if sampling["guideline_version"] != storage.GUIDELINE:
        raise ValueError("Manifest Tool 08 có guideline khác v1.1.")

    def tool8_file(name):
        return snapshot(tool8 / name, sampling["outputs"][name]["sha256"])

    guide = tool8_file(storage.GUIDE_FILE)
    basic_fields = (*IDENTITY, "qa_duplicate_group_id", "business_name", *storage.TEXT[:2], "clean_text_sha256")
    basic = index_source(read_rows(snapshot(project / "02_cleaning" / "clean_basic.csv",
                                            sampling["inputs"]["basic"]["sha256"]), basic_fields), "Tool 02")
    tee_fields = (*basic_fields, storage.TEXT[2], "teencode_changed", "teencode_unresolved_tokens", "teencode_text_sha256")
    tee = index_source(read_rows(snapshot(project / "03_teencode" / "clean_teencode.csv",
                                          sampling["inputs"]["tee"]["sha256"]), tee_fields), "Tool 03")
    groups = index_source(read_rows(tool8_file("duplicate_groups.csv"), GROUP_FIELDS), "Nhóm Tool 08")
    audit = index_source(read_rows(tool8_file("sampling_audit.csv"),
                                   (*GROUP_FIELDS, "eligible", "in_prior_ai_pilot")), "Audit Tool 08")
    if not basic.keys() == tee.keys() == groups.keys() == audit.keys() or len(tee) != sampling["input_rows"]:
        raise ValueError("Các nguồn không có cùng tập qa_row_number hoặc sai số dòng.")
    group_counts = Counter(row["duplicate_group_id"] for row in groups.values())
    group_anchors = {}
    for key, row in tee.items():
        group = groups[key]
        meta = audit[key]
        gid = group["duplicate_group_id"]
        ident = group["annotation_id"]
        group_anchors[gid] = min(group_anchors.get(gid, ident), ident)
        if (any(row[field] != basic[key][field] for field in basic_fields)
                or any(group[field] != row[field] for field in (*IDENTITY, "qa_duplicate_group_id"))
                or any(group[field] != meta[field] for field in GROUP_FIELDS)
                or row["teencode_changed"] not in {"True", "False"}
                or any(meta[field] not in {"True", "False"} for field in ("eligible", "in_prior_ai_pilot"))
                or group["group_size"] != str(group_counts[gid]) or ident != source_id(row)
                or any(storage.sha(row[text].encode("utf-8")) != digest for text, digest in zip(
                    storage.TEXT, (group["text_sha256"], row["clean_text_sha256"], row["teencode_text_sha256"])))):
            raise ValueError(f"Nguồn văn bản, khóa ID hoặc metadata trùng không khớp tại qa_row_number {key}.")
        row.update(group, eligible=meta["eligible"], in_prior_ai_pilot=meta["in_prior_ai_pilot"])
    if any(gid != "dup_" + anchor[4:] for gid, anchor in group_anchors.items()):
        raise ValueError("ID nhóm Tool 08 không khớp ID đại diện của thành phần.")

    links = read_rows(tool8_file("near_duplicate_links.csv"), (
        "left_qa_row_number", "right_qa_row_number", "left_variant_sha256", "right_variant_sha256", "overlap", "union"))
    for link in links:
        a, b = (tee[link[f"{side}_qa_row_number"]] for side in ("left", "right"))
        overlap, union = int(link["overlap"]), int(link["union"])
        if (a is b or a["duplicate_group_id"] != b["duplicate_group_id"] or not 0 < overlap <= union
                or overlap * 5 < union * 4
                or any(link[f"{side}_variant_sha256"] not in {storage.sha(v.encode("utf-8")) for v in variant_keys(row)}
                       for side, row in (("left", a), ("right", b)))):
            raise ValueError("Liên kết near-duplicate Tool 08 không khớp nhóm hoặc văn bản.")

    gold_path = latest_gold(project)
    finalized = read_object(snapshot(gold_path))
    if (finalized["status"] != "finalized" or finalized["row_count"] != 200
            or finalized["guideline_version"] != storage.GUIDELINE
            or finalized["exceptions_confirmed"] != finalized["exceptions_required"]):
        raise ValueError("Gold Pilot mới nhất chưa finalized hoặc sai guideline/quy mô.")
    gold_fields = ("annotation_id", *storage.TEXT, "final_status", "final_sentiment_label", "label_source",
                   "final_reason", "annotation_guideline_version", *(f"{field}_sha256" for field in storage.TEXT))
    gold_data = snapshot(gold_path.parent / GOLD_CSV, finalized["output_sha256"][GOLD_CSV])
    gold = index_rows(read_rows(gold_data, gold_fields), 200, "Gold Pilot")
    master_fields = ("annotation_id", *IDENTITY, "duplicate_group_id", *storage.TEXT)
    master = index_rows(read_rows(tool8_file("pilot_annotation_master.csv"), master_fields), 200, "Master Tool 08")
    if gold.keys() != master.keys():
        raise ValueError("Gold Pilot không khớp tập ID master Tool 08.")
    for ident, row in gold.items():
        source = tee[master[ident]["qa_row_number"]]
        status, label = row["final_status"], row["final_sentiment_label"]
        if (source["annotation_id"] != ident or any(source[k] != master[ident][k] for k in master_fields)
                or row["annotation_guideline_version"] != storage.GUIDELINE or status not in storage.STATUSES
                or (label not in storage.LABELS if status == "labeled" else bool(label))
                or any(row[k] != source[k] or row[f"{k}_sha256"] != storage.sha(row[k].encode("utf-8"))
                       for k in storage.TEXT)):
            raise ValueError(f"Gold Pilot sai dữ liệu hoặc lịch sử nguồn tại {ident}.")
    distribution = dict.fromkeys(OUTCOMES, 0) | dict(Counter(
        row["final_sentiment_label"] or row["final_status"] for row in gold.values()))
    if (distribution != finalized["by_outcome"] or sum(distribution[label] for label in storage.LABELS) != 199
            or distribution["uncertain"] != 1):
        raise ValueError("Phân bố Gold Pilot không khớp biên bản finalized hoặc số mẫu đã xác nhận.")
    return tee, gold, master, guide, checksums, distribution, len(links), gold_path.relative_to(project).as_posix()
