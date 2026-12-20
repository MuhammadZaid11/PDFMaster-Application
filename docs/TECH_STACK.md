# PDFMaster — Technology Stack & Selection Rationale

| Field | Value |
| :--- | :--- |
| **Document ID** | `DOC-TECH-001` |
| **Version** | `1.0.0` |
| **Status** | Approved for Architecture & Planning |
| **Last Updated** | 2026-12-20 |
| **Related Docs** | [PRD.md](./PRD.md) · [SRS.md](./SRS.md) · [ARCHITECTURE.md](./ARCHITECTURE.md) · [ROADMAP.md](./ROADMAP.md) · [ARCHITECTURE_REVIEW.md](./ARCHITECTURE_REVIEW.md) |

---

## 1. Stack Summary at a Glance

| Layer | Core Technology | License | Release | Primary Role |
| :--- | :--- | :--- | :--- | :--- |
| **Frontend Framework** | React + TypeScript (Vite) | MIT | `R1` | Single-page application, editor UI, state & type safety |
| **Frontend PDF Viewer** | PDF.js (`pdfjs-dist`) | Apache-2.0 | `R1` | Canvas PDF rendering, thumbnails, text layer & search |
| **Overlay / Drawing Layer** | HTML5 Canvas / SVG Overlay (custom React or Konva/Fabric evaluated in M2) | MIT | `R1` | Drag/resize/rotate text boxes, images, ink, shapes |
| **Backend API** | FastAPI + Python 3.12+ (Pydantic v2) | MIT | `R1` | Modular monolith REST API, validation, auto-OpenAPI docs |
| **ORM & Migrations** | SQLAlchemy 2.x (async or sync) + Alembic | MIT | `R1` | Typed DB access, parameterized queries, schema migrations |
| **PDF Inspection / Editing** | **PyMuPDF (`fitz`)** ⚠️ | **AGPLv3** (commercial opt.) | `R1`–`R2` | Fast thumbnails, overlays, redaction, text inspection, limited text replace |
| **PDF Structural Ops** | **pypdf** | BSD-3-Clause | `R1` | Pure-Python merge, split, rotate, page extraction, metadata |
| **Image Handling** | Pillow | HPND | `R1` | Overlay PNG/JPEG validation, strip EXIF, resize, compression helpers |
| **OCR Engine** | Tesseract OCR + OCRmyPDF wrapper | Apache-2.0 / MPL-2.0 | `R2` | Invisible searchable text layer on scanned PDFs, deskew |
| **Compression Helper (Opt.)** | Ghostscript ⚠️ / `qpdf` | AGPLv3 / Apache-2.0 | `R2` | Stronger PDF image downsampling & linearized stream cleanup |
| **Digital Signatures (Crypto)** | **`pyHanko`** | MIT | `R2`–`R3` | PAdES / PKCS#7 signing, ByteRange verification, LTV/timestamps (`R3`) |
| **Primary Database** | PostgreSQL 16+ | PostgreSQL License | `R1` | Users, workspaces, versions, JSON overlays, jobs, audit logs |
| **Broker / Cache / Rate Limit** | Redis 7+ | RSALv2/SSPLv1/AGPLv3 (note: Valkey BSD option) | `R1` | Celery broker, rate limits, short-lived cache |
| **Background Worker** | Celery (+ Celery Beat) | BSD-3-Clause | `R1` | Async merge, split, export, OCR, compression, redaction, cleanup |
| **Auth / Crypto Libraries** | `argon2-cffi`, `PyJWT` / `authlib`, `cryptography` | MIT / Apache-2.0 | `R1`–`R3` | Argon2id password hashing, JWT signing, PKCS#12 handling |
| **Object Storage** | Local Disk Adapter (`R1`) → **AWS S3** (`boto3`, `R2`) | Apache-2.0 | `R1`–`R2` | Durable binary PDF/image/export storage |
| **Containers & Cloud** | Docker, Docker Compose (`R1`/`R2`) → AWS ECS/RDS/ElastiCache/S3 (`R2`+) | Apache-2.0 | `R1`–`R3` | Reproducible dev/prod runtime and horizontal scaling |

> **⚠️ Licensing Watchlist:** Both **PyMuPDF** and **Ghostscript** use **AGPLv3** (commercial licenses are sold by Artifex). Before shipping a closed-source commercial SaaS (`R2`+), legal/leadership **must** resolve `RISK-001` (buy a commercial license, comply with AGPLv3 source disclosure, or swap to permissive alternatives such as `pypdfium2` + `pypdf` + `reportlab` + `pdfplumber`). Also note Redis licensing changes in v7.4+; **Valkey** (BSD-3-Clause) is a drop-in wire-compatible alternative if desired in cloud deployments.

---

## 2. Frontend Stack Details (`MOD-01`)

| Component | Selection | Why Chosen (Simple English) | Honest Limitations / Notes |
| :--- | :--- | :--- | :--- |
| **UI & Language** | React 18/19 + TypeScript (`strict: true`) + Vite | Fast dev builds, huge ecosystem, strong type checking that catches mismatched API fields before runtime. | Requires disciplined folder boundaries (`features/`) as editor grows. |
| **PDF Rendering** | **PDF.js** (`pdfjs-dist`) | Industry-standard browser PDF renderer used by Firefox. Displays PDFs cleanly with selectable text and zoom. | **Viewer, not an editor.** Does not bake custom overlays into PDF binaries; must be paired with server-side export. Run with `isEvalSupported: false` (`SEC-008`). |
| **Server State & API** | TanStack Query + OpenAPI-generated TS types (`openapi-typescript`) | Automatically caches document lists, handles retries, and simplifies job status polling. OpenAPI codegen keeps frontend/backend contracts in sync. | Debounce overlay auto-save carefully so drags don't spam `PUT` requests. |
| **Client Editor State** | Zustand (or React Context + Reducer) | Tiny, fast state store ideal for active tool, zoom level, selected overlay, and undo/redo history stack. | Keep undo/redo snapshots lightweight (diff or capped at 50 steps). |
| **Styling & UI Primitives** | Tailwind CSS + Radix UI / headless accessible components | Rapid consistent styling with built-in keyboard navigation, focus traps, and ARIA semantics (`NFR-010`). | Avoid building custom modals/dropdowns from scratch. |
| **Overlay Canvas Layer** | Positioned React/SVG layer (or lightweight Konva) synced to PDF.js viewport | Crisp vector highlights, simple accessible text editing inputs, normalized `0..1` coordinate persistence. | Test tightly on rotated/cropped pages (`RISK-004`). |
| **Testing & Quality** | Vitest, React Testing Library, Playwright, ESLint | Fast unit checks + real browser E2E & screenshot diffing for PDF coordinate alignment. | Keep E2E fixtures small and deterministic. |

---

## 3. Backend Stack Details (`MOD-02`–`MOD-13`)

| Component | Selection | Why Chosen (Simple English) | Honest Limitations / Notes |
| :--- | :--- | :--- | :--- |
| **Web Framework** | **FastAPI** (Python 3.12+) | Fast, modern Python framework with built-in Pydantic v2 validation and automatic OpenAPI docs that drive frontend TS types. | Python GIL does not hurt I/O API routes; CPU-heavy PDF work runs in separate Celery worker processes anyway. |
| **Validation** | Pydantic v2 | Strict request/response schemas stop bad coordinates, invalid page ranges, and unexpected JSON payloads at the API edge (`SEC-009`). | Keep overlay schemas versioned (`schema_version: 1`) for future evolution. |
| **Database Layer** | SQLAlchemy 2.x + Alembic | Mature ORM with parameterized SQL (SQLi safe), clean transaction control, and reliable versioned schema migrations. | Prefer explicit indexes and avoid N+1 lazy loads (`selectinload`). |
| **Background Jobs** | **Celery** + Redis (+ Celery Beat) | Battle-tested Python task queue supporting separate queues (`pdf_ops` vs `ocr`), retries with backoff, soft timeouts, and `max_tasks_per_child` restarts (`NFR-015`). | More setup than FastAPI `BackgroundTasks` (which are unsafe for heavy/crashable jobs). Alternatives if simpler ops preferred later: `Arq` or `Dramatiq`. |
| **Security & Auth** | `argon2-cffi`, `PyJWT` (RS256/EdDSA), `slowapi`/Redis limiter | Modern password hashing standard (Argon2id) and stateless short-lived JWTs paired with revocable refresh cookies. | Keep asymmetric keys rotatable via `kid` header in `R2`. |
| **Email** | Provider adapter (`SMTP` / AWS SES) | Simple interface; prints reset links to dev logs locally and sends real emails in staging/prod. | Configure SPF/DKIM/DMARC before prod launch to avoid spam folders. |
| **Observability** | `structlog` JSON logging + OpenTelemetry hooks | Correlates API requests and background jobs via `request_id`/`job_id`. Ready for Sentry/Datadog/CloudWatch. | Never log Authorization headers, cookies, reset tokens, or PDF text contents. |
| **Testing & Quality** | `pytest`, `httpx`, `ruff`, `mypy`, `bandit`, `pip-audit` | Enforces code quality, types, security checks, and automated PDF fixture verification. | Use real PostgreSQL/Redis in CI integration tests (not SQLite). |

---

## 4. PDF Processing Engines — Honest Capabilities & Trade-offs

No single open-source library solves all PDF problems. Here is the exact division of responsibilities behind `MOD-08`:

| Library / Tool | What It Does Well | What It Does NOT Do Well (Don't Overclaim!) | PDFMaster Usage |
| :--- | :--- | :--- | :--- |
| **PDF.js** | Smooth browser rendering, zoom, thumbnails, text selection/search on native PDFs, basic link/annotation display. | Does **not** edit/rewrite full PDF files, perform OCR, compress images, or apply cryptographic signatures. | Browser viewer (`R1`+). |
| **pypdf** | Clean pure-Python (BSD) structural ops: merge, split, page reorder, rotate, duplicate, page count, basic metadata, encryption checks. | Slow/unable to rasterize pages to PNG; limited layout/font rendering; not ideal for drawing rich Unicode overlays or redacting pixels. | Merge, split, structural page ops, PDF header/metadata checks (`R1`+). |
| **PyMuPDF (`fitz`)** | Very fast C-backed (MuPDF) rendering of thumbnails/previews, inserting text/image/shape/annotation overlays, **true pixel + text redaction** (`apply_redactions`), bounding-box text inspection. | **AGPLv3 license** (`RISK-001`). Not a Word-like paragraph reflow editor. Raw PyMuPDF does not implement full enterprise PAdES/LTV signing workflows. | Thumbnails, scan detection, overlay/annotation export (`R1`); redaction & limited single-line text replace (`R2`). |
| **Pillow** | Safe PNG/JPEG decoding, stripping EXIF metadata, image dimension inspection, downsampling images before embedding. | Does not understand PDF structure on its own. | Image overlay validation (`R1`); compression helpers (`R2`). |
| **OCRmyPDF + Tesseract** | Mature open-source pipeline that analyzes scanned PDFs, deskews pages, and embeds an invisible searchable PDF text layer (`--skip-text` preserves native pages). | Slow CPU work; imperfect accuracy on handwriting, blurry scans, skewed tables, or complex scripts; does **not** make pages reflowably editable. | Async OCR worker (`R2`). |
| **qpdf / Ghostscript** | `qpdf` (Apache-2.0) repairs/optimizes object streams & linearization; Ghostscript aggressively downsamples embedded images for strong compression and PDF/A conversion. | Ghostscript is **AGPLv3** (licensing review) and heavy subprocess invocation requires strict sandboxing (`SEC-010`). | Optional `R2` compression presets & `R3` PDF/A conversion. |
| **pyHanko** | Dedicated MIT-licensed Python library for **PAdES / PKCS#7** cryptographic PDF signatures, ByteRange verification, incremental updates, RFC 3161 timestamps, and LTV. | Does not provide a trusted Certificate Authority (CA) identity—self-signed certs won't show green "trusted" checkmarks in Adobe Acrobat without AATL/eIDAS CA certs. | Basic cryptographic sign/verify (`R2`); enterprise CA/HSM/LTV (`R3`). |
| **Commercial PDF SDK** *(Future Eval Only)* | Apryse (PDFTron), Nutrient (PSPDFKit), or Foxit SDK provide commercial-grade paragraph reflow editing, complex AcroForms, XFA fallback, and commercial SLAs. | Significant annual licensing fees (often tens of thousands USD/year). | Optional `R3` evaluation if enterprise revenue justifies cost (`FR-046`). |

---

## 5. Data & Messaging Infrastructure

| Component | Role | Practical Notes |
| :--- | :--- | :--- |
| **PostgreSQL 16+** | System of record for all structured metadata, users, workspaces, RBAC, versions, JSON overlays, jobs, and append-only audit logs. | Use `JSONB` for flexible overlay/style payloads and `page_metadata_json`. Use separate least-privilege DB roles in `R2` so the app cannot `UPDATE`/`DELETE` `audit_logs`. |
| **Redis 7+** (or Valkey) | Celery task broker, auth rate-limiting counters, ephemeral job progress cache, and optional short-lived metadata cache. | Never store permanent document data only in Redis; treat Redis as volatile (except queued tasks configured with AOF persistence in prod). |
| **Local FS → AWS S3** | Stores PDF binaries, thumbnails, overlay images, visual signature PNGs, and temporary export/split ZIPs. | In `R1`, mount a persistent Docker volume outside the web root. In `R2`, migrate to private AWS S3 bucket with Block Public Access enabled, SSE-S3/SSE-KMS encryption, lifecycle rule to auto-delete temp exports (`exports/*`) after 24–48 h. |

---

## 6. Deployment & DevOps Evolution

| Phase | Infrastructure | CI/CD & Tooling |
| :--- | :--- | :--- |
| **`R1` (MVP / Dev & Beta)** | Docker Compose on local dev / single hardened VM: `frontend` (Nginx static build), `api` (Uvicorn/Gunicorn), `worker` (Celery `pdf_ops`), `beat`, `postgres`, `redis`, persistent volume. | GitHub Actions: lint (`ruff`, `eslint`), types (`mypy`, `tsc`), `pytest` + fixture corpus, `Vitest`, `Playwright` smoke, `pip-audit`/`npm audit`. |
| **`R2` (Cloud Production)** | AWS (or equivalent cloud): ALB + TLS (ACM), ECS Fargate (or EKS) running stateless `api` + autoscaled `pdf_ops` and `ocr` workers, RDS PostgreSQL (Multi-AZ + PITR), ElastiCache Redis (TLS), AWS S3 (private, encrypted), Secrets Manager, CloudWatch/Sentry. | Container image scanning (Trivy), blue/green or rolling deploys, expand-and-contract Alembic migrations, automated staging deploys. |
| **`R3` (Enterprise Scale)** | Multi-AZ/multi-region DR, AWS WAF, VPC private subnets & VPC endpoints for S3/Secrets Manager, KMS CMK / HSM, GuardDuty Malware Protection for S3, OpenTelemetry + SIEM log forwarder. | Terraform/IaC modules, SOC 2 automated compliance evidence, regular third-party penetration testing. |

---

## 7. Key Fonts & Unicode Strategy (`RISK-006`)

Standard PDF built-in fonts (Helvetica, Times-Roman, Courier) only cover basic Latin-1 characters (`WinAnsiEncoding`). If a user types `€`, `—`, Polish/Turkish accents, Cyrillic, Arabic, or CJK into a text overlay and we use Helvetica, the export renders blank boxes (`□`) or crashes.

**Practical Solution:**
- Bundle permissive open-license fonts (e.g., **Noto Sans**, **Noto Serif**, **Noto Sans Mono**) inside the backend/worker Docker image for overlay export rendering (`R1`).
- In `R2`, allow workspace custom font uploads and add proper RTL/complex-script shaping checks (e.g., HarfBuzz/Pango evaluation) before promising full Arabic/Indic/CJK parity.

---

## 8. Version Compatibility Matrix & Runtime Notes

Pin exact patch versions via lockfiles (`uv.lock` / `poetry.lock`, `package-lock.json` / `pnpm-lock.yaml`) when `M0` starts. Watch these specific compatibility constraints:

| Combination | Compatibility Constraint / Gotcha | Mitigation |
| :--- | :--- | :--- |
| **Python 3.12 + C PDF libs** | `PyMuPDF`, `Pillow`, and `cryptography` ship prebuilt Linux/Windows wheels, but Alpine (`musl`) often fails or compiles slowly. | Use **Debian slim** (`python:3.12-slim`) Docker base images—never Alpine—for API and worker containers. |
| **PDF.js + Worker Script** | `pdfjs-dist` throws runtime errors if the main library and `pdf.worker.mjs` versions mismatch (or if served from a mismatched CDN). | Bundle the matching `pdf.worker.mjs` directly from the installed `pdfjs-dist` npm package via Vite; pin exact minor version. |
| **Celery 5.x + Redis 7.x / Valkey** | If Redis `visibility_timeout` (default 3600 s or overridden too low) is *shorter* than a task's `hard_time_limit`, Redis redelivers an in-flight OCR job to a second worker. | Set `visibility_timeout=1800` ≥ 2.5× OCR `time_limit=660` (`ARCHITECTURE.md §4.5`). Avoid unmaintained `kombu` combinations; keep Celery/Kombu/redis-py matched via lockfile. |
| **SQLAlchemy 2.x + FastAPI + Celery** | Async SQLAlchemy sessions (`asyncpg`) cannot be shared directly across synchronous Celery prefork workers. | Keep domain service logic cleanly callable from both sync Celery sessions (`psycopg[binary]`) and FastAPI (either sync SQLAlchemy everywhere for simplicity in `R1` or dedicated async/sync session factories). |
| **OCRmyPDF + Tesseract + OS Tools (`R2`)** | OCRmyPDF wraps external CLI binaries (`tesseract`, `qpdf`, `unpaper`, optional `ghostscript`) with strict minimum version requirements. | Install OS packages inside a dedicated **OCR worker image** so the fast `api` and `pdf_ops` images stay small and low-CVE. |
| **pyHanko + `cryptography` + `pypdf` (`R2`)** | `pyHanko` has its own PDF parser/incremental writer; upgrading `cryptography` across major versions can break older `pyHanko` releases. | Run signing/verification tests (`TC-018`) in CI on every Dependabot bump before merging. |
| **Node.js 22 LTS + Vite + React 18/19** | Some older canvas/UI wrapper libraries lag React 19 peer dependencies. | Confirm `peerDependencies` during `M0` scaffold; stay on React 18.3 LTS if any chosen UI library lacks React 19 support. |

---

## 9. Alternatives Considered & Rejected (Simple English)

| Rejected Option | Why We Passed (For Now) |
| :--- | :--- |
| **Microservices from Day 1** | Too much operational overhead (service discovery, distributed tracing, network failures) for an early team. Modular monolith gives clean code without the headache. |
| **MongoDB / NoSQL Primary DB** | PDFMaster data is heavily relational (users → workspaces → roles → documents → versions → audit logs). PostgreSQL gives ACID transactions *and* `JSONB` for overlays. |
| **Storing PDFs Inside PostgreSQL (`BYTEA`)** | Bloats database backups, RAM cache, and queries fast. Object storage (local disk / S3) is cheaper, faster, and scales cleanly. |
| **Client-Side-Only PDF Editing (`pdf-lib` only)** | Great for lightweight tweaks, but weak for large PDFs, OCR, true redaction, cryptographic signing, and enterprise audit/RBAC guarantees. Still useful as a minor future helper, not the core engine. |
| **FastAPI `BackgroundTasks` for PDF Jobs** | Runs inside the web server process—if the request/pod restarts or a PDF eats 2 GB RAM, the whole API dies and jobs vanish. Celery + Redis isolates failures cleanly. |
| **Drawing Black Boxes as "Redaction"** | Dangerous security trap—underlying text stays readable and copyable (`RISK-005`). Wait for true redaction in `R2`. |
