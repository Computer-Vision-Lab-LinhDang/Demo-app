import hashlib
import json
import shutil
import sqlite3
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional


class Enrollment:
    def __init__(
        self,
        id,
        subject_id,
        finger_id,
        sample_path,
        source_path,
        capture_mode,
        created_at,
        metadata,
    ):
        self.id = id
        self.subject_id = subject_id
        self.finger_id = finger_id
        self.sample_path = sample_path
        self.source_path = source_path
        self.capture_mode = capture_mode
        self.created_at = created_at
        self.metadata = metadata

    def as_dict(self):
        return {
            "id": self.id,
            "subject_id": self.subject_id,
            "finger_id": self.finger_id,
            "sample_path": str(self.sample_path),
            "source_path": self.source_path,
            "capture_mode": self.capture_mode,
            "created_at": self.created_at,
            "metadata": self.metadata,
        }


class EdgeStore:
    """Local edge state for raw samples and enrollment metadata."""

    def __init__(self, state_dir):
        self.state_dir = Path(state_dir).expanduser().resolve()
        self.db_path = self.state_dir / "edge_store.sqlite3"
        self.raw_dir = self.state_dir / "raw_samples"

    def init(self):
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.raw_dir.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS enrollments (
                    id TEXT PRIMARY KEY,
                    subject_id TEXT NOT NULL,
                    finger_id TEXT NOT NULL,
                    sample_path TEXT NOT NULL,
                    source_path TEXT NOT NULL,
                    capture_mode TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    metadata_json TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_enrollments_subject_finger
                ON enrollments(subject_id, finger_id)
                """
            )

    def register_sample(
        self,
        image_path,
        subject_id,
        finger_id,
        capture_mode="mock_file",
        sample_id=None,
        metadata=None,
        copy_raw=True,
    ):
        self.init()
        src = Path(image_path).expanduser().resolve()
        if not src.is_file():
            raise FileNotFoundError(f"Sample image does not exist: {src}")

        now = time.time()
        enrollment_id = sample_id or self._make_sample_id(src, subject_id, finger_id, now)
        suffix = src.suffix.lower() or ".png"
        dst_dir = self.raw_dir / _safe_name(subject_id) / _safe_name(finger_id)
        dst_dir.mkdir(parents=True, exist_ok=True)
        dst = dst_dir / f"{_safe_name(enrollment_id)}{suffix}"

        if copy_raw:
            shutil.copy2(src, dst)
        else:
            if dst.exists() or dst.is_symlink():
                dst.unlink()
            dst.symlink_to(src)

        row = Enrollment(
            id=enrollment_id,
            subject_id=subject_id,
            finger_id=finger_id,
            sample_path=dst,
            source_path=str(src),
            capture_mode=capture_mode,
            created_at=now,
            metadata=metadata or {},
        )
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO enrollments(
                    id, subject_id, finger_id, sample_path, source_path,
                    capture_mode, created_at, metadata_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    row.id,
                    row.subject_id,
                    row.finger_id,
                    str(row.sample_path),
                    row.source_path,
                    row.capture_mode,
                    row.created_at,
                    json.dumps(row.metadata, sort_keys=True),
                ),
            )
        return row

    def list_enrollments(
        self,
        subject_id=None,
        finger_id=None,
    ):
        self.init()
        clauses = []
        params = []
        if subject_id:
            clauses.append("subject_id = ?")
            params.append(subject_id)
        if finger_id:
            clauses.append("finger_id = ?")
            params.append(finger_id)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        query = f"""
            SELECT id, subject_id, finger_id, sample_path, source_path,
                   capture_mode, created_at, metadata_json
            FROM enrollments
            {where}
            ORDER BY created_at DESC
        """
        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [self._row_to_enrollment(row) for row in rows]

    def _connect(self):
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    @staticmethod
    def _row_to_enrollment(row):
        return Enrollment(
            id=row["id"],
            subject_id=row["subject_id"],
            finger_id=row["finger_id"],
            sample_path=Path(row["sample_path"]),
            source_path=row["source_path"],
            capture_mode=row["capture_mode"],
            created_at=float(row["created_at"]),
            metadata=json.loads(row["metadata_json"]),
        )

    @staticmethod
    def _make_sample_id(src, subject_id, finger_id, created_at):
        digest = hashlib.sha256()
        digest.update(str(src).encode("utf-8"))
        digest.update(str(src.stat().st_mtime_ns).encode("ascii"))
        digest.update(str(src.stat().st_size).encode("ascii"))
        digest.update(str(created_at).encode("ascii"))
        return f"{_safe_name(subject_id)}_{_safe_name(finger_id)}_{digest.hexdigest()[:12]}"


def enrollments_as_dicts(enrollments):
    return [enrollment.as_dict() for enrollment in enrollments]


def _safe_name(value):
    safe = []
    for char in value:
        if char.isalnum() or char in ("-", "_", "."):
            safe.append(char)
        else:
            safe.append("_")
    result = "".join(safe).strip("._")
    return result or "value"
