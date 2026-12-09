"""Seeded component sampling and text-only candidate ranking."""

from collections import Counter, defaultdict
from fractions import Fraction
import re

from source_data import normalize, storage, variant_keys
from qa_rules import phrase_pattern, signals


SEED = 20261123
QUOTAS = {"A": 150, "B": 100, "C": 50}
WORDS = re.compile(r"[^\W_]+")
CLAUSE = re.compile(r"[,;.!?\n]+|\b(?:nhưng|tuy nhiên|bù lại)\b")
WEAK = phrase_pattern("bình thường|cũng được|tạm ổn|tạm được|khá ổn|cũng ổn|vừa phải|"
                      "như mọi khi|như các cửa hàng khác|như những nơi khác|không có gì đặc biệt|"
                      "không có gì nổi bật|không khác mấy|chấp nhận được|tàm tạm|ok|oke|okay")
DESCRIPTIVE = phrase_pattern("có hai tầng|có 2 tầng|có tầng|tầng trệt|tầng một|tầng 1|tầng 2|"
                             "mở cửa|đóng cửa|giờ mở cửa|nằm ở|nằm ngay|nằm trong|ngay góc|"
                             "đối diện|bên cạnh|gần cổng|ở ngã tư|gửi xe|bãi xe|có chỗ ngồi|"
                             "ngoài trời|mang đi|tại quầy|tự phục vụ|thanh toán|menu|wifi|"
                             "có bán|mình gọi|tôi gọi|có khu vực|đặt qua app|bao nhiêu|ở đâu")
INTENSE = phrase_pattern("quá tệ|rất tệ|tệ nhất|rất ngon|quá ngon|tuyệt vời|thất vọng|"
                         "kinh khủng|không bao giờ|không quay lại|bực mình|ức chế|lừa đảo|"
                         "chất lượng kém|thích nhất|đáng thất vọng|xuất sắc")
BRAND = re.compile(r"^(?:highlands?|highland|hl)(?:\s+(?:coffee|coffe|cafe|cf|cà phê))?(?:\s+|$)")
PREDICATE = phrase_pattern("có|là|uống|ngồi|thấy|ghé|thích|mua|bán|phục vụ|đẹp|ngon|tệ|rộng|"
                            "nằm|mở|đóng|gọi|đợi|chờ|giá|đông|vắng|đắt|rẻ|ngọt|chậm|nhanh|ổn|tốt")


def rank(stream, key):
    return storage.sha(f"{SEED}|{stream}|{key}".encode("utf-8")), key


def words(text):
    return " ".join(WORDS.findall(normalize(text)))


def name_only(text, business_name):
    clean, business = words(text), words(business_name)
    name = BRAND.sub("", business)
    without_brand = BRAND.sub("", clean)
    if business and (clean == business or name and without_brand == name):
        return True
    return bool(BRAND.match(clean) and len(clean.split()) <= 8 and not PREDICATE.search(without_brand)
                and not WEAK.search(without_brand) and not DESCRIPTIVE.search(without_brand))


def assess(row):
    # Teencode is a context aid for shorthand. Raw remains unchanged for annotation.
    text = normalize(row["clean_comment_teencode"] or row["raw_comment"])
    found = signals(text)
    short = len(WORDS.findall(text))
    descriptive = DESCRIPTIVE.findall(text)
    weak = [match for clause in CLAUSE.split(text) if not INTENSE.search(clause)
            and not signals(clause)["complaint"] for match in WEAK.findall(clause)]
    both = bool(found["praise"] and found["complaint"])
    polarity = len(found["praise"]) + len(found["complaint"])
    intense = bool(INTENSE.search(text))
    store_only = any(name_only(row[field], row["business_name"]) for field in storage.TEXT)
    neutral = None
    evidence = []
    if short >= 3 and not store_only and not intense and not both and not found["irony"] and (weak or descriptive):
        neutral = (5 * min(len(set(descriptive)), 3) + 5 * min(len(set(weak)), 2)
                   + (2 if 5 <= short <= 40 else 0) - 4 * min(polarity, 4)
                   - (3 if found["contrast"] else 0))
        evidence = (["descriptive_context"] if descriptive else []) + (["weak_context"] if weak else [])
    challenges = {
        "irony": 4 * min(len(found["irony"]), 3),
        "mixed_context": 5 * both + 2 * bool(found["contrast"]),
        "negation": 3 * min(len(found["negation"]), 4),
        "teencode": 3 * (row["teencode_changed"] == "True") + 3 * bool(row["teencode_unresolved_tokens"]),
        "weak_or_long": 2 * bool(weak) + 2 * (short >= 45),
    }
    return neutral, evidence, challenges


def select(source, gold, master):
    gold_groups = {row["duplicate_group_id"] for row in master.values()}
    gold_texts = set().union(*(variant_keys(row) for row in gold.values()))
    prior_groups = {row["duplicate_group_id"] for row in source.values() if row["in_prior_ai_pilot"] == "True"}
    groups = defaultdict(list)
    removed = Counter()
    for row in source.values():
        ident, group = row["annotation_id"], row["duplicate_group_id"]
        keys = variant_keys(row)
        if ident in gold or group in gold_groups or keys & gold_texts:
            removed["gold_identity_group_or_text"] += 1
        elif group in prior_groups:
            removed["prior_ai_pilot_group"] += 1
        elif row["eligible"] != "True" or not keys:
            removed["ineligible_or_empty"] += 1
        else:
            groups[group].append(row)
    if len(groups) < sum(QUOTAS.values()):
        raise ValueError("Không đủ nhóm độc lập để chọn 300 mẫu.")

    selected = []
    used = set()

    def add(row, group, reason, score="", probability=""):
        selected.append(dict(row, sample_group=group, selection_reason=reason, ranking_score=score,
                             group_a_inclusion_probability=probability,
                             eligible_group_members=len(groups[row["duplicate_group_id"]])))
        used.add(row["duplicate_group_id"])

    for gid in sorted(groups, key=lambda gid: rank("a_group", gid))[:QUOTAS["A"]]:
        members = groups[gid]
        row = min(members, key=lambda r: rank("a_member", r["qa_row_number"]))
        probability = Fraction(QUOTAS["A"], len(groups) * len(members))
        add(row, "A", "seeded_component_and_member", probability=str(probability))

    ranked_b = []
    ranked_c = defaultdict(list)
    for gid in groups.keys() - used:
        for row in groups[gid]:
            neutral, evidence, challenges = assess(row)
            ident = row["qa_row_number"]
            if neutral is not None and neutral > 0:
                ranked_b.append(((-neutral, rank("b_candidate", ident)), row, "|".join(evidence)))
            for category, score in challenges.items():
                if score:
                    ranked_c[category].append(((-score, -sum(challenges.values()), rank(f"c_{category}", ident)), row))
    remaining = QUOTAS["B"]
    for order, row, evidence in sorted(ranked_b, key=lambda item: item[0]):
        if row["duplicate_group_id"] not in used:
            add(row, "B", evidence, -order[0])
            remaining -= 1
            if not remaining:
                break
    if remaining:
        raise ValueError("Không đủ ứng viên văn bản cho nhóm B.")

    streams = {key: iter(sorted(ranked_c[key], key=lambda item: item[0]))
               for key in ("irony", "mixed_context", "negation", "teencode", "weak_or_long")}
    remaining = QUOTAS["C"]
    while remaining:
        previous = remaining
        for category, stream in streams.items():
            for order, row in stream:
                if row["duplicate_group_id"] not in used:
                    add(row, "C", category, -order[0])
                    remaining -= 1
                    break
            if not remaining:
                break
        if remaining == previous:
            raise ValueError("Không đủ ứng viên khó cho nhóm C.")

    ids, variants = set(gold), set(gold_texts)
    for row in selected:
        ident, keys = row["annotation_id"], variant_keys(row)
        if ident in ids or keys & variants or row["duplicate_group_id"] in gold_groups:
            raise ValueError(f"Trùng ID, nội dung hoặc nhóm với Gold/đợt mới tại {ident}.")
        ids.add(ident)
        variants.update(keys)
    if len(used) != sum(QUOTAS.values()):
        raise ValueError("Có nhóm trùng trong đợt lấy mẫu.")
    selected.sort(key=lambda row: rank("blind_display", row["annotation_id"]))
    return selected, {"eligible_rows": sum(map(len, groups.values())), "eligible_groups": len(groups),
                      "excluded_rows": dict(sorted(removed.items())),
                      "distinct_places_by_group": {key: len({r["place_id"] for r in selected if r["sample_group"] == key})
                                                   for key in QUOTAS},
                      "distinct_places": len({r["place_id"] for r in selected})}
