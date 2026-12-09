"""Audit the preprocessing lineage and prepare a blind, two-reader pilot."""

import argparse
from collections import Counter, defaultdict
import csv
from datetime import UTC, date, datetime
from fractions import Fraction
import hashlib
import itertools
import json
import logging
from pathlib import Path
import platform
import re
import sys
from tempfile import TemporaryDirectory
import time
import unicodedata


VERSION = "1.0.0"
GUIDELINE = "1.0"
TEXT = ("raw_comment", "clean_comment_basic", "clean_comment_teencode")
KEY = ("qa_row_number", "place_id", "review_id")
IDENTITY_TEXT = (*KEY, *TEXT)
BASE = (*KEY, *TEXT[:2], "business_name", "rating", "language",
        "sentiment_weak_label", "review_date", "date_label", "date_min",
        "date_max", "review_date_status", "qa_duplicate_group_id", "qa_dup_text",
        "qa_cross_store_same_text", "qa_status", "qa_flags", "preprocessing_flags",
        "clean_text_sha256", "possibly_truncated")
TEE = (*BASE, TEXT[2], "teencode_changed", "teencode_change_count",
       "teencode_text_sha256", "teencode_unresolved_tokens")
AI = (*IDENTITY_TEXT, "ai_input", "ai_suggestion", "ai_changed", "ai_status",
      "review_decision", "review_meaning_preserved", "review_polarity_preserved")
REVIEW_FIELDS = ("annotation_status", "sentiment_label", "annotation_confidence",
                 "mixed_sentiment", "uncertainty_reason", "annotation_note")
BLIND = ("annotation_id", *TEXT, *REVIEW_FIELDS, "annotator_id",
         "annotation_guideline_version")
GROUP = ("annotation_id", *KEY, "duplicate_group_id", "group_size",
         "duplicate_evidence", "qa_duplicate_group_id", "text_sha256")
AUDIT = (*GROUP, "sample_group", "sample_seed", "rating", "length_words",
         "length_band", "challenge_proxy", "eligible", "selected")
MASTER = (*AUDIT, "business_name", *TEXT, "basic_sha256", "teencode_sha256",
          "language", "review_date", "date_label", "date_min", "date_max",
          "review_date_status", *REVIEW_FIELDS, "annotator_id",
          "annotation_guideline_version")
PATHS = {
    "qa": "01_quality_audit/01_toan_bo_co_qa.csv",
    "basic": "02_cleaning/clean_basic.csv",
    "pending": "02_cleaning/needs_review.csv",
    "report02": "02_cleaning/cleaning_report.json",
    "tee": "03_teencode/clean_teencode.csv",
    "edits": "03_teencode/teencode_change_log.csv",
    "dictionary": "03_teencode/teencode_approvals.csv",
    "context": "03_teencode/context_approvals.csv",
    "report03": "03_teencode/teencode_report.json",
    "ai04": "04_ai_pilot/ai_pilot_review.csv",
    "report04": "04_ai_pilot/ai_pilot_report.json",
    "ai05": "05_ai_audit/ai_audit_review.csv",
    "report05": "05_ai_audit/ai_audit_report.json",
    "ai06": "06_human_review/ai_human_review.csv",
    "report06": "06_human_review/human_review_report.json",
    "report07": "07_ai_evaluation/ai_correction_eval_report.json",
    "markdown07": "07_ai_evaluation/ai_correction_eval_report.md",
}
THRESHOLD = Fraction(4, 5)
MIN_CHARS = 20


def digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def file_hash(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def read_csv(path, required=()):
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle, strict=True)
        columns = reader.fieldnames or []
        missing = sorted(set(required) - set(columns))
        if missing or not columns or len(set(columns)) != len(columns):
            raise ValueError(f"{path}: tiêu đề CSV không hợp lệ, thiếu cột {missing}")
        rows = []
        for row in reader:
            if None in row or None in row.values():
                raise ValueError(f"{path}: sai số cột tại dòng vật lý {reader.line_num}")
            rows.append(row)
    return columns, rows


def write_csv(path, fields, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True)
                    + "\n", encoding="utf-8")


def check(report, name, actual, expected):
    report["checks"][name] = {
        "actual": actual, "expected": expected, "pass": actual == expected
    }
    if actual != expected:
        report["errors"].append(name)


def flag(value):
    lowered = value.strip().lower()
    if lowered not in {"true", "1", "yes", "false", "0", "no"}:
        raise ValueError(f"Cờ Boolean không hợp lệ {value!r}")
    return lowered in {"true", "1", "yes"}


def key_index(rows):
    index = {r["qa_row_number"]: r for r in rows}
    if "" in index or len(index) != len(rows):
        raise ValueError("qa_row_number rỗng hoặc trùng")
    return index


def compare_rows(parent, child, fields):
    index = key_index(parent)
    key_index(child)
    return sum(r["qa_row_number"] not in index or any(
        r[k] != index[r["qa_row_number"]][k] for k in fields
    ) for r in child)


def replay_edits(row, edits):
    base = row[TEXT[1]]
    cursor = 0
    pieces = []
    for edit in sorted(edits, key=lambda e: int(e["start"])):
        start, end = int(edit["start"]), int(edit["end"])
        if (not cursor <= start < end <= len(base)
                or base[start:end] != edit["original_token"]
                or any(row[k] != edit[k] for k in KEY)
                or edit["text_sha256"] != digest(base)):
            raise ValueError("Nhật ký Teencode lệch nguồn hoặc vị trí")
        pieces.extend((base[cursor:start], edit["replacement"]))
        cursor = end
    return "".join([*pieces, base[cursor:]])


def preflight(paths, report):
    inputs = report["inputs"]
    for name, path in paths.items():
        inputs[name] = {"path": str(path)}
        if not path.is_file():
            report["errors"].append(f"Thiếu {path}")
            continue
        inputs[name]["sha256"] = file_hash(path)
    if report["errors"]:
        return []

    def load(name, required=()):
        columns, rows = read_csv(paths[name], required)
        inputs[name].update(rows=len(rows), columns=columns)
        return columns, rows

    docs = {}
    for name, path in paths.items():
        if path.suffix == ".json":
            docs[name] = json.loads(path.read_text(encoding="utf-8-sig"))
            inputs[name]["reported_version"] = docs[name].get(
                "tool_version", docs[name].get("version"))
            inputs[name]["reported_time"] = next(
                (value for key, value in docs[name].items()
                 if key in {"generated_utc", "generated_at_local", "created_at_utc",
                            "updated_utc", "generated_at_utc"}), None)

    _, qa = load("qa", KEY)
    base_columns, basic = load("basic", BASE)
    _, pending = load("pending", KEY)
    tee_columns, rows = load("tee", TEE)
    _, edits = load("edits", (*KEY, "start", "end", "original_token",
                            "replacement", "approval_type", "text_sha256"))
    load("dictionary")
    load("context")
    _, ai04 = load("ai04", AI)
    _, ai05 = load("ai05", AI)
    _, ai06 = load("ai06", AI)
    d2, d3, d4, d5, d6, d7 = (docs[f"report0{i}"] for i in range(2, 8))
    observations = {
        "02_input_sha256": (inputs["qa"]["sha256"], d2["input_sha256"]),
        "02_input_rows": (len(qa), d2["input_rows"]),
        "02_basic_rows": (len(basic), d2["clean_basic_rows"]),
        "02_pending_rows": (len(pending), d2["needs_review"]),
        "02_pending_in_tee": (len(key_index(pending).keys() & key_index(rows).keys()), 0),
        "03_basic_sha256": (inputs["basic"]["sha256"], d3["input_sha256"]),
        "03_dictionary_sha256": (inputs["dictionary"]["sha256"], d3["dictionary_sha256"]),
        "03_context_sha256": (inputs["context"]["sha256"], d3["context_approval_sha256"]),
        "03_input_rows": (len(basic), d3["input_rows"]),
        "03_output_rows": (len(rows), d3["output_rows"]),
        "03_retained_columns": (sorted(set(base_columns) - set(tee_columns)), []),
        "04_tee_sha256": (inputs["tee"]["sha256"], d4["source_sha256"]),
        "04_rows": (len(ai04), d4["sample_size_actual"]),
        "05_ai04_sha256": (inputs["ai04"]["sha256"], d5["source_sha256"]),
        "05_rows": (len(ai05), d5["total_rows"]),
        "06_rows": (len(ai06), d6["total"]),
        "07_ai06_sha256": (inputs["ai06"]["sha256"], d7["input"]["sha256"]),
        "07_rows": (len(ai06), d7["input"]["rows"]),
    }
    for name, (actual, expected) in observations.items():
        check(report, name, actual, expected)
    check(report, "02_source_key_mismatches",
          compare_rows(qa, basic, KEY) + compare_rows(qa, pending, KEY), 0)
    if not observations["03_retained_columns"][0]:
        check(report, "03_inherited_rows", compare_rows(basic, rows, base_columns), 0)
    check(report, "03_same_row_keys", set(key_index(basic)) == set(key_index(rows)), True)
    ai_lineage = (*IDENTITY_TEXT, "ai_input", "ai_suggestion", "ai_status", "ai_changed")
    check(report, "04_current_text", compare_rows(rows, ai04, IDENTITY_TEXT), 0)
    check(report, "05_pilot_lineage", compare_rows(ai04, ai05, ai_lineage), 0)
    check(report, "06_pilot_lineage", compare_rows(ai05, ai06, ai_lineage), 0)
    check(report, "06_same_pilot_keys",
          set(key_index(ai04)) == set(key_index(ai05)) == set(key_index(ai06)), True)
    by_row = defaultdict(list)
    for edit in edits:
        by_row[edit["qa_row_number"]].append(edit)
    check(report, "03_log_unknown_rows", len(by_row.keys() - key_index(rows).keys()), 0)
    log_errors, bad_flags, bad_hashes, changed = 0, 0, 0, 0
    for row in rows:
        row_edits = by_row.get(row["qa_row_number"], ())
        differs = row[TEXT[1]] != row[TEXT[2]]
        changed += differs
        bad_flags += differs != flag(row["teencode_changed"])
        bad_hashes += (digest(row[TEXT[1]]) != row["clean_text_sha256"]
                       or digest(row[TEXT[2]]) != row["teencode_text_sha256"])
        try:
            log_errors += (replay_edits(row, row_edits) != row[TEXT[2]]
                           or len(row_edits) != int(row["teencode_change_count"]))
        except ValueError:
            log_errors += 1
    check(report, "03_changed_rows", changed, d3["changed_rows"])
    check(report, "03_change_flag_disagreements", bad_flags, 0)
    check(report, "03_text_hash_disagreements", bad_hashes, 0)
    check(report, "03_log_replay_disagreements", log_errors, 0)
    check(report, "03_replacement_occurrences", len(edits), d3["replacement_occurrences"])
    check(report, "03_replacements_by_approval",
          dict(Counter(e["approval_type"] for e in edits)), d3["applied_by_approval_type"])
    tee_index = key_index(rows)
    check(report, "04_pilot_teencode_changed",
          sum(flag(tee_index[r["qa_row_number"]]["teencode_changed"])
              for r in ai04 if r["qa_row_number"] in tee_index), d4["teencode_changed_in_sample"])
    ai_changed = [r for r in ai06 if r["ai_status"] == "ok" and flag(r["ai_changed"])]
    check(report, "07_ai_change_flag_disagreements", sum(
        flag(r["ai_changed"]) != (r["ai_status"] == "ok" and r["ai_input"] != r["ai_suggestion"])
        for r in ai06), 0)
    decisions = Counter(r["review_decision"].strip().lower() or "unreviewed" for r in ai_changed)
    for name, document, field in (("04", d4, "ai_changed"), ("05", d5, "ai_changed"),
                                  ("06", d6, "ai_changed"), ("07", d7, "changed_rows")):
        check(report, f"{name}_ai_changed", len(ai_changed), document[field])
    check(report, "06_decisions", dict(decisions), d6["decisions_changed"])
    check(report, "07_decisions", {**dict.fromkeys(d7["decisions_on_changed"], 0), **decisions},
          d7["decisions_on_changed"])
    check(report, "07_statuses", dict(Counter(r["ai_status"] for r in ai06)),
          d7["status_counts_all_rows"])
    for csv_field, json_field in (("review_meaning_preserved", "meaning_preservation_assessments_on_changed"),
                                  ("review_polarity_preserved", "polarity_preservation_assessments_on_changed")):
        check(report, f"07_{csv_field}", dict(Counter(r[csv_field] for r in ai_changed)),
              d7[json_field])
    markdown = paths["markdown07"].read_text(encoding="utf-8-sig")
    check(report, "07_markdown_sha256", inputs["ai06"]["sha256"] in markdown, True)
    report["versions"] = {
        "basic": "Tool 03 xác nhận SHA256 bản Basic và đối chiếu toàn bộ cột kế thừa",
        "teencode": "Tool 04 xác nhận SHA256 bản Teencode, Tool 08 phát lại toàn bộ nhật ký Tool 03",
        "ai": "Kiểm tra chuỗi Tool 04–07. Nội dung và quyết định AI chỉ dùng để đối chiếu."
    }
    prior_pilot_ids = key_index(ai06)
    for row in rows:
        row["in_prior_ai_pilot"] = row["qa_row_number"] in prior_pilot_ids
    return rows


def normalize(text):
    return " ".join(unicodedata.normalize("NFC", text.casefold()).split())


def annotation_id(row):
    identity = ["review", row["review_id"]] if row["review_id"] else [
        "source_row", row["place_id"], row["qa_row_number"]]
    return "ann_" + digest(json.dumps(identity, ensure_ascii=False))[:24]


def length_band(words):
    if words <= 5:
        return "01_1-5" if words else "00_0"
    if words <= 20:
        return "02_6-20"
    if words <= 60:
        return "03_21-60"
    return "04_61+"


def date_state(row):
    try:
        if row["review_date"]:
            date.fromisoformat(row["review_date"])
            return "exact_with_date"
        low, high = (date.fromisoformat(row[k]) for k in ("date_min", "date_max"))
        if low > high:
            return "invalid_reversed_interval"
        return "bounded_interval" if low < high else "one_day_bound_without_exact_date"
    except ValueError:
        return "missing_or_invalid_date"


def text_state(text):
    if not text.strip() or all(c.isspace() or unicodedata.category(c).startswith("C") for c in text):
        return "empty_or_invisible"
    if not any(c.isalnum() or unicodedata.category(c).startswith("S") for c in text):
        return "punctuation_or_marks_only"
    if not any(c.isalnum() for c in text):
        return "symbols_or_emoji_only"
    return "has_letters_or_numbers"


def describe(rows):
    hist = {}
    for field in TEXT:
        length = sorted(len(r[field]) for r in rows)
        words = [len(r[field].split()) for r in rows]
        hist[field] = {
            "characters_min_p25_median_p75_p95_max": [
                length[(len(length) - 1) * p // 100] for p in (0, 25, 50, 75, 95, 100)],
            "word_bands": dict(Counter(length_band(n) for n in words)),
            "text_state": dict(Counter(text_state(r[field]) for r in rows)),
        }
    places = defaultdict(Counter)
    for r in rows:
        places[r["place_id"]][r["business_name"]] += 1
    categories = ("rating", "language", "review_date_status", "qa_status",
                  "qa_dup_text", "qa_cross_store_same_text", "possibly_truncated")
    summary = {field: dict(Counter(r[field] or "(trống)" for r in rows)) for field in categories}
    summary.update(text=hist, place_ids=len(places) - ("" in places),
                   business_names=len({r["business_name"] for r in rows if r["business_name"]}),
                   place_counts=dict(places), date_precision=dict(Counter(map(date_state, rows))),
                   qa_flag_counts=dict(Counter(f for r in rows for f in r["qa_flags"].split(";") if f)),
                   preprocessing_flag_counts=dict(Counter(
                       f for r in rows for f in r["preprocessing_flags"].split(";") if f)),
                   rows_with_unresolved_teencode=sum(bool(r["teencode_unresolved_tokens"]) for r in rows),
                   rows_with_missing_review_id=sum(not r["review_id"] for r in rows),
                   rows_with_missing_place_id=sum(not r["place_id"] for r in rows))
    return summary


def near_links(texts):
    """Yield every pair meeting the Jaccard threshold in the eligible variant frame."""
    grams = {s: {s[i:i+4] for i in range(len(s) - 3)}
             for s in texts if len(s) >= MIN_CHARS and any(c.isalnum() for c in s)}
    frequencies = Counter(itertools.chain.from_iterable(grams.values()))
    postings = defaultdict(list)
    numerator, denominator = THRESHOLD.numerator, THRESHOLD.denominator
    for value in sorted(grams, key=lambda s: (len(grams[s]), s)):
        own = grams[value]
        min_size = (numerator * len(own) + denominator - 1) // denominator
        # An eligible pair shares at least one gram in these globally ordered prefixes.
        prefix = sorted(own, key=lambda g: (frequencies[g], g))[:len(own) - min_size + 1]
        candidates = set(itertools.chain.from_iterable(postings[g] for g in prefix))
        for previous in sorted(candidates):
            other = grams[previous]
            if len(other) < min_size:
                continue
            overlap = len(own & other)
            union = len(own) + len(other) - overlap
            if overlap * denominator >= union * numerator:
                yield previous, value, overlap, union
        for gram in prefix:
            postings[gram].append(value)


def group_rows(rows):
    parent = list(range(len(rows)))
    reasons = [set() for _ in rows]

    def root(index):
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    def join(a, b, reason):
        reasons[a].add(reason)
        reasons[b].add(reason)
        parent[root(b)] = root(a)

    variants = defaultdict(list)
    counts = {}
    for field in ("review_id", "qa_duplicate_group_id", *TEXT):
        buckets = defaultdict(list)
        for i, row in enumerate(rows):
            value = normalize(row[field]) if field in TEXT else row[field]
            if value:
                buckets[value].append(i)
                if field in TEXT:
                    variants[value].append(i)
        groups = [items for items in buckets.values() if len(items) > 1]
        counts[field] = {
            "groups": len(groups), "rows": sum(map(len, groups)),
            "cross_place_groups": sum(len({rows[i]["place_id"] for i in items}) > 1 for items in groups),
        }
        if field not in TEXT:
            for items in groups:
                for other in items[1:]:
                    join(items[0], other, field)

    literal = Counter(row[TEXT[0]] for row in rows if row[TEXT[0]].strip())
    counts["literal_raw"] = {"groups": sum(n > 1 for n in literal.values()),
                             "rows": sum(n for n in literal.values() if n > 1)}
    exact_groups = []
    for value, items in variants.items():
        unique = variants[value] = sorted(set(items))
        if len(unique) > 1:
            exact_groups.append(unique)
            for other in unique[1:]:
                join(unique[0], other, "exact_normalized_text")
    counts["exact_across_variants"] = {
        "normalized_keys": len(exact_groups),
        "distinct_rows": len(set(itertools.chain.from_iterable(exact_groups))),
    }

    links = []
    near_members = set()
    for left, right, overlap, union in near_links(variants):
        a, b = variants[left], variants[right]
        members = set(a) | set(b)
        if len(members) == 1:
            continue
        first, second = a[0], b[0]
        if first == second:
            if len(b) > 1:
                second = next(i for i in b if i != first)
            else:
                first = next(i for i in a if i != second)
        join(first, second, "near_text")
        for i in members:
            reasons[i].add("near_text")
        near_members.update(members)
        links.append({"left_variant_sha256": digest(left), "right_variant_sha256": digest(right),
                      "left_qa_row_number": rows[first]["qa_row_number"],
                      "right_qa_row_number": rows[second]["qa_row_number"],
                      "overlap": overlap, "union": union, "jaccard": f"{overlap / union:.6f}"})

    components = defaultdict(list)
    identities = {}
    for i, row in enumerate(rows):
        row["annotation_id"] = annotation_id(row)
        identity = row["review_id"] or (row["place_id"], row["qa_row_number"])
        if identities.setdefault(row["annotation_id"], identity) != identity:
            raise ValueError("Xung đột annotation_id giữa các review khác nhau")
        row["text_sha256"] = digest(row[TEXT[0]])
        components[root(i)].append(i)
    for items in components.values():
        members = [rows[i] for i in items]
        anchor = min(row["annotation_id"] for row in members)
        group_id = "dup_" + anchor.removeprefix("ann_")
        for i in items:
            rows[i].update(duplicate_group_id=group_id, group_size=len(items),
                           duplicate_evidence=";".join(sorted(reasons[i])))
    counts.update(
        components_total=len(components),
        non_singleton_components=sum(len(v) > 1 for v in components.values()),
        rows_in_non_singleton_components=sum(len(v) for v in components.values() if len(v) > 1),
        max_component_size=max(map(len, components.values())),
        near_matching_variant_pairs=len(links), near_evidence_distinct_rows=len(near_members),
    )
    return counts, links


def order_key(seed, stream, value):
    return digest(f"{seed}|{stream}|{value}")


def sample(rows, seed, quotas=(140, 30, 30)):
    candidates = defaultdict(list)
    for row in rows:
        state = text_state(row[TEXT[0]])
        words = len(row[TEXT[0]].split())
        proxy = []
        if state in {"symbols_or_emoji_only", "punctuation_or_marks_only"}:
            proxy.append(state)
        if words <= 2:
            proxy.append("at_most_two_whitespace_tokens")
        if flag(row["teencode_changed"]):
            proxy.append("teencode_changed")
        if row["teencode_unresolved_tokens"] or row["preprocessing_flags"] or row["qa_flags"]:
            proxy.append("upstream_review_signal")
        row.update(sample_group="", sample_seed=seed, length_words=words,
                   length_band=length_band(words), challenge_proxy=";".join(proxy),
                   eligible=state != "empty_or_invisible", selected=False)
        if row["eligible"]:
            candidates[row["duplicate_group_id"]].append(row)
    if len(candidates) < sum(quotas):
        raise ValueError(f"Thiếu nhóm đủ điều kiện: {len(candidates)} < {sum(quotas)}")

    selected = []
    used = set()
    place_load = Counter()

    def select(row, group):
        used.add(row["duplicate_group_id"])
        place_load[row["place_id"]] += 1
        row.update(sample_group=group, selected=True)
        selected.append(row)

    group_order = sorted(candidates, key=lambda group: order_key(seed, "group", group))
    for group in group_order[:quotas[0]]:
        row = min(candidates[group], key=lambda r: order_key(seed, "member", r["qa_row_number"]))
        select(row, "representative_groups")

    frame_strata = {}
    for label, quota in zip(("enriched_challenge", "enriched_coverage"), quotas[1:]):
        strata = defaultdict(list)
        for group, members in candidates.items():
            if group in used:
                continue
            for row in members:
                if label == "enriched_coverage" or row["challenge_proxy"]:
                    key = (row["rating"], row["length_band"])
                    ticket = order_key(seed, label, row["qa_row_number"])
                    strata[key].append((ticket, row))
        frame_strata[label] = {
            "|".join(key): {"rows": len(choices),
                           "groups": len({r["duplicate_group_id"] for _, r in choices})}
            for key, choices in strata.items()
        }
        keys = sorted(strata, key=lambda k: order_key(seed, label, "|".join(k)))
        filled = 0
        while filled < quota:
            before = filled
            for key in keys:
                available = [(place_load[r["place_id"]], ticket, r)
                             for ticket, r in strata[key] if r["duplicate_group_id"] not in used]
                if available:
                    select(min(available, key=lambda item: item[:2])[2], label)
                    filled += 1
                    if filled == quota:
                        break
            if before == filled:
                raise ValueError(f"Mẫu {label} chỉ có {filled}/{quota} nhóm đủ điều kiện")
    selected.sort(key=lambda r: order_key(seed, "display", r["annotation_id"]))
    return selected, {
        "eligible_rows": sum(map(len, candidates.values())),
        "eligible_groups": len(candidates),
        "strata_before_each_enriched_draw": frame_strata,
        "counts": dict(Counter(r["sample_group"] for r in selected)),
        "rating": dict(Counter(r["rating"] for r in selected)),
        "length_bands": dict(Counter(r["length_band"] for r in selected)),
        "place_ids": len({r["place_id"] for r in selected if r["place_id"]}),
        "challenge_proxy_rows": sum(bool(r["challenge_proxy"]) for r in selected),
        "overlap_with_prior_ai_pilot": sum(r.get("in_prior_ai_pilot", False) for r in selected),
        "by_sample_group": {
            name: {
                "rating": dict(Counter(r["rating"] for r in selected if r["sample_group"] == name)),
                "length_bands": dict(Counter(r["length_band"] for r in selected
                                             if r["sample_group"] == name)),
            } for name in sorted({r["sample_group"] for r in selected})
        },
    }


def prepare_outputs(stage, rows, links, selected):
    files = {
        "duplicate_groups.csv": (GROUP, rows),
        "near_duplicate_links.csv": (("left_variant_sha256", "right_variant_sha256",
                                      "left_qa_row_number", "right_qa_row_number", "overlap",
                                      "union", "jaccard"), links),
        "sampling_audit.csv": (AUDIT, rows),
    }
    master = [dict(row, annotation_guideline_version=GUIDELINE) for row in selected]
    files["pilot_annotation_master.csv"] = (MASTER, master)
    for annotator in ("A", "B"):
        blind = [dict(row, annotator_id=annotator) for row in master]
        files[f"pilot_annotator_{annotator}.csv"] = (BLIND, blind)
    for name, (fields, content) in files.items():
        write_csv(stage / name, fields, content)
    expected_ids = [r["annotation_id"] for r in selected]
    if (len(selected) != 200 or len(set(expected_ids)) != 200
            or len({r["duplicate_group_id"] for r in selected}) != 200
            or len({(r["review_id"] or r["annotation_id"]) for r in selected}) != 200):
        raise ValueError("Pilot không đủ 200 ID, review và nhóm riêng biệt")
    outputs = {}
    for name, (fields, original) in files.items():
        columns, saved = read_csv(stage / name)
        expected = [{key: str(row.get(key, "")) for key in fields} for row in original]
        if list(fields) != columns or saved != expected:
            raise ValueError(f"{name}: dữ liệu đọc lại khác dữ liệu cần xuất")
        if name.startswith("pilot_annotator_"):
            if [r["annotation_id"] for r in saved] != expected_ids or any(
                    r[k] for r in saved for k in REVIEW_FIELDS):
                raise ValueError(f"{name}: sai ID hoặc có trường gán nhãn đã điền")
        outputs[name] = {"rows": len(saved), "sha256": file_hash(stage / name)}
    return outputs


def markdown_report(report):
    def fmt(value):
        return json.dumps(value, ensure_ascii=False, sort_keys=True).replace("|", "\\|")

    lines = ["# Tool 08 · Kiểm toán và chuẩn bị gán nhãn", "",
             f"- Trạng thái `{report['status']}`",
             f"- Phiên bản `{VERSION}`, seed `{report['seed']}`, Python `{report['python']}`",
             f"- Thời điểm chạy `{report['generated_at_utc']}` (UTC)",
             f"- Thời gian xử lý {report['elapsed_seconds']} giây",
             "", "## Nguồn và SHA256", "",
             "| Tệp | Dòng dữ liệu | SHA256 |", "|---|---:|---|"]
    for info in report["inputs"].values():
        lines.append(f"| `{info['path']}` | {info.get('rows', '—')} | `{info.get('sha256', '—')}` |")
    lines.extend(["", "## Đối chiếu nguồn", "",
                  "| Phép kiểm | Thực tế | Đối chiếu | Đạt |", "|---|---|---|---|"])
    for name, result in report["checks"].items():
        lines.append(f"| `{name}` | {fmt(result['actual'])} | {fmt(result['expected'])} | "
                     f"{'Có' if result['pass'] else 'Sai'} |")
    if report["errors"]:
        lines.extend(["", "## Sai khác cần xử lý", ""] + [f"- {e}" for e in report["errors"]])
    for title, key in (("Văn bản, rating, địa điểm và thời gian", "data"),
                       ("Nhóm review và nội dung", "duplicates"), ("Mẫu pilot", "sample")):
        if key in report:
            lines.extend(["", f"## {title}", ""])
            for field, value in report[key].items():
                if field not in {"place_counts", "strata_before_each_enriched_draw"}:
                    lines.append(f"- `{field}` · {fmt(value)}")
    lines.extend(["", "Các cột đầy đủ, số dòng theo từng Place ID, phân tầng và thông tin phiên bản "
                  "có trong tệp JSON tương ứng.", "",
                  "Các khoảng ngày chỉ thể hiện giới hạn của ngày đăng. "
                  "Nhóm gần trùng là kết quả so khớp ký tự và cần thẩm tra ý nghĩa nếu sử dụng để chia tập.", ""])
    return "\n".join(lines)


def protected_snapshot(root):
    files = list(root.glob("*.csv")) + list(root.glob("0[1-7]_*.py"))
    for path in root.iterdir():
        if path.is_dir() and (re.match(r"^0[1-7]_", path.name) or path.name == "ket_qua_loc"):
            files.extend(p for p in path.rglob("*") if p.is_file())
    return {str(path.relative_to(root)): file_hash(path) for path in sorted(files)}


def run(root, output, seed, dry_run):
    started = time.perf_counter()
    report = {
        "tool": "08_annotation_prepare", "version": VERSION,
        "generated_at_utc": datetime.now(UTC).isoformat(), "python": platform.python_version(),
        "seed": seed, "dry_run": dry_run, "inputs": {}, "checks": {}, "errors": [],
    }
    paths = {name: root / relative for name, relative in PATHS.items()}
    with TemporaryDirectory(prefix=".tool08-", dir=output) as temp:
        stage = Path(temp)
        outputs = {}
        try:
            before = protected_snapshot(root)
            rows = preflight(paths, report)
            if not rows and not report["errors"]:
                report["errors"].append("Dữ liệu Teencode không có dòng")
            if rows:
                report["data"] = describe(rows)
                check(report, "ratings_outside_1_to_5", sum(
                    r["rating"] not in {"1", "2", "3", "4", "5"} for r in rows), 0)
            if not report["errors"]:
                logging.info("Đã đối chiếu nguồn %d dòng. Đang kiểm tra nhóm trùng.", len(rows))
                report["duplicates"], links = group_rows(rows)
                if not dry_run:
                    selected, report["sample"] = sample(rows, seed)
                    outputs = prepare_outputs(stage, rows, links, selected)
                    for name in outputs:
                        existing = output / name
                        if name.startswith("pilot_annotator_") and existing.exists() and (
                                file_hash(existing) != outputs[name]["sha256"]):
                            raise ValueError(f"{name} hiện có nội dung khác. Dùng thư mục đầu ra mới.")
            after = protected_snapshot(root)
            differences = sorted(p for p in before.keys() | after.keys()
                                 if before.get(p) != after.get(p))
            check(report, "protected_source_changes", differences, [])
            report["protected_source_sha256"] = after
        except (OSError, ValueError, KeyError, csv.Error) as exc:
            report["errors"].append(str(exc))
        report["status"] = "blocked" if report["errors"] else "preflight_passed" if dry_run else "success"
        report["elapsed_seconds"] = round(time.perf_counter() - started, 3)
        stem = "preflight_report"
        if dry_run:
            stem = "preflight_dry_run_report"
        elif report["errors"] and (output / "sampling_manifest.json").exists():
            stem = "preflight_blocked_report"
        json_name, md_name = f"{stem}.json", f"{stem}.md"
        write_json(stage / json_name, report)
        (stage / md_name).write_text(markdown_report(report), encoding="utf-8")
        artifact_names = [json_name, md_name]
        if report["status"] == "success":
            artifacts = {name: {"sha256": file_hash(stage / name)} for name in artifact_names}
            for name in ("annotation_guidelines_v1.md", "annotation_schema.json",
                         "08_annotation_prepare.py"):
                artifacts[name] = {"sha256": file_hash(Path(__file__).with_name(name))}
            write_json(stage / "sampling_manifest.json", {
                "tool_version": VERSION, "guideline_version": GUIDELINE,
                "generated_at_utc": report["generated_at_utc"], "seed": seed,
                "python": report["python"], "unicode_version": unicodedata.unidata_version,
                "inputs": report["inputs"], "input_rows": len(rows), "pilot_rows": len(selected),
                "elapsed_seconds": report["elapsed_seconds"],
                "duplicate_method": {"normalization": "casefold, NFC, collapse whitespace",
                                     "near": "set of character 4-grams", "min_chars": MIN_CHARS,
                                     "near_requires_letter_or_digit": True,
                                     "jaccard_threshold": str(THRESHOLD),
                                     "grouping": "connected components across all variants and IDs"},
                "sampling_method": {
                    "representative_groups": "140 uniform groups then one uniform eligible row per group",
                    "representative_row_inclusion":
                        "140 / eligible_groups / eligible_member_count_in_group (before enrichment)",
                    "enriched_challenge": "30 unused groups with challenge proxy, cycle rating x length strata",
                    "enriched_coverage": "30 unused groups, cycle rating x length strata",
                    "enriched_ties": "least represented place so far, then seeded SHA256 order within stratum",
                    "seeded_order": "SHA256(seed|stream|stable_key), streams for group/member/stratum/display",
                    "purpose": "calibrate annotation guidelines and workflow",
                },
                "sample": report["sample"], "outputs": outputs | artifacts,
                "verification": "CSV exact round-trip, 200 unique IDs and groups, annotation fields blank",
            })
            artifact_names = [*outputs, *artifact_names, "sampling_manifest.json"]
        for name in artifact_names:
            target = output / name
            # Preserve existing blind templates on deterministic reruns.
            if name.startswith("pilot_annotator_") and target.exists():
                continue
            (stage / name).replace(target)
        logging.info("%s · %s · %.3f giây", report["status"], output / md_name,
                     report["elapsed_seconds"])
        for error in report["errors"]:
            logging.error("%s", error)
        return 1 if report["errors"] else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    default_output = Path(__file__).resolve().parent
    parser.add_argument("--root", type=Path, default=default_output.parent,
                        help="Thư mục dữ liệu Tool 01–07")
    parser.add_argument("--output-dir", type=Path, default=default_output,
                        help="Thư mục kết quả Tool 08, tách riêng nguồn")
    parser.add_argument("--seed", type=int, default=20261120, help="Seed, mặc định 20261120")
    parser.add_argument("--dry-run", action="store_true",
                        help="Chỉ kiểm tra nguồn và nhóm trùng, xuất báo cáo kiểm toán riêng")
    args = parser.parse_args()
    root, output = args.root.resolve(), args.output_dir.resolve()
    protected = [root / relative.split("/")[0] for relative in PATHS.values()]
    protected.append(root / "ket_qua_loc")
    if output == root or any(output.is_relative_to(p.resolve()) for p in protected):
        parser.error("Thư mục đầu ra phải tách riêng khỏi nguồn Tool 01–07")
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        output.mkdir(parents=True, exist_ok=True)
        lock = output / ".tool08.lock"
        with lock.open("x", encoding="utf-8"):
            pass
        try:
            return run(root, output, args.seed, args.dry_run)
        finally:
            lock.unlink()
    except OSError as exc:
        logging.error("Không thể chạy hoặc ghi đầu ra: %s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
