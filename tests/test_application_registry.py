import json
import sqlite3
from datetime import datetime
from pathlib import Path

import pytest

from scripts.application_registry import (
    RegistryConflictError,
    RegistryError,
    application_detail,
    application_history,
    application_list,
    block_queue_item,
    cancel_queue_item,
    claim_next_queue_item,
    complete_follow_up,
    complete_queue_item,
    connect_database,
    due_follow_ups,
    enqueue_job_urls,
    import_all,
    initialize_database,
    queue_list,
    reserve_application_id,
    retry_queue_item,
    schedule_follow_up,
    set_status,
    set_status_bulk,
    verification_summary,
)


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def application_payload(
    application_id: str,
    *,
    status: str = "captured",
    artifacts: dict | None = None,
) -> dict:
    return {
        "schema_version": "1.0",
        "application_id": application_id,
        "created_at": "2026-07-16T09:00:00+02:00",
        "updated_at": "2026-07-16T09:00:00+02:00",
        "status": status,
        "profile_version_id": "PROFILE-TEST-V001",
        "source": {
            "original_url": "https://example.test/job",
            "canonical_url": "https://example.test/job",
        },
        "job": {
            "external_reference": "TEST-001",
            "employer": "Example Bank",
            "role": "Product Owner",
            "location": "Utrecht",
        },
        "workflow": {},
        "artifacts": artifacts or {},
    }


@pytest.fixture
def registry(tmp_path: Path):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    database_path = data_dir / "job-hunting.sqlite3"
    initialize_database(database_path)
    yield data_dir, database_path


def test_import_indexes_applications_reviews_and_artifacts(registry) -> None:
    data_dir, database_path = registry
    application_dir = data_dir / "applications" / "APP-2026-001"
    fit_review = {
        "status": "pass",
        "iteration": 2,
        "recommendation": "possible_match",
        "scores": {
            "mandatory_requirement_coverage": 70,
            "preferred_requirement_coverage": 20,
            "evidence_strength": 75,
            "ats_keyword_alignment": 68,
            "recruiter_clarity": 90,
            "motivation_quality": 88,
        },
    }
    write_json(application_dir / "fit-review.json", fit_review)
    write_json(
        application_dir / "application.json",
        application_payload(
            "APP-2026-001",
            artifacts={"fit_review": "fit-review.json"},
        ),
    )

    with connect_database(database_path) as connection:
        assert import_all(connection, data_dir) == ["APP-2026-001"]
        application = application_list(connection)[0]
        assert application["employer"] == "Example Bank"
        assert application["current_status"] == "captured"
        event = application_history(connection, "APP-2026-001")[0]
        assert event["event_type"] == "application_created"
        review = connection.execute("SELECT * FROM review_summaries").fetchone()
        assert review["recommendation"] == "possible_match"
        assert review["recruiter_clarity"] == 90
        artifact = connection.execute("SELECT * FROM artifacts").fetchone()
        assert artifact["artifact_key"] == "fit_review"
        assert artifact["exists_on_disk"] == 1

    mirrored = json.loads((application_dir / "application.json").read_text(encoding="utf-8"))
    assert mirrored["registry_snapshot"]["current_status"] == "captured"


def test_reserve_id_accounts_for_imports_and_prior_reservations(registry) -> None:
    data_dir, database_path = registry
    for sequence in (1, 2):
        application_id = f"APP-2026-{sequence:03d}"
        write_json(
            data_dir / "applications" / application_id / "application.json",
            application_payload(application_id),
        )

    with connect_database(database_path) as connection:
        import_all(connection, data_dir)
        assert reserve_application_id(connection, 2026, "test") == "APP-2026-003"
        assert reserve_application_id(connection, 2026, "test") == "APP-2026-004"


def test_queue_add_is_fifo_and_rejects_canonical_duplicates_atomically(registry) -> None:
    _, database_path = registry
    with connect_database(database_path) as connection:
        records = enqueue_job_urls(
            connection,
            [
                "HTTPS://Example.TEST:443/jobs/one#description",
                "https://example.test/jobs/two",
            ],
            "candidate",
        )
        assert [record["queue_id"] for record in records] == [1, 2]
        assert records[0]["canonical_url"] == "https://example.test/jobs/one"

        with pytest.raises(RegistryError, match="already queue item 1"):
            enqueue_job_urls(
                connection,
                ["https://example.test/jobs/three", "https://example.test/jobs/one"],
                "candidate",
            )
        assert [item["queue_id"] for item in queue_list(connection)] == [1, 2]

        duplicate = enqueue_job_urls(
            connection,
            ["https://example.test/jobs/one#apply"],
            "candidate",
            force=True,
        )
        assert duplicate[0]["queue_id"] == 3


def test_queue_add_rejects_url_already_registered_as_application(registry) -> None:
    data_dir, database_path = registry
    application_path = data_dir / "applications" / "APP-2026-001" / "application.json"
    write_json(application_path, application_payload("APP-2026-001"))

    with connect_database(database_path) as connection:
        import_all(connection, data_dir)
        with pytest.raises(RegistryError, match="already registered as APP-2026-001"):
            enqueue_job_urls(
                connection,
                ["https://example.test/job#description"],
                "candidate",
            )


def test_queue_claim_blocks_concurrent_work_and_retry_keeps_reserved_id(registry) -> None:
    _, database_path = registry
    with connect_database(database_path) as connection:
        enqueue_job_urls(
            connection,
            ["https://example.test/jobs/one", "https://example.test/jobs/two"],
            "candidate",
        )
        first = claim_next_queue_item(connection, 2026, "codex")
        assert first is not None
        assert first["queue_id"] == 1
        assert first["application_id"] == "APP-2026-001"
        assert first["attempts"] == 1

        with pytest.raises(RegistryError, match="already active"):
            claim_next_queue_item(connection, 2026, "codex")

        block_queue_item(connection, 1, "The employer page is unavailable.")
        second = claim_next_queue_item(connection, 2026, "codex")
        assert second is not None
        assert second["queue_id"] == 2
        assert second["application_id"] == "APP-2026-002"
        block_queue_item(connection, 2, "Waiting for a supplied description.")

        retry_queue_item(connection, 1)
        retried = claim_next_queue_item(connection, 2026, "codex")
        assert retried is not None
        assert retried["queue_id"] == 1
        assert retried["application_id"] == "APP-2026-001"
        assert retried["attempts"] == 2


def test_queue_complete_requires_linked_brief_ready_application(registry) -> None:
    data_dir, database_path = registry
    with connect_database(database_path) as connection:
        enqueue_job_urls(
            connection, ["https://example.test/jobs/one"], "candidate"
        )
        claimed = claim_next_queue_item(connection, 2026, "codex")
        assert claimed is not None
        application_id = claimed["application_id"]
        application_path = data_dir / "applications" / application_id / "application.json"
        write_json(application_path, application_payload(application_id))
        import_all(connection, data_dir)

        with pytest.raises(RegistryError, match="only after the brief is ready"):
            complete_queue_item(connection, claimed["queue_id"])

        set_status(
            connection,
            data_dir,
            application_id,
            "brief_ready",
            "codex",
        )
        complete_queue_item(connection, claimed["queue_id"])
        completed = queue_list(connection)[0]
        assert completed["status"] == "completed"
        assert completed["completed_at"] is not None
        assert application_detail(connection, application_id)["queue"]["queue_id"] == 1


def test_queue_cancel_is_limited_to_non_active_items(registry) -> None:
    _, database_path = registry
    with connect_database(database_path) as connection:
        enqueue_job_urls(
            connection,
            ["https://example.test/jobs/one", "https://example.test/jobs/two"],
            "candidate",
        )
        claim_next_queue_item(connection, 2026, "codex")
        with pytest.raises(RegistryError, match="only queued or blocked"):
            cancel_queue_item(connection, 1)

        cancel_queue_item(connection, 2)
        assert queue_list(connection, "cancelled")[0]["queue_id"] == 2


def test_initialize_migrates_a_version_one_registry(tmp_path: Path) -> None:
    database_path = tmp_path / "job-hunting.sqlite3"
    with sqlite3.connect(database_path) as connection:
        connection.executescript(
            """
            CREATE TABLE registry_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            INSERT INTO registry_meta (key, value) VALUES ('schema_version', '1');
            """
        )

    initialize_database(database_path)

    with connect_database(database_path) as connection:
        version = connection.execute(
            "SELECT value FROM registry_meta WHERE key = 'schema_version'"
        ).fetchone()
        queue_table = connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'application_queue'"
        ).fetchone()
        assert version["value"] == "2"
        assert queue_table["name"] == "application_queue"


def test_set_status_updates_database_json_and_timeline(registry) -> None:
    data_dir, database_path = registry
    application_path = data_dir / "applications" / "APP-2026-001" / "application.json"
    write_json(application_path, application_payload("APP-2026-001"))

    with connect_database(database_path) as connection:
        import_all(connection, data_dir)
        changed = set_status(
            connection,
            data_dir,
            "APP-2026-001",
            "submitted",
            "candidate",
            "Submitted through the employer portal.",
            "2026-07-17T10:30:00+02:00",
        )
        assert changed is True
        application = application_list(connection)[0]
        assert application["current_status"] == "submitted"
        assert application["submitted_at"] == "2026-07-17T10:30:00+02:00"
        history = application_history(connection, "APP-2026-001")
        assert [event["event_type"] for event in history] == [
            "application_created",
            "submitted",
        ]

    mirrored = json.loads(application_path.read_text(encoding="utf-8"))
    assert mirrored["status"] == "submitted"
    assert mirrored["submission"]["confirmed_by"] == "candidate"
    assert mirrored["registry_snapshot"]["current_status"] == "submitted"


def test_verification_summary_is_concise_and_includes_latest_event(registry) -> None:
    data_dir, database_path = registry
    application_path = data_dir / "applications" / "APP-2026-001" / "application.json"
    write_json(application_path, application_payload("APP-2026-001"))

    with connect_database(database_path) as connection:
        import_all(connection, data_dir)
        set_status(
            connection,
            data_dir,
            "APP-2026-001",
            "submitted",
            "candidate",
            "Candidate confirmed submission.",
            "2026-07-17T10:30:00+02:00",
        )
        summary = verification_summary(connection, "APP-2026-001")

    assert set(summary) == {
        "application_id",
        "employer",
        "role",
        "current_status",
        "latest_event",
    }
    assert summary["current_status"] == "submitted"
    assert summary["latest_event"] == {
        "event_type": "submitted",
        "previous_status": "captured",
        "new_status": "submitted",
        "occurred_at": "2026-07-17T10:30:00+02:00",
        "note": "Candidate confirmed submission.",
    }


def test_bulk_status_update_is_atomic_and_uses_one_timestamp(registry) -> None:
    data_dir, database_path = registry
    for sequence in (1, 2):
        application_id = f"APP-2026-{sequence:03d}"
        write_json(
            data_dir / "applications" / application_id / "application.json",
            application_payload(application_id),
        )

    with connect_database(database_path) as connection:
        import_all(connection, data_dir)
        changed = set_status_bulk(
            connection,
            data_dir,
            ["APP-2026-001", "APP-2026-002"],
            "submitted",
            "candidate",
            "Candidate confirmed both submissions.",
            "2026-07-17T11:00:00+02:00",
        )
        assert changed == ["APP-2026-001", "APP-2026-002"]
        applications = application_list(connection)
        assert {item["current_status"] for item in applications} == {"submitted"}
        assert {item["submitted_at"] for item in applications} == {
            "2026-07-17T11:00:00+02:00"
        }

    for sequence in (1, 2):
        payload = json.loads(
            (
                data_dir
                / "applications"
                / f"APP-2026-{sequence:03d}"
                / "application.json"
            ).read_text(encoding="utf-8")
        )
        assert payload["status"] == "submitted"
        assert payload["updated_at"] == "2026-07-17T11:00:00+02:00"


def test_bulk_status_validates_every_target_before_writing(registry) -> None:
    data_dir, database_path = registry
    application_path = data_dir / "applications" / "APP-2026-001" / "application.json"
    write_json(application_path, application_payload("APP-2026-001"))

    with connect_database(database_path) as connection:
        import_all(connection, data_dir)
        with pytest.raises(RegistryError, match="Unknown application: APP-2026-999"):
            set_status_bulk(
                connection,
                data_dir,
                ["APP-2026-001", "APP-2026-999"],
                "submitted",
                "candidate",
            )
        assert application_list(connection)[0]["current_status"] == "captured"

    payload = json.loads(application_path.read_text(encoding="utf-8"))
    assert payload["status"] == "captured"


def test_import_reports_status_conflict_and_can_prefer_database(registry) -> None:
    data_dir, database_path = registry
    application_path = data_dir / "applications" / "APP-2026-001" / "application.json"
    write_json(application_path, application_payload("APP-2026-001"))

    with connect_database(database_path) as connection:
        import_all(connection, data_dir)
        changed_payload = application_payload("APP-2026-001", status="reviewing")
        write_json(application_path, changed_payload)
        with pytest.raises(RegistryConflictError, match="Status conflict"):
            import_all(connection, data_dir)
        import_all(connection, data_dir, "prefer-db")

    mirrored = json.loads(application_path.read_text(encoding="utf-8"))
    assert mirrored["status"] == "captured"
    assert mirrored["registry_snapshot"]["current_status"] == "captured"


def test_follow_up_schedule_due_and_completion(registry) -> None:
    data_dir, database_path = registry
    application_path = data_dir / "applications" / "APP-2026-001" / "application.json"
    write_json(application_path, application_payload("APP-2026-001"))

    with connect_database(database_path) as connection:
        import_all(connection, data_dir)
        follow_up_id = schedule_follow_up(
            connection,
            "APP-2026-001",
            "2026-07-20",
            "candidate",
            "Check whether an update is available.",
        )
        due = due_follow_ups(connection, "2026-07-20")
        assert [item["follow_up_id"] for item in due] == [follow_up_id]
        assert datetime.fromisoformat(due[0]["due_at"]).hour == 9

        complete_follow_up(connection, follow_up_id, "candidate")
        assert due_follow_ups(connection, "2026-07-21") == []
        history = application_history(connection, "APP-2026-001")
        assert history[-2]["event_type"] == "follow_up_scheduled"
        assert history[-1]["event_type"] == "follow_up_completed"
