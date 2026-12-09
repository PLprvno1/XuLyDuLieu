"""Finalize the blind pilot and prepare a human review queue for duplicate groups."""
import argparse
from collections import Counter, defaultdict
from datetime import UTC, datetime
from difflib import SequenceMatcher
import importlib.util
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import sys


HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
GUIDELINE = "1.1"
spec = importlib.util.spec_from_file_location("annotation_prepare", HERE / "08_annotation_prepare.py")
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)
NEGATIONS = {"không", "ko", "k", "chẳng", "chưa", "chả", "đừng", "chớ", "khó", "khỏi"}
POSITIVE = ("ngon", "tốt", "tuyệt", "hài lòng", "thân thiện", "nhiệt tình", "đáng tiền", "sẽ quay lại")
NEGATIVE = ("dở", "tệ", "chán", "thất vọng", "thô lỗ", "quá lâu", "bực", "không quay lại")
TOKEN = re.compile(r"[^\W_]+", re.UNICODE)
AUDIT_FIELDS = (*tool.AUDIT, "in_prior_ai_pilot")
DUP_FIELDS = ("kind", "flags", "duplicate_group_id", "group_size",
              "left_annotation_id", "right_annotation_id", "left_qa_row_number",
              "right_qa_row_number", "left_variant_sha256", "right_variant_sha256",
              "jaccard", "left_variant", "right_variant", "negation_edits",
              "left_cues", "right_cues", "review_decision", "review_note")


def blank_templates(directory):
    templates = {}
    for person in ("A", "B"):
        name = f"pilot_annotator_{person}.csv"
        header, rows = tool.read_csv(directory / name, tool.BLIND)
        ids = [r["annotation_id"] for r in rows]
        if (tuple(header) != tool.BLIND or len(ids) != 200 or len(set(ids)) != 200
                or any(r["annotator_id"] != person for r in rows)):
            raise ValueError(f"{name} có schema, ID hoặc định danh annotator sai")
        if any(row[k] for row in rows for k in tool.REVIEW_FIELDS):
            raise ValueError(f"{name} đã có dữ liệu người gán nhãn. Dừng để bảo toàn dữ liệu.")
        templates[person] = rows
    if [r["annotation_id"] for r in templates["A"]] != [r["annotation_id"] for r in templates["B"]]:
        raise ValueError("Danh sách mẫu A và B khác nhau")
    return templates


def replace_overlaps(rows, original, prior, seed):
    occupied = {r["duplicate_group_id"] for r in original}
    places = Counter(r["place_id"] for r in original if r["qa_row_number"] not in prior)
    final, changes = [], []
    for old in original:
        if old["qa_row_number"] not in prior:
            final.append(old.copy())
            continue
        group = old["sample_group"]
        candidates = (r for r in rows if r["eligible"] == "True"
                      and r["qa_row_number"] not in prior
                      and r["duplicate_group_id"] not in occupied
                      and (group != "enriched_challenge" or r["challenge_proxy"]))
        def priority(row):
            rating_diff = row["rating"] != old["rating"]
            length_diff = row["length_band"] != old["length_band"]
            return (rating_diff + length_diff, rating_diff, places[row["place_id"]],
                    tool.order_key(seed, "08b|" + old["annotation_id"], row["annotation_id"]))
        new = min(candidates, key=priority, default=None)
        if new is None:
            raise ValueError(f"Thiếu mẫu thay thế cho {old['annotation_id']}")
        occupied.add(new["duplicate_group_id"])
        places[new["place_id"]] += 1
        final.append(new | {"selected": True, "sample_group": group})
        trace = ("annotation_id", "review_id", "qa_row_number", "duplicate_group_id",
                 "place_id", "rating", "length_band", "challenge_proxy")
        changes.append({"reason": "prior_ai_pilot_exposure", "seed": seed, "sample_group": group,
                        "same_stratum": all(new[k] == old[k] for k in ("rating", "length_band")),
                        "old": {k: old[k] for k in trace}, "new": {k: new[k] for k in trace}})
    return final, changes


def lexical_flags(left, right):
    a, b = TOKEN.findall(left), TOKEN.findall(right)
    negation_edits = []
    for tag, i, j, k, stop in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag != "equal" and NEGATIONS.intersection(a[i:j] + b[k:stop]):
            negation_edits.append(" ".join(a[i:j]) + " → " + " ".join(b[k:stop]))

    def cues(tokens):
        padded = " " + " ".join(tokens) + " "
        negative = [p for p in NEGATIVE if f" {p} " in padded]
        positive = []
        for term in POSITIVE:
            words = term.split()
            for i in range(len(tokens)):
                if tokens[i:i+len(words)] == words:
                    if i and tokens[i-1] in NEGATIONS:
                        negative.append(tokens[i-1] + " " + term)
                    else:
                        positive.append(term)
        return set(positive), set(negative)
    pa, na = cues(a)
    pb, nb = cues(b)
    opposite = (bool(pa and nb and not na and not pb) or bool(na and pb and not pa and not nb))
    fmt = lambda p, n: "; ".join([*("+" + x for x in sorted(p)), *("-" + x for x in sorted(n))])
    return "; ".join(negation_edits), opposite, fmt(pa, na), fmt(pb, nb)


def exact_components(rows):
    parent = {r["qa_row_number"]: r["qa_row_number"] for r in rows}
    seen = {}
    variants = {}

    def root(key):
        while key != parent[key]:
            parent[key] = parent[parent[key]]
            key = parent[key]
        return key

    for row in rows:
        key = row["qa_row_number"]
        keys = [(field, row[field]) for field in ("review_id", "qa_duplicate_group_id")]
        for field in tool.TEXT:
            value = tool.normalize(row[field])
            if value:
                variants[tool.digest(value)] = value
                keys.append(("variant", value))
        for pair in keys:
            if pair[1]:
                parent[root(key)] = root(seen.setdefault(pair, key))
    return {key: root(key) for key in parent}, variants


def graph_bridges(edges):
    graph = defaultdict(set)
    for a, b in edges:
        if a != b:
            graph[a].add(b)
            graph[b].add(a)
    result = set()
    for a, b in edges:
        if a == b:
            continue
        visited, queue = {a}, [a]
        while queue and b not in visited:
            vertex = queue.pop()
            for child in graph[vertex] - visited:
                if {vertex, child} != {a, b}:
                    visited.add(child)
                    queue.append(child)
        if b not in visited:
            result.add((a, b))
    return result


def duplicate_review(rows, links):
    exact, variants = exact_components(rows)
    exact_sizes = Counter(exact.values())
    row_index = tool.key_index(rows)
    components = defaultdict(list)
    for row in rows:
        components[row["duplicate_group_id"]].append(row)
    def edge(link):
        return tuple(sorted(exact[link[col]] for col in ("left_qa_row_number", "right_qa_row_number")))

    edges = Counter(map(edge, links))
    bridges = graph_bridges(edges)
    output = []
    for group, members in sorted(components.items()):
        if len(members) >= 10:
            first = min(members, key=lambda r: r["annotation_id"])
            output.append(dict(kind="large_component", flags="large_component",
                               duplicate_group_id=group, group_size=len(members),
                               left_annotation_id=first["annotation_id"],
                               left_qa_row_number=first["qa_row_number"],
                               left_variant=first[tool.TEXT[0]]))
    for link in links:
        left = variants[link["left_variant_sha256"]]
        right = variants[link["right_variant_sha256"]]
        a = row_index[link["left_qa_row_number"]]
        b = row_index[link["right_qa_row_number"]]
        if a["duplicate_group_id"] != b["duplicate_group_id"]:
            raise ValueError("Cặp gần trùng lệch mã nhóm")
        pair = edge(link)
        edit, opposite, cues_a, cues_b = lexical_flags(left, right)
        flags = []
        if pair in bridges:
            flags.append("bridge_between_exact_components")
            if edges[pair] == 1:
                flags.append("single_near_evidence")
        if edit:
            flags.append("negation_edit")
        if opposite:
            flags.append("opposing_lexical_cues")
        if min(len(left), len(right)) <= 32:
            flags.append("near_length_floor")
        if max(exact_sizes[pair[0]], exact_sizes[pair[1]]) >= 5:
            flags.append("reused_exact_phrase")
        output.append(dict(link, kind="near_pair", flags=";".join(flags),
                           duplicate_group_id=a["duplicate_group_id"], group_size=a["group_size"],
                           left_annotation_id=a["annotation_id"], right_annotation_id=b["annotation_id"],
                           left_variant=left, right_variant=right,
                           negation_edits=edit, left_cues=cues_a, right_cues=cues_b))
    return output, dict(Counter(f for r in output for f in r["flags"].split(";") if f))


def summarize(rows, baseline):
    result = dict(baseline)
    result.update(
        counts=dict(Counter(r["sample_group"] for r in rows)),
        rating=dict(Counter(r["rating"] for r in rows)),
        length_bands=dict(Counter(r["length_band"] for r in rows)),
        place_ids=len({r["place_id"] for r in rows}),
        challenge_proxy_rows=sum(bool(r["challenge_proxy"]) for r in rows),
        overlap_with_prior_ai_pilot=0,
        by_sample_group={
            group: {field: dict(Counter(r[source] for r in rows if r["sample_group"] == group))
                    for field, source in (("rating", "rating"), ("length_bands", "length_band"))}
            for group in sorted({r["sample_group"] for r in rows})
        })
    return result


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def finalize():
    started = datetime.now(UTC)
    manifest_file = HERE / "sampling_manifest.json"
    archive = HERE / "sampling_manifest_v1.0.json"
    blank_templates(HERE)
    current = load_json(manifest_file)
    for name, info in current["outputs"].items():
        if tool.file_hash(HERE / name) != info["sha256"]:
            raise ValueError(f"Hash đầu ra hiện tại không khớp: {name}")
    original = load_json(archive) if archive.exists() else current
    if original["guideline_version"] != "1.0":
        raise ValueError("Thiếu manifest pilot 1.0")
    snapshot = tool.protected_snapshot(ROOT)
    with TemporaryDirectory(prefix=".tool08b-", dir=HERE) as tmp:
        stage = Path(tmp)
        baseline = stage / "baseline"
        baseline.mkdir()
        if tool.run(ROOT, baseline, original["seed"], False):
            raise ValueError("Không tái lập được đầu vào pilot 1.0")
        for name, info in original["outputs"].items():
            if name.endswith(".csv") and tool.file_hash(baseline / name) != info["sha256"]:
                raise ValueError(f"Pilot 1.0 tái lập lệch hash: {name}")
        _, prior_ai = tool.read_csv(ROOT / tool.PATHS["ai06"], tool.KEY)
        prior = set(tool.key_index(prior_ai))
        _, frame = tool.read_csv(baseline / "sampling_audit.csv", tool.AUDIT)
        _, old = tool.read_csv(baseline / "pilot_annotation_master.csv", tool.MASTER)
        if sum(r["qa_row_number"] in prior for r in old) != original["sample"]["overlap_with_prior_ai_pilot"]:
            raise ValueError("Số mẫu giao pilot AI lệch manifest 1.0")
        selected, changes = replace_overlaps(frame, old, prior, original["seed"])
        if (len(selected) != 200 or any(len({r[k] for r in selected}) != 200
                for k in ("annotation_id", "review_id", "duplicate_group_id"))
                or any(r["qa_row_number"] in prior for r in selected)
                or Counter(r["sample_group"] for r in selected) != Counter(r["sample_group"] for r in old)):
            raise ValueError("Pilot v1.1 sai số mẫu, phân bổ, ID, nhóm trùng hoặc còn giao pilot AI")
        selected_map = {r["qa_row_number"]: r for r in selected}
        _, source_rows = tool.read_csv(ROOT / tool.PATHS["tee"], tool.TEE)
        source_index = tool.key_index(source_rows)
        for row in frame:
            row.update({k: source_index[row["qa_row_number"]][k] for k in tool.TEXT})
        _, links = tool.read_csv(baseline / "near_duplicate_links.csv")
        checks, flags = duplicate_review(frame, links)
        master = []
        for row in selected:
            source = source_index[row["qa_row_number"]]
            master.append(source | row | {"basic_sha256": source["clean_text_sha256"],
                "teencode_sha256": source["teencode_text_sha256"],
                "annotation_guideline_version": GUIDELINE})
        for row in frame:
            approved = selected_map.get(row["qa_row_number"])
            row.update(selected=bool(approved), sample_group=approved["sample_group"] if approved else "",
                       in_prior_ai_pilot=row["qa_row_number"] in prior)
        exports = {"sampling_audit.csv": (AUDIT_FIELDS, frame),
                   "pilot_annotation_master.csv": (tool.MASTER, master),
                   "duplicate_review_check.csv": (DUP_FIELDS, checks)}
        for person in ("A", "B"):
            exports[f"pilot_annotator_{person}.csv"] = (tool.BLIND,
                [dict(r, annotator_id=person) for r in master])
        outputs = dict(original["outputs"])
        for name, (fields, data) in exports.items():
            tool.write_csv(stage / name, fields, data)
            headers, readback = tool.read_csv(stage / name, fields)
            if tuple(headers) != fields or readback != [
                    {k: str(r.get(k, "")) for k in fields} for r in data]:
                raise ValueError(f"CSV đọc lại khác dữ liệu xuất: {name}")
            outputs[name] = {"rows": len(data), "sha256": tool.file_hash(stage / name)}
        templates = blank_templates(stage)
        if any({k: a[k] for k in tool.BLIND if k != "annotator_id"} !=
               {k: b[k] for k in tool.BLIND if k != "annotator_id"}
               for a, b in zip(templates["A"], templates["B"])):
            raise ValueError("Template A/B khác văn bản")
        documents = {}
        for name in ("annotation_guidelines_v1.1.md", "annotation_schema_v1.1.json", Path(__file__).name):
            documents[name] = outputs[name] = {"sha256": tool.file_hash(HERE / name)}
        for person, rows in templates.items():
            name = f"pilot_annotator_{person}.csv"
            handoff = f"pilot_annotator_{person}_manifest.json"
            tool.write_json(stage / handoff, {
                "annotator_id": person, "guideline_version": GUIDELINE,
                "template": {"name": name, **outputs[name]},
                "documents": {k: v for k, v in documents.items() if not k.endswith(".py")},
                "text_sha256": {r["annotation_id"]: {k: tool.digest(r[k]) for k in tool.TEXT}
                                for r in rows},
            })
            outputs[handoff] = {"sha256": tool.file_hash(stage / handoff)}
        duplicate_report = [
            "# Kiểm tra nhóm gần trùng · Task 08B", "",
            f"Danh sách gồm {len(links)} cặp gần trùng và {flags.get('large_component', 0)} "
            "nhóm liên thông có ít nhất 10 dòng. Một cặp có thể có nhiều cờ.", "",
            "| Cờ | Số dòng kiểm tra |", "|---|---:|",
            *[f"| `{f}` | {n} |" for f, n in sorted(flags.items())], "",
            "Cầu được tính giữa các thành phần chỉ có liên kết chính xác, trước khi thêm các liên kết "
            "gần trùng. Cờ `single_near_evidence` ghi nhận cầu chỉ có một cặp biến thể làm bằng chứng.",
            "", "Cờ phủ định dựa vào token thay đổi khi căn chỉnh. Cờ trái chiều dựa vào một danh sách "
            "tín hiệu từ vựng và phủ định ngay trước cụm từ. Cả hai chỉ phục vụ sàng lọc thủ công.",
            "", "Câu gần sàn độ dài có biến thể tối đa 32 ký tự. Cụm lặp có thành phần trùng chính xác "
            "từ năm dòng. Các dòng giữ nguyên nhóm và không có quyết định kiểm duyệt điền sẵn.", "",
        ]
        name = "duplicate_review_report.md"
        (stage / name).write_text("\n".join(duplicate_report), encoding="utf-8")
        outputs[name] = {"sha256": tool.file_hash(stage / name)}
        if tool.protected_snapshot(ROOT) != snapshot:
            raise ValueError("Nguồn bảo vệ thay đổi trong lúc chạy")
        finished = datetime.now(UTC)
        tool.write_json(stage / manifest_file.name, original | {
            "guideline_version": GUIDELINE, "outputs": outputs,
            "sample": summarize(selected, original["sample"]),
            "revision_08b": {"version": "1.0.0", "generated_at_utc": started.isoformat(),
                "elapsed_seconds": (finished-started).total_seconds(), "changes": changes,
                "unchanged_review_count": len(selected)-len(changes),
                "baseline_manifest": archive.name,
                "protected_files_verified": len(snapshot),
                "near_duplicate_review_counts": flags,
                "replacement_policy": "Exclude AI rows and all original groups. Preserve branch and original "
                "position. Minimize number of changed strata then rating change, then place load, then seeded SHA256.",
                "sampling_scope": "Guideline calibration; build a separate evaluation sample in Tasks 11–12.",
            },
        })
        publish = [*exports, "pilot_annotator_A_manifest.json", "pilot_annotator_B_manifest.json",
                   "duplicate_review_report.md"]
        if not archive.exists():
            (stage / archive.name).write_bytes(manifest_file.read_bytes())
            publish.insert(0, archive.name)
        publish.append(manifest_file.name)
        blank_templates(HERE)
        backups = {name: (HERE / name).read_bytes() if (HERE / name).exists() else None for name in publish}
        replaced = []
        try:
            for name in publish:
                (stage / name).replace(HERE / name)
                replaced.append(name)
            for name, info in outputs.items():
                if tool.file_hash(HERE / name) != info["sha256"]:
                    raise ValueError(f"Hash sau công bố không khớp: {name}")
        except (OSError, ValueError):
            for name in reversed(replaced):
                if backups[name] is None:
                    (HERE / name).unlink()
                else:
                    restore = stage / name
                    restore.write_bytes(backups[name])
                    restore.replace(HERE / name)
            raise
        print(f"Task 08B · {len(selected)} review, {len(changes)} mẫu thay thế, "
              f"{len(checks)} dòng kiểm tra trùng, {(finished-started).total_seconds():.3f} giây")


def main():
    argparse.ArgumentParser(description=__doc__).parse_args()
    lock = HERE / ".tool08.lock"
    try:
        with lock.open("x", encoding="utf-8"):
            pass
        try:
            finalize()
        finally:
            lock.unlink()
    except (OSError, ValueError, KeyError) as error:
        print(f"Task 08B dừng · {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
