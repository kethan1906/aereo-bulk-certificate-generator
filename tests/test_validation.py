"""Input validation: request-level (HTTP 422) and recipient-level (FAILED)."""

import pytest

from app.core.config import settings
from app.models import GenerationJob
from app.utils.validators import validate_recipient
from tests.helpers import JOBS_URL, get_job, make_payload, person, submit_job


def _without(key: str) -> dict:
    payload = make_payload()
    del payload[key]
    return payload


INVALID_REQUESTS = {
    "missing event_name": _without("event_name"),
    "blank event_name": make_payload(event_name="   "),
    "missing event_date": _without("event_date"),
    "malformed event_date": make_payload(event_date="not-a-date"),
    "missing issuer_name": _without("issuer_name"),
    "missing recipients": _without("recipients"),
    "empty recipients list": make_payload(recipients=[]),
    "recipient without email": make_payload(recipients=[{"name": "No Email"}]),
    "recipient name wrong type": make_payload(
        recipients=[{"name": 123, "email": "a@example.com"}]
    ),
    "too many recipients": make_payload(
        recipients=[person("Bulk Person")] * (settings.max_recipients_per_job + 1)
    ),
}


@pytest.mark.parametrize("payload", INVALID_REQUESTS.values(), ids=INVALID_REQUESTS.keys())
def test_invalid_request_is_rejected_with_422_and_creates_no_job(
    client, session_factory, payload
):
    response = client.post(JOBS_URL, json=payload)

    assert response.status_code == 422
    with session_factory() as db:
        assert db.query(GenerationJob).count() == 0


def test_invalid_recipients_are_marked_failed_and_valid_ones_still_succeed(client):
    recipients = [
        {"name": "", "email": "empty@example.com"},
        {"name": "Bad Email", "email": "not-an-email"},
        {"name": "శ్రీనివాస్", "email": "telugu@example.com"},
        {"name": "Valid Person", "email": "valid@example.com"},
    ]
    job_id = submit_job(client, make_payload(recipients))

    job = get_job(client, job_id)
    results = job["certificates"]

    assert [r["status"] for r in results] == ["FAILED", "FAILED", "FAILED", "SUCCESS"]
    assert "name must not be empty" in results[0]["error_message"]
    assert "not a valid email" in results[1]["error_message"]
    assert "cannot display" in results[2]["error_message"]
    assert results[3]["error_message"] is None
    assert job["status"] == "COMPLETED_WITH_ERRORS"
    assert (job["successful_count"], job["failed_count"]) == (1, 3)


@pytest.mark.parametrize(
    ("name", "email", "expected"),
    [
        ("John Doe", "john@example.com", None),
        ("José Müller", "jose@example.com", None),
        ("", "john@example.com", "Recipient name must not be empty."),
        ("   ", "john@example.com", "Recipient name must not be empty."),
        ("John", "john-at-example.com", "Recipient email is not a valid email address."),
        ("John", "john@example", "Recipient email is not a valid email address."),
        ("John", "", "Recipient email is not a valid email address."),
        ("A" * 101, "john@example.com", "Recipient name must be at most 100 characters."),
    ],
)
def test_validate_recipient(name, email, expected):
    assert validate_recipient(name, email) == expected


@pytest.mark.parametrize("field", ["event_name", "issuer_name"])
def test_unprintable_event_or_issuer_name_is_rejected_with_422(client, session_factory, field):
    """These fields appear on every certificate, so they are checked up front."""
    response = client.post(JOBS_URL, json=make_payload(**{field: "తెలుగు వర్క్‌షాప్"}))

    assert response.status_code == 422
    assert "certificate font cannot display" in response.text
    with session_factory() as db:
        assert db.query(GenerationJob).count() == 0


def test_duplicate_recipient_is_reported_and_first_copy_is_generated(client):
    recipients = [
        {"name": "John Doe", "email": "john@example.com"},
        {"name": "Jane Doe", "email": "jane@example.com"},
        {"name": "  john   DOE ", "email": "JOHN@example.com"},  # same person again
    ]
    job = get_job(client, submit_job(client, make_payload(recipients)))
    results = job["certificates"]

    assert [r["status"] for r in results] == ["SUCCESS", "SUCCESS", "FAILED"]
    assert results[2]["error_message"].startswith("Duplicate recipient")
    assert "position 1" in results[2]["error_message"]
    assert job["status"] == "COMPLETED_WITH_ERRORS"
    assert (job["successful_count"], job["failed_count"]) == (2, 1)


def test_same_name_with_different_email_is_not_a_duplicate(client):
    recipients = [
        {"name": "Priya Sharma", "email": "priya.s@example.com"},
        {"name": "Priya Sharma", "email": "priya.sharma@example.com"},
    ]
    job = get_job(client, submit_job(client, make_payload(recipients)))

    assert [r["status"] for r in job["certificates"]] == ["SUCCESS", "SUCCESS"]


def test_invalid_recipient_does_not_block_a_later_valid_copy(client):
    """Duplicate detection only compares valid recipients."""
    recipients = [
        {"name": "Ravi Kumar", "email": "not-an-email"},
        {"name": "Ravi Kumar", "email": "ravi@example.com"},
    ]
    job = get_job(client, submit_job(client, make_payload(recipients)))

    assert [r["status"] for r in job["certificates"]] == ["FAILED", "SUCCESS"]


def test_max_recipients_per_job_is_read_from_the_environment(monkeypatch):
    from app.core.config import Settings

    monkeypatch.setenv("MAX_RECIPIENTS_PER_JOB", "25")
    assert Settings().max_recipients_per_job == 25

    monkeypatch.setenv("MAX_RECIPIENTS_PER_JOB", "zero")
    with pytest.raises(ValueError, match="must be an integer"):
        Settings()

    monkeypatch.setenv("MAX_RECIPIENTS_PER_JOB", "0")
    with pytest.raises(ValueError, match="at least 1"):
        Settings()
