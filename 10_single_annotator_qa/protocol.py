"""Freeze Round 1 and maintain the separate blind and analysis inputs."""

from collections import Counter
import csv
from datetime import UTC, datetime, timedelta, timezone
import io
import json
from pathlib import Path
import re
import stat
import sys
import tempfile

from qa_rules import hard_text


HERE = Path(__file__).resolve().parent
TOOL09 = HERE.parent / "09_annotation_ui"
sys.path.insert(0, str(TOOL09))
import annotation_storage as storage


PERSON = "A"
ROUND1_SIZE = 200
RANDOM_SIZE = 40
CHALLENGE_SIZE = 10
ROUND2_SIZE = RANDOM_SIZE + CHALLENGE_SIZE
SEED = 20261123
OUTCOMES = (*storage.LABELS, "uncertain", "exclude")
CONFIDENCE = ("high", "medium", "low")
CSV_NAME = "annotator_A.csv"
PROGRESS_NAME = "annotator_A_progress.json"
TEMPLATE_NAME = "pilot_annotator_A.csv"
MASTER_NAME = "pilot_annotation_master.csv"
BLIND_NAME = "round2_annotator_A.csv"
LOCAL = timezone(timedelta(hours=7))


def read_object(data):
    value = json.loads(data)
    if not isinstance(value, dict):
        raise ValueError("Nội dung JSON phải là object.")
    return value


def parse_time(value):
    timestamp = datetime.fromisoformat(value)
    if timestamp.utcoffset() is None:
        raise ValueError("Thời điểm checkpoint phải có múi giờ.")
    return timestamp.astimezone(UTC)


def local_time(timestamp):
    return timestamp.astimezone(LOCAL).strftime("%H:%M:%S ngày %d/%m/%Y (UTC+7)")


def csv_bytes(rows, fields):
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fields)
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue().encode("utf-8-sig")


def publish(destination, files, *, readonly=False):
    """Publish a complete bundle once and verify byte-for-byte on retries."""
    if not destination.exists():
        destination.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=destination.parent, prefix=".staging-") as temp:
            bundle = Path(temp) / "bundle"
            bundle.mkdir()
            for name, data in files.items():
                path = bundle / name
                path.parent.mkdir(parents=True, exist_ok=True)
                storage.atomic_write(path, data)
                if readonly:
                    path.chmod(stat.S_IREAD)
            try:
                bundle.rename(destination)
            except OSError:
                if not destination.is_dir():
                    raise
    actual = {p.relative_to(destination).as_posix() for p in destination.rglob("*") if p.is_file()}
    if actual != set(files) or any((destination / name).read_bytes() != data
                                   for name, data in files.items()):
        raise ValueError(f"Gói đã tồn tại nhưng khác nội dung đã kiểm chứng: {destination}")


def checked_bytes(path, expected):
    data = path.read_bytes()
    if storage.sha(data) != expected:
        raise ValueError(f"SHA256 không khớp: {path.name}")
    return data


def index_rows(rows, count, name):
    indexed = {row["annotation_id"]: row for row in rows}
    if (len(rows) != count or len(indexed) != count
            or any(not re.fullmatch(r"ann_[a-f0-9]{24}", ident) for ident in indexed)):
        raise ValueError(f"{name} phải có đúng {count} annotation ID hợp lệ và duy nhất.")
    return indexed


def compare_rows(expected, actual, fields, name):
    if expected.keys() != actual.keys():
        raise ValueError(f"{name} không khớp tập annotation ID nguồn.")
    for ident, row in expected.items():
        if any(row[key] != actual[ident][key] for key in fields):
            raise ValueError(f"{name} có trường nguồn hoặc văn bản không khớp annotation ID {ident}.")


def outcome(row):
    return row["sentiment_label"] or row["annotation_status"]


def counts(values, categories):
    counter = Counter(values)
    return dict.fromkeys(categories, 0) | dict(counter)


def checked_decisions(rows):
    for row in rows:
        fields = {key: row[key] for key in storage.FIELDS}
        ident = row["annotation_id"]
        try:
            storage.validate_fields(fields)
            if (not fields["annotation_status"] or row["annotator_id"] != PERSON
                    or row["annotation_guideline_version"] != storage.GUIDELINE):
                raise ValueError("Thiếu quyết định, sai annotator hoặc sai hướng dẫn.")
        except ValueError as error:
            raise ValueError(f"Quyết định không hợp lệ tại {ident}. {error}") from error


def progress_check(progress, results, rows):
    if progress["results_sha256"] != storage.sha(results):
        raise ValueError("SHA256 của CSV kết quả không khớp báo cáo tiến độ.")
    if (progress["annotator_id"] != PERSON
            or progress["annotation_guideline_version"] != storage.GUIDELINE
            or progress["total"] != len(rows) or progress["completed"] != len(rows)
            or progress["pending"] != 0 or progress["draft_count"] != 0
            or progress["by_outcome"] != counts(map(outcome, rows), OUTCOMES)):
        raise ValueError("Báo cáo tiến độ không khớp với các quyết định hoàn tất.")
    return parse_time(progress["last_checkpoint_utc"])


def get_round1_inputs(project):
    task09 = project / "09_annotation_ui"
    task08 = project / "08_annotation"
    results = (task09 / "results" / CSV_NAME).read_bytes()
    progress_data = (task09 / "reports" / PROGRESS_NAME).read_bytes()
    progress = read_object(progress_data)
    if progress["results_sha256"] != storage.sha(results):
        raise ValueError("SHA256 của CSV Round 1 không khớp báo cáo tiến độ Tool 09. Dừng trước khi sao lưu.")
    rows = storage.read_csv(results)
    source = index_rows(rows, ROUND1_SIZE, "Round 1")
    checked_decisions(rows)
    completed_at = progress_check(progress, results, rows)

    sampling_data = (task08 / "sampling_manifest.json").read_bytes()
    sampling = read_object(sampling_data)
    if sampling["guideline_version"] != storage.GUIDELINE or sampling["pilot_rows"] != ROUND1_SIZE:
        raise ValueError("Manifest Task 08 không khớp phiên bản hướng dẫn hoặc số mẫu.")
    task08_files = {name: checked_bytes(task08 / name, sampling["outputs"][name]["sha256"])
                    for name in (storage.GUIDE_FILE, MASTER_NAME, TEMPLATE_NAME)}
    template = task08_files[TEMPLATE_NAME]
    if storage.sha(template) != progress["source_template_sha256"]:
        raise ValueError("CSV mẫu Task 08 không khớp SHA256 nguồn trong báo cáo Tool 09.")
    template_rows = storage.read_csv(template)
    compare_rows(source, index_rows(template_rows, ROUND1_SIZE, "Mẫu Task 08"),
                 storage.IMMUTABLE, "Mẫu Task 08")
    if any(row[key] for row in template_rows for key in storage.FIELDS):
        raise ValueError("CSV mẫu Task 08 có trường quyết định không trống.")

    # Project only the identifiers and unchanged text; other metadata is never used.
    master = csv.DictReader(io.StringIO(task08_files[MASTER_NAME].decode("utf-8-sig"), newline=""),
                            strict=True)
    master_fields = ("annotation_id", *storage.TEXT, "annotation_guideline_version")
    if not set(master_fields).issubset(master.fieldnames or ()):
        raise ValueError("Master Task 08 thiếu trường nguồn bắt buộc.")
    master_rows = [{key: row[key] for key in master_fields} for row in master]
    compare_rows(source, index_rows(master_rows, ROUND1_SIZE, "Master Task 08"),
                 master_fields, "Master Task 08")
    inputs = {f"08_annotation/{name}": storage.sha(data) for name, data in task08_files.items()}
    inputs["08_annotation/sampling_manifest.json"] = storage.sha(sampling_data)
    return source, results, progress_data, completed_at, task08_files[storage.GUIDE_FILE], inputs


def seeded_rank(stream, ident):
    return storage.sha(f"{SEED}|{stream}|{ident}".encode("ascii")), ident


def challenge_tier(row):
    confidence = row["annotation_confidence"]
    if confidence == "low":
        return 0
    if row["mixed_sentiment"] == "true":
        return 1
    if confidence == "medium":
        return 2
    return 3 if hard_text(row) else None


def sample_round2(source):
    random_ids = sorted(source, key=lambda ident: seeded_rank("random", ident))[:RANDOM_SIZE]
    candidates = {ident: challenge_tier(source[ident]) for ident in source.keys() - set(random_ids)}
    eligible = [ident for ident, tier in candidates.items() if tier is not None]
    if len(eligible) < CHALLENGE_SIZE:
        raise ValueError("Không đủ ID phù hợp để bổ sung ca khó.")
    enriched_ids = sorted(eligible, key=lambda ident: (candidates[ident],
                                                       seeded_rank("challenge", ident)))[:CHALLENGE_SIZE]
    groups = dict.fromkeys(random_ids, "random") | dict.fromkeys(enriched_ids, "enriched")
    return {ident: groups[ident] for ident in sorted(groups, key=lambda ident: seeded_rank("display", ident))}


def blind_rows(source, ids):
    return [{key: source[ident][key] if key in storage.IMMUTABLE else "" for key in storage.BLIND}
            for ident in ids]


def prepare(project, work):
    source, results, progress, checkpoint, guide, inputs = get_round1_inputs(project)
    protocol_dir = work / "protocol"
    manifest_path = protocol_dir / "round1_frozen" / "freeze_manifest.json"
    frozen_at = (read_object(manifest_path.read_bytes())["frozen_at_utc"]
                 if manifest_path.exists() else datetime.now(UTC).isoformat())
    starts = (checkpoint + timedelta(days=7)).isoformat()
    sampling = sample_round2(source)
    blind = csv_bytes(blind_rows(source, sampling), storage.BLIND)
    blind_manifest = {
        "annotator_id": PERSON, "guideline_version": storage.GUIDELINE, "rows": ROUND2_SIZE,
        "template_sha256": storage.sha(blind), "guideline_sha256": storage.sha(guide),
        "earliest_round2_utc": starts,
    }
    private = {
        "seed": SEED, "random_count": RANDOM_SIZE, "enriched_count": CHALLENGE_SIZE,
        "method": "Rank IDs by SHA256('seed|stream|id'); separate random, challenge and display streams.",
        "enrichment_priority": ["low confidence", "mixed true", "medium confidence", "hard text"],
        "display_order": [dict(annotation_id=ident, sample_type=group) for ident, group in sampling.items()],
    }
    private_data = storage.json_bytes(private)
    summary = {
        "status": "round1_frozen_round2_pending", "annotator_id": PERSON,
        "guideline_version": storage.GUIDELINE, "frozen_at_utc": frozen_at,
        "round1_last_checkpoint_utc": checkpoint.isoformat(), "earliest_round2_utc": starts,
        "row_count": len(source), "annotation_ids": list(source),
        "by_outcome": counts(map(outcome, source.values()), OUTCOMES),
        "by_confidence": counts((row["annotation_confidence"] for row in source.values()), CONFIDENCE),
        "by_mixed": counts((row["mixed_sentiment"] or "unset" for row in source.values()),
                           ("true", "false", "unset")),
        "source_sha256": inputs | {
            f"09_annotation_ui/results/{CSV_NAME}": storage.sha(results),
            f"09_annotation_ui/reports/{PROGRESS_NAME}": storage.sha(progress),
        },
        "round2_blind_sha256": storage.sha(blind), "round2_sampling_sha256": storage.sha(private_data),
    }
    publish(protocol_dir, {
        f"round1_frozen/{CSV_NAME}": results,
        f"round1_frozen/{PROGRESS_NAME}": progress,
        "round1_frozen/freeze_manifest.json": storage.json_bytes(summary),
        f"round2_blind/{BLIND_NAME}": blind,
        f"round2_blind/{storage.GUIDE_FILE}": guide,
        "round2_blind/manifest.json": storage.json_bytes(blind_manifest),
        "internal/round2_sampling.json": private_data,
    }, readonly=True)
    return summary


def load_round2_pilot(work):
    blind_dir = work / "protocol" / "round2_blind"
    manifest = read_object((blind_dir / "manifest.json").read_bytes())
    if (manifest["annotator_id"] != PERSON or manifest["guideline_version"] != storage.GUIDELINE
            or manifest["rows"] != ROUND2_SIZE):
        raise ValueError("Manifest gán lại không đúng annotator, số mẫu hoặc phiên bản hướng dẫn.")
    data = checked_bytes(blind_dir / BLIND_NAME, manifest["template_sha256"])
    guideline = blind_dir / storage.GUIDE_FILE
    checked_bytes(guideline, manifest["guideline_sha256"])
    rows = storage.read_csv(data)
    index_rows(rows, ROUND2_SIZE, "Mẫu Round 2")
    if any(row["annotator_id"] != PERSON or row["annotation_guideline_version"] != storage.GUIDELINE
           or any(row[key] for key in storage.FIELDS) for row in rows):
        raise ValueError("CSV Round 2 không đúng annotator, phiên bản hoặc có trường quyết định điền sẵn.")
    return storage.Pilot(PERSON, tuple(rows), manifest["template_sha256"], guideline), parse_time(
        manifest["earliest_round2_utc"])


def load_frozen(work, pilot, starts):
    folder = work / "protocol" / "round1_frozen"
    summary = read_object((folder / "freeze_manifest.json").read_bytes())
    hashes = summary["source_sha256"]
    data = checked_bytes(folder / CSV_NAME, hashes[f"09_annotation_ui/results/{CSV_NAME}"])
    progress = read_object(checked_bytes(folder / PROGRESS_NAME,
                                        hashes[f"09_annotation_ui/reports/{PROGRESS_NAME}"]))
    rows = storage.read_csv(data)
    source = index_rows(rows, ROUND1_SIZE, "Round 1 đóng băng")
    checked_decisions(rows)
    checkpoint = progress_check(progress, data, rows)
    if (summary["annotation_ids"] != list(source) or summary["round2_blind_sha256"] != pilot.template_sha
            or parse_time(summary["earliest_round2_utc"]) != starts
            or starts != checkpoint + timedelta(days=7)
            or storage.sha(pilot.guideline_path.read_bytes()) != hashes[f"08_annotation/{storage.GUIDE_FILE}"]):
        raise ValueError("Dấu vết Round 1 và gói Round 2 không khớp nhau.")
    path = work / "protocol" / "internal" / "round2_sampling.json"
    sampling = read_object(checked_bytes(path, summary["round2_sampling_sha256"]))
    entries = sampling["display_order"]
    ordered = [entry["annotation_id"] for entry in entries]
    groups = {entry["annotation_id"]: entry["sample_type"] for entry in entries}
    if (groups != sample_round2(source) or ordered != [row["annotation_id"] for row in pilot.rows]
            or list(pilot.rows) != blind_rows(source, ordered)):
        raise ValueError("Sai ID nguồn, thứ tự, văn bản hoặc nhóm lấy mẫu Round 2.")
    return source, groups, storage.sha(data)


def require_wait(starts, now=None):
    if (now if now is not None else datetime.now(UTC)) < starts:
        raise ValueError(f"Round 2 mở từ {local_time(starts)}, sau đủ 7 ngày kể từ checkpoint Round 1.")


def early_interval_type(checkpoint, opened):
    if checkpoint.astimezone(LOCAL).date() == opened.astimezone(LOCAL).date():
        return "same_day"
    return "early_reannotation"


class EarlyStore(storage.Store):
    def __init__(self, base, pilot, scheduled_start):
        self.scheduled_start = scheduled_start
        self.round1_checkpoint = scheduled_start - timedelta(days=7)
        super().__init__(base, pilot)

    def validate_state(self, state):
        super().validate_state(state)
        try:
            opened = parse_time(state["round2_started_at_utc"])
            updated = parse_time(state["updated_at"])
            completed = state.get("round2_completed_at_utc")
            full = len(state["records"]) == len(self.ids)
            if (not self.round1_checkpoint <= opened < self.scheduled_start or opened > updated
                    or state["interval_type"] != early_interval_type(self.round1_checkpoint, opened)
                    or full != (completed is not None)
                    or (full and not opened <= parse_time(completed) <= updated)):
                raise ValueError("Thời gian phiên gán lại sớm không nhất quán.")
        except (KeyError, TypeError) as error:
            raise ValueError("Hồ sơ phiên gán lại sớm thiếu thời điểm hợp lệ.") from error

    def save_state(self, proposed):
        now = datetime.now(UTC)
        if self.state is None:
            if not self.round1_checkpoint <= now < self.scheduled_start:
                raise ValueError("Phiên sớm chỉ khởi tạo được từ checkpoint Round 1 đến trước mốc chờ 7 ngày.")
            proposed["round2_started_at_utc"] = now.isoformat()
            proposed["interval_type"] = early_interval_type(self.round1_checkpoint, now)
        elif len(proposed["records"]) == len(self.ids) and proposed["records"] != self.state["records"]:
            proposed["round2_completed_at_utc"] = now.isoformat()
        super().save_state(proposed)


def completed_round2(store, starts):
    state = store.checked_state(store.path.read_bytes())
    if len(state["records"]) < ROUND2_SIZE:
        raise ValueError(f"Đã lưu {len(state['records'])}/{ROUND2_SIZE} quyết định Round 2. Chưa đủ để phân tích.")
    if state["drafts"]:
        raise ValueError("Round 2 còn nháp chỉnh sửa. Hãy lưu hoặc khôi phục lựa chọn trước khi phân tích.")
    data = store.results.read_bytes()
    progress = read_object(store.progress.read_bytes())
    rows = storage.read_csv(data)
    decisions = index_rows(rows, ROUND2_SIZE, "Kết quả Round 2")
    expected = index_rows(list(store.pilot.rows), ROUND2_SIZE, "Mẫu Round 2")
    compare_rows(expected, decisions, storage.IMMUTABLE, "Kết quả Round 2")
    checked_decisions(rows)
    checkpoint = progress_check(progress, data, rows)
    if (progress["source_template_sha256"] != store.pilot.template_sha
            or checkpoint != parse_time(state["updated_at"]) or checkpoint < starts):
        raise ValueError("Round 2 sai checkpoint hoặc không khớp gói mẫu đã giao.")
    if any(state["records"][ident] != {key: row[key] for key in storage.FIELDS}
           for ident, row in decisions.items()):
        raise ValueError("Quyết định trong CSV Round 2 không khớp hồ sơ đã lưu theo ID.")
    return decisions, storage.sha(data), state
