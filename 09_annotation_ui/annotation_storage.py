"""Validated input and recoverable per-annotator storage for Tool 09."""

from collections import Counter
from contextlib import contextmanager
from copy import deepcopy
import csv
from dataclasses import dataclass
from datetime import UTC, datetime
import hashlib
import io
import json
import os
from pathlib import Path
import re
import tempfile


GUIDELINE = "1.1"
TEXT = ("raw_comment", "clean_comment_basic", "clean_comment_teencode")
FIELDS = ("annotation_status", "sentiment_label", "annotation_confidence",
          "mixed_sentiment", "uncertainty_reason", "annotation_note")
BLIND = ("annotation_id", *TEXT, *FIELDS, "annotator_id", "annotation_guideline_version")
IMMUTABLE = tuple(k for k in BLIND if k not in FIELDS)
LABELS = ("Positive", "Neutral", "Negative")
STATUSES = ("labeled", "uncertain", "exclude")
FILTERS = ("all", "pending", *STATUSES, *LABELS)
EMPTY = dict.fromkeys(FIELDS, "")
GUIDE_FILE = "annotation_guidelines_v1.1.md"
SCHEMA_FILE = "annotation_schema_v1.1.json"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read_csv(data):
    reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
    if tuple(reader.fieldnames or ()) != BLIND:
        raise ValueError("Danh sách cột CSV không khớp schema gán nhãn v1.1.")
    rows = list(reader)
    if any(None in row or None in row.values() for row in rows):
        raise ValueError("CSV có dòng bị thiếu hoặc thừa cột.")
    return rows


@dataclass(frozen=True)
class Pilot:
    person: str
    rows: tuple
    template_sha: str
    guideline_path: Path


def load_pilot(folder, person):
    if person not in {"A", "B"}:
        raise ValueError("Annotator phải là A hoặc B.")
    template = f"pilot_annotator_{person}.csv"
    manifest_file = folder / f"pilot_annotator_{person}_manifest.json"
    try:
        manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
        if (manifest["annotator_id"] != person or manifest["guideline_version"] != GUIDELINE
                or manifest["template"]["name"] != template):
            raise ValueError("Manifest không khớp annotator hoặc phiên bản hướng dẫn v1.1.")
        template_data = (folder / template).read_bytes()
        template_sha = sha(template_data)
        if template_sha != manifest["template"]["sha256"]:
            raise ValueError("SHA256 của CSV nguồn không khớp manifest.")
        documents = {name: (folder / name).read_bytes() for name in (GUIDE_FILE, SCHEMA_FILE)}
        for name, data in documents.items():
            if sha(data) != manifest["documents"][name]["sha256"]:
                raise ValueError(f"SHA256 của {name} không khớp manifest.")
        schema = json.loads(documents[SCHEMA_FILE])
        if (tuple(schema["required"]) != BLIND or set(schema["properties"]) != set(BLIND)
                or schema["properties"]["annotation_guideline_version"]["const"] != GUIDELINE):
            raise ValueError("Schema hướng dẫn không đúng phiên bản v1.1.")
        rows = read_csv(template_data)
        ids = [r["annotation_id"] for r in rows]
        if (len(rows) != 200 or len(rows) != manifest["template"]["rows"]
                or len(set(ids)) != len(rows) or set(ids) != set(manifest["text_sha256"])):
            raise ValueError("Pilot phải có đúng 200 annotation ID duy nhất khớp manifest.")
        for row in rows:
            ident = row["annotation_id"]
            if (not re.fullmatch(r"ann_[a-f0-9]{24}", ident)
                    or row["annotator_id"] != person or row["annotation_guideline_version"] != GUIDELINE
                    or any(row[k] for k in FIELDS)):
                raise ValueError(f"Dòng {ident} sai ID, phiên bản, annotator hoặc đã có dữ liệu.")
            hashes = {k: sha(row[k].encode("utf-8")) for k in TEXT}
            if hashes != manifest["text_sha256"][ident]:
                raise ValueError(f"Checksum văn bản không khớp tại {ident}.")
    except (KeyError, TypeError, AttributeError, UnicodeError, csv.Error) as error:
        raise ValueError("Gói mẫu có cấu trúc hoặc văn bản không hợp lệ.") from error
    return Pilot(person, tuple(rows), template_sha, folder / GUIDE_FILE)


def validate_fields(record, *, draft=False):
    if not isinstance(record, dict) or set(record) != set(FIELDS) or any(
            not isinstance(v, str) for v in record.values()):
        raise ValueError("Bản ghi gán nhãn thiếu trường hoặc sai kiểu dữ liệu.")
    status, label, confidence, mixed, reason, _ = (record[k] for k in FIELDS)
    if status not in ("", *STATUSES) or label not in ("", *LABELS):
        raise ValueError("Trạng thái hoặc nhãn không hợp lệ.")
    if (status == "labeled" and not label) or (status != "labeled" and label):
        raise ValueError("Trạng thái và nhãn cảm xúc không khớp.")
    if confidence not in ("", "high", "medium", "low") or mixed not in ("", "true", "false"):
        raise ValueError("Confidence hoặc mixed sentiment không hợp lệ.")
    if draft or not status:
        return
    if status in ("uncertain", "exclude") and not reason.strip():
        raise ValueError("Hãy nhập lý do cho Uncertain hoặc Exclude.")
    if not confidence:
        raise ValueError("Hãy chọn confidence high, medium hoặc low.")
    if status == "labeled" and not mixed:
        raise ValueError("Hãy chọn có hoặc không có cảm xúc hỗn hợp.")


def selected_filter(state, ident, filter_name):
    status = state["records"].get(ident, EMPTY)["annotation_status"]
    label = state["records"].get(ident, EMPTY)["sentiment_label"]
    return (filter_name == "all" or (filter_name == "pending" and not status)
            or filter_name == status or filter_name == label)


@contextmanager
def annotator_lock(path):
    with path.open("a+b") as handle:
        if handle.seek(0, os.SEEK_END) == 0:
            handle.write(b"\0")
            handle.flush()
        handle.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise OSError("Annotator này đang mở ở cửa sổ khác trong cùng thư mục kết quả.") from error
        # The OS releases the lock on close, including after forced termination.
        yield


def atomic_write(path, data):
    temp = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=f".{path.name}.",
                                         suffix=".tmp", delete=False) as handle:
            temp = Path(handle.name)
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        if temp.read_bytes() != data:
            raise OSError(f"Kiểm tra tệp tạm thất bại: {path.name}")
        os.replace(temp, path)
        if path.read_bytes() != data:
            raise OSError(f"Kiểm tra sau khi lưu thất bại: {path.name}")
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def json_bytes(payload):
    return (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


class Store:
    def __init__(self, base, pilot):
        self.pilot = pilot
        self.ids = tuple(r["annotation_id"] for r in pilot.rows)
        self.id_set = set(self.ids)
        for name in ("results", "reports", "state"):
            (base / name).mkdir(parents=True, exist_ok=True)
        person = pilot.person
        self.results = base / "results" / f"annotator_{person}.csv"
        self.progress = base / "reports" / f"annotator_{person}_progress.json"
        self.path = base / "state" / f"annotator_{person}.json"
        self.backup = self.path.with_suffix(".backup.json")
        self.lock = self.path.with_suffix(".lock")
        self.state = None

    def validate_state(self, state):
        if (not isinstance(state, dict) or state.get("version") != 1
                or state.get("annotator_id") != self.pilot.person
                or state.get("template_sha256") != self.pilot.template_sha
                or state.get("guideline_version") != GUIDELINE
                or state.get("current_id") not in self.id_set
                or state.get("filter") not in FILTERS):
            raise ValueError("Hồ sơ lưu khác annotator, pilot hoặc phiên bản.")
        if not isinstance(state.get("updated_at"), str):
            raise ValueError("Hồ sơ lưu thiếu thời điểm.")
        for name in ("records", "drafts"):
            data = state.get(name)
            if not isinstance(data, dict) or data.keys() - self.id_set:
                raise ValueError("Hồ sơ lưu chứa annotation ID không thuộc pilot này.")
            for record in data.values():
                validate_fields(record, draft=name == "drafts")
                if name == "records" and not record["annotation_status"]:
                    raise ValueError("Hồ sơ hoàn thành chứa trạng thái trống.")

    def checked_state(self, data):
        try:
            value = json.loads(data)
            self.validate_state(value)
            return value
        except (ValueError, TypeError) as error:
            raise ValueError(f"Hồ sơ lưu không hợp lệ. {error}") from error

    def load(self, recover=False):
        if self.path.exists():
            try:
                self.state = self.checked_state(self.path.read_bytes())
            except ValueError:
                if not recover:
                    raise ValueError("Hồ sơ lưu bị lỗi. Giữ nguyên tệp hiện có. "
                                     "Xem README trước khi chạy --recover-backup.") from None
        if self.state is None and self.backup.exists() and recover:
            data = self.backup.read_bytes()
            recovered = self.checked_state(data)
            if self.path.exists():
                preserve = self.path.with_suffix(
                    f".damaged-{datetime.now(UTC).strftime('%Y%m%dT%H%M%S%f')}.json")
                atomic_write(preserve, self.path.read_bytes())
            atomic_write(self.path, data)
            self.state = recovered
        if self.state is None:
            if any(p.exists() for p in (self.path, self.backup, self.results, self.progress)):
                raise ValueError("Thiếu hồ sơ lưu gốc. Giữ nguyên kết quả hiện có. Xem README.")
            self.save_state({
                "version": 1, "annotator_id": self.pilot.person,
                "template_sha256": self.pilot.template_sha, "guideline_version": GUIDELINE,
                "current_id": self.ids[0], "filter": "all", "records": {}, "drafts": {},
            })
        self.sync_exports()

    def save_state(self, proposed):
        proposed["updated_at"] = datetime.now(UTC).isoformat()
        self.validate_state(proposed)
        data = json_bytes(proposed)
        if self.path.exists():
            original = self.path.read_bytes()
            if self.checked_state(original) != self.state:
                raise ValueError("Hồ sơ trên đĩa đã thay đổi. Hãy kiểm tra trước khi lưu lại.")
            atomic_write(self.backup, original)
        atomic_write(self.path, data)
        self.state = self.checked_state(self.path.read_bytes())

    def draft(self, ident, record):
        validate_fields(record, draft=True)
        original = self.state["records"].get(ident, EMPTY)
        current = self.state["drafts"].get(ident, original)
        if record == current:
            return
        proposed = deepcopy(self.state)
        if record == original:
            proposed["drafts"].pop(ident, None)
        else:
            proposed["drafts"][ident] = record.copy()
        self.save_state(proposed)

    def commit(self, ident, record):
        validate_fields(record)
        if record["annotation_status"]:
            proposed = deepcopy(self.state)
            proposed["records"][ident] = record.copy()
            proposed["drafts"].pop(ident, None)
            if proposed != self.state:
                self.save_state(proposed)
        else:
            self.draft(ident, record)
        self.sync_exports()

    def position(self, ident, filter_name):
        if ident == self.state["current_id"] and filter_name == self.state["filter"]:
            return
        proposed = deepcopy(self.state)
        proposed.update(current_id=ident, filter=filter_name)
        self.save_state(proposed)

    def counts(self):
        result = Counter(row["sentiment_label"] or row["annotation_status"]
                         for row in self.state["records"].values())
        return {name: result[name] for name in (*LABELS, "uncertain", "exclude")}

    def sync_exports(self):
        records = self.state["records"]
        expected = [row | records.get(row["annotation_id"], {}) for row in self.pilot.rows]
        buffer = io.StringIO(newline="")
        writer = csv.DictWriter(buffer, BLIND)
        writer.writeheader()
        writer.writerows(expected)
        data = buffer.getvalue().encode("utf-8-sig")
        if not self.results.exists() or self.results.read_bytes() != data:
            atomic_write(self.results, data)
        if read_csv(self.results.read_bytes()) != expected:
            raise OSError("Kết quả CSV đọc lại không khớp hồ sơ và văn bản nguồn.")
        progress = {
            "annotator_id": self.pilot.person, "annotation_guideline_version": GUIDELINE,
            "total": len(expected), "completed": len(records), "pending": len(expected)-len(records),
            "by_outcome": self.counts(), "draft_count": len(self.state["drafts"]),
            "last_checkpoint_utc": self.state["updated_at"],
            "results_sha256": sha(data), "source_template_sha256": self.pilot.template_sha,
        }
        data = json_bytes(progress)
        if not self.progress.exists() or self.progress.read_bytes() != data:
            atomic_write(self.progress, data)
