"""Text heuristics for human review. These functions never propose a label."""

from collections import Counter
from difflib import SequenceMatcher
import re
import unicodedata


def phrase_pattern(phrases):
    return re.compile(r"(?<!\w)(?:" + "|".join(map(re.escape, phrases.split("|"))) + r")(?!\w)")


SIGNALS = {
    "praise": phrase_pattern("ngon|tốt|đẹp|yên tĩnh|thoải mái|tuyệt vời|hài lòng|thân thiện|"
                             "nhiệt tình|chu đáo|dễ thương|sạch sẽ|nhanh nhẹn|thoáng mát|"
                             "chuyên nghiệp|hợp lý|ưng ý|rất thích|đáng tiền"),
    "complaint": phrase_pattern("tệ|dở|chán|đắt|bẩn|dơ|ồn|thất vọng|chờ lâu|đợi lâu|"
                                 "quá lâu|phục vụ chậm|thái độ lồi lõm|cọc cằn|khó chịu|"
                                 "vệ sinh kém|không gian chật|vô trách nhiệm|không ngon|"
                                 "không tốt|không hài lòng|thiếu nhiệt tình|quá ngọt|"
                                 "quá mắc|ngọt gắt|hời hợt|khó hiểu|mất vệ sinh"),
    "contrast": phrase_pattern("nhưng|tuy nhiên|mặc dù|bù lại|có điều|tiếc là|trừ việc|dù vậy"),
    "negation": phrase_pattern("không|chẳng|chả|chưa|không hề|ko|k|khum|hông|đâu có|chẳng hề"),
    "weak": phrase_pattern("bình thường|cũng được|tạm ổn|tạm được|khá ổn|ổn áp|không tệ|"
                           "không quá|vừa phải|tương đối|chấp nhận được|tàm tạm|"
                           "không có gì đặc biệt|cũng ổn|bình bình|ok|oke|okay"),
    "irony": phrase_pattern("hay ghê|tuyệt ghê|nhanh ghê|nhanh dữ|tốt ghê|"
                            "tưởng đâu|chắc là đùa|mỉa mai|trời ơi"),
}
TOKENS = re.compile(r"\w+|[^\w\s]")
WORDS = re.compile(r"\w+")
NEGATED_PREFIX = re.compile(r"(?<!\w)(?:không|chẳng|chả|chưa|ko|k|khum|hông) "
                            r"(?:(?:hề|được|thấy|mấy|quá|còn) ){0,2}")
VARIANTS = {"basic": "clean_comment_basic", "teencode": "clean_comment_teencode"}
FLAG_DESCRIPTIONS = {
    "neutral_review": "Rà soát toàn bộ lớp Neutral vì số lượng trong Round 1 thấp.",
    "high_confidence_nuance": "Confidence high đi kèm dấu hiệu nhiều sắc thái.",
    "mixed_true_evidence_unclear": "Mixed true nhưng bộ từ khóa chưa tìm được dấu hiệu của cả hai chiều.",
    "mixed_false_both_signals": "Mixed false đi kèm dấu hiệu từ vựng của cả khen lẫn chê.",
    "possible_irony": "Tín hiệu mỉa mai, ví dụ một số cụm từ, emoji hoặc ngoặc kép cạnh dấu hiệu trái chiều.",
    "negation": "Có từ phủ định, cần đọc phạm vi phủ định trong câu.",
    "weak_evaluation": "Có cụm đánh giá yếu hoặc phụ thuộc ngữ cảnh.",
    "basic_difference": "Basic thay đổi dấu hiệu ngữ nghĩa hoặc đạt ngưỡng chênh lệch token so với Raw.",
    "teencode_difference": "Teencode thay đổi dấu hiệu ngữ nghĩa hoặc đạt ngưỡng chênh lệch token so với Raw.",
}


def normalize(text):
    return " ".join(unicodedata.normalize("NFC", text).casefold().split())


def signals(text):
    found = {kind: pattern.findall(text) for kind, pattern in SIGNALS.items()}
    # A directly negated praise term alone is not evidence of praise.
    negated = {match.end() for match in NEGATED_PREFIX.finditer(text)}
    found["praise"] = [match[0] for match in SIGNALS["praise"].finditer(text)
                      if match.start() not in negated]
    found["irony"] += [emoji for emoji in ("🙃", "🤡", "😏") if emoji in text]
    if found["praise"] and found["complaint"] and any(mark in text for mark in ('"', '“', '”')):
        found["irony"].append("ngoặc kép với dấu hiệu trái chiều")
    return found


def hard_text(row):
    found = signals(normalize(row["raw_comment"]))
    return bool(found["contrast"] or found["irony"] or found["weak"]
                or (found["praise"] and found["complaint"]))


def variant_difference(raw, raw_signals, variant):
    if raw == variant:
        return ""
    variant_signals = signals(variant)
    changed = [key for key in raw_signals
               if Counter(raw_signals[key]) != Counter(variant_signals[key])]
    if changed:
        return "Thay đổi dấu hiệu: " + ", ".join(changed)
    left, right = TOKENS.findall(raw), TOKENS.findall(variant)
    if 0 < max(len(left), len(right)) < 4:
        raw_words, variant_words = WORDS.findall(raw), WORDS.findall(variant)
        if raw_words or variant_words:
            left, right = raw_words, variant_words
    similarity = SequenceMatcher(None, left, right, autojunk=False).ratio()
    if similarity <= 0.75:
        return f"Độ tương đồng token {similarity:.0%}"
    return ""


def review_flags(row, *, rare_neutral):
    raw = normalize(row["raw_comment"])
    found = signals(raw)
    both = found["praise"] and found["complaint"]
    terms = dict.fromkeys(term for matches in found.values() for term in matches)
    evidence = ", ".join(list(terms)[:12])
    flags = {}
    if rare_neutral and row["sentiment_label"] == "Neutral":
        flags["neutral_review"] = "Lớp Neutral ít mẫu trong Round 1"
    if row["annotation_confidence"] == "high" and (
            both or found["contrast"] or found["irony"] or found["weak"]):
        flags["high_confidence_nuance"] = evidence
    if row["mixed_sentiment"] == "true" and not both:
        flags["mixed_true_evidence_unclear"] = evidence or "Chưa khớp từ khóa"
    if row["mixed_sentiment"] == "false" and both:
        flags["mixed_false_both_signals"] = evidence
    for key, flag in (("irony", "possible_irony"), ("negation", "negation"),
                      ("weak", "weak_evaluation")):
        if found[key]:
            flags[flag] = ", ".join(dict.fromkeys(found[key]))
    for key, field in VARIANTS.items():
        difference = variant_difference(raw, found, normalize(row[field]))
        if difference:
            flags[f"{key}_difference"] = difference
    return flags
