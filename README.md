# AEREO Bulk Certificate Generator API

A backend API that accepts **one request containing many recipients**, generates a PDF certificate for every valid recipient from a single predefined template, tracks progress per job, and lets the client download each certificate.

Built for the AEREO Software Development Intern backend assignment.

## Overview

An organization finishes an event or course and wants certificates for hundreds of participants. Instead of calling the API once per person, the client sends **one** request with the event details and the full recipient list. The API:

1. validates the request,
2. stores a *generation job* and one *certificate record* per recipient,
3. generates the PDFs in a background task,
4. exposes job progress and per-recipient results,
5. serves each generated PDF for download.

A problem with one recipient never stops the others.

## Features

- Bulk generation: one `POST` creates a job for up to 1000 recipients (configurable).
- Request validation with Pydantic (HTTP 422 on malformed requests).
- Per-recipient validation (empty name, invalid email, unsupported characters). Invalid recipients are recorded as `FAILED` with a reason; valid recipients are still generated.
- Background processing with FastAPI `BackgroundTasks` (the `POST` returns `202 Accepted` immediately).
- Isolated failures: each certificate is generated inside its own `try/except`.
- Live progress: counts and `progress_percent` are updated after every certificate.
- One professional landscape A4 certificate template (title, recipient, event, date, issuer, certificate ID).
- PDF download endpoint.
- Automated tests with pytest (temporary database and folder per test).
- Interactive Swagger UI at `/docs`.

## Tech Stack

| Purpose | Technology |
| --- | --- |
| Language | Python 3.10+ |
| Web framework | FastAPI |
| Validation | Pydantic v2 |
| ORM | SQLAlchemy 2.0 |
| Database | SQLite (local development) |
| PDF generation | ReportLab |
| Server | Uvicorn |
| Tests | pytest + httpx (FastAPI `TestClient`) |

## Architecture

```
Client
  -> FastAPI route          (app/api/routes)        HTTP in / HTTP out
  -> Pydantic schema        (app/schemas)           validates request shape
  -> Service layer          (app/services)          business logic
  -> Repository layer       (app/repositories)      database queries
  -> SQLAlchemy models      (app/models)            tables
  -> PDF service + template (app/services, app/templates) creates the PDF
  -> generated/<job_id>/<certificate_id>.pdf
```

| Layer | Responsibility |
| --- | --- |
| Routes | Receive HTTP requests, call the service, return responses. No business logic. |
| Schemas | Describe and validate request/response JSON. |
| Services | Decide *what happens*: create jobs, process recipients, set statuses, handle failures. |
| Repositories | Run SQL through SQLAlchemy. They never commit; the service owns the transaction. |
| Models | Define the tables. |
| Template / PDF service | Draw the certificate and write the file. |
| Core / DB | Settings, exceptions, error handlers, engine and sessions. |

## Project Structure

```
.
├── app/
│   ├── main.py                    # FastAPI app, startup, error handlers
│   ├── api/
│   │   ├── deps.py                # dependency providers (db session, settings)
│   │   ├── router.py              # mounts routes under /api/v1
│   │   └── routes/
│   │       ├── generation_jobs.py # POST/GET generation jobs
│   │       └── certificates.py    # GET certificate PDF
│   ├── core/
│   │   ├── config.py              # Settings (env vars with defaults)
│   │   ├── exceptions.py          # AppError and subclasses
│   │   └── error_handlers.py      # exceptions -> JSON responses
│   ├── db/
│   │   ├── base.py                # SQLAlchemy declarative Base
│   │   └── session.py             # engine, session factory, init_db
│   ├── models/                    # GenerationJob, Certificate, enums
│   ├── schemas/generation_job.py  # Pydantic request/response models
│   ├── repositories/              # database access
│   ├── services/
│   │   ├── generation_service.py      # create/process/read jobs
│   │   └── certificate_pdf_service.py # writes one PDF to disk
│   ├── templates/certificate_template.py  # the single certificate design
│   └── utils/                     # validators.py, time_utils.py
├── generated/                     # PDFs are written here (git-ignored)
├── tests/
├── requirements.txt
├── pytest.ini
└── README.md
```

## Database Design

Two tables with a one-to-many relationship.

**generation_jobs** - one row per bulk request

| Column | Meaning |
| --- | --- |
| id (PK) | UUID string |
| event_name, event_date, issuer_name | Certificate information shared by all recipients |
| status | `PENDING`, `PROCESSING`, `COMPLETED`, `COMPLETED_WITH_ERRORS`, `FAILED` |
| total_recipients, successful_count, failed_count | Progress counters |
| created_at, updated_at, completed_at | Timestamps |

**certificates** - one row per recipient

| Column | Meaning |
| --- | --- |
| id (PK) | UUID string (also printed on the PDF) |
| job_id (FK -> generation_jobs.id) | Owning job |
| position | Order of the recipient in the request |
| recipient_name, recipient_email | Recipient data as submitted |
| status | `PENDING`, `SUCCESS`, `FAILED` |
| file_path | PDF path relative to `generated/` (NULL until success) |
| error_message | Why it failed (NULL otherwise) |
| created_at | Timestamp |

**Why two tables?** Job-level data (event, issuer, counters) exists once per request, while recipient-level data (name, email, result, file, error) exists once per person. Keeping them separate avoids repeating the event details on every row and lets each recipient have its own status and error. That per-recipient status is what makes partial failure reportable.

## API Endpoints

Base path: `/api/v1`. Interactive docs: `http://127.0.0.1:8000/docs`.

### 1. Create a generation job

- **Method / URL:** `POST /api/v1/generation-jobs`
- **Purpose:** Submit event details and a list of recipients. Returns immediately; certificates are generated in the background.

Request:

```json
{
  "event_name": "Python Workshop",
  "event_date": "2026-10-01",
  "issuer_name": "AEREO",
  "recipients": [
    {"name": "John Doe", "email": "john@example.com"},
    {"name": "Jane Doe", "email": "jane@example.com"}
  ]
}
```

Response `202 Accepted`:

```json
{
  "job_id": "5f0c4b0e-8d7e-4c1e-9b55-2f3a9d1c7a10",
  "status": "PENDING",
  "total_recipients": 2,
  "status_url": "/api/v1/generation-jobs/5f0c4b0e-8d7e-4c1e-9b55-2f3a9d1c7a10"
}
```

Errors:

| Status | When |
| --- | --- |
| 422 | Missing/blank `event_name` or `issuer_name`, bad `event_date`, missing or empty `recipients`, more than 1000 recipients, recipient with wrong field types |
| 500 | Unexpected database/server error (generic message) |

### 2. Get job status

- **Method / URL:** `GET /api/v1/generation-jobs/{job_id}`
- **Purpose:** Progress, counts and the result of every recipient.

Response `200 OK` (example with one failed recipient):

```json
{
  "job_id": "5f0c4b0e-8d7e-4c1e-9b55-2f3a9d1c7a10",
  "event_name": "Python Workshop",
  "event_date": "2026-10-01",
  "issuer_name": "AEREO",
  "status": "COMPLETED_WITH_ERRORS",
  "total_recipients": 2,
  "successful_count": 1,
  "failed_count": 1,
  "progress_percent": 100.0,
  "created_at": "2026-10-08T10:15:30.123456",
  "completed_at": "2026-10-08T10:15:30.456789",
  "certificates": [
    {
      "certificate_id": "a1b2c3d4-0000-4000-8000-000000000001",
      "recipient_name": "John Doe",
      "recipient_email": "john@example.com",
      "status": "SUCCESS",
      "download_url": "/api/v1/certificates/a1b2c3d4-0000-4000-8000-000000000001",
      "error_message": null
    },
    {
      "certificate_id": "a1b2c3d4-0000-4000-8000-000000000002",
      "recipient_name": "Jane Doe",
      "recipient_email": "not-an-email",
      "status": "FAILED",
      "download_url": null,
      "error_message": "Recipient email is not a valid email address."
    }
  ]
}
```

Errors: `404` job not found (`{"detail": "Generation job not found."}`), `500` unexpected error.

### 3. Download a certificate

- **Method / URL:** `GET /api/v1/certificates/{certificate_id}`
- **Purpose:** Download the generated PDF (`Content-Type: application/pdf`).

Errors:

| Status | When |
| --- | --- |
| 404 | Unknown certificate id (`Certificate not found.`) |
| 404 | Certificate failed, or its file is missing on disk (`Certificate file is not available.`) |
| 500 | Unexpected error |

### 4. Health check

`GET /health` returns `{"status": "ok"}`.

## Certificate Generation Flow

1. The service builds a `CertificateData` object (certificate id, recipient name, event name, date, issuer).
2. `certificate_template.draw_certificate` draws the single predefined design onto a ReportLab canvas. Long names and event titles shrink to fit.
3. `certificate_pdf_service.generate_certificate_pdf` saves it to `generated/<job_id>/<certificate_id>.pdf`. If drawing fails, any half-written file is deleted and the error is raised to the caller.
4. The service stores the *relative* path in `certificates.file_path`.
5. `GET /api/v1/certificates/{id}` looks up the row, resolves the path and returns the file.

## Bulk Processing Flow

1. `POST /api/v1/generation-jobs` -> Pydantic validates the request shape.
2. `create_job` validates every recipient. Valid recipients become `PENDING` certificates; invalid ones are stored as `FAILED` with an error message. Everything is saved in one transaction.
3. The route schedules `run_job_in_background` and returns `202` with the job id.
4. The background task opens its **own** database session and calls `process_job`.
5. Job status becomes `PROCESSING`. For each `PENDING` certificate: try to generate the PDF, mark it `SUCCESS` or `FAILED`, recompute the job counters, commit.
6. When the loop ends the job becomes `COMPLETED` (no failures), `COMPLETED_WITH_ERRORS` (mixed) or `FAILED` (nothing succeeded).
7. The client polls `GET /api/v1/generation-jobs/{job_id}` and downloads each certificate from its `download_url`.

## Error Handling

| Situation | Behaviour |
| --- | --- |
| Malformed request | `422` from Pydantic, nothing is stored |
| Invalid recipient (empty name, bad email, unsupported characters) | Certificate stored as `FAILED` with a reason, other recipients continue |
| PDF generation error for one recipient | Caught per recipient, certificate `FAILED` with a generic message, details only in server logs |
| Unknown job / certificate, or file missing | `404` with a short message |
| Database error in a request | `500` `{"detail": "A database error occurred."}` |
| Any other unexpected error | `500` `{"detail": "Internal server error."}` |
| Unexpected crash inside the background task | Remaining `PENDING` certificates are marked `FAILED`, the job is marked `FAILED` so it never stays stuck in `PROCESSING` |

Stack traces and SQL are logged, never returned to the client.

## Testing

```bash
pytest
```

The suite has 37 tests. They use a temporary SQLite database and a temporary output folder for each test. They cover:

| File | Covers |
| --- | --- |
| `test_job_creation.py` | creating a job, records stored, many recipients in one request |
| `test_validation.py` | HTTP 422 cases, invalid recipients marked failed, validator unit tests |
| `test_certificate_generation.py` | PDF service output, files on disk per recipient |
| `test_job_status.py` | status, counts, progress PENDING -> COMPLETED, unknown job |
| `test_failure_handling.py` | one failing certificate, all failing, unexpected crash |
| `test_certificate_retrieval.py` | PDF download, unknown id, failed certificate, missing file |

## Setup

Requires Python 3.10 or newer.

```bash
git clone https://github.com/kethan1906/aereo-bulk-certificate-generator.git
cd aereo-bulk-certificate-generator
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## Running Locally

```bash
uvicorn app.main:app --reload
```

- Swagger UI: http://127.0.0.1:8000/docs
- The SQLite file `certificates.db` and the `generated/` folder are created automatically.

Optional environment variables: `DATABASE_URL` (default `sqlite:///./certificates.db` in the project folder) and `GENERATED_DIR` (default `./generated`).

## Example API Usage

```bash
# 1. Create a job
curl -X POST http://127.0.0.1:8000/api/v1/generation-jobs \
  -H "Content-Type: application/json" \
  -d '{
    "event_name": "Python Workshop",
    "event_date": "2026-10-01",
    "issuer_name": "AEREO",
    "recipients": [
      {"name": "John Doe", "email": "john@example.com"},
      {"name": "Jane Doe", "email": "jane@example.com"}
    ]
  }'

# 2. Check status (use the job_id from step 1)
curl http://127.0.0.1:8000/api/v1/generation-jobs/<job_id>

# 3. Download a certificate (use a certificate_id from step 2)
curl -o certificate.pdf http://127.0.0.1:8000/api/v1/certificates/<certificate_id>
```

## Design Decisions

- **FastAPI**: automatic request validation, automatic Swagger docs, dependency injection and built-in background tasks keep the code short and explainable.
- **SQLite**: zero setup for local development and for reviewers. SQLAlchemy makes switching to PostgreSQL a configuration change (`DATABASE_URL`) plus a driver.
- **SQLAlchemy**: maps tables to Python classes, prevents hand-written SQL strings and works with any relational database.
- **Service layer**: routes stay thin; the business rules (validation per recipient, status transitions, failure isolation) live in one place and can be tested without HTTP.
- **Repository layer**: only database queries live here, so the service is not mixed with query details. Repositories never commit; the service controls transaction boundaries.
- **Bulk jobs**: one request creates one job with many recipients, so the client makes 1 call to start and polls 1 endpoint instead of making N calls.
- **Background processing (FastAPI `BackgroundTasks`)**: generating hundreds of PDFs inside the request would keep the client waiting and risk timeouts. Returning `202` immediately and letting the client poll is simple and needs no extra infrastructure. Trade-off: the task runs inside the web process, so jobs in flight are lost if the server stops (see Future Improvements).
- **Per-recipient validation in the service**: the schema checks types and required fields; recipient content (empty name, bad email) is checked per recipient so one bad row does not reject the whole bulk request (assignment: "failure of one certificate should not prevent others").
- **Individual failures do not stop the job**: every certificate is generated in its own `try/except` and gets its own status. The job finishes with an accurate summary (`COMPLETED_WITH_ERRORS`).
- **Counts recomputed from the database** after each recipient (`GROUP BY status`) so counters can never drift from the certificate rows.
- **Relative file paths in the database**: the output folder can move without rewriting rows.
- **PDF font limitation**: the built-in Helvetica font supports Western (cp1252) characters only. Names outside it (for example Telugu or Chinese) are rejected per recipient with a clear error instead of producing a broken PDF.
- **Tables created at startup** with `create_all` instead of migrations, to keep the project small.

## Development Status

**Completed.** Everything listed under Features is implemented and covered by the test suite described above. It was built as an assignment project for local use: there is no authentication, and jobs run inside the web process, so a job that is still running is lost if the server stops (see Future Improvements).

## Future Improvements

These are **not implemented**; they are realistic next steps.

- PostgreSQL instead of SQLite, with Alembic migrations.
- Redis + Celery (or RQ) for durable, distributed background jobs that survive restarts.
- Cloud object storage (for example S3) for PDFs, with signed download URLs.
- Authentication and authorization (API keys or OAuth2/JWT).
- Idempotency keys to prevent duplicate job submissions.
- Pagination of the certificates list for very large jobs.
- Rate limiting.
- Docker packaging.
- Structured logging and monitoring.
- Unicode font embedding for non-Latin names.

## Author

**M. Srinikethan** – GitHub: [@kethan1906](https://github.com/kethan1906)
