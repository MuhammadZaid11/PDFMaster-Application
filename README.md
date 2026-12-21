# PDFMaster

**Built with Muhammad Zaid** · [Portfolio](http://muhammadzaidportfolio.netlify.app/)

Enterprise-grade, browser-based PDF editor inspired by Adobe Acrobat.  
Current stage: **Document CRUD + Page/Text Editing + Day 8 Async Processing** (FastAPI backend + React/TypeScript/Vite shell + Celery worker). Authentication, database persistence, OCR, compression, redaction, and signing are **not implemented yet**.

## Documentation

Read the approved planning documents before adding features:

- [PRD](docs/PRD.md) — Product scope, personas, user stories, release tiers (`R1` / `R2` / `R3`)
- [SRS](docs/SRS.md) — Functional/non-functional/security requirements, canonical `CNU` coordinate system, risks, test cases
- [Architecture](docs/ARCHITECTURE.md) — Modular monolith design, ADRs, data flows, DB entities, REST API plan
- [Tech Stack](docs/TECH_STACK.md) — Approved technologies, compatibility matrix, licensing notes
- [Roadmap](docs/ROADMAP.md) — Phased milestones, dependencies, release gates
- [Architecture Review](docs/ARCHITECTURE_REVIEW.md) — Principal architect consistency review

## Repository Layout

```text
PDFMaster/
├── backend/       # FastAPI API, Celery worker, PDF engine, local repositories
├── frontend/      # React + TypeScript + Vite SPA
└── docs/          # Planning & architecture documentation
```

Frontend and backend remain separate applications communicating over HTTP/JSON (`/api/v1`).

## Quick Start (Windows PowerShell)

### 1. Backend (`FastAPI`)

```powershell
cd D:\PDFMaster\backend
Copy-Item .env.example .env
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

- Health check: `http://127.0.0.1:8000/api/v1/health`
- Interactive OpenAPI docs (non-production): `http://127.0.0.1:8000/docs`

### 1b. Background worker (`Redis` + `Celery`)

Page reorder/rotate/delete/duplicate jobs are dispatched to Redis and executed by a Celery worker. Start Redis locally, then run:

```powershell
cd D:\PDFMaster\backend
.\venv\Scripts\celery.exe -A app.workers.celery_app:celery_app worker --loglevel=info --queues=pdf_ops
```

**Git Bash / MINGW64:** use forward slashes. Backslashes are escape characters in bash, so `.\venv\Scripts\celery.exe` becomes `.venvScriptscelery.exe`.

```bash
cd /d/PDFMaster/backend
./venv/Scripts/celery.exe -A app.workers.celery_app:celery_app worker --loglevel=info --queues=pdf_ops
```

Or activate the virtual environment first:

```bash
cd /d/PDFMaster/backend
source venv/Scripts/activate
celery -A app.workers.celery_app:celery_app worker --loglevel=info --queues=pdf_ops
```

If `celery` is still not found, run it as a module:

```bash
python -m celery -A app.workers.celery_app:celery_app worker --loglevel=info --queues=pdf_ops
```

On Windows, if the default prefork pool fails with a `billiard` handle-permission error (for example when launched from an automated shell), use the single-process pool:

```bash
python -m celery -A app.workers.celery_app:celery_app worker --loglevel=info --queues=pdf_ops --pool=solo
```

Check Redis before starting the worker:

```bash
redis-cli ping
```

Expected output: `PONG`.

The worker applies page plans with `pypdf`, draws overlay text with `reportlab`, and rewrites simple text operators in place with `pypdf` `ContentStream`. Every successful job writes a new immutable version under `storage/versions`. The original upload is never overwritten. `GET /api/v1/documents/{id}/content` streams the latest committed version.

Text editing has two real modes:

- `overlay` draws styled text on top of the page. With `cover: true`, the target region is whitened first.
- `inplace` rewrites matched text operators in the PDF content stream. It supports exact single-line matches, occurrence/replace-all, Helvetica/Times/Courier families, bold, italic, RGB presets, and left/center/right alignment inside the edited region. It is intentionally limited to simple text using plain built-in Latin fonts. Embedded/composite fonts, custom encodings, kerning adjustments, character/word spacing, scaling, rotated text, scanned pages, and unsupported characters fail with safe errors instead of claiming success or corrupting a line. Use `overlay` with `cover: true` for those documents.

Document CRUD endpoints:

- `POST /api/v1/documents/upload` — validates and stores the original PDF under a server-generated UUID.
- `GET /api/v1/documents` — lists active documents; `?include_deleted=true` includes Trash.
- `GET /api/v1/documents/{id}` — returns safe detail metadata (never storage keys or checksums).
- `PATCH /api/v1/documents/{id}` — updates title, description, and star state only.
- `DELETE /api/v1/documents/{id}` — soft-deletes a document; bytes and versions are retained.
- `POST /api/v1/documents/{id}/restore` — restores a soft-deleted document.

Async endpoints:

- `POST /api/v1/documents/{id}/page-ops` — accepts a page plan and returns a `202` job id.
- `POST /api/v1/documents/{id}/text-edit` — accepts an `overlay` or `inplace` text plan and returns a `202` job id.
- `GET /api/v1/jobs/{job_id}` — polls status, progress, safe error codes, and commit metadata.
- `POST /api/v1/jobs/{job_id}/cancel` — cancels a queued job or requests cooperative cancellation of a running job.

Send a unique `Idempotency-Key` on either submit endpoint for safe retries. A `503 JOB_DISPATCH_FAILED` is returned honestly when Redis is unavailable; the local edit plan is not lost. In the browser, **Edit PDF** handles page operations and **Edit Text** offers both styled overlays and true in-place replacement of existing text.

Run backend tests:

```powershell
cd D:\PDFMaster\backend
.\venv\Scripts\python.exe -m pytest -v
```

### 2. Frontend (`React + TypeScript + Vite`)

> **Windows note:** If PowerShell blocks `npm` scripts (`npm.ps1`), use `npm.cmd`.

```powershell
cd D:\PDFMaster\frontend
Copy-Item .env.example .env.local
npm.cmd install
npm.cmd run dev
```

- App URL: `http://127.0.0.1:5173`

Run typecheck and production build:

```powershell
cd D:\PDFMaster\frontend
npm.cmd run typecheck
npm.cmd run build
```

## Development & Security Standards

- Never commit `.env`, `.env.local`, certificates (`.p12`/`.pfx`), keys, or real user PDFs.
- Only commit `.env.example` templates with safe non-secret defaults.
- Frontend variables must use the `VITE_` prefix; never place server secrets in frontend env files.
- Backend errors follow the standard JSON envelope (`{ "error": { "code", "message", "request_id" } }`) without exposing stack traces.
- Keep PDF processing, database, and worker code cleanly separated inside `app/` as later milestones begin.

## License

Released under the [MIT License](LICENSE). Copyright (c) 2026 Muhammad Zaid.
