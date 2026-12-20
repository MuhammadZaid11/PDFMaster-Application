# PDFMaster — Software Requirements Specification (SRS)

| Field | Value |
| :--- | :--- |
| **Document ID** | `DOC-SRS-001` |
| **Version** | `1.0.0` |
| **Status** | Approved for Architecture & Planning |
| **Last Updated** | 2026-12-20 |
| **Related Docs** | [PRD.md](./PRD.md) · [ARCHITECTURE.md](./ARCHITECTURE.md) · [TECH_STACK.md](./TECH_STACK.md) · [ROADMAP.md](./ROADMAP.md) |

---

## 1. Introduction & Conventions

This Software Requirements Specification (SRS) translates the product goals in [PRD.md](./PRD.md) into testable engineering requirements, security controls, non-functional targets, risks, and verification criteria.

- **Requirement keywords:** **MUST** (mandatory), **SHOULD** (strongly recommended; deviation requires ADR), **MAY** (optional).
- **Release tags:** `R1` (MVP), `R2` (Later Releases), `R3` (Future Enterprise).
- **Coordinate system note:** All persisted overlay, highlight, ink, shape, and redaction coordinates **MUST** use the single canonical **CNU (Canonical Normalized Upright CropBox)** system defined in Section 1.1 below.

### 1.1 Canonical PDF Coordinate System (`CNU`)

> **Plain-English Rule:** Picture the page printed right-side up in front of you. `(0, 0)` is the **top-left corner** of the visible page area (`CropBox`), and `(1, 1)` is the **bottom-right corner**. Every box or point is stored as a percentage of that visible page, so zoom levels and screen DPI never shift your edits.

| Property | Canonical Specification |
| :--- | :--- |
| **Reference Box** | Effective `CropBox` intersected with `MediaBox` (falls back to `MediaBox` if `CropBox` is absent). |
| **Orientation** | **Upright displayed page** — *after* applying `/Rotate` (`r = (/Rotate mod 360) ∈ {0, 90, 180, 270}` clockwise). |
| **Origin & Axes** | Top-left `(0.0, 0.0)` of upright `CropBox`; `+x` right to `1.0`, `+y` down to `1.0`. |
| **Stored Geometry** | Rectangles `{ x, y, w, h }`, quads `[[x,y]×4]`, and ink polylines `[[x,y]…]` in `[0.0, 1.0]` floats. `NaN`, `Infinity`, and negative `w`/`h` **MUST** be rejected. |
| **Typography & Stroke Sizes** | Stored in **PDF points** (`font_size_pt`, `stroke_width_pt`, where 72 pt = 1 inch) independent of browser zoom; UI scales by `viewport.scale`. |
| **Optional Element Rotation** | `element_rotation_deg` clockwise relative to the upright page (default `0`). |
| **Stored Anchor Metadata** | Each `ENT-07` record **MUST** store `base_version_id`, `schema_version` (`1`), and `page_rotation_at_create` (`0\|90\|180\|270`). |

**Forward Transform (Raw PDF User Space → `CNU`):** Given raw `CropBox` `(x0, y0, x1, y1)` in PDF points (`+y` up), `W_raw = x1 - x0`, `H_raw = y1 - y0`, and clockwise rotation `r`:
1. Translate to CropBox-local top-left (`+y` down): `lx = x_pdf - x0`, `ly = y1 - y_pdf`.
2. Rotate clockwise to upright displayed coordinates `(ux, uy)` and dimensions `(W_disp, H_disp)`:
   - `r = 0°`: `ux = lx`, `uy = ly`, `(W_disp, H_disp) = (W_raw, H_raw)`
   - `r = 90°`: `ux = H_raw - ly`, `uy = lx`, `(W_disp, H_disp) = (H_raw, W_raw)`
   - `r = 180°`: `ux = W_raw - lx`, `uy = H_raw - ly`, `(W_disp, H_disp) = (W_raw, H_raw)`
   - `r = 270°`: `ux = ly`, `uy = W_raw - lx`, `(W_disp, H_disp) = (H_raw, W_raw)`
3. Normalize: `nx = ux / W_disp`, `ny = uy / H_disp`.

**Inverse Transform (`CNU` → Raw PDF User Space):**
1. Denormalize: `ux = nx * W_disp`, `uy = ny * H_disp`.
2. Unrotate:
   - `r = 0°`: `lx = ux`, `ly = uy`
   - `r = 90°`: `lx = uy`, `ly = H_raw - ux`
   - `r = 180°`: `lx = W_raw - ux`, `ly = H_raw - uy`
   - `r = 270°`: `lx = W_raw - uy`, `ly = ux`
3. Translate back to PDF User Space: `x_pdf = lx + x0`, `y_pdf = y1 - ly`.

**Round-trip accuracy requirement:** `inverse(forward(p))` **MUST** match `p` within **`±0.01 pt`** in automated unit tests across all four rotations and non-zero `CropBox` offsets. On page rotation (`FR-019`), overlays rotating with the page **MUST** transform coordinates consistently to match the new upright orientation.

---

## 2. Functional Requirements (`FR`) & Acceptance Criteria (`AC`)

### 2.1 `R1` (MVP) — Authentication & Account Management

| ID | Story | Requirement Statement | Acceptance Criteria |
| :--- | :--- | :--- | :--- |
| `FR-001` | `US-001` | System **MUST** support email/password registration with email format validation, password strength checks (min 10 chars, non-common), and unique lowercase email enforcement. | `AC-001`: Registering a new valid email returns `201`, creates a user + default personal workspace (`ENT-01`, `ENT-02`), hashes password with Argon2id, and rejects duplicate emails with `409` without leaking internal errors. |
| `FR-002` | `US-001` | System **MUST** authenticate users with short-lived JWT access tokens (≤ 15 min) and rotating opaque refresh tokens stored in `HttpOnly`, `Secure`, `SameSite=Lax` cookies (hashed in DB/Redis). | `AC-002`: Valid login issues access + refresh tokens. Reusing a rotated refresh token invalidates the entire token family and returns `401`. Logout revokes the active refresh token. |
| `FR-003` | `US-001` | System **MUST** provide a time-limited, single-use password reset flow via emailed token (hashed at rest, TTL ≤ 30 min). | `AC-003`: Requesting a reset always returns `202` regardless of email existence (prevents user enumeration). Redeeming a valid token updates the password, invalidates the token, and revokes all existing refresh sessions. |
| `FR-004` | `US-001` | System **SHOULD** support email verification tokens upon signup before unlocking export/share limits in production. | `AC-004`: Clicking a valid verification link sets `email_verified_at`. Unverified accounts see a non-blocking banner in dev and enforce configured limits in prod. |

### 2.2 `R1` (MVP) — Upload, Validation & Document Library

| ID | Story | Requirement Statement | Acceptance Criteria |
| :--- | :--- | :--- | :--- |
| `FR-005` | `US-002` | System **MUST** accept PDF uploads via multipart upload (`R1`), verify `%PDF-` magic bytes, MIME type, file size cap (default 50 MB), page count cap (default 500), and reject corrupted or encrypted-without-password PDFs gracefully. | `AC-005`: Uploading a renamed `.exe`/`.html` file returns `415`. Uploading a > 50 MB file returns `413`. Uploading a valid PDF creates `ENT-04` (document), `ENT-05` (version 1, immutable original), extracts page count & page dimensions, and returns `201`. |
| `FR-006` | `US-002` | System **MUST** store uploaded binaries through a storage adapter interface (`local` disk in `R1`, `S3` in `R2`) using server-generated UUID keys, never user-supplied filenames. | `AC-006`: File paths containing `../` or special characters are sanitized for display only and never influence storage keys. Original `v1` file bytes remain unmodified after edits. |
| `FR-007` | `US-002` | System **MUST** provide a personal document library with pagination, title search, sort (updated/created/size/name), rename, and soft delete (with scheduled purge). | `AC-007`: Users only see documents belonging to workspaces they have access to. Soft-deleted documents return `404` on normal read endpoints and are excluded from list queries. |

### 2.3 `R1` (MVP) — Viewing & Scanned-PDF Detection

| ID | Story | Requirement Statement | Acceptance Criteria |
| :--- | :--- | :--- | :--- |
| `FR-008` | `US-003` | Frontend **MUST** render PDFs using PDF.js with zoom controls (25%–400%, fit-width, fit-page), page navigation, keyboard shortcuts, lazy-rendered page thumbnails, and virtualization for large documents. | `AC-008`: A 200-page PDF scrolls smoothly without rendering all 200 full-res canvases simultaneously (only viewport + buffer pages rendered). |
| `FR-009` | `US-003` | System **MUST** enable native text selection and in-document text search (case-insensitive, next/prev match) on PDFs that contain a text layer. | `AC-009`: Searching a known word in a native-text PDF highlights matches and jumps to the matching page with match count shown. |
| `FR-010` | `US-004` | Backend **MUST** analyze uploaded PDFs (on ingest) to flag likely scanned/image-only pages (e.g., pages with large raster images and near-zero extracted text characters) and expose `is_likely_scanned` + `scanned_page_count`. | `AC-010`: Uploading an image-only scanned PDF displays a clear UI banner explaining that text search, text highlight, and existing-text editing require OCR (`R2`), while visual overlays and page operations remain available. |

### 2.4 `R1` (MVP) — Non-Destructive Overlay Editing & Annotations

> **Design Note:** All `FR-011`–`FR-017` items are stored as structured JSON draft records (`ENT-07`) layered *on top* of a specific document version. They do **not** alter existing PDF text streams.

| ID | Story | Requirement Statement | Acceptance Criteria |
| :--- | :--- | :--- | :--- |
| `FR-011` | `US-005` | Users **MUST** be able to add, edit, move, resize, and delete text box overlays with configurable font family (safe standard PDF fonts: Helvetica/Arial, Times, Courier), size, color, bold/italic, alignment, and optional opaque background fill. | `AC-011`: Saving a text overlay persists normalized coordinates, survives browser reload at identical relative position across zoom levels (75%, 100%, 200%), and renders identically after PDF export (±2 pt tolerance). |
| `FR-012` | `US-005` | Users **MUST** be able to upload and place PNG or JPEG image overlays (max 10 MB per image, stripped of metadata/SVG disallowed), move, resize with aspect-ratio lock, adjust opacity, and delete them. | `AC-012`: SVG files are rejected (`415`) to prevent script injection. Placed PNG with transparency preserves alpha channel in viewer and exported PDF. |
| `FR-013` | `US-005` | Editor **SHOULD** provide undo/redo stack (minimum 50 steps) for overlay and annotation actions within an active session. | `AC-013`: Pressing `Ctrl/Cmd+Z` reverts the last add/move/delete overlay action; `Ctrl/Cmd+Shift+Z` reapplies it. |
| `FR-014` | `US-006` | Users **MUST** be able to highlight, underline, and strike through selected text on native-text PDFs with customizable color and opacity. | `AC-014`: Highlight stores page index, normalized quad points, and color. On scanned pages, UI suggests rectangle highlight or freehand marker instead. |
| `FR-015` | `US-006` | Users **MUST** be able to add, edit, and delete sticky-note/comment pins on any page. | `AC-015`: Clicking a sticky-note pin opens the note text. Author and timestamp are stored; note text is safely HTML-escaped on display. |
| `FR-016` | `US-006` | Users **MUST** be able to draw freehand ink strokes and simple vector shapes (rectangle, ellipse, line, arrow) with stroke color, thickness, opacity, and optional fill. | `AC-016`: Freehand strokes store simplified polyline points to keep JSON payloads bounded; shapes survive reload and export accurately. |
| `FR-017` | `US-007` | Users **SHOULD** be able to create and place a **visual signature image** (draw on canvas, type in cursive font rendered to PNG, or upload PNG/JPEG). UI **MUST** display a clear disclaimer that visual signatures are not cryptographically certified (`R2`/`R3`). | `AC-017`: Disclaimer text is visible in the signature modal. Placed visual signature behaves as a transparent image overlay on export. |

### 2.5 `R1` (MVP) — Page Operations, Merge, Split & Export

| ID | Story | Requirement Statement | Acceptance Criteria |
| :--- | :--- | :--- | :--- |
| `FR-018` | `US-008` | Users **MUST** be able to reorder pages via drag-and-drop thumbnail grid and save as a new document version. | `AC-018`: Reordering `[1,2,3]` to `[3,1,2]` produces a new immutable version (`vN+1`) with pages in order `3,1,2`; `vN` remains downloadable unchanged. |
| `FR-019` | `US-008` | Users **MUST** be able to rotate individual or selected pages by 90°, 180°, or 270° clockwise/counter-clockwise. | `AC-019`: Rotated pages persist `/Rotate` metadata accurately, adjust overlays consistently, and open with the same orientation in Adobe Acrobat, Chrome, and Preview. |
| `FR-020` | `US-008` | Users **MUST** be able to delete or duplicate selected pages, preventing deletion of the last remaining page in a document. | `AC-020`: Attempting to delete all pages returns `400` with a clear validation message. |
| `FR-021` | `US-009` | Users **MUST** be able to merge 2 to 20 owned PDFs (within combined size/page limits, e.g., 100 MB / 1,000 pages) in a user-defined order into a **new** document via background job. | `AC-021`: Merge creates an async job (`ENT-09`), returns `202` with `job_id`, and upon completion creates a new document whose page count equals the sum of inputs. Source PDFs remain intact. |
| `FR-022` | `US-010` | Users **MUST** be able to split a PDF by custom page ranges (e.g., `1-3, 5, 7-9`), every `N` pages, or extract selected pages into new PDF document(s) or a downloadable ZIP archive. | `AC-022`: Invalid ranges (e.g., `0-5`, `10-2`, out-of-bounds) return `400`. Valid split runs asynchronously and outputs accurate page counts matching the requested ranges. |
| `FR-023` | `US-011` | System **MUST** allow **`Editor+`** users to export documents asynchronously via `API-034` by applying active draft overlays and annotations onto the current version's PDF bytes into a temporary `ENT-10` artifact (does **not** mutate `ENT-05`), supporting **Flattened** (default) and **Standard Annotations**. **`Viewer`** users **MUST** download committed immutable versions via `API-026` instead and **MUST** receive `403` on draft-baking exports or `contains_drafts=true` artifacts. | `AC-023`: Exported PDF opens cleanly in PDF.js, Chrome PDF viewer, and external PDF readers without corruption warnings. Original upload bytes remain identical (verified by SHA-256 checksum). `Viewer` attempting `POST /export` with drafts receives `403`. |
| `FR-024` | `US-011` | System **MUST** authorize every download/preview request against workspace membership and serve safe headers (`Content-Disposition: attachment` for downloads, `X-Content-Type-Options: nosniff`). | `AC-024`: User B attempting to download User A's document ID receives `403` or `404` with zero metadata leakage. |

### 2.6 `R1` (MVP) — Versioning & Async Job UX

| ID | Story | Requirement Statement | Acceptance Criteria |
| :--- | :--- | :--- | :--- |
| `FR-025` | `US-012` | System **MUST** maintain immutable document versions (`ENT-05`) with unique `(document_id, version_number)`, SHA-256 checksum, byte size, page count, creation reason (`upload`, `manual_save`, `page_op`, `restore`, `ocr`, `compress`, `redact`, `text_replace`, `sign`), author, and timestamp, using optimistic concurrency (`expected_base_version_id`) and write-storage-before-DB-commit atomicity. | `AC-025`: Performing page reorder/delete/rotate or clicking "Save Version" creates `vN+1` without mutating `vN`. Concurrent mutating jobs on the same `vN` fail cleanly with `VERSION_CONFLICT` (`409`) instead of overwriting or duplicating `version_number`. Version list shows newest first. |
| `FR-026` | `US-012` | Users **MUST** be able to download any prior version and restore a prior version (implemented as creating a *new* latest version copying the chosen historical snapshot—never deleting newer history). | `AC-026`: Restoring `v2` when current is `v4` creates `v5` with identical SHA-256 to `v2`, preserving `v3` and `v4`. |
| `FR-027` | `US-013` | System **MUST** expose a job status & cooperative cancellation endpoint (`queued`, `running`, `succeeded`, `failed`, `cancelled`, progress %, safe error code/message) supporting `Idempotency-Key` deduplication and active mutating-job prevention. | `AC-027`: Replaying the same `Idempotency-Key` returns the existing `job_id`. Cancelling a queued job prevents execution; cancelling a running job stops cleanly between stages. Failed jobs expose user-safe error summaries (never stack traces) and release temp files. |

### 2.7 `R2` (Later Releases) — Compression, OCR, Redaction, Limited Text Edit & Collaboration

| ID | Story | Requirement Statement | Acceptance Criteria |
| :--- | :--- | :--- | :--- |
| `FR-028` | `US-014` | System **MUST** compress PDFs asynchronously using 3 presets (`light`/lossless structural, `balanced`/150 DPI JPEG recompression, `smallest`/96–110 DPI JPEG) and report before/after byte size and % saved. Note: must never claim compression always shrinks text/vector-only PDFs. | `AC-028`: If compressed output ≥ original size, system informs user and keeps original unless user overrides. Original remains preserved as prior version. |
| `FR-029` | `US-015` | System **MUST** run OCR asynchronously on scanned/mixed PDFs using Tesseract / OCRmyPDF to produce a new searchable version containing an invisible aligned text layer, selectable language(s), and auto-deskew option. | `AC-029`: After OCR completes on a clean 300-DPI English printed scan, text search and copy work on the new version, with OCR disclaimer noting accuracy depends on scan quality. |
| `FR-030` | `US-015` | System **SHOULD** allow running OCR on *only* pages flagged as image-only (`--skip-text`) to preserve existing native text streams. | `AC-030`: Mixed native+scanned PDF retains crisp selectable vector text on native pages while gaining searchable text on scanned pages. |
| `FR-031` | `US-016` | System **MUST** implement **true irreversible redaction**: users mark redaction boxes, confirm warning, and backend applies PyMuPDF redaction (`apply_redactions`) removing underlying text operators, vector drawings, and intersecting image pixels into a new version. | `AC-031`: Text extraction (`pdftotext`/PyMuPDF/PDF.js copy) on the redacted output **cannot** recover any redacted substring, and screenshot inspection confirms area is scrubbed. Metadata sanitization runs optionally. |
| `FR-032` | `US-017` | System **SHOULD** provide opt-in **limited existing-text replacement** for simple single-line spans on native PDFs (via redact-and-reinsert) with mandatory pre-edit warning about missing fonts, kerning, and lack of reflow. | `AC-032`: If target text uses an unembedded/complex font or is on a scanned page, UI disables replacement and recommends overlay or OCR. |
| `FR-033` | `US-018` | System **SHOULD** apply configurable text/image watermarks, headers/footers, and automatic page numbers (`Page X of Y`) to selected page ranges as overlays or exported layers. | `AC-033`: Applying watermarks to even pages only leaves odd pages untouched and exports consistently. |
| `FR-034` | `US-019` | System **MUST** support threaded replies on sticky-note/highlight comments with `open`/`resolved` status and author attribution. | `AC-034`: Resolving a thread hides it under default "Open" filter and persists in DB. |
| `FR-035` | `US-019` | System **SHOULD** notify mentioned users (`@email`/member) inside workspace comments via in-app notification bell / optional email. | `AC-035`: Only workspace members appear in `@mention` autocomplete. |
| `FR-036` | `US-020` | System **MUST** support multi-user organization workspaces (`ENT-02`), email invitations (signed token, expiring 7 days), member listing, removal, and ownership transfer. | `AC-036`: Removed member loses access immediately on next request (even with unexpired access token via membership DB/cache check). |
| `FR-037` | `US-020` | System **MUST** enforce RBAC (`Owner`, `Admin`, `Editor`, `Viewer`) on every workspace/document API endpoint using a centralized authorization dependency. `Viewer` **MAY** view/download committed versions (`API-020`, `API-026`) and non-sensitive shared annotations, but **MUST NOT** view unapplied `redaction_mark` layers, export uncommitted drafts (`API-034`), or download draft artifacts (`contains_drafts=true`). | `AC-037`: `Viewer` cannot upload, edit, delete, read `redaction_mark` layers, export drafts, or trigger mutating jobs (`403`), but can download committed `vN` (`200`). `Editor` cannot invite/remove users or view org audit logs (`403`). Only `Owner` can delete the workspace or transfer ownership. |
| `FR-038` | `US-021` | System **MUST** write append-only audit log entries (`ENT-11`) for auth events, uploads, views/downloads, edits, exports, structural ops, deletions, shares, and role changes, viewable/exportable (CSV/JSON) by `Owner`/`Admin`. | `AC-038`: No API endpoint allows updating or deleting audit logs. Sensitive fields (passwords, tokens, document text contents) are never logged. |
| `FR-039` | `US-022` | System **SHOULD** apply cryptographic **PAdES / PKCS#7 digital signatures** using `pyHanko` with a user-uploaded PKCS#12 (`.p12`/`.pfx`) certificate (passphrase held in memory only, never persisted) or org-managed certificate, generating a new signed version. | `AC-039`: Modifying even 1 byte of the signed PDF outside incremental update breaks signature verification in Acrobat and PDFMaster. UI clearly states trust-store limitations if self-signed. |
| `FR-040` | `US-022` | System **SHOULD** inspect and display embedded PDF digital signatures (signer CN, signing time, integrity valid/invalid, certificate trust status: *trusted*, *self-signed/unknown*, *expired*). | `AC-040`: Opening a tampered signed PDF shows clear "Signature Invalid / Document Altered" status badge. |
| `FR-041` | `US-023` | System **MUST** support AWS S3 storage adapter with server-side encryption (SSE-S3 or SSE-KMS), private buckets, and short-lived pre-signed upload/download URLs (≤ 5 min TTL). | `AC-041`: Zero public S3 objects exist; switching `STORAGE_BACKEND=s3` requires no changes to business logic modules. |

### 2.8 `R3` (Future Enterprise) — Summary Requirements

| ID | Story | Requirement Statement | High-Level Acceptance Indicator |
| :--- | :--- | :--- | :--- |
| `FR-042` | `US-024` | Support enterprise SSO (SAML 2.0, OIDC), SCIM 2.0 provisioning/deprovisioning, and enforced MFA (TOTP, WebAuthn/Passkeys). | Enterprise orgs can disable password login and revoke access via IdP deprovisioning within minutes. |
| `FR-043` | `US-025` | Support multi-party sequential signing envelopes, AATL/eIDAS CA & HSM/Cloud KMS signing keys, RFC 3161 timestamps, and LTV validation. | Legally recognized audit certificate bundle generated per completed envelope. |
| `FR-044` | `US-026` | Support retention policies, legal hold (preventing delete/purge), customer-managed KMS keys (BYOK), and real-time SIEM audit log export. | Legal-hold documents cannot be purged even by workspace owners until hold is lifted. |
| `FR-045` | `US-027` | Support interactive AcroForm builder/filler, PDF/A-2b archival conversion/validation (via Ghostscript/veraPDF), and side-by-side PDF comparison. | Exported PDF/A passes automated validation checks; comparison highlights pixel and text diffs. |
| `FR-046` | `US-028` | Evaluate and optionally integrate a licensed commercial PDF SDK (e.g., Apryse/Nutrient) for true paragraph reflow editing if enterprise demand justifies license cost. | Executed behind `MOD-08` engine abstraction with isolated per-tenant feature flag. |

---

## 3. Non-Functional Requirements (`NFR`)

| ID | Category | Target / Requirement | Release | Verification |
| :--- | :--- | :--- | :--- | :--- |
| `NFR-001` | Performance | Standard API metadata endpoints (list docs, get version, save draft overlay) p95 latency ≤ 250 ms at 50 RPS. | `R1` | Load test (k6/Locust) |
| `NFR-002` | Performance | PDF viewer first-page paint p95 ≤ 3.0 s for a 10 MB PDF on 20 Mbps connection. | `R1` | Browser Lighthouse / RUM |
| `NFR-003` | Performance | Async PDF merge/split/export of typical 20-page PDF completes within ≤ 10 s (p95) excluding queue wait. | `R1` | Benchmark test suite |
| `NFR-004` | Performance | OCR throughput baseline: ≤ 3 s per standard 300-DPI English page on 2 vCPU worker container. | `R2` | Worker benchmark |
| `NFR-005` | Scalability | Stateless FastAPI web processes scale horizontally behind a load balancer; heavy work scales independently via Celery worker replicas. | `R1`–`R2` | Container deployment test |
| `NFR-006` | Reliability | Background jobs are idempotent (retry-safe), prevent duplicates via `Idempotency-Key` and active-job locks, auto-retry transient errors only (max 3 attempts with jitter), recover crashed workers via heartbeat reconciliation, and clean up temp files in `finally` blocks. | `R1` | Fault-injection tests (`TC-022`) |
| `NFR-007` | Availability | Target availability: 99.0% best-effort (`R1` beta), 99.5% (`R2` SaaS), 99.9% (`R3` Enterprise SLA). | `R1`–`R3` | Uptime monitoring |
| `NFR-008` | Data Durability | PostgreSQL automated daily backups (PITR in `R2`+) + S3 versioning/durability (`99.999999999%` design target in `R2`). RPO ≤ 15 min (`R2`), RTO ≤ 1 hr (`R2`). | `R2` | Restore drill |
| `NFR-009` | Usability | Clear onboarding tooltips, explicit mode indicators (*Overlay Mode* vs *Text Select* vs *Scanned PDF*), and accessible error messages without raw stack traces. | `R1` | Manual QA / UX review |
| `NFR-010` | Accessibility | Core navigation, auth, library, and modals target **WCAG 2.1 AA** (keyboard nav, focus states, ARIA labels, contrast ≥ 4.5:1). PDF canvas editing provides keyboard fallback alternatives where feasible. | `R1`–`R2` | axe-core audit |
| `NFR-011` | Maintainability | Clean modular monolith boundaries (`MOD-01`..`MOD-13`), strict typing (`mypy` / `tsc --strict`), OpenAPI auto-generated client types, automated linting (`ruff`, `eslint`). | `R1` | CI pipeline gates |
| `NFR-012` | Observability | Structured JSON logs with `request_id` and `job_id` correlation, `/health/live` & `/health/ready` probes, error tracking (Sentry-compatible), Prometheus/OpenTelemetry hooks. | `R1`–`R2` | Integration check |
| `NFR-013` | Portability | Local dev mirrors prod via Docker Compose (`R1`/`R2`); zero hard-coded absolute paths; config driven by 12-factor environment variables. | `R1` | Clean-machine spin-up |
| `NFR-014` | Browser Support | Latest 2 major versions of Chrome, Edge, Firefox, Safari (desktop/tablet ≥ 768 px; mobile read/comment responsive layout). | `R1` | Playwright matrix |
| `NFR-015` | Memory Safety | Worker processes enforce per-task memory/time limits (e.g., soft timeout 120 s for PDF ops, 600 s for OCR; max child tasks per worker restart to curb C-library leaks). | `R1` | Stress test with large PDFs |
| `NFR-016` | Storage Efficiency | Expired temporary exports (24 h), per-job temp dirs (2 h), abandoned `upload-init` stubs (1 h), unattached assets (7 d), and unreferenced orphaned binaries (> 24 h grace window) are automatically purged by scheduled jobs. SHA-256 checksums track version integrity. | `R1`–`R2` | Periodic cleanup job (`TC-023`) |
| `NFR-017` | Compliance Readiness | Architecture supports GDPR rights (export my data, account deletion + storage purge) and SOC 2 audit trails from `R2` onward. | `R2`–`R3` | Policy + deletion test |
| `NFR-018` | Localization Readiness | All UI strings externalized cleanly (English only in `R1`) and OCR accepts ISO language codes (`eng`, `spa`, `fra`, `deu`, etc. in `R2`). | `R2` | Code review |

---

## 4. Security Requirements (`SEC`)

| ID | Category | Requirement | Release |
| :--- | :--- | :--- | :--- |
| `SEC-001` | Passwords | Hash passwords using **Argon2id** (tuned parameters via `argon2-cffi`). Never store plaintext or reversible passwords. | `R1` |
| `SEC-002` | Session / JWT | Sign JWT access tokens with asymmetric RS256/EdDSA (preferred) or strong HS256 secret (≥ 256-bit, rotatable). Access TTL ≤ 15 min; refresh tokens opaque 256-bit random stored SHA-256-hashed server-side with reuse detection. | `R1` |
| `SEC-003` | Cookies & CSRF | Refresh token cookie uses `HttpOnly`, `Secure` (prod), `SameSite=Lax`, scoped path `/api/v1/auth`. Mutating cookie-authenticated endpoints check CSRF token or `Origin` header validation. | `R1` |
| `SEC-004` | Authorization | Deny-by-default authorization on **every** endpoint. Always scope DB queries by `workspace_id` + membership role (prevents IDOR / broken object-level auth). Never trust client-supplied `user_id`, `role`, or `workspace_id` without verification. | `R1`–`R2` |
| `SEC-005` | Rate Limiting | Apply Redis-backed rate limiting: strict limits on login/register/password-reset (e.g., 5–10 req/min/IP+email), moderate limits on upload/export/OCR jobs to prevent DoS and cost spikes. | `R1` |
| `SEC-006` | Upload Safety | Enforce strict size limits, `%PDF-` header check, image overlay allowlist (PNG/JPEG only; **block SVG**), and server-generated UUID storage keys. Never pass user filenames to shell commands or filesystem paths. | `R1` |
| `SEC-007` | Malicious PDF Protection | Parse untrusted PDFs inside **isolated worker processes** with CPU time, RAM, and page/pixel-count caps to mitigate PDF bombs, infinite XRef loops, and decompression attacks. Strip/disable PDF embedded JavaScript & launch actions on preview. | `R1` |
| `SEC-008` | PDF.js Hardening | Configure PDF.js with `isEvalSupported: false`, disable external link auto-navigation, restrict `script` execution via strict CSP headers. | `R1` |
| `SEC-009` | XSS & Injection | Escape all annotation comments, overlay text previews, and document titles; use parameterized SQLAlchemy queries exclusively; validate inputs with strict Pydantic v2 schemas. | `R1` |
| `SEC-010` | SSRF / Subprocess Safety | Never fetch external URLs referenced inside PDF annotations/streams. When invoking external binaries (`ocrmypdf`, `tesseract`, `gs`) in `R2`, pass argument arrays (`shell=False`), sanitize options against allowlists, and run as non-root user. | `R1`–`R2` |
| `SEC-011` | Transport Security | Enforce TLS 1.2+ (HTTPS) in staging/prod with HSTS, strict CORS origin allowlist (no `*` with credentials), and security headers (`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`). | `R1` |
| `SEC-012` | Encryption at Rest | Encrypt PostgreSQL volumes, Redis TLS/auth, and S3 buckets (SSE-S3/SSE-KMS in `R2`; customer-managed KMS keys in `R3`). | `R2`–`R3` |
| `SEC-013` | Secrets Management | Zero secrets committed to Git. Load via environment variables locally and AWS Secrets Manager / SSM Parameter Store in cloud deployments. | `R1`–`R2` |
| `SEC-014` | Pre-Signed URL Security | S3 pre-signed URLs expire in ≤ 5 minutes, bind exact `Content-Type` and max size (`POST` policy), and are minted only after server-side RBAC check. | `R2` |
| `SEC-015` | True Redaction Integrity | Redaction jobs MUST permanently purge underlying PDF operators and intersecting raster pixels and optionally clear PDF metadata/incremental history/thumbnails before saving output. | `R2` |
| `SEC-016` | Signing Key Safety | User-uploaded `.p12`/`.pfx` signing passphrases are processed in memory only and never logged or written to DB/disk. Org signing keys in `R3` must reside in HSM/KMS. | `R2`–`R3` |
| `SEC-017` | Audit Log Integrity | Audit logs (`ENT-11`) are append-only (app DB role lacks `UPDATE`/`DELETE` privilege on `audit_logs`), record actor, IP, user-agent, action, target ID, outcome, and timestamp. Never log raw secrets or document contents. | `R2` |
| `SEC-018` | Malware Scanning | Scan uploaded PDFs asynchronously via ClamAV / AWS GuardDuty Malware Protection for S3 before marking files clean for team sharing. | `R3` (recommended `R2.1`) |
| `SEC-019` | Supply Chain & Dependencies | Pin dependencies with lockfiles, run automated SCA (`pip-audit`, `npm audit`/Dependabot), SAST (`bandit`/Semgrep), and container image scanning (Trivy) in CI. | `R1`–`R2` |
| `SEC-020` | Error Handling | Return consistent JSON error envelopes without stack traces, SQL snippets, or internal filesystem paths. | `R1` |

---

## 5. Risks & Mitigations (`RISK`)

| ID | Risk Description | Category | Likelihood | Impact | Mitigation |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `RISK-001` | **PyMuPDF AGPLv3 licensing** imposes copyleft obligations on commercial closed-source SaaS products. | Legal / Licensing | High | Critical | Isolate PDF engine behind `MOD-08` adapter interface. Obtain Artifex commercial license before commercial launch, or evaluate `pypdfium2` + `pypdf` + `reportlab` + `pdfplumber` fallback. |
| `RISK-002` | **Users expect Word-style existing-text editing** and complain when PDFMaster only does overlays in `R1`. | Product / UX | High | Medium | Prominent, honest UI messaging explaining *Overlay Mode* vs *Existing PDF Text*. Add opt-in limited single-line text replacement in `R2`, and commercial SDK option in `R3`. |
| `RISK-003` | **Malicious / malformed PDFs** crash workers, exhaust RAM (PDF bombs), or trigger C-library CVEs in MuPDF/Tesseract. | Security | Medium | Critical | Strict size/page limits, isolated worker containers with `ulimit`/Docker memory & CPU caps, non-root execution, patched base images, max-tasks-per-child recycling. |
| `RISK-004` | **Coordinate drift** between PDF.js canvas rendering and backend PyMuPDF export (rotation, CropBox vs MediaBox, DPI). | Technical | High | High | Store normalized `0..1` coordinates anchored to displayed CropBox + explicit rotation; run automated visual regression tests (`TC-008`) across rotated/cropped fixtures. |
| `RISK-005` | **Fake redaction liability** if users draw black rectangles and assume data is erased. | Security / Legal | Medium | Critical | Explicitly label shape fills as "Visual Mask (NOT Redaction)". Provide true irreversible redaction (`FR-031`) with automated verification tests (`TC-014`). |
| `RISK-006` | **Font substitution / missing glyphs** (Unicode, CJK, Arabic RTL, custom embedded fonts) during text overlay export. | Technical | Medium | High | Bundle open-license Unicode fonts (e.g., Noto Sans) inside the worker image for export rendering; warn when unsupported scripts are typed. |
| `RISK-007` | **Poor OCR accuracy or slow jobs** on skewed, noisy, handwritten, or huge scanned PDFs. | Technical / Cost | High | Medium | Pre-process with OCRmyPDF deskew/clean flags, cap max OCR pages per job, run on dedicated `ocr` queue so OCR never starves fast merges/exports. |
| `RISK-008` | **Compression disappoints** on already-compressed or text/vector-only PDFs (output stays similar size or grows). | Product / Technical | Medium | Low | Report exact before/after size; never replace file if larger; explain that image-heavy PDFs compress most. |
| `RISK-009` | **Legal misunderstanding of signatures** (`R1` visual image vs `R2` self-signed PAdES vs `R3` CA-trusted QES). | Legal / Product | Medium | High | Mandatory UI labels and disclaimers distinguishing visual sign-off, self-signed tamper-evident signatures, and trusted CA/QTSP enterprise signatures. |
| `RISK-010` | **Cross-tenant data leak (IDOR)** when transitioning from personal (`R1`) to multi-user workspaces (`R2`). | Security | Low | Critical | Enforce `workspace_id` scoping and auth dependency tests (`TC-012`, `TC-016`) from `R1` day one. |
| `RISK-011` | **Temp disk exhaustion** from concurrent merges/splits/OCR jobs writing large intermediates. | Operational | Medium | High | Stream files when possible, use isolated per-job temp dirs cleaned in `finally`, plus scheduled sweep of stale temp files (> 24 h) and disk alerts. |
| `RISK-012` | **Unbounded version storage costs** when users repeatedly save large PDFs. | Cost / Ops | Medium | Medium | Delta-free JSON drafts (`ENT-07`) avoid duplicating PDF bytes on every overlay tweak; binary snapshots (`ENT-05`) created only on explicit save/structural ops; plan storage quotas for `R2`. |
| `RISK-013` | **Memory leaks in C extensions** (MuPDF/Pillow) degrading long-running workers. | Operational | Medium | Medium | Celery `worker_max_tasks_per_child=20` (configurable) and container memory limits with graceful restart. |
| `RISK-014` | **Large PDF viewer sluggishness / browser OOM** on low-RAM laptops. | Performance | Medium | Medium | Virtualized page rendering in PDF.js, low-res thumbnails, bounded canvas pixel ratio. |
| `RISK-015` | **Incremental save vs signature invalidation:** editing/re-saving a signed PDF breaks prior cryptographic signatures. | Technical | Medium | High | Detect existing digital signatures (`FR-040`) and warn before modifying/exporting that changes will invalidate existing signatures (or require saving as a new unsigned copy). |

---

## 6. Testing Strategy & Representative Test Cases

### 6.1 Testing Pyramid

| Layer | Tools | Scope | Target Gate |
| :--- | :--- | :--- | :--- |
| **Static & Type Checks** | `ruff`, `mypy`, `eslint`, `tsc --strict` | Formatting, linting, strict types across backend & frontend. | Mandatory on every PR |
| **Unit Tests** | `pytest`, `Vitest` | Coordinate math, page-range parsing, RBAC policy logic, token rotation, overlay JSON schema validation. | ≥ 80% coverage on core domain modules |
| **PDF Engine Integration Tests** | `pytest` + curated PDF fixture corpus | Merge, split, rotate (0/90/180/270), non-standard CropBox, scanned PDFs, malformed/corrupt PDFs, Unicode overlays, true redaction extraction checks. | 100% pass on fixture corpus |
| **API & DB Integration Tests** | `pytest` + `httpx` + Testcontainers/Postgres + Redis | Auth lifecycle, IDOR/cross-tenant isolation, soft delete, versioning immutability, async job state machine, audit log append-only constraint. | Mandatory on every PR |
| **End-to-End (E2E) Tests** | `Playwright` | Upload → view → overlay/annotate → save version → reorder/rotate → merge/split → export → verify download & re-upload rendering. | Smoke suite on PR; full matrix nightly |
| **Visual Regression Tests** | Playwright screenshots + PyMuPDF raster diff | Compare browser-rendered overlays against exported PDF rendered back to PNG (checks `RISK-004` coordinate drift). | Mandatory for editor/export changes |
| **Performance & Load Tests** | `k6` / `Locust` | Concurrent uploads, list endpoints (`NFR-001`), queued PDF exports/OCR (`NFR-003`, `NFR-004`), worker memory under load (`NFR-015`). | Before each release milestone |
| **Security Tests** | `pip-audit`, `npm audit`, `bandit`/Semgrep, Trivy, manual OWASP checklist | Malicious PDF fixtures (JS, oversized streams, renamed binaries), XSS payloads in notes, CSRF/JWT tests, S3 IAM review. | Before `R1` launch & every `R2`/`R3` release |

### 6.2 Representative Test Cases (`TC`)

| ID | Linked Req(s) | Test Scenario | Expected Result | Release |
| :--- | :--- | :--- | :--- | :--- |
| `TC-001` | `FR-001`, `FR-002`, `SEC-002` | Register, login, refresh token twice with *same* old refresh token. | First refresh succeeds with new token; replay of old token returns `401` and revokes entire family. | `R1` |
| `TC-002` | `FR-005`, `SEC-006` | Upload `.html` renamed to `.pdf`, corrupt bytes, and password-locked PDF. | All rejected cleanly with `415`/`400`/`422`; no temp file left behind; no 500 error. | `R1` |
| `TC-003` | `FR-005`, `SEC-007` | Upload deeply nested / high-page-count (> 500 pages) or bomb-like PDF. | Rejected or aborted within configured time/RAM limits; worker stays healthy for subsequent jobs. | `R1` |
| `TC-004` | `FR-010` | Upload an image-only scanned PDF and a native-text PDF. | Scanned PDF returns `is_likely_scanned: true` and shows UI banner; native PDF returns `false`. | `R1` |
| `TC-005` | `FR-011`, `FR-012` | Add Unicode text overlay (`Café — 日本語`) and transparent PNG image at 75% and 200% zoom, reload, export. | Overlay positions match normalized coords; exported PDF renders text & alpha PNG cleanly without boxes/garbling. | `R1` |
| `TC-006` | `FR-012`, `SEC-009` | Attempt to upload an `.svg` containing `<script>` as an image overlay. | Rejected with `415`. | `R1` |
| `TC-007` | `FR-015`, `SEC-009` | Enter `<img src=x onerror=alert(1)>` in sticky-note comment and document title. | Rendered strictly as literal escaped text; no script executes in browser or export. | `R1` |
| `TC-008` | `FR-019`, `FR-023`, `RISK-004` | Unit-test `CNU` forward/inverse round-trip (`≤ 0.01 pt`), then place overlays on pages rotated 0°, 90°, 180°, 270° and non-zero `CropBox` offset; export and raster-diff. | Round-trip error ≤ 0.01 pt; exported overlays align within ±2 pt of viewer preview on every rotation. | `R1` |
| `TC-009` | `FR-018`, `FR-020` | Reorder pages `[1,2,3] → [3,1,2]`, duplicate page 2, attempt to delete all pages. | Valid ops create new version `vN+1`; deleting final remaining page returns `400`. | `R1` |
| `TC-010` | `FR-021`, `FR-022` | Merge 3 PDFs (5, 2, 10 pages); split result into `1-5, 6-17`. | Merge yields 17-page doc; split yields 5-page and 12-page docs; sources unchanged. | `R1` |
| `TC-011` | `FR-023`, `FR-025`, `FR-026` | Upload `v1`, reorder to `v2`, add overlay draft, export, restore `v1`. | Original `v1` SHA-256 unchanged throughout; restore creates `v3` matching `v1` SHA-256. | `R1` |
| `TC-012` | `FR-024`, `SEC-004` | User B requests download, edit, version list, and job status of User A's document/job. | Every endpoint returns `403` or `404` with zero data leaked. | `R1` |
| `TC-013` | `FR-029`, `FR-030` | Run OCR on 5-page scanned English invoice + mixed PDF (native p1, scan p2). | Search/highlight finds known invoice strings post-OCR; native p1 text stays crisp vector text. | `R2` |
| `TC-014` | `FR-031`, `SEC-015` | Redact word `CONFIDENTIAL-999` on native text page and scanned page image; run `pdftotext`, PDF.js copy, and inspect pixels. | Substring does **not** exist anywhere in extracted text or raw PDF streams; pixels are scrubbed. | `R2` |
| `TC-015` | `FR-028` | Compress image-heavy PDF and tiny vector-only PDF with `balanced` preset. | Image-heavy PDF shrinks significantly (≥ 35% target); vector-only PDF warns if savings ≤ 0%. | `R2` |
| `TC-016` | `FR-036`, `FR-037`, `FR-023` | `Viewer` downloads committed `v1` (`API-026`), then attempts upload, delete, draft export (`API-034`), reading `redaction_mark` layers, and downloading an `Editor`'s draft artifact (`contains_drafts=true`). `Admin` removes active member mid-session. | Committed `v1` download returns `200`; all forbidden actions return `403`; removed member's next API call fails immediately with `403`/`401`. | `R2` |
| `TC-017` | `FR-038`, `SEC-017` | Trigger login, upload, download, delete, role change; attempt SQL `UPDATE`/`DELETE` on `audit_logs` via app DB role. | All events appear in `audit_logs`; DB rejects `UPDATE`/`DELETE` due to least-privilege role. | `R2` |
| `TC-018` | `FR-039`, `FR-040`, `RISK-015` | Sign PDF with test `.p12`, verify intact, modify 1 byte, re-verify. | Intact verifies valid (self-signed notice); tampered copy reports **Invalid / Altered**. | `R2` |
| `TC-019` | `FR-041`, `SEC-014` | Access S3 object URL directly without signature and with expired pre-signed URL. | Direct access returns `403`; expired URL returns `403`. | `R2` |
| `TC-020` | `FR-042`, `FR-044` | Enterprise user deprovisioned via SCIM; admin attempts to purge document under legal hold. | Deprovisioned session invalidated; legal-hold purge blocked with `409`. | `R3` |
| `TC-021` | `FR-018`, `FR-025`, `FR-026` | Submit two concurrent `page-ops` referencing `v2` (one via DB transaction race with forced delay) and simulate DB commit failure after storage upload. | First succeeds (`v3`); second fails cleanly with `VERSION_CONFLICT` (`409`); failed DB commit leaves `v2` intact and orphan binary deleted/queued for sweep. | `R1` |
| `TC-022` | `FR-027`, `NFR-006`, `NFR-015` | Replay identical `Idempotency-Key`; double-submit active `page-op`; cancel queued & running job; simulate worker crash (stale `heartbeat_at`). | Replayed key returns same `job_id`; duplicate active mutating job returns `409`; cancel stops cleanly; stuck-job reconciler requeues/recovers safely without duplicate versions. | `R1` |
| `TC-023` | `NFR-016`, `RISK-011` | Seed expired `export_artifacts` (> 24 h), stale temp dir (> 2 h), abandoned `upload-init` (> 1 h), unreferenced binary > 24 h, and active in-flight upload < 1 h; run cleanup tasks. | Expired/stale/orphaned > 24 h items deleted cleanly; active in-flight upload and committed versions untouched. | `R1`–`R2` |
