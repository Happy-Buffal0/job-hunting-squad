"""Local SQLite application registry backed by readable JSON application packages."""

from __future__ import annotations

import argparse
import calendar
import hashlib
import json
import os
import re
import sqlite3
import sys
from collections.abc import Iterable
from datetime import date, datetime, time, timedelta, tzinfo
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

REPO_ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = REPO_ROOT / "database" / "application-registry.sql"


class AmsterdamFallbackTimezone(tzinfo):
    """Europe/Amsterdam rules for systems without an IANA timezone database."""

    @staticmethod
    def _last_sunday(year: int, month: int) -> int:
        last_day = calendar.monthrange(year, month)[1]
        weekday = date(year, month, last_day).weekday()
        return last_day - ((weekday + 1) % 7)

    @classmethod
    def _local_dst_range(cls, year: int) -> tuple[datetime, datetime]:
        start = datetime(year, 3, cls._last_sunday(year, 3), 2)
        end = datetime(year, 10, cls._last_sunday(year, 10), 3)
        return start, end

    @classmethod
    def _utc_dst_range(cls, year: int) -> tuple[datetime, datetime]:
        start = datetime(year, 3, cls._last_sunday(year, 3), 1)
        end = datetime(year, 10, cls._last_sunday(year, 10), 1)
        return start, end

    def utcoffset(self, value: datetime | None) -> timedelta:
        return timedelta(hours=1) + self.dst(value)

    def dst(self, value: datetime | None) -> timedelta:
        if value is None:
            return timedelta(0)
        local = value.replace(tzinfo=None)
        start, end = self._local_dst_range(local.year)
        if end - timedelta(hours=1) <= local < end and value.fold:
            return timedelta(0)
        return timedelta(hours=1) if start <= local < end else timedelta(0)

    def tzname(self, value: datetime | None) -> str:
        return "CEST" if self.dst(value) else "CET"

    def fromutc(self, value: datetime) -> datetime:
        utc = value.replace(tzinfo=None)
        start, end = self._utc_dst_range(utc.year)
        daylight = start <= utc < end
        offset = timedelta(hours=2 if daylight else 1)
        fold = int(end <= utc < end + timedelta(hours=1))
        return (utc + offset).replace(tzinfo=self, fold=fold)


try:
    AMSTERDAM: tzinfo = ZoneInfo("Europe/Amsterdam")
except ZoneInfoNotFoundError:  # Windows commonly lacks the optional tzdata package.
    AMSTERDAM = AmsterdamFallbackTimezone()
APPLICATION_ID_PATTERN = re.compile(r"^APP-(?P<year>\d{4})-(?P<sequence>\d{3,})$")

ALLOWED_STATUSES = (
    "captured",
    "brief_ready",
    "drafting",
    "reviewing",
    "awaiting_content_approval",
    "rendered",
    "submitted",
    "interview",
    "offer",
    "rejected",
    "withdrawn",
    "closed",
)

QUEUE_STATUSES = (
    "queued",
    "active",
    "completed",
    "blocked",
    "cancelled",
)

BRIEF_PREPARED_STATUSES = frozenset(ALLOWED_STATUSES[1:])

DOCUMENT_ARTIFACTS = {
    "cv_content": "cv",
    "cover_letter": "cover_letter",
    "outreach": "outreach",
}


class RegistryError(RuntimeError):
    """Base error for registry operations."""


class RegistryConflictError(RegistryError):
    """Raised when SQLite and the JSON status snapshot disagree."""


def now_iso() -> str:
    """Return an Amsterdam timestamp with a stable second-level representation."""
    return datetime.now(AMSTERDAM).isoformat(timespec="seconds")


def file_hash(path: Path) -> str:
    """Return the SHA-256 digest for a file."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_json(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise RegistryError(f"Cannot read valid JSON from {path}: {error}") from error
    if not isinstance(payload, dict):
        raise RegistryError(f"Expected a JSON object in {path}")
    return payload


def write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    """Write formatted JSON through an adjacent temporary file."""
    temporary = path.with_name(f".{path.name}.registry-tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def write_text_atomic(path: Path, content: str) -> None:
    """Restore text through an adjacent temporary file."""
    temporary = path.with_name(f".{path.name}.registry-restore-tmp")
    temporary.write_text(content, encoding="utf-8")
    os.replace(temporary, path)


def read_local_env(path: Path, key: str) -> str | None:
    """Read one simple KEY=VALUE entry without adding a dotenv dependency."""
    if not path.exists():
        return None
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        if name.strip() == key:
            return value.strip().strip("\"'")
    return None


def resolve_data_dir(explicit: str | None) -> Path:
    value = explicit or os.environ.get("JOB_HUNTING_DATA_DIR")
    value = value or read_local_env(REPO_ROOT / ".env.local", "JOB_HUNTING_DATA_DIR")
    if not value:
        raise RegistryError(
            "Set JOB_HUNTING_DATA_DIR, add it to .env.local, or pass --data-dir."
        )
    data_dir = Path(value).expanduser().resolve()
    if not data_dir.is_dir():
        raise RegistryError(f"Data directory does not exist: {data_dir}")
    return data_dir


def resolve_database_path(data_dir: Path, explicit: str | None) -> Path:
    return Path(explicit).expanduser().resolve() if explicit else data_dir / "job-hunting.sqlite3"


def connect_database(database_path: Path) -> sqlite3.Connection:
    connection: sqlite3.Connection | None = None
    try:
        connection = sqlite3.connect(database_path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA journal_mode = WAL")
        connection.execute("PRAGMA busy_timeout = 5000")
        return connection
    except sqlite3.OperationalError as error:
        if connection is not None:
            connection.close()
        raise RegistryError(
            f"Cannot open the configured registry at {database_path}. "
            "Check directory access and SQLite WAL permissions. "
            f"SQLite reported: {error}"
        ) from error


def initialize_database(database_path: Path) -> None:
    database_path.parent.mkdir(parents=True, exist_ok=True)
    schema = SCHEMA_PATH.read_text(encoding="utf-8")
    with connect_database(database_path) as connection:
        connection.executescript(schema)


def ensure_initialized(connection: sqlite3.Connection) -> None:
    row = connection.execute(
        "SELECT value FROM registry_meta WHERE key = 'schema_version'"
    ).fetchone()
    if row is None or row["value"] != "2":
        raise RegistryError("Registry schema is missing or unsupported; run the init command.")


def relative_to_data(path: Path, data_dir: Path) -> str:
    resolved = path.resolve()
    try:
        return resolved.relative_to(data_dir.resolve()).as_posix()
    except ValueError:
        return str(resolved)


def resolve_stored_path(stored_path: str, data_dir: Path) -> Path:
    path = Path(stored_path)
    return path if path.is_absolute() else data_dir / path


def validate_application(payload: dict[str, Any], path: Path) -> None:
    application_id = payload.get("application_id")
    job = payload.get("job")
    if not isinstance(application_id, str) or not APPLICATION_ID_PATTERN.fullmatch(application_id):
        raise RegistryError(f"Invalid application_id in {path}: {application_id!r}")
    if not isinstance(job, dict) or not job.get("employer") or not job.get("role"):
        raise RegistryError(f"Missing job employer or role in {path}")
    status = payload.get("status")
    if status not in ALLOWED_STATUSES:
        raise RegistryError(f"Unsupported status in {path}: {status!r}")
    if not payload.get("created_at") or not payload.get("updated_at"):
        raise RegistryError(f"Missing created_at or updated_at in {path}")


def insert_event(
    connection: sqlite3.Connection,
    application_id: str,
    event_type: str,
    occurred_at: str,
    actor: str,
    previous_status: str | None = None,
    new_status: str | None = None,
    note: str | None = None,
    payload: dict[str, Any] | None = None,
) -> None:
    connection.execute(
        """
        INSERT INTO application_events (
            application_id, event_type, previous_status, new_status,
            occurred_at, actor, note, payload_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            application_id,
            event_type,
            previous_status,
            new_status,
            occurred_at,
            actor,
            note,
            json.dumps(payload, ensure_ascii=False) if payload is not None else None,
        ),
    )


def seed_historical_events(
    connection: sqlite3.Connection,
    application_id: str,
    payload: dict[str, Any],
) -> None:
    current_status = payload["status"]
    initial_status = "captured" if current_status != "captured" else current_status
    insert_event(
        connection,
        application_id,
        "application_created",
        payload["created_at"],
        "import",
        new_status=initial_status,
        note="Created from the preserved application record.",
    )
    if current_status == initial_status:
        return
    occurred_at = payload.get("submitted_at") or payload["updated_at"]
    event_type = "submitted" if current_status == "submitted" else "state_imported"
    insert_event(
        connection,
        application_id,
        event_type,
        occurred_at,
        "import",
        previous_status=initial_status,
        new_status=current_status,
        note="Intermediate historical transitions were not available in the JSON record.",
    )


def flatten_artifact_paths(value: Any, prefix: str = "") -> Iterable[tuple[str, str]]:
    if isinstance(value, str):
        yield prefix, value
    elif isinstance(value, dict):
        for key, child in value.items():
            child_prefix = f"{prefix}.{key}" if prefix else key
            yield from flatten_artifact_paths(child, child_prefix)


def index_artifacts(
    connection: sqlite3.Connection,
    data_dir: Path,
    application_path: Path,
    application_id: str,
    artifacts: dict[str, Any],
    synced_at: str,
) -> None:
    seen: set[str] = set()
    for artifact_key, stored_path in flatten_artifact_paths(artifacts):
        if not artifact_key or not stored_path:
            continue
        resolved = (application_path.parent / stored_path).resolve()
        seen.add(artifact_key)
        connection.execute(
            """
            INSERT INTO artifacts (
                application_id, artifact_key, relative_path, resolved_path, format,
                exists_on_disk, source_hash, last_seen_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(application_id, artifact_key) DO UPDATE SET
                relative_path = excluded.relative_path,
                resolved_path = excluded.resolved_path,
                format = excluded.format,
                exists_on_disk = excluded.exists_on_disk,
                source_hash = excluded.source_hash,
                last_seen_at = excluded.last_seen_at
            """,
            (
                application_id,
                artifact_key,
                stored_path,
                relative_to_data(resolved, data_dir),
                resolved.suffix.lower().lstrip(".") or None,
                int(resolved.is_file()),
                file_hash(resolved) if resolved.is_file() else None,
                synced_at,
            ),
        )
    if seen:
        placeholders = ",".join("?" for _ in seen)
        connection.execute(
            f"DELETE FROM artifacts WHERE application_id = ? "
            f"AND artifact_key NOT IN ({placeholders})",
            (application_id, *sorted(seen)),
        )
    else:
        connection.execute("DELETE FROM artifacts WHERE application_id = ?", (application_id,))


def index_document_versions(
    connection: sqlite3.Connection,
    data_dir: Path,
    application_path: Path,
    application_id: str,
    artifacts: dict[str, Any],
    synced_at: str,
) -> None:
    connection.execute(
        "DELETE FROM document_versions WHERE application_id = ?", (application_id,)
    )
    for artifact_key, document_type in DOCUMENT_ARTIFACTS.items():
        stored_path = artifacts.get(artifact_key)
        if not isinstance(stored_path, str):
            continue
        source_path = (application_path.parent / stored_path).resolve()
        if not source_path.is_file():
            continue
        document_version_id = None
        document_status = None
        if source_path.suffix.lower() == ".json":
            document = load_json(source_path)
            document_version_id = document.get("document_version_id")
            document_status = document.get("status")
        connection.execute(
            """
            INSERT INTO document_versions (
                application_id, document_type, source_path, document_version_id,
                document_status, source_hash, last_synced_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(application_id, document_type, source_path) DO UPDATE SET
                document_version_id = excluded.document_version_id,
                document_status = excluded.document_status,
                source_hash = excluded.source_hash,
                last_synced_at = excluded.last_synced_at
            """,
            (
                application_id,
                document_type,
                relative_to_data(source_path, data_dir),
                document_version_id,
                document_status,
                file_hash(source_path),
                synced_at,
            ),
        )


def index_review(
    connection: sqlite3.Connection,
    data_dir: Path,
    application_id: str,
    review_type: str,
    path: Path,
    synced_at: str,
) -> None:
    if not path.is_file():
        return
    review = load_json(path)
    scores = review.get("scores") if isinstance(review.get("scores"), dict) else {}
    connection.execute(
        """
        INSERT INTO review_summaries (
            application_id, review_type, iteration, status, recommendation,
            mandatory_requirement_coverage, preferred_requirement_coverage,
            evidence_strength, ats_keyword_alignment, recruiter_clarity,
            motivation_quality, source_path, source_hash, last_synced_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(application_id, review_type) DO UPDATE SET
            iteration = excluded.iteration,
            status = excluded.status,
            recommendation = excluded.recommendation,
            mandatory_requirement_coverage = excluded.mandatory_requirement_coverage,
            preferred_requirement_coverage = excluded.preferred_requirement_coverage,
            evidence_strength = excluded.evidence_strength,
            ats_keyword_alignment = excluded.ats_keyword_alignment,
            recruiter_clarity = excluded.recruiter_clarity,
            motivation_quality = excluded.motivation_quality,
            source_path = excluded.source_path,
            source_hash = excluded.source_hash,
            last_synced_at = excluded.last_synced_at
        """,
        (
            application_id,
            review_type,
            review.get("iteration"),
            review.get("status", "unknown"),
            review.get("recommendation"),
            scores.get("mandatory_requirement_coverage"),
            scores.get("preferred_requirement_coverage"),
            scores.get("evidence_strength"),
            scores.get("ats_keyword_alignment"),
            scores.get("recruiter_clarity"),
            scores.get("motivation_quality"),
            relative_to_data(path, data_dir),
            file_hash(path),
            synced_at,
        ),
    )


def mirror_database_status(
    application_path: Path,
    row: sqlite3.Row,
    synced_at: str,
) -> dict[str, Any]:
    payload = load_json(application_path)
    payload["status"] = row["current_status"]
    payload["updated_at"] = row["updated_at"]
    if row["submitted_at"]:
        payload["submitted_at"] = row["submitted_at"]
    payload["registry_snapshot"] = {
        "current_status": row["current_status"],
        "synced_at": synced_at,
    }
    write_json_atomic(application_path, payload)
    return payload


def import_application(
    connection: sqlite3.Connection,
    data_dir: Path,
    application_path: Path,
    conflict_policy: str = "error",
) -> str:
    payload = load_json(application_path)
    validate_application(payload, application_path)
    application_id = payload["application_id"]
    synced_at = now_iso()
    row = connection.execute(
        "SELECT * FROM applications WHERE application_id = ?", (application_id,)
    ).fetchone()

    if row is not None and row["current_status"] != payload["status"]:
        if conflict_policy == "error":
            raise RegistryConflictError(
                f"Status conflict for {application_id}: database={row['current_status']!r}, "
                f"json={payload['status']!r}. Re-run with --on-conflict prefer-db or prefer-json."
            )
        if conflict_policy == "prefer-db":
            payload = mirror_database_status(application_path, row, synced_at)
        elif conflict_policy == "prefer-json":
            previous_status = row["current_status"]
            connection.execute(
                """
                UPDATE applications
                SET current_status = ?, updated_at = ?, submitted_at = ?
                WHERE application_id = ?
                """,
                (
                    payload["status"],
                    payload["updated_at"],
                    payload.get("submitted_at"),
                    application_id,
                ),
            )
            insert_event(
                connection,
                application_id,
                "status_reconciled_from_json",
                synced_at,
                "import",
                previous_status=previous_status,
                new_status=payload["status"],
                note="Explicitly accepted JSON status during import.",
            )
        else:
            raise RegistryError(f"Unknown conflict policy: {conflict_policy}")

    payload["registry_snapshot"] = {
        "current_status": payload["status"],
        "synced_at": synced_at,
    }
    write_json_atomic(application_path, payload)

    job = payload["job"]
    source = payload.get("source") if isinstance(payload.get("source"), dict) else {}
    source_path = relative_to_data(application_path, data_dir)
    source_digest = file_hash(application_path)

    if row is None:
        connection.execute(
            """
            INSERT INTO applications (
                application_id, source_path, profile_version_id, employer, role,
                external_reference, location, source_url, current_status, created_at,
                updated_at, submitted_at, outcome, notes, source_hash, last_synced_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                application_id,
                source_path,
                payload.get("profile_version_id"),
                job["employer"],
                job["role"],
                job.get("external_reference"),
                job.get("location"),
                source.get("canonical_url") or source.get("original_url"),
                payload["status"],
                payload["created_at"],
                payload["updated_at"],
                payload.get("submitted_at"),
                None,
                None,
                source_digest,
                synced_at,
            ),
        )
        seed_historical_events(connection, application_id, payload)
    else:
        connection.execute(
            """
            UPDATE applications SET
                source_path = ?, profile_version_id = ?, employer = ?, role = ?,
                external_reference = ?, location = ?, source_url = ?,
                source_hash = ?, last_synced_at = ?
            WHERE application_id = ?
            """,
            (
                source_path,
                payload.get("profile_version_id"),
                job["employer"],
                job["role"],
                job.get("external_reference"),
                job.get("location"),
                source.get("canonical_url") or source.get("original_url"),
                source_digest,
                synced_at,
                application_id,
            ),
        )

    connection.execute(
        "UPDATE id_reservations SET consumed_at = ? WHERE application_id = ?",
        (synced_at, application_id),
    )
    artifacts = payload.get("artifacts") if isinstance(payload.get("artifacts"), dict) else {}
    index_artifacts(
        connection, data_dir, application_path, application_id, artifacts, synced_at
    )
    index_document_versions(
        connection, data_dir, application_path, application_id, artifacts, synced_at
    )
    connection.execute(
        "DELETE FROM review_summaries WHERE application_id = ?", (application_id,)
    )
    fit_review_path = artifacts.get("fit_review")
    final_review_path = artifacts.get("review")
    if isinstance(fit_review_path, str):
        index_review(
            connection,
            data_dir,
            application_id,
            "fit",
            (application_path.parent / fit_review_path).resolve(),
            synced_at,
        )
    if isinstance(final_review_path, str):
        index_review(
            connection,
            data_dir,
            application_id,
            "final",
            (application_path.parent / final_review_path).resolve(),
            synced_at,
        )
    connection.execute(
        """
        INSERT INTO sync_state (source_path, source_hash, last_synced_at)
        VALUES (?, ?, ?)
        ON CONFLICT(source_path) DO UPDATE SET
            source_hash = excluded.source_hash,
            last_synced_at = excluded.last_synced_at
        """,
        (source_path, source_digest, synced_at),
    )
    return application_id


def import_all(
    connection: sqlite3.Connection,
    data_dir: Path,
    conflict_policy: str = "error",
) -> list[str]:
    ensure_initialized(connection)
    application_paths = sorted((data_dir / "applications").glob("APP-*/application.json"))
    imported: list[str] = []
    with connection:
        for application_path in application_paths:
            imported.append(
                import_application(connection, data_dir, application_path, conflict_policy)
            )
    return imported


def next_application_id(connection: sqlite3.Connection, year: int) -> str:
    prefix = f"APP-{year}-"
    rows = connection.execute(
        """
        SELECT application_id FROM applications WHERE application_id LIKE ?
        UNION ALL
        SELECT application_id FROM id_reservations WHERE application_id LIKE ?
        """,
        (f"{prefix}%", f"{prefix}%"),
    ).fetchall()
    sequences = []
    for row in rows:
        match = APPLICATION_ID_PATTERN.fullmatch(row["application_id"])
        if match and int(match.group("year")) == year:
            sequences.append(int(match.group("sequence")))
    sequence = max(sequences, default=0) + 1
    return f"APP-{year}-{sequence:03d}"


def insert_id_reservation(
    connection: sqlite3.Connection,
    application_id: str,
    actor: str,
    reserved_at: str,
) -> None:
    connection.execute(
        """
        INSERT INTO id_reservations (application_id, reserved_at, reserved_by)
        VALUES (?, ?, ?)
        """,
        (application_id, reserved_at, actor),
    )


def reserve_application_id(
    connection: sqlite3.Connection,
    year: int,
    actor: str,
) -> str:
    ensure_initialized(connection)
    connection.execute("BEGIN IMMEDIATE")
    try:
        application_id = next_application_id(connection, year)
        insert_id_reservation(connection, application_id, actor, now_iso())
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    return application_id


def canonicalize_job_url(url: str) -> str:
    original = url.strip()
    if not original:
        raise RegistryError("Job URLs must not be empty")
    try:
        parsed = urlsplit(original)
        port = parsed.port
    except ValueError as error:
        raise RegistryError(f"Invalid job URL {url!r}: {error}") from error
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
        raise RegistryError(f"Job URL must be an absolute HTTP(S) URL: {url!r}")
    if parsed.username is not None or parsed.password is not None:
        raise RegistryError(f"Job URL must not contain credentials: {url!r}")

    scheme = parsed.scheme.lower()
    hostname = parsed.hostname.lower()
    if ":" in hostname and not hostname.startswith("["):
        hostname = f"[{hostname}]"
    default_port = (scheme == "http" and port == 80) or (scheme == "https" and port == 443)
    netloc = hostname if port is None or default_port else f"{hostname}:{port}"
    path = parsed.path or "/"
    return urlunsplit((scheme, netloc, path, parsed.query, ""))


def queue_item(connection: sqlite3.Connection, queue_id: int) -> sqlite3.Row:
    row = connection.execute(
        "SELECT * FROM application_queue WHERE queue_id = ?", (queue_id,)
    ).fetchone()
    if row is None:
        raise RegistryError(f"Unknown queue item: {queue_id}")
    return row


def enqueue_job_urls(
    connection: sqlite3.Connection,
    urls: list[str],
    actor: str,
    *,
    force: bool = False,
) -> list[dict[str, Any]]:
    ensure_initialized(connection)
    if not urls:
        raise RegistryError("At least one job URL is required")
    prepared = [(url.strip(), canonicalize_job_url(url)) for url in urls]
    canonical_urls = [canonical_url for _, canonical_url in prepared]
    if not force and len(set(canonical_urls)) != len(canonical_urls):
        raise RegistryError("The supplied batch contains duplicate job URLs")

    enqueued_at = now_iso()
    connection.execute("BEGIN IMMEDIATE")
    try:
        if not force:
            for canonical_url in canonical_urls:
                duplicate = connection.execute(
                    """
                    SELECT queue_id, status FROM application_queue
                    WHERE canonical_url = ? ORDER BY queue_id DESC LIMIT 1
                    """,
                    (canonical_url,),
                ).fetchone()
                if duplicate is not None:
                    raise RegistryError(
                        f"Job URL is already queue item {duplicate['queue_id']} "
                        f"({duplicate['status']}): {canonical_url}. "
                        "Use --force to enqueue it again."
                    )
            existing_applications: dict[str, str] = {}
            for application in connection.execute(
                "SELECT application_id, source_url FROM applications WHERE source_url IS NOT NULL"
            ).fetchall():
                try:
                    existing_url = canonicalize_job_url(application["source_url"])
                except RegistryError:
                    continue
                existing_applications.setdefault(existing_url, application["application_id"])
            for canonical_url in canonical_urls:
                application_id = existing_applications.get(canonical_url)
                if application_id is not None:
                    raise RegistryError(
                        f"Job URL is already registered as {application_id}: {canonical_url}. "
                        "Use --force to enqueue it again."
                    )

        queue_ids: list[int] = []
        for original_url, canonical_url in prepared:
            cursor = connection.execute(
                """
                INSERT INTO application_queue (
                    original_url, canonical_url, status, enqueued_at, enqueued_by,
                    updated_at
                ) VALUES (?, ?, 'queued', ?, ?, ?)
                """,
                (original_url, canonical_url, enqueued_at, actor, enqueued_at),
            )
            queue_ids.append(int(cursor.lastrowid))
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    return [dict(queue_item(connection, queue_id)) for queue_id in queue_ids]


def queue_list(
    connection: sqlite3.Connection,
    status: str | None = None,
) -> list[dict[str, Any]]:
    ensure_initialized(connection)
    if status is not None and status not in QUEUE_STATUSES:
        raise RegistryError(
            f"Unsupported queue status {status!r}; choose from {', '.join(QUEUE_STATUSES)}"
        )
    query = "SELECT * FROM application_queue"
    parameters: tuple[Any, ...] = ()
    if status is not None:
        query += " WHERE status = ?"
        parameters = (status,)
    query += " ORDER BY queue_id"
    return [dict(row) for row in connection.execute(query, parameters).fetchall()]


def claim_next_queue_item(
    connection: sqlite3.Connection,
    year: int,
    actor: str,
) -> dict[str, Any] | None:
    ensure_initialized(connection)
    claimed_at = now_iso()
    connection.execute("BEGIN IMMEDIATE")
    try:
        active = connection.execute(
            "SELECT queue_id FROM application_queue WHERE status = 'active'"
        ).fetchone()
        if active is not None:
            raise RegistryError(
                f"Queue item {active['queue_id']} is already active; complete or block it first."
            )
        row = connection.execute(
            """
            SELECT * FROM application_queue
            WHERE status = 'queued' ORDER BY queue_id LIMIT 1
            """
        ).fetchone()
        if row is None:
            connection.commit()
            return None

        application_id = row["application_id"]
        if application_id is None:
            application_id = next_application_id(connection, year)
            insert_id_reservation(connection, application_id, actor, claimed_at)
        else:
            reservation = connection.execute(
                "SELECT application_id FROM id_reservations WHERE application_id = ?",
                (application_id,),
            ).fetchone()
            if reservation is None:
                raise RegistryError(
                    f"Queue item {row['queue_id']} references missing reservation "
                    f"{application_id}."
                )

        connection.execute(
            """
            UPDATE application_queue
            SET status = 'active', application_id = ?, claimed_at = ?, updated_at = ?,
                attempts = attempts + 1, last_error = NULL
            WHERE queue_id = ?
            """,
            (application_id, claimed_at, claimed_at, row["queue_id"]),
        )
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    return dict(queue_item(connection, row["queue_id"]))


def complete_queue_item(connection: sqlite3.Connection, queue_id: int) -> None:
    ensure_initialized(connection)
    row = queue_item(connection, queue_id)
    if row["status"] != "active":
        raise RegistryError(f"Queue item {queue_id} is {row['status']}, not active")
    application_id = row["application_id"]
    if application_id is None:
        raise RegistryError(f"Active queue item {queue_id} has no reserved application ID")
    application = get_application(connection, application_id)
    if application["current_status"] not in BRIEF_PREPARED_STATUSES:
        raise RegistryError(
            f"Application {application_id} is {application['current_status']}; "
            "the queue item can complete only after the brief is ready."
        )
    completed_at = now_iso()
    with connection:
        connection.execute(
            """
            UPDATE application_queue
            SET status = 'completed', completed_at = ?, updated_at = ?
            WHERE queue_id = ?
            """,
            (completed_at, completed_at, queue_id),
        )


def block_queue_item(connection: sqlite3.Connection, queue_id: int, reason: str) -> None:
    ensure_initialized(connection)
    row = queue_item(connection, queue_id)
    if row["status"] != "active":
        raise RegistryError(f"Queue item {queue_id} is {row['status']}, not active")
    normalized_reason = reason.strip()
    if not normalized_reason:
        raise RegistryError("A blocked queue item requires a reason")
    blocked_at = now_iso()
    with connection:
        connection.execute(
            """
            UPDATE application_queue
            SET status = 'blocked', updated_at = ?, last_error = ?
            WHERE queue_id = ?
            """,
            (blocked_at, normalized_reason, queue_id),
        )


def retry_queue_item(connection: sqlite3.Connection, queue_id: int) -> None:
    ensure_initialized(connection)
    row = queue_item(connection, queue_id)
    if row["status"] != "blocked":
        raise RegistryError(f"Queue item {queue_id} is {row['status']}, not blocked")
    retried_at = now_iso()
    with connection:
        connection.execute(
            """
            UPDATE application_queue
            SET status = 'queued', claimed_at = NULL, updated_at = ?
            WHERE queue_id = ?
            """,
            (retried_at, queue_id),
        )


def cancel_queue_item(connection: sqlite3.Connection, queue_id: int) -> None:
    ensure_initialized(connection)
    row = queue_item(connection, queue_id)
    if row["status"] not in {"queued", "blocked"}:
        raise RegistryError(
            f"Queue item {queue_id} is {row['status']}; only queued or blocked items "
            "can be cancelled."
        )
    cancelled_at = now_iso()
    with connection:
        connection.execute(
            """
            UPDATE application_queue
            SET status = 'cancelled', updated_at = ? WHERE queue_id = ?
            """,
            (cancelled_at, queue_id),
        )


def get_application(connection: sqlite3.Connection, application_id: str) -> sqlite3.Row:
    row = connection.execute(
        "SELECT * FROM applications WHERE application_id = ?", (application_id,)
    ).fetchone()
    if row is None:
        raise RegistryError(f"Unknown application: {application_id}")
    return row


def set_status(
    connection: sqlite3.Connection,
    data_dir: Path,
    application_id: str,
    new_status: str,
    actor: str,
    note: str | None = None,
    occurred_at: str | None = None,
) -> bool:
    return bool(
        set_status_bulk(
            connection,
            data_dir,
            [application_id],
            new_status,
            actor,
            note,
            occurred_at,
        )
    )


def set_status_bulk(
    connection: sqlite3.Connection,
    data_dir: Path,
    application_ids: list[str],
    new_status: str,
    actor: str,
    note: str | None = None,
    occurred_at: str | None = None,
) -> list[str]:
    """Change multiple statuses atomically across SQLite and mirrored JSON files."""
    if new_status not in ALLOWED_STATUSES:
        raise RegistryError(
            f"Unsupported status {new_status!r}; choose from {', '.join(ALLOWED_STATUSES)}"
        )
    if not application_ids:
        raise RegistryError("At least one application ID is required")
    if len(set(application_ids)) != len(application_ids):
        raise RegistryError("Bulk status targets must be unique")
    changed_at = normalize_timestamp(occurred_at) if occurred_at else now_iso()
    prepared: list[tuple[sqlite3.Row, Path, str, dict[str, Any]]] = []
    for application_id in application_ids:
        row = get_application(connection, application_id)
        application_path = resolve_stored_path(row["source_path"], data_dir)
        original_text = application_path.read_text(encoding="utf-8")
        payload = load_json(application_path)
        if payload.get("status") != row["current_status"]:
            raise RegistryConflictError(
                f"Status conflict for {application_id}: database={row['current_status']!r}, "
                f"json={payload.get('status')!r}. Run import with an explicit conflict policy."
            )
        if row["current_status"] == new_status:
            continue
        payload["status"] = new_status
        payload["updated_at"] = changed_at
        if new_status == "submitted" and not payload.get("submitted_at"):
            payload["submitted_at"] = changed_at
            payload["submission"] = {
                "status": "submitted",
                "confirmed_by": actor,
                "confirmed_at": changed_at,
                "channel": None,
                "confirmation_reference": None,
            }
        payload["registry_snapshot"] = {
            "current_status": new_status,
            "synced_at": changed_at,
        }
        prepared.append((row, application_path, original_text, payload))

    if not prepared:
        return []

    connection.execute("BEGIN IMMEDIATE")
    written: list[tuple[Path, str]] = []
    try:
        for row, application_path, original_text, payload in prepared:
            write_json_atomic(application_path, payload)
            written.append((application_path, original_text))
            source_digest = file_hash(application_path)
            submitted_at = payload.get("submitted_at") or row["submitted_at"]
            application_id = row["application_id"]
            connection.execute(
                """
                UPDATE applications
                SET current_status = ?, updated_at = ?, submitted_at = ?,
                    source_hash = ?, last_synced_at = ?
                WHERE application_id = ?
                """,
                (
                    new_status,
                    changed_at,
                    submitted_at,
                    source_digest,
                    changed_at,
                    application_id,
                ),
            )
            insert_event(
                connection,
                application_id,
                new_status,
                changed_at,
                actor,
                previous_status=row["current_status"],
                new_status=new_status,
                note=note,
            )
            connection.execute(
                """
                INSERT INTO sync_state (source_path, source_hash, last_synced_at)
                VALUES (?, ?, ?)
                ON CONFLICT(source_path) DO UPDATE SET
                    source_hash = excluded.source_hash,
                    last_synced_at = excluded.last_synced_at
                """,
                (row["source_path"], source_digest, changed_at),
            )
        connection.commit()
    except Exception:
        connection.rollback()
        for application_path, original_text in written:
            write_text_atomic(application_path, original_text)
        raise
    return [row["application_id"] for row, *_ in prepared]


def normalize_timestamp(value: str | None, *, end_of_day: bool = False) -> str:
    if not value:
        return now_iso()
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            parsed_date = date.fromisoformat(value)
            chosen_time = time(23, 59, 59) if end_of_day else time(9, 0)
            parsed = datetime.combine(parsed_date, chosen_time, tzinfo=AMSTERDAM)
        else:
            parsed = datetime.fromisoformat(value)
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=AMSTERDAM)
            parsed = parsed.astimezone(AMSTERDAM)
    except ValueError as error:
        raise RegistryError(f"Invalid ISO date or timestamp: {value}") from error
    return parsed.isoformat(timespec="seconds")


def schedule_follow_up(
    connection: sqlite3.Connection,
    application_id: str,
    due_at: str,
    actor: str,
    note: str | None = None,
) -> int:
    get_application(connection, application_id)
    normalized_due_at = normalize_timestamp(due_at)
    created_at = now_iso()
    with connection:
        cursor = connection.execute(
            """
            INSERT INTO follow_ups (application_id, due_at, status, created_at, note)
            VALUES (?, ?, 'pending', ?, ?)
            """,
            (application_id, normalized_due_at, created_at, note),
        )
        follow_up_id = int(cursor.lastrowid)
        insert_event(
            connection,
            application_id,
            "follow_up_scheduled",
            created_at,
            actor,
            note=note,
            payload={"follow_up_id": follow_up_id, "due_at": normalized_due_at},
        )
    return follow_up_id


def complete_follow_up(
    connection: sqlite3.Connection,
    follow_up_id: int,
    actor: str,
    note: str | None = None,
) -> None:
    row = connection.execute(
        "SELECT * FROM follow_ups WHERE follow_up_id = ?", (follow_up_id,)
    ).fetchone()
    if row is None:
        raise RegistryError(f"Unknown follow-up: {follow_up_id}")
    if row["status"] != "pending":
        raise RegistryError(f"Follow-up {follow_up_id} is already {row['status']}")
    completed_at = now_iso()
    with connection:
        connection.execute(
            """
            UPDATE follow_ups SET status = 'completed', completed_at = ?
            WHERE follow_up_id = ?
            """,
            (completed_at, follow_up_id),
        )
        insert_event(
            connection,
            row["application_id"],
            "follow_up_completed",
            completed_at,
            actor,
            note=note,
            payload={"follow_up_id": follow_up_id},
        )


def due_follow_ups(connection: sqlite3.Connection, as_of: str | None) -> list[dict[str, Any]]:
    cutoff = datetime.fromisoformat(normalize_timestamp(as_of, end_of_day=True))
    rows = connection.execute(
        """
        SELECT f.*, a.employer, a.role
        FROM follow_ups f
        JOIN applications a USING (application_id)
        WHERE f.status = 'pending'
        ORDER BY f.due_at, f.follow_up_id
        """
    ).fetchall()
    return [dict(row) for row in rows if datetime.fromisoformat(row["due_at"]) <= cutoff]


def application_list(
    connection: sqlite3.Connection,
    status: str | None = None,
) -> list[dict[str, Any]]:
    query = """
        SELECT a.*,
            (SELECT MIN(f.due_at) FROM follow_ups f
             WHERE f.application_id = a.application_id AND f.status = 'pending')
             AS next_follow_up_at
        FROM applications a
    """
    parameters: tuple[Any, ...] = ()
    if status:
        query += " WHERE a.current_status = ?"
        parameters = (status,)
    query += " ORDER BY a.created_at DESC, a.application_id DESC"
    return [dict(row) for row in connection.execute(query, parameters).fetchall()]


def application_detail(
    connection: sqlite3.Connection,
    application_id: str,
) -> dict[str, Any]:
    application = dict(get_application(connection, application_id))
    queue = connection.execute(
        "SELECT * FROM application_queue WHERE application_id = ?", (application_id,)
    ).fetchone()
    application["queue"] = dict(queue) if queue is not None else None
    application["reviews"] = [
        dict(row)
        for row in connection.execute(
            "SELECT * FROM review_summaries WHERE application_id = ? ORDER BY review_type",
            (application_id,),
        ).fetchall()
    ]
    application["follow_ups"] = [
        dict(row)
        for row in connection.execute(
            "SELECT * FROM follow_ups WHERE application_id = ? ORDER BY due_at",
            (application_id,),
        ).fetchall()
    ]
    application["artifacts"] = [
        dict(row)
        for row in connection.execute(
            "SELECT * FROM artifacts WHERE application_id = ? ORDER BY artifact_key",
            (application_id,),
        ).fetchall()
    ]
    return application


def application_history(
    connection: sqlite3.Connection,
    application_id: str,
) -> list[dict[str, Any]]:
    get_application(connection, application_id)
    return [
        dict(row)
        for row in connection.execute(
            """
            SELECT * FROM application_events
            WHERE application_id = ? ORDER BY occurred_at, event_id
            """,
            (application_id,),
        ).fetchall()
    ]


def verification_summary(
    connection: sqlite3.Connection,
    application_id: str,
) -> dict[str, Any]:
    application = get_application(connection, application_id)
    latest_event = connection.execute(
        """
        SELECT event_type, previous_status, new_status, occurred_at, note
        FROM application_events
        WHERE application_id = ?
        ORDER BY occurred_at DESC, event_id DESC
        LIMIT 1
        """,
        (application_id,),
    ).fetchone()
    return {
        "application_id": application["application_id"],
        "employer": application["employer"],
        "role": application["role"],
        "current_status": application["current_status"],
        "latest_event": dict(latest_event) if latest_event is not None else None,
    }


def print_records(records: list[dict[str, Any]], json_output: bool) -> None:
    if json_output:
        print(json.dumps(records, ensure_ascii=False, indent=2))
        return
    if not records:
        print("No records found.")
        return
    columns = [
        column
        for column in (
            "queue_id",
            "application_id",
            "employer",
            "role",
            "status",
            "current_status",
            "canonical_url",
            "attempts",
            "last_error",
            "due_at",
        )
        if any(column in record for record in records)
    ]
    if not columns:
        print(json.dumps(records, ensure_ascii=False, indent=2))
        return
    widths = {
        column: max(len(column), *(len(str(record.get(column, ""))) for record in records))
        for column in columns
    }
    print("  ".join(column.ljust(widths[column]) for column in columns))
    print("  ".join("-" * widths[column] for column in columns))
    for record in records:
        print("  ".join(str(record.get(column, "")).ljust(widths[column]) for column in columns))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", help="Private job-hunting data directory")
    parser.add_argument("--db", help="SQLite database path; defaults inside the data directory")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("init", help="Create or migrate the private registry database")

    import_parser = subparsers.add_parser("import", help="Import or refresh JSON projections")
    import_parser.add_argument(
        "--on-conflict",
        choices=("error", "prefer-db", "prefer-json"),
        default="error",
    )

    reserve_parser = subparsers.add_parser("reserve-id", help="Reserve the next application ID")
    reserve_parser.add_argument("--year", type=int, default=datetime.now(AMSTERDAM).year)
    reserve_parser.add_argument("--actor", default="user")

    list_parser = subparsers.add_parser("list", help="List indexed applications")
    list_parser.add_argument("--status", choices=ALLOWED_STATUSES)
    list_parser.add_argument("--json", action="store_true", dest="json_output")

    show_parser = subparsers.add_parser("show", help="Show one application registry record")
    show_parser.add_argument("application_id")

    history_parser = subparsers.add_parser("history", help="Show an application timeline")
    history_parser.add_argument("application_id")

    verify_parser = subparsers.add_parser(
        "verify", help="Show concise status and latest-event verification"
    )
    verify_parser.add_argument("application_id")

    status_parser = subparsers.add_parser("set-status", help="Change lifecycle status")
    status_parser.add_argument("application_id")
    status_parser.add_argument("status", choices=ALLOWED_STATUSES)
    status_parser.add_argument("--actor", default="user")
    status_parser.add_argument("--note")
    status_parser.add_argument("--at", help="ISO date or timestamp; defaults to now")

    bulk_status_parser = subparsers.add_parser(
        "set-status-bulk", help="Atomically change lifecycle status for multiple applications"
    )
    bulk_status_parser.add_argument("status", choices=ALLOWED_STATUSES)
    bulk_status_parser.add_argument("application_ids", nargs="+")
    bulk_status_parser.add_argument("--actor", default="user")
    bulk_status_parser.add_argument("--note")
    bulk_status_parser.add_argument("--at", help="ISO date or timestamp; defaults to now")

    follow_up_parser = subparsers.add_parser("follow-up", help="Schedule a follow-up")
    follow_up_parser.add_argument("application_id")
    follow_up_parser.add_argument("due_at", help="ISO date or timestamp")
    follow_up_parser.add_argument("--actor", default="user")
    follow_up_parser.add_argument("--note")

    complete_parser = subparsers.add_parser(
        "complete-follow-up", help="Complete a scheduled follow-up"
    )
    complete_parser.add_argument("follow_up_id", type=int)
    complete_parser.add_argument("--actor", default="user")
    complete_parser.add_argument("--note")

    due_parser = subparsers.add_parser("due", help="List pending follow-ups that are due")
    due_parser.add_argument("--as-of", help="ISO date or timestamp; defaults to now")
    due_parser.add_argument("--json", action="store_true", dest="json_output")

    queue_add_parser = subparsers.add_parser(
        "queue-add", help="Add one or more job URLs to the interactive FIFO queue"
    )
    queue_add_parser.add_argument("urls", nargs="+")
    queue_add_parser.add_argument("--actor", default="user")
    queue_add_parser.add_argument(
        "--force", action="store_true", help="Allow a URL already present in queue history"
    )
    queue_add_parser.add_argument("--json", action="store_true", dest="json_output")

    queue_list_parser = subparsers.add_parser("queue-list", help="List job URL queue items")
    queue_list_parser.add_argument("--status", choices=QUEUE_STATUSES)
    queue_list_parser.add_argument("--json", action="store_true", dest="json_output")

    queue_claim_parser = subparsers.add_parser(
        "queue-claim", help="Claim the next queued URL and reserve its application ID"
    )
    queue_claim_parser.add_argument("--year", type=int, default=datetime.now(AMSTERDAM).year)
    queue_claim_parser.add_argument("--actor", default="codex")

    queue_complete_parser = subparsers.add_parser(
        "queue-complete", help="Complete an active queue item after its brief is ready"
    )
    queue_complete_parser.add_argument("queue_id", type=int)

    queue_block_parser = subparsers.add_parser(
        "queue-block", help="Block an active queue item without stopping the remaining queue"
    )
    queue_block_parser.add_argument("queue_id", type=int)
    queue_block_parser.add_argument("reason")

    queue_retry_parser = subparsers.add_parser(
        "queue-retry", help="Return a blocked queue item to the FIFO queue"
    )
    queue_retry_parser.add_argument("queue_id", type=int)

    queue_cancel_parser = subparsers.add_parser(
        "queue-cancel", help="Cancel a queued or blocked queue item"
    )
    queue_cancel_parser.add_argument("queue_id", type=int)
    return parser


def run(args: argparse.Namespace) -> int:
    data_dir = resolve_data_dir(args.data_dir)
    database_path = resolve_database_path(data_dir, args.db)
    if args.command == "init":
        initialize_database(database_path)
        print(f"Initialized registry: {database_path}")
        return 0
    if not database_path.is_file():
        raise RegistryError(f"Registry does not exist: {database_path}. Run init first.")

    with connect_database(database_path) as connection:
        ensure_initialized(connection)
        if args.command == "import":
            imported = import_all(connection, data_dir, args.on_conflict)
            print(f"Imported {len(imported)} application(s): {', '.join(imported)}")
        elif args.command == "reserve-id":
            print(reserve_application_id(connection, args.year, args.actor))
        elif args.command == "list":
            print_records(application_list(connection, args.status), args.json_output)
        elif args.command == "show":
            print(json.dumps(application_detail(connection, args.application_id), indent=2))
        elif args.command == "history":
            print(json.dumps(application_history(connection, args.application_id), indent=2))
        elif args.command == "verify":
            print(json.dumps(verification_summary(connection, args.application_id), indent=2))
        elif args.command == "set-status":
            changed = set_status(
                connection,
                data_dir,
                args.application_id,
                args.status,
                args.actor,
                args.note,
                args.at,
            )
            print("Status updated." if changed else "Status already matched; no event added.")
        elif args.command == "set-status-bulk":
            changed_ids = set_status_bulk(
                connection,
                data_dir,
                args.application_ids,
                args.status,
                args.actor,
                args.note,
                args.at,
            )
            if changed_ids:
                print(f"Status updated: {', '.join(changed_ids)}")
            else:
                print("Statuses already matched; no events added.")
        elif args.command == "follow-up":
            follow_up_id = schedule_follow_up(
                connection,
                args.application_id,
                args.due_at,
                args.actor,
                args.note,
            )
            print(f"Scheduled follow-up {follow_up_id}.")
        elif args.command == "complete-follow-up":
            complete_follow_up(
                connection, args.follow_up_id, args.actor, args.note
            )
            print(f"Completed follow-up {args.follow_up_id}.")
        elif args.command == "due":
            print_records(due_follow_ups(connection, args.as_of), args.json_output)
        elif args.command == "queue-add":
            records = enqueue_job_urls(
                connection, args.urls, args.actor, force=args.force
            )
            print_records(records, args.json_output)
        elif args.command == "queue-list":
            print_records(queue_list(connection, args.status), args.json_output)
        elif args.command == "queue-claim":
            record = claim_next_queue_item(connection, args.year, args.actor)
            if record is None:
                print("No queued job URLs.")
            else:
                print(json.dumps(record, ensure_ascii=False, indent=2))
        elif args.command == "queue-complete":
            complete_queue_item(connection, args.queue_id)
            print(f"Completed queue item {args.queue_id}.")
        elif args.command == "queue-block":
            block_queue_item(connection, args.queue_id, args.reason)
            print(f"Blocked queue item {args.queue_id}.")
        elif args.command == "queue-retry":
            retry_queue_item(connection, args.queue_id)
            print(f"Queued item {args.queue_id} for retry.")
        elif args.command == "queue-cancel":
            cancel_queue_item(connection, args.queue_id)
            print(f"Cancelled queue item {args.queue_id}.")
        else:  # pragma: no cover - argparse enforces the command set
            raise RegistryError(f"Unhandled command: {args.command}")
    return 0


def main() -> int:
    parser = build_parser()
    try:
        return run(parser.parse_args())
    except RegistryError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
