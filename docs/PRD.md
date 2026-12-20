# PDFMaster — Product Requirements Document (PRD)

| Field | Value |
| :--- | :--- |
| **Document ID** | `DOC-PRD-001` |
| **Version** | `1.0.0` |
| **Status** | Approved for Architecture & Planning |
| **Last Updated** | 2026-12-20 |
| **Product Owner / PM** | Technical Product Management |
| **Related Docs** | [SRS.md](./SRS.md) · [ARCHITECTURE.md](./ARCHITECTURE.md) · [TECH_STACK.md](./TECH_STACK.md) · [ROADMAP.md](./ROADMAP.md) · [ARCHITECTURE_REVIEW.md](./ARCHITECTURE_REVIEW.md) |

---

## 1. Document Purpose & Conventions

This Product Requirements Document (PRD) defines **what** PDFMaster is, **who** it serves, **why** it matters, and **which capabilities** belong in each release phase. It does not prescribe low-level code; engineering specifications live in [SRS.md](./SRS.md) and [ARCHITECTURE.md](./ARCHITECTURE.md).

### 1.1 Release Tier Definitions

Every requirement and user story across all PDFMaster documents uses one of three release tags:

| Tag | Name | Goal |
| :--- | :--- | :--- |
| **`R1` (MVP)** | Minimum Viable Product | Reliable core web PDF editor for individuals and solo professionals: auth, upload, viewing, non-destructive overlays, annotations, page manipulation, merge/split, export, basic versioning, and visual signature images. |
| **`R2` (Later)** | Growth & Collaboration | Scanned-PDF OCR, compression presets, true redaction, limited single-line text replacement, team workspaces, RBAC, audit logs, basic cryptographic (PAdES) signatures, and Docker/AWS S3 cloud deployment. |
| **`R3` (Enterprise)** | Future Enterprise | SSO/SCIM, MFA/Passkeys, trusted CA/HSM signing workflows, legal hold & compliance controls, layout-aware PDF SDK upgrades, AcroForms, PDF comparison, and multi-region high availability. |

### 1.2 Shared ID Taxonomy

All planning documents share these prefixes for end-to-end traceability:

- `PER-XX` — User Personas
- `US-XXX` — User Stories
- `FR-XXX` — Functional Requirements (defined in [SRS.md](./SRS.md))
- `AC-XXX` — Acceptance Criteria (defined in [SRS.md](./SRS.md))
- `NFR-XXX` — Non-Functional Requirements (defined in [SRS.md](./SRS.md))
- `SEC-XXX` — Security Requirements (defined in [SRS.md](./SRS.md))
- `MOD-XX` — System Modules (defined in [ARCHITECTURE.md](./ARCHITECTURE.md))
- `ADR-XXX` — Architecture Decision Records (defined in [ARCHITECTURE.md](./ARCHITECTURE.md))
- `ENT-XX` — Database Entities (defined in [ARCHITECTURE.md](./ARCHITECTURE.md))
- `API-XXX` — REST API Endpoints (defined in [ARCHITECTURE.md](./ARCHITECTURE.md))
- `RISK-XXX` — Product, Technical & Security Risks (defined in [SRS.md](./SRS.md) & [TECH_STACK.md](./TECH_STACK.md))
- `TC-XXX` — Representative Test Scenarios (defined in [SRS.md](./SRS.md))

---

## 2. Product Vision & Problem Statement

### 2.1 Vision

**PDFMaster** is an enterprise-grade, browser-based PDF workbench inspired by Adobe Acrobat. Users can view, mark up, organize, optimize, OCR, sign, and version PDF documents securely from any modern browser—without installing heavy desktop software or sending files to untrusted ad-supported converter sites.

### 2.2 Problem Statement

1. **Fragmented workflows:** Individuals and teams juggle multiple disconnected tools (one site to merge, another to compress, a desktop app to sign, email threads to track versions).
2. **Desktop licensing & OS lock-in:** Adobe Acrobat Pro is expensive and desktop-heavy for occasional editors and cross-platform teams.
3. **Privacy & governance gaps:** Free online PDF tools lack access controls, audit logs, version history, and clear data-retention guarantees required by businesses.
4. **Confusing PDF editing expectations:** Users expect PDFs to behave like Word documents. Many web tools silently draw white boxes over text or black boxes over sensitive data, leading to broken layouts or accidental data leaks.

### 2.3 Product Principles

- **Honest editing model:** Clearly distinguish *overlay editing* from *editing existing PDF text*, and never pretend a black rectangle is secure redaction.
- **Non-destructive by default:** Preserve the original uploaded PDF bytes; track edits as layers and create immutable versions on structural saves.
- **Async by design for heavy work:** Keep the browser responsive by offloading large merges, splits, OCR, compression, and export jobs to a background worker.
- **Enterprise-ready foundations:** Build as a clean modular monolith with storage abstraction and tenant-ready data models from day one so `R2`/`R3` features do not require a rewrite.

---

## 3. Target Users & Personas

| ID | Persona | Profile | Primary Goals | Key Pain Points | Primary Release |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **`PER-01`** | **Individual User** (Student, Freelancer, Job Seeker) | Occasional user on laptop/tablet with native and scanned PDFs. | View PDFs, highlight study notes, fill forms visually, add a signature image, merge/split assignments, download fast. | Refuses expensive desktop licenses; worried about privacy on free converter sites. | `R1` |
| **`PER-02`** | **Professional** (Lawyer, Consultant, Accountant, PM) | Daily PDF user handling contracts, invoices, proposals, and scans. | Annotate reviews, reorder/rotate pages, compress large packets, OCR scanned receipts, keep versions, apply real digital signatures. | Needs speed, reliability, accurate text extraction, and clean version history without desktop installs. | `R1`–`R2` |
| **`PER-03`** | **Enterprise Team Member** (Department Staff) | Works inside a shared organization workspace across dozens of documents. | Access only authorized team PDFs, review comments, export approved versions, follow signing requests. | Emailing `_final_v3_REAL.pdf` attachments creates confusion and version drift. | `R2`–`R3` |
| **`PER-04`** | **Enterprise Admin / IT & Security Lead** | Manages seats, roles, compliance, and audit posture for the org. | Invite/revoke users, enforce least-privilege RBAC, review audit logs, integrate SSO/MFA, guarantee encryption and retention. | Shadow IT usage of consumer PDF websites creates security and compliance risk. | `R2`–`R3` |

---

## 4. Critical Domain Distinctions (What PDFMaster Can & Cannot Do)

Setting accurate expectations up front is essential for product trust and engineering scope control.

### 4.1 Overlay Editing vs. Editing Existing PDF Text

| Capability | Overlay Editing (`R1`) | Limited Existing-Text Replacement (`R2`) | Full Reflowable Existing-Text Editing (`R3` / Optional Commercial SDK) |
| :--- | :--- | :--- | :--- |
| **How it works** | Places new text boxes, images, shapes, highlights, or signature graphics *on top* of the existing page canvas. Underlying PDF content is untouched. | Identifies a single text span's bounding box, removes those underlying PDF operators (via PyMuPDF redaction/replace), and draws new text in the same area. | Re-parses paragraphs, font metrics, tables, and page flow to let users edit multi-line text like Microsoft Word. |
| **Works on native-text PDFs?** | Yes — reliable and lossless. | Partially — best effort for simple left-aligned lines with standard/available fonts. | Yes (only with specialized commercial layout engines). |
| **Works on scanned PDFs?** | Yes (new content goes on top of the page image). | **No** — scanned pages have no underlying text objects to replace. Requires OCR first (and even then, the page image remains unchanged). | **No** without OCR + full document reconstruction (convert-to-DOCX workflow). |
| **Layout risk** | None. Original graphics remain identical. | Moderate to high — missing subsetted fonts, kerning mismatches, overlap with neighbors, no automatic paragraph reflow across lines/pages. | Low when backed by commercial engine; high cost. |
| **PDFMaster commitment** | **Full support in `R1`**. | **Opt-in beta in `R2`** with clear UI warning and automatic fallback suggestion (overlay + whiteout or re-upload source file). | **Not claimed for open-source stack.** Requires evaluating licensed commercial SDK (e.g., Apryse/Nutrient) in `R3`. |

> **Plain-English Summary:** A PDF is more like a *digital printout* than a Word document. Drawing *on top* of a printout (overlay editing) is clean and reliable. Erasing and retyping words *inside* an already-printed page (existing-text editing) is fragile because PDFs rarely know what a "paragraph" or "missing font" is.

### 4.2 Scanned PDFs & OCR Expectations

- **What a scanned PDF is:** A wrapper around raster images (JPEG/TIFF/PNG pictures of paper pages). Even though it ends in `.pdf`, it contains **no selectable text**.
- **Consequence in `R1`:** Users can view scanned PDFs, zoom, reorder/rotate/delete pages, add visual overlays, freehand ink, sticky notes, and rectangle highlights. They **cannot** run native text search or word-accurate text selection highlights until OCR runs.
- **What OCR provides (`R2`):** An asynchronous background job (e.g., Tesseract / OCRmyPDF) reads the page images and attaches an **invisible searchable text layer** aligned behind/over the image. After OCR, users can search, copy, and highlight text.
- **What OCR does NOT do:**
  - It does not guarantee 100% accuracy (handwriting, blurry scans, skewed tables, low-DPI faxes, and decorative fonts reduce accuracy).
  - It does not magically make the scanned image reflowably editable like a Word file.
  - It runs asynchronously and takes seconds to minutes depending on page count, DPI, and language.

### 4.3 Electronic (Visual) Signatures vs. Cryptographic Digital Signatures

- **`R1` Visual / Electronic Signature:** Draws, types, or uploads a signature image as a page overlay. Convenient for informal sign-off, **no cryptographic tamper protection**.
- **`R2` Cryptographic Digital Signature (PAdES / PKCS#7):** Embeds a mathematical signature over the PDF byte range (using `pyHanko`). PDF readers can detect whether the document was altered after signing. Note: self-signed or app-managed certificates show as "unknown issuer" unless trusted by the recipient's reader.
- **`R3` Enterprise Trusted Signatures:** Integrates with Certificate Authorities (AATL / eIDAS QTSP), HSM/Cloud KMS keys, RFC 3161 trusted timestamps, LTV validation, and multi-party signing envelopes.

### 4.4 True Redaction vs. Drawing a Black Box

- Drawing a black rectangle overlay (`R1`) is **visual masking only**—the underlying text remains selectable, searchable, and copyable inside the PDF file.
- **True redaction (`R2`)** permanently destroys underlying PDF text operators and intersecting image pixels on export using PyMuPDF's redaction API, producing a new sanitized document version.

---

## 5. Feature Matrix by Release Tier

| Feature Area | `R1` (MVP) | `R2` (Later Releases) | `R3` (Future Enterprise) |
| :--- | :--- | :--- | :--- |
| **Authentication** | Email/password signup, login, logout, password reset, email verification, JWT + rotating refresh token | Session management UI (revoke devices), stricter password/rate-limit policies | SSO (SAML 2.0, OIDC), SCIM provisioning, enforced MFA / Passkeys |
| **Document Upload & Library** | Upload PDF, validate file/magic bytes, list/search by title, rename, soft delete, storage abstraction (local disk) | Shared team folders, tags, advanced metadata search, AWS S3 pre-signed direct upload/download | Malware scanning (ClamAV/GuardDuty), customer-managed encryption keys (KMS), legal hold & retention |
| **PDF Viewing** | PDF.js canvas viewer, zoom, fit width/page, thumbnails, page jump, text select & search (native PDFs) | Split-view / dual-page layout, dark-mode reading, improved annotation sidebar | Side-by-side visual/text PDF diff comparison |
| **Overlay Editing** | Add/move/resize/delete text boxes (basic fonts, size, color) & PNG/JPEG images | Custom font uploads, reusable stamps, watermarks, headers/footers, page numbering | Dynamic variable templates, batch watermarking across folders |
| **Annotations & Highlighting** | Text highlight (native PDFs), underline/strikethrough, sticky notes/comments, freehand ink, rectangle/arrow/line shapes | Threaded comment replies, resolve/reopen review status, `@mentions`, annotation filtering | Real-time collaborative presence (WebSockets/CRDT evaluation) |
| **Existing PDF Text Editing** | *Not included* (explicitly documented; overlay workaround provided) | Opt-in limited single-line text span replacement with layout/font warning | Evaluate commercial layout SDK for paragraph-level editing & reflow |
| **Page Organization** | Reorder (drag-and-drop), delete, rotate (90°/180°/270°), duplicate page | Insert blank page or insert pages from another PDF, crop box adjustment | Automated page-classification & batch assembly rules |
| **Merge & Split** | Merge 2+ PDFs (custom order); split by page ranges, every N pages, or extract selected pages | Split by bookmark/outline level; async batch merge queue | High-throughput enterprise batch pipeline API |
| **Compression** | *Deferred to `R2`* (clean unoptimized export only in `R1`) | Async compression presets (Light/Balanced/Smallest) with before/after size report | Configurable org-default optimization profiles & archival PDF/A conversion |
| **Export** | Export flattened or annotation-preserved PDF; keep original immutable | Selective export (page range), PDF/A readiness (experimental), export with redactions applied | Bulk archive ZIP export, watermarked view-only export |
| **OCR** | Detect likely scanned pages and show clear user banner ("Run OCR required in R2") | Async OCR job creating searchable invisible text layer, language selection, job progress | High-accuracy OCR clusters, table/form extraction, handwriting/cloud-OCR connectors |
| **Signatures** | Visual signature image overlay (draw, type, upload PNG) | Basic PAdES cryptographic signing & signature verification panel (`pyHanko`) | Multi-party sequential signing envelopes, AATL/eIDAS CA & HSM/KMS, RFC 3161 timestamps, LTV |
| **Team Management & RBAC** | Personal single-user workspace (DB schema keeps `workspace_id` ready) | Multi-user org workspaces, invite/remove members, RBAC (`Owner`, `Admin`, `Editor`, `Viewer`) | Custom roles, SCIM groups, document-level ACL inheritance & external guest links with expiry |
| **Audit Logs** | Structured internal backend security logging only (no UI) | Immutable org audit log table, admin filterable UI, CSV/JSON export | SIEM streaming (Splunk/Datadog/S3), tamper-evident hash chaining |
| **Document Versioning** | Version history snapshots on structural ops & manual "Save Version", download & restore prior version | Side-by-side version metadata diff, named milestone versions, automatic checkpoint pruning rules | Immutable compliance versioning & WORM archive retention |
| **Infrastructure & Ops** | Modular monolith (local dev + Docker-ready config), PostgreSQL, Redis, Celery worker, local storage adapter | Docker Compose/container deployment, AWS S3, RDS PostgreSQL, ElastiCache Redis, CI/CD | Multi-region HA, autoscaling workers, private VPC, WAF, SOC 2 Type II readiness |

---

## 6. User Stories

### 6.1 `R1` (MVP) User Stories

| ID | Persona | User Story | Mapped FRs | Priority |
| :--- | :--- | :--- | :--- | :--- |
| `US-001` | `PER-01` | As an individual user, I want to create an account, log in, and reset my password securely so that my uploaded PDFs stay private. | `FR-001`, `FR-002`, `FR-003`, `FR-004` | Must |
| `US-002` | `PER-01` | As a user, I want to upload a PDF document and see it listed in my personal library with file size and page count so that I can manage my files in one place. | `FR-005`, `FR-006`, `FR-007` | Must |
| `US-003` | `PER-01` | As a user, I want to view PDFs smoothly with zoom, fit modes, page thumbnails, and keyword search (for native-text PDFs) so that I can read long documents quickly. | `FR-008`, `FR-009` | Must |
| `US-004` | `PER-01` | As a user, I want to know clearly when an uploaded PDF appears to be scanned (image-only) so that I understand why text search/highlighting behaves differently. | `FR-010` | Must |
| `US-005` | `PER-02` | As a professional, I want to add, move, resize, style, and delete text box overlays and image overlays on top of PDF pages so that I can fill forms or annotate drafts without corrupting the original layout. | `FR-011`, `FR-012`, `FR-013` | Must |
| `US-006` | `PER-01` | As a student or reviewer, I want to highlight, underline, and strike through native PDF text, add sticky notes, draw freehand ink, and place simple shapes so that I can mark up documents. | `FR-014`, `FR-015`, `FR-016` | Must |
| `US-007` | `PER-02` | As a professional, I want to place a drawn, typed, or uploaded image of my signature on a page while understanding it is a visual signature (not cryptographically certified). | `FR-017` | Should |
| `US-008` | `PER-02` | As a professional, I want to reorder, rotate, and delete pages inside a PDF using drag-and-drop thumbnails so that I can assemble clean packets. | `FR-018`, `FR-019`, `FR-020` | Must |
| `US-009` | `PER-02` | As a professional, I want to merge multiple PDFs in a chosen order into a new document so that I can combine invoices, reports, or exhibits. | `FR-021` | Must |
| `US-010` | `PER-02` | As a professional, I want to split a PDF by page ranges or individual pages into separate PDFs so that I can share only relevant sections. | `FR-022` | Must |
| `US-011` | `PER-01` | As a user, I want to export and download my edited PDF (with overlays and annotations saved) while keeping my original uploaded PDF untouched. | `FR-023`, `FR-024` | Must |
| `US-012` | `PER-02` | As a professional, I want automatic and manual document versions so that I can inspect history, download an older copy, or restore a previous version after a mistake. | `FR-025`, `FR-026` | Must |
| `US-013` | `PER-01` | As a user, I want clear progress indicators when heavy jobs (merge, split, export) run in the background so that the UI never freezes or times out. | `FR-027` | Must |

### 6.2 `R2` (Later Releases) User Stories

| ID | Persona | User Story | Mapped FRs | Priority |
| :--- | :--- | :--- | :--- | :--- |
| `US-014` | `PER-02` | As a professional, I want to compress large PDFs using selectable quality presets and see the before/after file size so that I can email documents under size limits. | `FR-028` | Must (`R2`) |
| `US-015` | `PER-02` | As a professional, I want to run OCR on scanned PDFs in the background to generate a searchable PDF with an invisible text layer. | `FR-029`, `FR-030` | Must (`R2`) |
| `US-016` | `PER-02` | As a legal or HR user, I want true irreversible redaction that permanently removes underlying text and image data—not just a black box overlay—so that sensitive information cannot leak. | `FR-031` | Must (`R2`) |
| `US-017` | `PER-02` | As a professional, I want optional limited single-line existing-text replacement on simple native PDFs with clear font/layout warnings so that I can fix small typos when the source file is unavailable. | `FR-032` | Should (`R2`) |
| `US-018` | `PER-02` | As a professional, I want to apply watermarks, headers/footers, and page numbers across selected pages. | `FR-033` | Should (`R2`) |
| `US-019` | `PER-03` | As a team member, I want to collaborate inside shared team workspaces with threaded comments and resolve/reopen status. | `FR-034`, `FR-035` | Must (`R2`) |
| `US-020` | `PER-04` | As an admin, I want to invite/remove organization members and assign roles (`Owner`, `Admin`, `Editor`, `Viewer`) so that users only have the permissions they need (e.g., `Viewer` downloads committed versions only and cannot export uncommitted drafts or view redaction marks). | `FR-036`, `FR-037` | Must (`R2`) |
| `US-021` | `PER-04` | As an admin, I want an immutable audit log of authentication, document, sharing, and permission events with filter and export capabilities. | `FR-038` | Must (`R2`) |
| `US-022` | `PER-02` | As a professional, I want to apply a cryptographic PAdES digital signature and verify existing signatures for tampering inside PDFMaster. | `FR-039`, `FR-040` | Should (`R2`) |
| `US-023` | `PER-04` | As an operations owner, I want files stored in AWS S3 using short-lived pre-signed URLs so that the web server scales without local disk bottlenecks. | `FR-041` | Must (`R2`) |

### 6.3 `R3` (Future Enterprise) User Stories

| ID | Persona | User Story | Mapped FRs | Priority |
| :--- | :--- | :--- | :--- | :--- |
| `US-024` | `PER-04` | As an enterprise IT admin, I want SSO (SAML 2.0 / OIDC), SCIM user syncing, and enforced MFA/Passkeys so that access follows corporate identity policy. | `FR-042` | Must (`R3`) |
| `US-025` | `PER-04` | As a compliance officer, I want multi-party sequential signing workflows using trusted CA/HSM certificates, timestamps, and Long-Term Validation (LTV). | `FR-043` | Should (`R3`) |
| `US-026` | `PER-04` | As a compliance officer, I want automated data retention policies, legal hold, customer-managed KMS keys, and SIEM audit log streaming. | `FR-044` | Should (`R3`) |
| `US-027` | `PER-03` | As an enterprise user, I want interactive AcroForm building/filling, PDF/A archival export, and side-by-side PDF comparison. | `FR-045` | Could (`R3`) |
| `US-028` | `PER-03` | As an enterprise user, I want layout-aware existing-text editing/reflow powered by a vetted commercial SDK if business ROI justifies licensing costs. | `FR-046` | Could (`R3`) |

---

## 7. Non-Goals (Out of Scope for Initial Releases)

To keep delivery focused and avoid misleading claims, PDFMaster explicitly **does not** attempt the following in `R1`:

1. Full Adobe Acrobat / Word-style paragraph reflow editing of existing PDF text.
2. Client-side or server-side editing of Adobe XFA dynamic forms or DRM-protected PDFs.
3. Legally binding qualified electronic signatures (QES) backed by external Certificate Authorities (`R3` only).
4. Password-cracking or bypassing owner/user PDF encryption restrictions.
5. Real-time multi-cursor collaborative editing (like Google Docs).
6. Native iOS/Android/Desktop apps (responsive web browser experience first).
7. AI summarization / LLM chat over PDFs (possible future add-on, outside current architecture).

---

## 8. Product Success Metrics (KPIs)

| Release | Metric | Target | Measurement Method |
| :--- | :--- | :--- | :--- |
| **`R1` (MVP)** | Upload-to-first-page-rendered time (p95, 10 MB PDF) | ≤ 3.0 s | Frontend telemetry / RUM |
| **`R1` (MVP)** | Successful export rate (without PDF corruption) | ≥ 99.5% | Worker job metrics + automated round-trip tests |
| **`R1` (MVP)** | Weekly active editor completion rate (upload → edit/op → export) | ≥ 60% | Product analytics events |
| **`R1` (MVP)** | Critical security vulnerabilities in uploaded PDF handling | 0 open Critical/High | Security testing + dependency scans |
| **`R2` (Later)** | OCR job completion rate (scanned PDFs ≤ 50 pages) | ≥ 98% | Worker telemetry |
| **`R2` (Later)** | Mean compression size reduction (image-heavy PDFs, Balanced preset) | ≥ 35% | Before/after byte comparison metrics |
| **`R2` (Later)** | Audit log write reliability for audited actions | 100% (same transaction or outbox) | Automated integration tests |
| **`R3` (Enterprise)** | API availability SLA | 99.9% monthly uptime | Synthetic monitoring / SLO dashboard |

---

## 9. Assumptions & Dependencies

1. **Modern browsers:** Users run evergreen versions of Chrome, Edge, Firefox, or Safari (ES2020+, WebAssembly optional, Canvas 2D supported).
2. **PyMuPDF licensing review:** PyMuPDF (`fitz`) is licensed under AGPLv3. Before commercial SaaS launch (`R2`+), leadership must decide between obtaining a commercial Artifex license, complying with AGPLv3, or substituting libraries (tracked as `RISK-001`).
3. **File limits:** Initial `R1` defaults cap uploads at **50 MB** and **500 pages** per PDF to protect worker memory and disk space (configurable via environment variables).
4. **English-first UI & OCR:** `R1` UI ships in English; `R2` OCR defaults to English with downloadable Tesseract language packs as needed.
5. **Email delivery:** Password resets, email verification (`R1`), and team invites (`R2`) require a transactional email provider (SMTP/SES/Postmark) — mocked locally in dev.

---

## 10. Open Product Decisions

| ID | Question | Owner | Needed By | Default Assumption |
| :--- | :--- | :--- | :--- | :--- |
| `OQ-01` | Will PDFMaster pursue an Artifex commercial license for PyMuPDF, or evaluate an MIT/Apache alternative before public SaaS launch? | Exec / Legal / Arch | End of `R1` | Keep PDF engine behind an internal service interface (`MOD-08`) so engines remain swappable. |
| `OQ-02` | Should `R1` export default to **flattened** overlays/annotations (universal display, non-re-editable) or **interactive PDF annotations**? | Product | Before `R1` M3 | Default to **flattened** for overlays/signatures and offer checkbox toggle for standard PDF annotations on highlights/sticky notes. |
| `OQ-03` | What are the free vs. paid storage quotas and max OCR page limits per month? | Product / Business | Before `R2` | Configurable quota table per workspace (`ENT-02`). |
