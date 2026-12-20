# PDFMaster — Product & Engineering Roadmap

| Field | Value |
| :--- | :--- |
| **Document ID** | `DOC-ROADMAP-001` |
| **Version** | `1.0.0` |
| **Status** | Approved for Architecture & Planning |
| **Last Updated** | 2026-12-20 |
| **Related Docs** | [PRD.md](./PRD.md) · [SRS.md](./SRS.md) · [ARCHITECTURE.md](./ARCHITECTURE.md) · [TECH_STACK.md](./TECH_STACK.md) · [ARCHITECTURE_REVIEW.md](./ARCHITECTURE_REVIEW.md) |

---

## 1. Roadmap Overview

This roadmap breaks PDFMaster delivery into three distinct release tiers (**`R1` MVP**, **`R2` Later Releases**, **`R3` Future Enterprise**) organized into phased milestones (`M0`–`M6`). Durations are **relative sprint/week estimates** assuming a focused small team (e.g., 1–2 backend, 1–2 frontend, part-time DevOps/QA), not hard calendar promises.

```mermaid
flowchart LR
    subgraph R1["R1: MVP (Core Editor)"]
        M0["M0: Foundation & Security Base (Wk 1–2)"]
        M1["M1: Auth, Library & PDF.js Viewer (Wk 3–5)"]
        M2["M2: Overlays, Annotations & Visual Sign (Wk 6–8)"]
        M3["M3: Page Ops, Merge/Split, Export & Versioning (Wk 9–12)"]
        M0 --> M1 --> M2 --> M3
    end

    subgraph R2["R2: Later Releases (Growth & Teams)"]
        M4["M4: Cloud S3, Compression, OCR & Redaction (Wk 13–18)"]
        M5["M5: Teams, RBAC, Audit Logs & PAdES Sign (Wk 19–24)"]
        M4 --> M5
    end

    subgraph R3["R3: Future Enterprise"]
        M6["M6: SSO/SCIM, CA/HSM Signing, Compliance & SDK Eval (Post-R2)"]
    end

    M3 --> M4
    M5 --> M6
```

---

## 2. Release Tier 1 — `R1` (MVP: Core Web PDF Editor)

**Goal:** Deliver a secure, fast, trustworthy browser PDF editor for individuals (`PER-01`) and solo professionals (`PER-02`) without overpromising unsupported PDF reflow or enterprise compliance features.

### `M0` — Foundation & Architecture Scaffold (Weeks 1–2)

- **Key Deliverables:**
  - Repository skeleton (`backend/`, `frontend/`), Docker Compose dev stack (`postgres`, `redis`, `api`, `worker`, `beat`).
  - Core config, DB session, Alembic setup, structured JSON logs with `request_id`, `/health/live`, `/health/ready` (`MOD-13`, `API-001`, `API-002`, `NFR-012`).
  - `StorageBackend` adapter interface with `LocalDiskStorage` (`MOD-09`, `ADR-005`).
  - Initial `MOD-08` PDF Engine adapter interface + curated PDF test fixture corpus (native, scanned, rotated 0/90/180/270, non-zero CropBox, Unicode, malformed).
  - CI pipeline: `ruff`, `mypy`, `eslint`, `tsc --strict`, `pytest`, `Vitest`, dependency audits (`SEC-019`).
  - Resolve initial licensing tracking for PyMuPDF (`RISK-001`, `OQ-01`).
- **Exit Criteria:** Clean machine spins up via Docker Compose; CI green; health checks pass; test fixture corpus committed.

### `M1` — Auth, Library & PDF.js Viewer (Weeks 3–5)

- **Key Deliverables:**
  - Auth module (`MOD-02`): register, login, Argon2id hashing, short-lived JWT + rotating `HttpOnly` refresh cookies, password reset, email verification, Redis rate limits (`FR-001`–`FR-004`, `SEC-001`–`SEC-005`, `API-003`–`API-010`).
  - Personal workspace bootstrap (`ENT-02`, `ENT-03`) enforcing `workspace_id` scoping (`ADR-006`, `SEC-004`).
  - Document upload, `%PDF-` magic-byte & limit validation, library list/search/sort/rename/soft delete (`FR-005`–`FR-007`, `API-013`–`API-021`).
  - Background `inspect_pdf` job generating cover thumbnail, page dimensions, and **scanned-PDF detection** (`FR-010`, `ENT-09`).
  - PDF.js viewer (`MOD-01`, `isEvalSupported: false`, `SEC-008`): virtualized scrolling, zoom, fit-width/page, thumbnails, native text select & search, clear scanned-PDF banner (`FR-008`–`FR-010`).
- **Exit Criteria:** `TC-001`–`TC-004` and `TC-012` pass (100%); 200-page PDF scrolls at usable frame rates without rendering all full-res pages at once; first-page render p95 ≤ 3.0 s on 10 MB fixture (`NFR-002`).

### `M2` — Non-Destructive Overlays, Annotations & Visual Signature (Weeks 6–8)

- **Key Deliverables:**
  - Normalized `0.0`–`1.0` coordinate contract synced across frontend and backend (`ADR-004`, `RISK-004`).
  - Overlay & annotation persistence API (`MOD-06`, `ENT-07`, `API-022`, `API-023`, `API-028`, `API-029`).
  - Text box overlays (Unicode-ready font list, size, color, fill), PNG/JPEG image overlays (SVG blocked!), undo/redo stack (`FR-011`–`FR-013`, `SEC-006`).
  - Highlights, underline, strikethrough (native PDFs), sticky notes (XSS-escaped), freehand ink, rectangle/ellipse/line/arrow shapes (`FR-014`–`FR-016`, `SEC-009`).
  - Visual signature modal (draw/type/upload PNG) with explicit non-cryptographic disclaimer (`FR-017`, `RISK-009`).
  - Prominent UI badge distinguishing **Overlay Mode** from editing existing PDF text (`RISK-002`, `ADR-010`).
- **Exit Criteria:** `TC-005`–`TC-007` pass; overlays persist identically across browser reloads and zoom levels; SVG/XSS payloads safely blocked.

### `M3` — Page Operations, Merge/Split, Export, Versioning & MVP Launch (Weeks 9–12)

- **Key Deliverables:**
  - Thumbnail drag-and-drop page ops: reorder, rotate (90/180/270), delete, duplicate (`FR-018`–`FR-020`, `API-031`).
  - Async merge (2–20 PDFs) and split (ranges / every N / extract) jobs with ZIP artifact export (`FR-021`, `FR-022`, `API-032`, `API-033`, `ENT-10`).
  - Async export engine (`MOD-08`): bake normalized overlays/annotations into PDF (Flattened default + optional Standard Annotations toggle; bundled Noto Unicode fonts for `RISK-006`) (`FR-023`, `FR-024`, `API-034`, `API-036`).
  - Immutable version history, manual "Save Version", historical download, safe restore (`vN+1` copy) (`FR-025`, `FR-026`, `API-024`–`API-027`).
  - Job status polling UI, safe error messages, `Idempotency-Key`, active-job lock, cooperative cancellation, stuck-job reconciler, `finally` temp cleanup + stale-file/artifact sweeps (`FR-027`, `API-035`, `NFR-006`, `NFR-015`, `NFR-016`, `ARCHITECTURE.md §4.5–4.6`).
  - Full Playwright E2E smoke suite + visual regression diff across 0°/90°/180°/270° rotated/cropped fixtures (`TC-008`–`TC-011`, `TC-021`–`TC-023`).
  - Pre-launch security review, `k6`/`Locust` baseline load test (`NFR-001`, `NFR-003`), privacy notice & beta onboarding.
- **Exit Criteria (`R1` Release Gate):** Zero open Critical/High security findings; `TC-001`–`TC-012` and `TC-021`–`TC-023` passing (100%); API p95 ≤ 250 ms (`NFR-001`); 20-page export p95 ≤ 10 s (`NFR-003`); export success rate ≥ 99.5% on fixture & beta testing; original PDF SHA-256 proven immutable across all ops.

---

## 3. Release Tier 2 — `R2` (Later Releases: OCR, Optimization, Collaboration & Cloud)

**Goal:** Transform PDFMaster from an individual tool into a scalable cloud SaaS ready for demanding professionals (`PER-02`), teams (`PER-03`), and security-conscious admins (`PER-04`).

### `M4` — Cloud Infrastructure (AWS S3), Compression, OCR & True Redaction (Weeks 13–18)

- **Key Deliverables:**
  - **AWS Cloud Migration:** `S3Storage` implementation with SSE-S3/SSE-KMS and ≤ 5 min pre-signed upload/download URLs (`FR-041`, `SEC-012`, `SEC-014`, `API-015`, `API-016`); deploy ECS/EKS + RDS PostgreSQL (PITR) + ElastiCache Redis + Secrets Manager (`SEC-013`, `NFR-008`).
  - Split Celery workers into dedicated `pdf_ops` and `ocr` pools with independent autoscaling.
  - **Compression Presets:** `light`/`balanced`/`smallest` presets with before/after size report; guard against growing output (`FR-028`, `API-037`, `RISK-008`). Evaluate `qpdf`/Ghostscript (check AGPL licensing).
  - **Async OCR Pipeline:** OCRmyPDF/Tesseract wrapper (`shell=False`, allowlisted flags, `SEC-010`), language selector, `--skip-text` for mixed PDFs, deskew, creates new searchable version (`FR-029`, `FR-030`, `API-038`, `RISK-007`).
  - **True Irreversible Redaction:** Mark redaction areas, explicit warning modal, PyMuPDF `apply_redactions` + optional metadata scrub (`FR-031`, `SEC-015`, `API-039`, `RISK-005`).
  - **Limited Existing-Text Replacement (Beta):** Opt-in single-line text span replace for simple native PDFs with mandatory font/reflow warning (`FR-032`, `API-040`).
  - **Watermarks, Headers/Footers & Page Numbers** (`FR-033`).
  - **Mandatory Legal Milestone:** Execute commercial PyMuPDF license decision or engine swap (`RISK-001`, `OQ-01`) **before** public commercial billing.
- **Exit Criteria:** `TC-013`, `TC-014`, `TC-015`, `TC-019` pass; S3 bucket verified private; redacted strings unrecoverable by any text extractor; OCR queue load cannot starve `pdf_ops`.

### `M5` — Team Management, RBAC, Audit Logs & Basic Digital Signatures (Weeks 19–24)

- **Key Deliverables:**
  - **Team Workspaces & Folders:** Create team workspaces, nested folders (`ENT-14`), email invitations (`ENT-15`), member removal (`FR-036`, `API-043`–`API-046`).
  - **RBAC Enforcement:** Full `Owner`/`Admin`/`Editor`/`Viewer` matrix across every API endpoint and UI button (`FR-037`, `SEC-004`). Immediate access revocation when a member is removed.
  - **Collaboration:** Threaded comment replies (`ENT-08`), resolve/reopen status, `@mentions` (`FR-034`, `FR-035`, `API-030`).
  - **Immutable Audit Logs:** Append-only `audit_logs` (`ENT-11`) with least-privilege DB role (no `UPDATE`/`DELETE`), admin filterable UI & CSV/JSON export (`FR-038`, `SEC-017`, `API-047`).
  - **Basic PAdES Cryptographic Signatures:** `pyHanko` integration for user-supplied `.p12`/`.pfx` signing (passphrase in memory only, `SEC-016`), signature verification panel showing integrity & trust status (`FR-039`, `FR-040`, `ENT-16`, `API-041`, `API-042`, `RISK-015`).
  - **Recommended `R2.1` Hardening:** Async malware scanning (ClamAV / GuardDuty for S3, `SEC-018`), active session management UI (`API-011`), workspace storage/OCR quotas enforcement (`OQ-03`).
- **Exit Criteria (`R2` Release Gate):** `TC-016`–`TC-018` pass (100%, including `Viewer` blocked on draft export & `redaction_mark`); DB role verified unable to mutate `audit_logs`; independent security review / penetration test scheduled before enterprise pilot; zero unencrypted or public S3 objects.

---

## 4. Release Tier 3 — `R3` (Future Enterprise Features)

**Goal:** Meet procurement, compliance, and high-scale operational requirements of large enterprise organizations (`PER-04`). Scoped dynamically based on customer demand and ROI.

### `M6` — Enterprise Identity, Compliance, Trusted Signing & Advanced PDF (`Post-R2`)

| Track | Capabilities | Linked IDs |
| :--- | :--- | :--- |
| **Enterprise Identity** | SAML 2.0 & OIDC SSO, SCIM 2.0 automated provisioning/deprovisioning, enforced MFA (TOTP & WebAuthn/Passkeys), custom roles. | `FR-042`, `API-012`, `API-048`, `TC-020` |
| **Trusted Signing Workflows** | Multi-party sequential signing envelopes, AATL/eIDAS CA & QTSP integrations, Cloud HSM/KMS signing keys, RFC 3161 trusted timestamps, LTV validation, completion certificate bundles. | `FR-043`, `MOD-12`, `SEC-016` |
| **Governance & Compliance** | Customer-managed KMS keys (BYOK), configurable retention policies, legal hold (`ENT-04`), WORM archive tiering, real-time SIEM streaming (Splunk/Datadog), SOC 2 Type II readiness, GDPR/HIPAA controls. | `FR-044`, `NFR-017`, `SEC-012` |
| **Advanced PDF Capabilities** | Interactive AcroForm builder & submission workflows, PDF/A-2b archival conversion/validation (Ghostscript/veraPDF), side-by-side visual/text PDF diff comparison, batch pipeline API. | `FR-045` |
| **Commercial Text-Reflow SDK (Optional)** | Business evaluation of licensed SDK (e.g., Apryse/Nutrient) behind `MOD-08` adapter for true multi-paragraph existing-text editing & reflow. | `FR-046`, `ADR-007` |
| **Scale & Resilience** | Multi-region HA/DR, WAF, private VPC endpoints, GPU/CPU autoscaling OCR pools, GuardDuty Malware Protection for S3, 99.9% SLA operations. | `NFR-007`, `SEC-018` |

---

## 5. Milestone Dependencies & Key Decision Gates

### 5.1 Milestone Dependency Matrix

| Milestone | Hard Prerequisite(s) | Key External / Legal Dependency |
| :--- | :--- | :--- |
| **`M0`** (Foundation) | Approved planning docs (`PRD`, `SRS`, `ARCHITECTURE`, `TECH_STACK`) | None (local Docker dev) |
| **`M1`** (Auth, Library, Viewer) | `M0` green CI, DB/Redis, `MOD-08`/`MOD-09` interfaces | Email provider credentials (mock allowed in dev) |
| **`M2`** (Overlays & Annotations) | `M1` viewer + `CNU` coordinate helper unit-tested (`TC-008` math) | Bundled open-license fonts (`Noto`) |
| **`M3`** (`R1` Launch) | `M2` layer persistence + `MOD-07` Celery idempotency/cleanup | Gate 3 (`OQ-02` export default confirmed) |
| **`M4`** (S3, OCR, Compress, Redact) | `M3` `R1` release gate passed | AWS account/IAM; Gate 1 (PyMuPDF license), Gate 2 (compression binary), Gate 4 (quotas) |
| **`M5`** (Teams, RBAC, Audit, PAdES) | `M4` cloud infra & `R2` storage live | Transactional email (SES/Postmark) with SPF/DKIM/DMARC |
| **`M6`** (`R3` Enterprise) | `M5` `R2` release gate + enterprise pilot feedback | Gate 5 (SDK ROI), CA/QTSP vendor contract, SOC 2 auditor |

### 5.2 Key Decision Gates

| Gate | Timing | Question to Decide | Blocking Impact |
| :--- | :--- | :--- | :--- |
| **Gate 1: PyMuPDF License** | Before `R2` public launch | Buy Artifex commercial license vs. swap `MOD-08` to permissive libs? | Blocks closed-source commercial SaaS launch (`RISK-001`). |
| **Gate 2: Compression Binary** | Start of `M4` | Is PyMuPDF + Pillow image downsampling sufficient, or add `qpdf`/Ghostscript? | Affects Docker image size, security hardening, and AGPL review. |
| **Gate 3: Export Default Mode** | Start of `M3` | Confirm flattened export default vs. interactive PDF annotation option (`OQ-02`). | Impacts `MOD-08` export implementation and QA matrix. |
| **Gate 4: Pricing & Quotas** | End of `M3` / start of `M4` | Finalize file size, storage, and monthly OCR page quotas (`OQ-03`). | Needed to protect AWS compute/storage spend on OCR and S3. |
| **Gate 5: Enterprise SDK ROI** | During `R3` planning | Do paying enterprise customers demand Word-style paragraph reflow enough to fund a commercial PDF SDK? | Avoids premature six-figure annual license commitment. |

---

## 6. Cross-Document Traceability Quick Reference

| Concern | Primary Document | Key IDs |
| :--- | :--- | :--- |
| Personas, Scope, KPIs, User Stories | [PRD.md](./PRD.md) | `PER-01`–`04`, `US-001`–`028`, `OQ-01`–`03` |
| Functional / Non-Functional / Security Reqs, Risks, Tests | [SRS.md](./SRS.md) | `FR-001`–`046`, `AC-001`–`041`, `NFR-001`–`018`, `SEC-001`–`020`, `RISK-001`–`015`, `TC-001`–`023` |
| Modules, ADRs, Data Flows, DB Schema, REST API | [ARCHITECTURE.md](./ARCHITECTURE.md) | `MOD-01`–`13`, `ADR-001`–`010`, `ENT-01`–`16`, `API-001`–`048` |
| Tech Choices, Compatibility, Licensing, Engine Limits, Ops | [TECH_STACK.md](./TECH_STACK.md) | Stack matrix, compatibility table, PyMuPDF/Ghostscript AGPL notes |
| Phased Milestones, Dependencies & Release Gates | [ROADMAP.md](./ROADMAP.md) | `R1` (`M0`–`M3`), `R2` (`M4`–`M5`), `R3` (`M6`) |
| Principal Architect Review Report | [ARCHITECTURE_REVIEW.md](./ARCHITECTURE_REVIEW.md) | Review findings, fixes applied, unresolved decisions |
