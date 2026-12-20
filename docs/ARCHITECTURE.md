# PDFMaster — System Architecture Document

| Field | Value |
| :--- | :--- |
| **Document ID** | `DOC-ARCH-001` |
| **Version** | `1.0.0` |
| **Status** | Approved for Architecture & Planning |
| **Last Updated** | 2026-12-20 |
| **Related Docs** | [PRD.md](./PRD.md) · [SRS.md](./SRS.md) · [TECH_STACK.md](./TECH_STACK.md) · [ROADMAP.md](./ROADMAP.md) |

---

## 1. Architectural Overview

PDFMaster starts as a **Modular Monolith** with an **asynchronous background worker**. Instead of splitting a brand-new product into a dozen microservices (which slows development and multiplies deployment bugs), all backend business modules live inside **one well-structured Python codebase**, separated by clean module boundaries and internal interfaces.

Heavy CPU/memory work (PDF export, merge, split, OCR, compression, redaction, cryptographic signing) never blocks the web API. FastAPI places a job ticket onto **Redis**, and **Celery worker processes** pick up and execute those jobs using isolated temporary directories and resource limits.

### 1.1 High-Level Architecture (`R1` Local/Docker vs. `R2` AWS Cloud)

```mermaid
flowchart TB
    Browser["Browser SPA (React + TypeScript + PDF.js)"]

    subgraph Edge["Ingress / Edge (R2+ Cloud)"]
        LB["Reverse Proxy / ALB (TLS 1.2+, Security Headers)"]
    end

    subgraph App["Modular Monolith Backend (FastAPI + Python)"]
        API["FastAPI App (REST /api/v1)"]
        Modules["Domain Modules (MOD-02 .. MOD-13)"]
        StorageAdapter["Storage Adapter Interface (Local FS in R1 / S3 in R2)"]
    end

    subgraph Workers["Background Processing (Celery)"]
        QueueFast["Worker Pool: pdf_ops (Merge, Split, Export, Page Ops)"]
        QueueOCR["Worker Pool: ocr / heavy (OCR, Compression, Redaction)"]
        PDFEngine["PDF Engine Adapter (MOD-08: PyMuPDF, pypdf, pyHanko, OCRmyPDF)"]
    end

    subgraph Data["Data & Messaging Tier"]
        PG[("PostgreSQL (Metadata, Versions, Drafts, RBAC, Audit)")]
        Redis[("Redis (Broker, Rate Limits, Short-Lived Cache)")]
        Storage[("Binary Storage (Local Disk in R1 / AWS S3 in R2)")]
    end

    Browser -->|HTTPS / JSON| LB
    LB --> API
    API --> Modules
    Modules --> PG
    Modules --> Redis
    Modules --> StorageAdapter
    StorageAdapter --> Storage
    Modules -.->|Enqueue Job| Redis
    Redis --> QueueFast
    Redis --> QueueOCR
    QueueFast --> PDFEngine
    QueueOCR --> PDFEngine
    QueueFast --> PG
    QueueOCR --> PG
    QueueFast --> StorageAdapter
    QueueOCR --> StorageAdapter
    Browser -.->|R2 Pre-signed Upload/Download| Storage
```

### 1.2 Evolution Path (Without Rewriting Core Logic)

| Stage | Deployment Topology | Key Change |
| :--- | :--- | :--- |
| **`R1` (MVP)** | Single Docker Compose stack (or local dev): 1 FastAPI instance, 1 Celery worker, PostgreSQL, Redis, local mounted disk volume for PDFs. | Fast iteration, low cost, zero cloud vendor lock-in. |
| **`R2` (Later)** | Containerized cloud deployment (e.g., AWS ECS Fargate / EKS): Load-balanced FastAPI tasks, separate `pdf_ops` and `ocr` worker pools, RDS PostgreSQL, ElastiCache Redis, **AWS S3** with pre-signed URLs. | Flip `STORAGE_BACKEND=s3`, add separate worker queue autoscaling; **no business logic rewrite**. |
| **`R3` (Enterprise)** | Multi-AZ / multi-region HA, WAF, Cloud KMS / HSM signing, ClamAV/GuardDuty scanning, dedicated enterprise OCR pools, SIEM log export, optional commercial PDF SDK behind `MOD-08`. | Operational & compliance hardening around the same module contracts. |

---

## 2. Key Architecture Decision Records (Explained in Simple English)

| ID | Decision | Chosen Option | Plain-English Reason & Trade-offs |
| :--- | :--- | :--- | :--- |
| `ADR-001` | Application Architecture | **Modular Monolith** (not microservices) | Think of a modular monolith like a well-organized house with separate rooms (Auth, Documents, Editing, Jobs) under one roof. It is far easier to build, test, debug, and change than 10 separate services across a network. If one room (like OCR) ever gets too busy, we can pull *just that room* out into its own service later. |
| `ADR-002` | Heavy Work Execution | **Async Background Worker (Redis + Celery)** | Merging 10 PDFs or running OCR on 40 scanned pages can take 10–120 seconds and eat lots of RAM. If the web API did that directly, browsers would time out and other users would feel slowdowns. Instead, the API replies quickly with *"Got it, here's your job ID"* and the worker finishes it safely in the background. |
| `ADR-003` | Editing Data Model | **Non-destructive JSON Overlays + Immutable Binary Versions** | Instead of rewriting the whole 20 MB PDF file every time a user drags a text box 5 pixels to the right, we save a tiny JSON list of overlays in PostgreSQL. The original PDF stays untouched. We only "bake" overlays into a new PDF file when the user exports or saves a structural version. This saves huge disk space, prevents corruption, and gives reliable undo/history. |
| `ADR-004` | Coordinate System | **Canonical Normalized Upright CropBox (`CNU`)** | Think of holding the page right-side up: `(0, 0)` is the top-left of the visible `CropBox` and `(1, 1)` is bottom-right. Exact forward/inverse math in [SRS.md §1.1](./SRS.md#11-canonical-pdf-coordinate-system-cnu) prevents zoom, DPI, `CropBox`-offset, and `/Rotate` drift between PDF.js and PyMuPDF (`±0.01 pt` unit round-trip). Font/stroke sizes stay in PDF points. |
| `ADR-005` | File Storage | **Storage Adapter Pattern (Local Disk → AWS S3)** | PDF files are large binary blobs—storing them *inside* PostgreSQL makes backups huge and slow. We store only metadata in Postgres and bytes through a small `StorageBackend` interface (`put`, `get`, `delete`, `presign`). In `R1` it saves to disk; in `R2` it saves to AWS S3 by changing one setting. |
| `ADR-006` | Multi-Tenancy Readiness | **Workspace-Scoped Schema from Day 1 (`workspace_id`)** | Even though `R1` only has personal accounts, every document belongs to a `workspace_id`. When `R2` adds teams and shared folders, we don't have to rewrite every database query or risk leaking one customer's PDFs to another. |
| `ADR-007` | PDF Library Strategy | **Multi-Library Engine Behind `MOD-08` Adapter** | No single open-source Python tool does everything well: **PDF.js** is great at browser viewing, **pypdf** is pure Python for safe merge/split/page ops, **PyMuPDF** is super fast for rendering/overlays/redaction, **OCRmyPDF/Tesseract** handles scans, and **pyHanko** handles real cryptographic signatures. Putting them behind one adapter also lets us swap PyMuPDF later if we change licensing (`RISK-001`). |
| `ADR-008` | Authentication Tokens | **Short-Lived JWT Access + Rotating HttpOnly Refresh Cookie** | Short access tokens (≤ 15 min) limit damage if stolen. Keeping the refresh token inside an `HttpOnly` cookie means JavaScript (and XSS attacks) cannot read it. Rotating it on every use lets us spot stolen cookies immediately and log the user out safely. |
| `ADR-009` | Audit Logging | **Append-Only Database Table (`audit_logs`)** | Enterprise customers need proof of who opened, downloaded, shared, or deleted sensitive contracts. Making the audit table append-only (the app DB account literally cannot edit or delete old rows) gives trustworthy history without needing a complex blockchain or separate logging platform on day one. |
| `ADR-010` | Viewer & Text Editing Honesty | **Explicit Mode Separation (`Overlay` vs `Limited Text Replace` vs `OCR`)** | PDFs are printed snapshots, not Word files. Pretending users can freely edit paragraphs inside any PDF sets us up for broken layouts and angry users. Separating overlay editing (`R1`), scanned OCR (`R2`), and limited single-line text replacement (`R2`) keeps the app honest, reliable, and simple to build. |

---

## 3. Module Responsibilities (`MOD`)

| ID | Module Name | Location | Core Responsibilities | Release |
| :--- | :--- | :--- | :--- | :--- |
| `MOD-01` | **Frontend SPA & Viewer** | `frontend/` | React UI, auth flows, library, PDF.js canvas viewer (`isEvalSupported: false`), thumbnail virtualization, overlay/annotation canvas layer, undo/redo, job polling, mode warnings. | `R1`–`R3` |
| `MOD-02` | **Identity & Auth** | `backend/app/modules/auth/` | Registration, login, Argon2id hashing, JWT issuing, rotating refresh token families, password reset, email verification, rate-limit hooks (`R1`); sessions UI (`R2`); SSO/SCIM/MFA (`R3`). | `R1`–`R3` |
| `MOD-03` | **Workspaces, Teams & RBAC** | `backend/app/modules/workspaces/` | Personal workspace bootstrap (`R1`), org workspaces, invites, member management, centralized RBAC policy checks (`Owner`, `Admin`, `Editor`, `Viewer`) (`R2`), custom roles/SCIM groups (`R3`). | `R1`–`R3` |
| `MOD-04` | **Documents & Library** | `backend/app/modules/documents/` | Upload validation (`%PDF-`, size/page limits), metadata extraction, scanned-page detection trigger, list/search/sort/rename, soft delete & purge, folders/tags (`R2`), legal hold (`R3`). | `R1`–`R3` |
| `MOD-05` | **Versioning** | `backend/app/modules/versions/` | Immutable version records (`v1..vN`), SHA-256 verification, version history listing, historical download, safe restore (creates `vN+1` copy of chosen snapshot). | `R1` |
| `MOD-06` | **Overlays & Annotations** | `backend/app/modules/annotations/` | CRUD & schema validation for non-destructive JSON layers (text boxes, image overlay metadata, highlights, shapes, ink, sticky notes, visual signatures) (`R1`); threaded replies & `@mentions` (`R2`). | `R1`–`R2` |
| `MOD-07` | **Jobs Orchestration** | `backend/app/modules/jobs/` | Creates job rows, dispatches Celery tasks to `pdf_ops` or `ocr` queues, enforces idempotency/quotas, serves status/progress/safe error messages, handles cancellation & cleanup. | `R1`–`R2` |
| `MOD-08` | **PDF Engine Adapter** | `backend/app/modules/pdf_engine/` | Single internal interface hiding PyMuPDF, pypdf, Pillow, OCRmyPDF/Tesseract, and `pyHanko`: inspect, detect scans, render thumbnails, apply overlays/annotations, reorder/rotate/delete, merge/split (`R1`); compress, OCR, true redaction, limited text replace, PAdES sign/verify (`R2`); commercial SDK plugin (`R3`). | `R1`–`R3` |
| `MOD-09` | **Storage Adapter** | `backend/app/infrastructure/storage/` | Abstract `StorageBackend` (`put_stream`, `get_stream`, `delete`, `exists`, `generate_presigned_upload/download`). Implementations: `LocalDiskStorage` (`R1`) and `S3Storage` (`R2`). | `R1`–`R2` |
| `MOD-10` | **Audit & Compliance** | `backend/app/modules/audit/` | Structured security logs (`R1`); append-only `audit_logs` writer, admin filter/export API (`R2`); SIEM streaming, retention & legal-hold enforcement (`R3`). | `R1`–`R3` |
| `MOD-11` | **Notifications & Email** | `backend/app/modules/notifications/` | Transactional email adapter (password reset, verification in `R1`; team invites, job-complete, `@mention` alerts in `R2`). Console/mock provider for local dev. | `R1`–`R2` |
| `MOD-12` | **Digital Signatures** | `backend/app/modules/signatures/` | Visual signature image storage (`R1`); PAdES cryptographic signing/verification wrapper over `pyHanko` (`R2`); signing envelopes, CA/HSM/KMS & LTV (`R3`). | `R1`–`R3` |
| `MOD-13` | **Shared Core & Security** | `backend/app/core/` | Config/env parsing, DB session management, Redis client, error envelope handlers, security headers, CORS, CSRF/Origin checks, request ID middleware, rate limiter. | `R1` |

> **Module Boundary Rule:** Modules communicate via service methods/interfaces in Python, never by reaching directly into another module's internal ORM models without going through its service contract. `MOD-08` (PDF Engine) must **never** import FastAPI HTTP request objects so it runs cleanly inside both API (light metadata checks) and Celery workers (heavy operations).

---

## 4. Core Data Flows

### 4.1 PDF Upload & Scanned-Page Detection Flow (`R1` Local / `R2` S3)

```mermaid
sequenceDiagram
    actor User
    participant SPA as React SPA
    participant API as FastAPI (MOD-04)
    participant Store as Storage (Local / S3)
    participant DB as PostgreSQL
    participant Worker as Celery Worker (MOD-08)

    User->>SPA: Select PDF file
    alt R1 Direct Multipart Upload
        SPA->>API: POST /api/v1/workspaces/{wid}/documents (multipart PDF)
        API->>API: Validate auth, size ≤ 50MB, %PDF- magic bytes
        API->>Store: Write UUID object key (never user filename)
    else R2 S3 Pre-signed Upload
        SPA->>API: POST /api/v1/workspaces/{wid}/documents/upload-init (name, size, mime)
        API->>API: Check RBAC, quota, generate UUID key
        API->>Store: Mint pre-signed PUT/POST URL (TTL ≤ 5m)
        API-->>SPA: Upload URL + document_id
        SPA->>Store: Upload PDF directly to S3
        SPA->>API: POST /api/v1/documents/{id}/upload-complete
        API->>Store: Verify object exists, size & %PDF- header
    end
    API->>DB: Insert Document (ENT-04) + Version 1 (ENT-05)
    API->>Worker: Dispatch inspect_pdf(version_id)
    API-->>SPA: 201/202 Document created (status: processing)
    Worker->>Store: Read PDF to isolated temp dir
    Worker->>Worker: Check XRef health, page count, dims, text density
    Worker->>Worker: Generate low-res page 1 cover thumbnail
    Worker->>Store: Save thumbnail
    Worker->>DB: Update page_count, is_likely_scanned, status: ready
    SPA->>API: Poll/fetch document ready state & open viewer
```

### 4.2 Non-Destructive Overlay Editing & Export Flow (`R1`)

```mermaid
sequenceDiagram
    actor User
    participant SPA as React + PDF.js
    participant API as FastAPI (MOD-06 / MOD-07)
    participant DB as PostgreSQL
    participant Worker as Celery (pdf_ops)
    participant Store as Storage

    User->>SPA: Drag text box / highlight / signature image
    SPA->>SPA: Update local state + undo/redo stack (normalized 0..1 coords)
    SPA->>API: PUT /api/v1/documents/{id}/versions/{vid}/layers (debounced, draft_revision)
    API->>DB: Validate CNU schema & optimistic lock; save ENT-07
    API-->>SPA: 200 Saved (original PDF untouched)

    User->>SPA: Click "Export PDF" (Editor+, flattened or annotations)
    SPA->>API: POST /api/v1/documents/{id}/export
    API->>DB: Check Editor+ RBAC; create Job (ENT-09, status: queued)
    API->>Worker: Dispatch export_pdf(job_id)
    API-->>SPA: 202 Accepted { job_id }
    Worker->>Store: Fetch base version PDF + overlay image assets
    Worker->>DB: Fetch draft overlay/annotation JSON (ENT-07)
    Worker->>Worker: Inverse-transform CNU coords → PDF User/PyMuPDF space
    Worker->>Worker: Bake text/images/highlights/shapes using MOD-08
    Worker->>Store: Save exported artifact PDF (ENT-10, 24h TTL, contains_drafts)
    Worker->>DB: Mark Job succeeded + record export artifact key (ENT-10)
    SPA->>API: Poll GET /api/v1/jobs/{job_id} → succeeded
    SPA->>API: GET /api/v1/exports/{export_id}/download (RBAC + contains_drafts checked)
    API-->>User: Stream PDF (Content-Disposition: attachment)
```

### 4.3 Scanned PDF → Async OCR Flow (`R2`)

```mermaid
sequenceDiagram
    actor User
    participant SPA as React SPA
    participant API as FastAPI (MOD-07)
    participant Redis as Redis (ocr queue)
    participant Worker as Celery OCR Worker
    participant Store as Storage
    participant DB as PostgreSQL

    SPA->>API: POST /api/v1/documents/{id}/ocr { languages: ["eng"], skip_text: true }
    API->>DB: Verify RBAC (Editor+), check OCR page quota, insert Job (ENT-09)
    API->>Redis: Enqueue to dedicated `ocr` queue (won't block fast merges)
    API-->>SPA: 202 Accepted { job_id }
    Worker->>Store: Stream source PDF to isolated temp dir
    Worker->>Worker: Run OCRmyPDF/Tesseract (shell=False, allowlisted flags, timeout)
    Worker->>Store: Upload searchable PDF as NEW version key
    Worker->>DB: Insert Version vN+1 (reason: "ocr", is_likely_scanned: false)
    Worker->>DB: Update Job succeeded (progress: 100%) + write Audit Log (ENT-11)
    SPA->>SPA: Reload viewer on vN+1 (text search & highlight now active)
```

> **Note:** True Redaction (`FR-031`), Compression (`FR-028`), Merge/Split (`FR-021`/`FR-022`), and PAdES Signing (`FR-039`) follow the exact same safe async job pattern: **API validates & authorizes → creates `ENT-09` job → worker writes *new* immutable version/artifact in isolated temp dir → `finally` cleans temp dir → UI polls and refreshes.**

### 4.4 Transactional & Failure Behavior (Page Ops & Immutable Version Creation)

> **Plain-English Rule:** Always upload the new PDF file *first* to a brand-new unique name, then flip the database pointer inside *one* locked transaction. If anything fails halfway through, the user's previous version stays 100% untouched.

1. **Pre-check & Isolation:** API validates `expected_base_version_id == documents.current_version_id`, checks RBAC, and enforces the active mutating-job lock (`§4.5`).
2. **Write-Before-Commit:** Worker builds output PDF + cover thumbnail inside `/tmp/pdfmaster/<job_id>/`, computes SHA-256, byte size, page count, and uploads to a **fresh UUID storage key** (existing keys are never overwritten).
3. **Single Atomic PostgreSQL Transaction:**
   - Lock parent row: `SELECT id, current_version_id, deleted_at, legal_hold FROM documents WHERE id = :id FOR UPDATE`.
   - Re-verify `deleted_at IS NULL` and `current_version_id == expected_base_version_id`. If stale, **rollback**, delete the unused UUID object (best-effort), and mark job `failed` with `error_code = VERSION_CONFLICT` (`409`).
   - Allocate `next_version = COALESCE(MAX(version_number), 0) + 1` (backed by `UNIQUE (document_id, version_number)`).
   - `INSERT INTO document_versions` (`ENT-05`, setting `parent_version_id = expected_base_version_id`).
   - `UPDATE documents SET current_version_id = :new_vid, updated_at = NOW(), ...`.
   - `UPDATE jobs SET status = 'succeeded', progress_pct = 100, result_json = ..., finished_at = NOW()`.
   - (`R2`) `INSERT INTO audit_logs` (`ENT-11`) in the **same transaction** for guaranteed audit reliability.
4. **Failure & Rollback Outcomes:**
   - *Storage write fails:* DB untouched; `vN` stays current; transient errors retry per `§4.5`; temp dir deleted in `finally`.
   - *DB commit fails:* Postgres rolls back; `vN` stays current; worker attempts best-effort delete of the newly uploaded UUID binary (any failed delete is swept by the orphan reconciler in `§4.6`).
   - *Restore prior version (`API-027`):* Uses the exact same transaction—restoring `v2` when current is `v4` creates `v5` with identical SHA-256 (new immutable copy or verified key copy), preserving `v3` and `v4`.
   - *Pending draft layers (`ENT-07`) during structural ops:* Layers stay bound to their `base_version_id` and are **never silently dropped or placed on wrong pages**. Before running `page_op` / `ocr` / `redact` / `text_replace` / `compress` / `sign`, the UI checks for active draft layers on `vN` and prompts the user to (a) save drafts into a new version first (default recommendation), (b) explicitly carry over transformed layers (supported for pure rotate/reorder/compress), or (c) proceed without drafts (old drafts remain safely attached to historical `vN`).

### 4.5 Celery Execution, Retry, Idempotency, Cancellation & Crash Recovery

> **Plain-English Rule:** Assume workers can crash, users will double-click buttons, and networks will blink. Design every job so running it twice—or killing it halfway—never breaks a document.

| Mechanism | Concrete Specification |
| :--- | :--- |
| **Core Celery Settings** | `task_acks_late=True`, `task_reject_on_worker_lost=True`, `worker_prefetch_multiplier=1`, `worker_max_tasks_per_child=20` (`RISK-013`). |
| **Queue Timeouts & Visibility** | `pdf_ops`: `soft_time_limit=120 s`, `time_limit=150 s`. `ocr`: `soft_time_limit=600 s`, `time_limit=660 s`. Redis `visibility_timeout=1800 s` (**must exceed** longest hard limit so Redis never redelivers a still-running OCR job). |
| **Retry Classification** | **Transient** (S3/network timeout, temporary DB deadlock/disconnect, Redis blip): auto-retry up to `max_attempts=3` with exponential backoff + jitter (`5 s`, `20 s`, `60 s`). **Permanent** (corrupt/encrypted PDF, `VERSION_CONFLICT`, `JOB_CANCELLED`, invalid range, quota exceeded, `SoftTimeLimitExceeded` on oversized input): **0 retries**; mark `failed` with safe `error_code`. |
| **Idempotency (`Idempotency-Key`)** | Optional UUID header on mutating job `POST` endpoints (`API-031`–`API-034`, `API-037`–`API-041`). DB enforces `UNIQUE (workspace_id, idempotency_key) WHERE idempotency_key IS NOT NULL`. Replaying the same key returns the existing `job_id` instead of enqueueing a second job. |
| **Duplicate Active-Job Guard** | Partial unique index on `jobs (document_id) WHERE status IN ('queued', 'running') AND type IN ('page_op', 'ocr', 'compress', 'redact', 'sign', 'text_replace')`. Concurrent mutating clicks receive `409 ACTIVE_JOB_EXISTS`. Non-mutating jobs (`export`, `split`) allow concurrency subject to rate limits. |
| **Worker Claim Guard** | On start, worker atomically runs `UPDATE jobs SET status='running', attempts=attempts+1, started_at=COALESCE(started_at, NOW()), heartbeat_at=NOW(), worker_id=:wid WHERE id=:job_id AND status IN ('queued','running')`. Already `succeeded`/`failed`/`cancelled` jobs exit immediately as safe no-ops. |
| **Cooperative Cancellation** | `POST /jobs/{job_id}/cancel` (`API-035`): if `queued`, atomically sets `status='cancelled'`. If `running`, sets `cancel_requested_at=NOW()`; worker checks between pages/stages, terminates any child OCR subprocess (`SIGTERM` → `SIGKILL` fallback), cleans temp dir, and marks `cancelled`. |
| **Worker Crash Recovery** | Running tasks update `heartbeat_at` every ~15 s (or per page batch). Celery Beat task `reconcile_stuck_jobs` runs every **3 min** and flags jobs where `status='running'` and `heartbeat_at < NOW() - INTERVAL '5 minutes'` (or past `hard_time_limit + 60 s`). If `attempts < max_attempts`, resets to `queued` and re-dispatches; otherwise marks `failed` (`WORKER_CRASHED`) and emits an ops alert. |

### 4.6 File Cleanup, Temporary Artifact Expiry & Orphaned Upload Handling

| Object / Location | Retention / Trigger | Cleanup Mechanism | Safety Guard |
| :--- | :--- | :--- | :--- |
| **Worker Temp Dir** (`/tmp/pdfmaster/<job_id>/`) | Immediate on exit; sweep > **2 h** old | `finally:` block removes dir; Beat sweeps stale dirs every 30 min. | Skip dirs whose `job_id` is currently `running` with fresh heartbeat. |
| **Temp Export / Split ZIP** (`ENT-10`, `exports/*`) | **24 h** TTL (`expires_at`) | Hourly Beat deletes expired storage keys and marks `status='expired'`. In `R2`, S3 Lifecycle Rule deletes `exports/*` after 48 h as backup. | Never delete `active` artifacts before `expires_at`. |
| **Abandoned `R1` Multipart Upload** | Immediate rollback; sweep > **24 h** | `except` block deletes written UUID key if DB insert fails; daily orphan reconciler handles hard crashes. | 24 h grace window prevents deleting in-flight uploads. |
| **Abandoned `R2` `upload-init` Stub** (`status='uploading'`) | **1 h** TTL (`upload_expires_at`) | Hourly Beat aborts S3 multipart (if used), deletes uploaded object if present, marks stub `upload_expired` / deletes stub. | Only selects rows with `status='uploading' AND upload_expires_at < NOW()`. |
| **Failed Version Binary** (written before DB rollback/conflict) | Immediate best-effort; sweep > **24 h** | Daily orphan reconciler scans storage keys older than **24 h** not referenced by `document_versions`, `assets`, active `export_artifacts`, or `uploading` stubs. | Batch-limited; **dry-run/alert mode** during `R1`→`R2` migration; never deletes keys < 24 h old. |
| **Unattached `assets` (`ENT-06`)** | **7 days** (if not saved signature/referenced by any layer) | Daily Beat deletes unreferenced overlay image blobs & rows. | Keep `visual_signature` assets flagged as saved user signatures. |
| **Soft-Deleted `documents`** (`deleted_at IS NOT NULL`) | **30 days** trash retention | Daily Beat purges expired docs: deletes binaries, thumbnails, layers, exports, and marks purge in `audit_logs` (`R2`). | **Skip** if `legal_hold = true` (`R3`) or any job referencing doc is `queued`/`running`. |

---

## 5. Database Entity Suggestions (`ENT` — PostgreSQL)

All primary keys use **UUIDv7** (or UUIDv4) to prevent enumerable integer IDs in URLs. Timestamps are stored as `TIMESTAMPTZ` in UTC.

```mermaid
erDiagram
    USERS ||--o{ WORKSPACE_MEMBERS : joins
    WORKSPACES ||--o{ WORKSPACE_MEMBERS : has
    WORKSPACES ||--o{ DOCUMENTS : owns
    WORKSPACES ||--o{ FOLDERS : organizes
    FOLDERS ||--o{ DOCUMENTS : contains
    USERS ||--o{ REFRESH_TOKENS : holds
    DOCUMENTS ||--o{ DOCUMENT_VERSIONS : snapshots
    DOCUMENT_VERSIONS ||--o{ ANNOTATION_LAYERS : overlays
    ANNOTATION_LAYERS ||--o{ COMMENT_REPLIES : threads
    DOCUMENTS ||--o{ ASSETS : attaches
    WORKSPACES ||--o{ JOBS : executes
    DOCUMENTS ||--o{ JOBS : targets
    WORKSPACES ||--o{ INVITATIONS : sends
    WORKSPACES ||--o{ AUDIT_LOGS : records
    DOCUMENTS ||--o{ SIGNATURE_RECORDS : tracks
    DOCUMENTS ||--o{ EXPORT_ARTIFACTS : produces
```

| ID | Table / Entity | Key Columns (Suggested) | Purpose & Notes | Release |
| :--- | :--- | :--- | :--- | :--- |
| `ENT-01` | `users` | `id`, `email` (unique, lower), `password_hash`, `full_name`, `email_verified_at`, `is_active`, `mfa_enabled` (`R3`), `created_at`, `updated_at` | Core user accounts. Soft-deactivate supported. | `R1` |
| `ENT-02` | `workspaces` | `id`, `name`, `slug`, `type` (`personal` \| `team`), `owner_user_id`, `storage_quota_bytes`, `ocr_pages_quota`, `legal_hold_enabled` (`R3`), `created_at` | Tenant isolation boundary. Every user gets 1 `personal` workspace in `R1`. | `R1` |
| `ENT-03` | `workspace_members` | `id`, `workspace_id`, `user_id`, `role` (`owner` \| `admin` \| `editor` \| `viewer`), `joined_at` (unique `workspace_id, user_id`) | Maps users to workspaces and RBAC roles. Checked on every request. | `R1` (`owner` only) / `R2` |
| `ENT-04` | `documents` | `id`, `workspace_id`, `folder_id` (nullable, `R2`), `title`, `status` (`uploading` \| `upload_expired` \| `processing` \| `ready` \| `error`), `current_version_id` (nullable while `uploading`), `upload_expires_at` (nullable, `R2`), `is_likely_scanned`, `scanned_page_count`, `has_digital_signature`, `legal_hold` (`R3`), `created_by`, `deleted_at` (soft delete), `created_at`, `updated_at` | Logical PDF document record. Indexed on `(workspace_id, deleted_at, updated_at)` and `(status, upload_expires_at)` for stub cleanup. | `R1` |
| `ENT-05` | `document_versions` | `id`, `document_id`, `parent_version_id` (nullable), `version_number` (`UNIQUE(document_id, version_number)`), `draft_revision` (`INT DEFAULT 0`), `storage_key`, `thumbnail_key`, `sha256_checksum`, `size_bytes`, `page_count`, `page_metadata_json` (dims/CropBox/rotation), `creation_reason` (`upload` \| `manual_save` \| `page_op` \| `restore` \| `ocr` \| `compress` \| `redact` \| `text_replace` \| `sign`), `label`, `created_by`, `created_at` | Immutable PDF binary snapshots. Never overwritten or mutated. `draft_revision` backs optimistic locking for `API-029`. | `R1` |
| `ENT-06` | `assets` | `id`, `workspace_id`, `document_id` (nullable for saved user signatures), `kind` (`overlay_image` \| `visual_signature` \| `stamp`), `is_saved_reusable` (`BOOL DEFAULT false`), `storage_key`, `mime_type` (PNG/JPEG), `width_px`, `height_px`, `size_bytes`, `created_by`, `created_at` | Uploaded images & visual signature graphics used in overlays. Unreferenced non-reusable assets swept after 7 days (`§4.6`). | `R1` |
| `ENT-07` | `annotation_layers` | `id`, `document_id`, `base_version_id`, `schema_version` (`INT DEFAULT 1`), `page_number`, `page_rotation_at_create` (`0\|90\|180\|270`), `kind` (`text_overlay` \| `image_overlay` \| `visual_signature` \| `highlight` \| `underline` \| `strikethrough` \| `sticky_note` \| `ink` \| `shape` \| `redaction_mark` \| `watermark`), `geometry_json` (`CNU` `0..1` coords), `style_json` (sizes in PDF pts), `payload_json` (text/comment/asset_id), `status` (`active` \| `resolved` \| `deleted`), `created_by`, `updated_at` | Non-destructive overlays & annotations bound to a PDF version. Indexed on `(document_id, base_version_id, page_number)`. `redaction_mark` is `Editor+` only. | `R1` |
| `ENT-08` | `comment_replies` | `id`, `annotation_layer_id`, `author_id`, `body`, `created_at`, `updated_at` | Threaded replies for `sticky_note` and review highlights. | `R2` |
| `ENT-09` | `jobs` | `id`, `workspace_id`, `document_id` (nullable for multi-doc merge), `base_version_id` (nullable), `type` (`inspect` \| `export` \| `merge` \| `split` \| `page_op` \| `compress` \| `ocr` \| `redact` \| `sign` \| `text_replace`), `queue_name` (`pdf_ops` \| `ocr`), `status` (`queued` \| `running` \| `succeeded` \| `failed` \| `cancelled`), `progress_pct`, `attempts`, `max_attempts` (`DEFAULT 3`), `params_json`, `result_json`, `error_code`, `error_message` (safe), `idempotency_key` (partial unique per workspace), `celery_task_id`, `worker_id`, `heartbeat_at`, `cancel_requested_at`, `created_by`, `started_at`, `finished_at`, `created_at` | Tracks all async jobs, retries, cancellation, active-job locks, and crash recovery (`§4.5`). | `R1` |
| `ENT-10` | `export_artifacts` | `id`, `workspace_id`, `document_id`, `job_id`, `storage_key`, `filename`, `mime_type` (`application/pdf` \| `application/zip`), `size_bytes`, `contains_drafts` (`BOOL NOT NULL DEFAULT false`), `status` (`active` \| `expired` \| `deleted`), `expires_at`, `created_by`, `created_at` | Temporary downloadable exports/split ZIPs swept after 24 h (`§4.6`). `contains_drafts` gates `Viewer` download access (`API-036`). | `R1` |
| `ENT-11` | `audit_logs` | `id`, `workspace_id`, `actor_user_id` (nullable for anon auth fail), `action` (e.g., `auth.login`, `doc.download`, `role.update`), `target_type`, `target_id`, `outcome` (`success` \| `failure`), `ip_address`, `user_agent`, `metadata_json` (no secrets/text), `created_at` | **Append-only** table. App DB role granted `INSERT` + `SELECT` only (no `UPDATE`/`DELETE`). Partitioned by month at scale. | `R2` |
| `ENT-12` | `refresh_tokens` | `id`, `user_id`, `family_id`, `token_hash` (SHA-256), `expires_at`, `revoked_at`, `replaced_by_id`, `device_label`, `ip_address`, `created_at` | Supports rotation and token-family reuse revocation (`SEC-002`). | `R1` |
| `ENT-13` | `email_tokens` | `id`, `user_id`, `purpose` (`verify_email` \| `reset_password`), `token_hash`, `expires_at`, `used_at`, `created_at` | Single-use hashed tokens for verification & password reset. | `R1` |
| `ENT-14` | `folders` | `id`, `workspace_id`, `parent_folder_id`, `name`, `created_by`, `created_at` | Optional nested folder hierarchy for team libraries. | `R2` |
| `ENT-15` | `invitations` | `id`, `workspace_id`, `email`, `role`, `token_hash`, `invited_by`, `expires_at`, `accepted_at`, `revoked_at`, `created_at` | Pending workspace member invites. | `R2` |
| `ENT-16` | `signature_records` | `id`, `document_id`, `version_id`, `kind` (`pades` \| `envelope`), `signer_cn`, `cert_fingerprint`, `trust_status` (`trusted` \| `self_signed` \| `unknown` \| `expired`), `integrity_valid`, `signed_at`, `verified_at`, `metadata_json` | Tracks verified cryptographic signatures and `R3` signing envelopes. | `R2`–`R3` |

---

## 6. REST API Endpoint Suggestions (`API`)

Base path: `/api/v1`. All responses use consistent JSON error envelopes: `{ "error": { "code": "...", "message": "...", "request_id": "..." } }`.

### 6.1 Health & Auth (`MOD-02`, `MOD-13`)

| ID | Method & Path | Purpose | Auth / Role | Release | FRs |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `API-001` | `GET /health/live` | Liveness probe (process up) | Public | `R1` | `NFR-012` |
| `API-002` | `GET /health/ready` | Readiness probe (DB + Redis ping) | Public (internal) | `R1` | `NFR-012` |
| `API-003` | `POST /auth/register` | Create account + personal workspace | Public (rate-limited) | `R1` | `FR-001` |
| `API-004` | `POST /auth/login` | Login; issue JWT + refresh cookie | Public (rate-limited) | `R1` | `FR-002` |
| `API-005` | `POST /auth/refresh` | Rotate refresh cookie; issue new JWT | Refresh cookie | `R1` | `FR-002` |
| `API-006` | `POST /auth/logout` | Revoke active refresh token family | Auth | `R1` | `FR-002` |
| `API-007` | `POST /auth/password-reset/request` | Send reset email (always `202`) | Public (rate-limited) | `R1` | `FR-003` |
| `API-008` | `POST /auth/password-reset/confirm` | Redeem reset token & revoke sessions | Public | `R1` | `FR-003` |
| `API-009` | `POST /auth/email/verify` | Redeem email verification token | Public | `R1` | `FR-004` |
| `API-010` | `GET /auth/me` | Current user profile & workspaces | Auth | `R1` | `FR-002` |
| `API-011` | `GET /auth/sessions` · `DELETE /auth/sessions/{id}` | List/revoke active refresh sessions | Auth | `R2` | `FR-002` |
| `API-012` | `GET /auth/sso/{org_slug}/login` · `POST /auth/sso/callback` | SAML 2.0 / OIDC SSO endpoints | Public | `R3` | `FR-042` |

### 6.2 Documents, Uploads & Assets (`MOD-04`, `MOD-06`)

| ID | Method & Path | Purpose | Auth / Role | Release | FRs |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `API-013` | `GET /workspaces/{wid}/documents` | List/search/sort/paginate documents | `Viewer+` | `R1` | `FR-007` |
| `API-014` | `POST /workspaces/{wid}/documents` | Multipart PDF upload (`R1`) | `Editor+` | `R1` | `FR-005`, `FR-006` |
| `API-015` | `POST /workspaces/{wid}/documents/upload-init` | Mint S3 pre-signed upload URL (`R2`) | `Editor+` | `R2` | `FR-041` |
| `API-016` | `POST /documents/{id}/upload-complete` | Finalize S3 upload & start inspect job | `Editor+` | `R2` | `FR-041` |
| `API-017` | `GET /documents/{id}` | Document details, scan flag, current version | `Viewer+` | `R1` | `FR-007`, `FR-010` |
| `API-018` | `PATCH /documents/{id}` | Rename or move folder (`R2`) | `Editor+` | `R1` | `FR-007` |
| `API-019` | `DELETE /documents/{id}` | Soft-delete document | `Editor+` / `Admin+` | `R1` | `FR-007` |
| `API-020` | `GET /documents/{id}/file` | Stream current committed PDF for viewer (or pre-signed URL in `R2`) | `Viewer+` | `R1` | `FR-008`, `FR-009`, `FR-024` |
| `API-021` | `GET /documents/{id}/thumbnail` | Fetch cover thumbnail | `Viewer+` | `R1` | `FR-007` |
| `API-022` | `POST /workspaces/{wid}/assets` | Upload PNG/JPEG overlay or visual signature image | `Editor+` | `R1` | `FR-012`, `FR-017` |
| `API-023` | `GET /assets/{id}/file` | Authorized stream of overlay/signature asset | `Viewer+` | `R1` | `FR-012`, `FR-024` |

### 6.3 Versions, Overlays & Annotations (`MOD-05`, `MOD-06`)

| ID | Method & Path | Purpose | Auth / Role | Release | FRs |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `API-024` | `GET /documents/{id}/versions` | List immutable version history | `Viewer+` | `R1` | `FR-025` |
| `API-025` | `POST /documents/{id}/versions` | Manual "Save Version" snapshot (bakes draft optional) | `Editor+` | `R1` | `FR-025` |
| `API-026` | `GET /documents/{id}/versions/{vid}/download` | Download specific version PDF | `Viewer+` | `R1` | `FR-024`, `FR-026` |
| `API-027` | `POST /documents/{id}/versions/{vid}/restore` | Restore version (creates new latest `vN+1`) | `Editor+` | `R1` | `FR-026` |
| `API-028` | `GET /documents/{id}/versions/{vid}/layers` | Fetch overlay & annotation layers (`redaction_mark` stripped unless `Editor+`) | `Viewer+` (no `redaction_mark`) / `Editor+` | `R1` | `FR-011`–`FR-016`, `FR-033` |
| `API-029` | `PUT /documents/{id}/versions/{vid}/layers` | Bulk save/sync draft layer changes (`draft_revision` optimistic lock) | `Editor+` | `R1` | `FR-011`–`FR-016`, `FR-033` |
| `API-030` | `POST /layers/{lid}/replies` · `PATCH /layers/{lid}/status` | Add threaded reply / resolve comment | `Viewer+` (reply option) / `Editor+` | `R2` | `FR-034`, `FR-035` |

### 6.4 PDF Operations, Jobs & Exports (`MOD-07`, `MOD-08`, `MOD-12`)

| ID | Method & Path | Purpose | Auth / Role | Release | FRs |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `API-031` | `POST /documents/{id}/page-ops` | Reorder, rotate, delete, duplicate pages (async → `vN+1`) | `Editor+` | `R1` | `FR-018`–`FR-020` |
| `API-032` | `POST /workspaces/{wid}/merge` | Merge 2–20 PDFs into new document (`202` job) | `Editor+` | `R1` | `FR-021` |
| `API-033` | `POST /documents/{id}/split` | Split by ranges / every N pages (`202` job) | `Editor+` | `R1` | `FR-022` |
| `API-034` | `POST /documents/{id}/export` | Export PDF with draft overlays/annotations into temp `ENT-10` artifact (`202` job, `Idempotency-Key` opt.). *(Viewers download committed `vN` via `API-026`.)* | `Editor+` | `R1` | `FR-023`, `FR-033` |
| `API-035` | `GET /jobs/{job_id}` · `POST /jobs/{job_id}/cancel` | Poll status/progress or request cooperative cancellation | `Viewer+` (read scoped) / `Editor+` or creator (cancel) | `R1` | `FR-027` |
| `API-036` | `GET /exports/{export_id}/download` | Download completed export/split ZIP | `Editor+` if `contains_drafts=true`; else `Viewer+` | `R1` | `FR-023`, `FR-024` |
| `API-037` | `POST /documents/{id}/compress` | Run compression preset (`light`/`balanced`/`smallest`) | `Editor+` | `R2` | `FR-028` |
| `API-038` | `POST /documents/{id}/ocr` | Queue OCR job (languages, `skip_text`, deskew) | `Editor+` | `R2` | `FR-029`, `FR-030` |
| `API-039` | `POST /documents/{id}/redact` | Apply true irreversible redactions (`202` job) | `Editor+` | `R2` | `FR-031` |
| `API-040` | `POST /documents/{id}/replace-text` | Opt-in limited single-line text replacement | `Editor+` | `R2` | `FR-032` |
| `API-041` | `POST /documents/{id}/sign` | Apply PAdES cryptographic signature (`.p12` in-memory) | `Editor+` | `R2` | `FR-039` |
| `API-042` | `GET /documents/{id}/signatures` | Inspect/verify embedded digital signatures | `Viewer+` | `R2` | `FR-040` |

### 6.5 Workspaces, Teams, RBAC & Audit Logs (`MOD-03`, `MOD-10`)

| ID | Method & Path | Purpose | Auth / Role | Release | FRs |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `API-043` | `GET /workspaces` · `POST /workspaces` | List user's workspaces / create team workspace (`R2`) | Auth | `R1` / `R2` | `FR-036` |
| `API-044` | `GET /workspaces/{wid}/members` | List members & roles | `Viewer+` | `R2` | `FR-036` |
| `API-045` | `POST /workspaces/{wid}/invitations` | Send member email invite with role | `Admin+` | `R2` | `FR-036` |
| `API-046` | `PATCH /workspaces/{wid}/members/{uid}` · `DELETE .../members/{uid}` | Change member role / remove member | `Admin+` (`Owner` for admin/owner) | `R2` | `FR-037` |
| `API-047` | `GET /workspaces/{wid}/audit-logs` · `GET .../audit-logs/export` | Filter/paginate or CSV/JSON export audit logs | `Admin+` | `R2` | `FR-038` |
| `API-048` | `POST /documents/{id}/legal-hold` · `POST /scim/v2/Users` | Enterprise legal hold & SCIM provisioning | Enterprise Admin | `R3` | `FR-042`, `FR-044` |

### 6.6 RBAC Permission Matrix (`R2`, enforced via `workspace_id` from `R1`)

| Action | `Viewer` | `Editor` | `Admin` | `Owner` |
| :--- | :---: | :---: | :---: | :---: |
| View/search committed PDF (`API-020`), view version history (`API-024`), download committed version (`API-026`) | ✅ | ✅ | ✅ | ✅ |
| Read non-sensitive annotations (`API-028`, excluding `redaction_mark`) | ✅ | ✅ | ✅ | ✅ |
| Download non-draft export/split ZIP (`API-036`, `contains_drafts=false`) | ✅ | ✅ | ✅ | ✅ |
| Export **uncommitted drafts** (`API-034`) or download draft artifacts (`contains_drafts=true`) | ❌ | ✅ | ✅ | ✅ |
| View/edit `redaction_mark` layers, upload PDF, edit overlays, page ops, merge/split, OCR, compress, redact, sign | ❌ | ✅ | ✅ | ✅ |
| Soft-delete any document, restore deleted docs | ❌ | Own only* | ✅ | ✅ |
| Invite/remove `Viewer`/`Editor`, change non-admin roles | ❌ | ❌ | ✅ | ✅ |
| View & export audit logs | ❌ | ❌ | ✅ | ✅ |
| Promote/demote `Admin`, delete workspace, transfer ownership | ❌ | ❌ | ❌ | ✅ |

*\*Configurable per org in `R2.1`. Note: client-only undo/redo (`FR-013`) has no backend API. Future `R3` endpoints for signing envelopes (`FR-043`), AcroForms/PDF-A/diff (`FR-045`), and commercial SDK reflow (`FR-046`) will be specified during `R3` detailed design.*

---

## 7. Planned Repository Layout (Blueprint Only — Not Created Yet)

```text
PDFMaster/
├── docs/                        # Planning documentation (created now)
│   ├── PRD.md
│   ├── SRS.md
│   ├── ARCHITECTURE.md
│   ├── TECH_STACK.md
│   ├── ROADMAP.md
│   └── ARCHITECTURE_REVIEW.md
├── backend/                     # FastAPI modular monolith (future R1 implementation)
│   ├── app/
│   │   ├── main.py              # App factory, middleware, router mounting
│   │   ├── core/                # MOD-13: config, db, redis, security, errors
│   │   ├── infrastructure/      # MOD-09: storage (local, s3), email
│   │   ├── modules/             # MOD-02..MOD-08, MOD-10..MOD-12
│   │   └── workers/             # Celery app, task definitions, queue routing
│   ├── migrations/              # Alembic database migrations
│   └── tests/                   # Unit, API, PDF fixture corpus, security tests
└── frontend/                    # React + TypeScript SPA (future R1 implementation)
    └── src/
        ├── app/                 # Routing, providers, global state
        ├── features/            # auth, library, viewer, editor, jobs, versions, teams
        ├── components/          # Shared accessible UI primitives
        └── api/                 # Generated OpenAPI client types & fetch wrapper
```

---

## 8. Cross-Cutting Operational Considerations

- **Structured Logging & Correlation:** Every HTTP request receives an `X-Request-ID` propagated into Celery job payloads so API logs and worker logs link cleanly during debugging.
- **Worker Queue Separation:** Run separate Celery queues so a slow 100-page OCR job never stalls a user's 2-second export or merge (`pdf_ops` queue vs `ocr` queue).
- **Temp File Hygiene & Cleanup:** Full retention, orphan reconciliation, and expired artifact rules live in `§4.6`. Workers create `/tmp/pdfmaster/<job_id>/` per task and unconditionally remove it inside `finally`.
- **Database Migrations:** Use **Alembic** with backward-compatible expand-and-contract migrations so rolling container deploys in `R2` do not break live requests.
- **Graceful Degradation:** If Redis is temporarily unavailable, `/health/ready` fails while read-only metadata endpoints may still succeed (rate limiting fails closed on auth endpoints).
