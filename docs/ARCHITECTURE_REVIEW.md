# PDFMaster — Architecture & Consistency Review Report

| Field | Value |
| :--- | :--- |
| **Document ID** | `DOC-REV-001` |
| **Review Role** | Principal Software Architect |
| **Date** | 2026-12-20 |
| **Reviewed Docs** | [PRD.md](./PRD.md) · [SRS.md](./SRS.md) · [ARCHITECTURE.md](./ARCHITECTURE.md) · [TECH_STACK.md](./TECH_STACK.md) · [ROADMAP.md](./ROADMAP.md) |
| **Overall Verdict** | **Ready for `M0` Scaffold** (with unresolved business/legal decisions tracked in §4) |

---

## 1. Executive Summary

PDFMaster's modular monolith + Celery worker design is sound, right-sized (no unnecessary microservices), and cleanly separates **`R1` (MVP)**, **`R2` (Growth & Teams)**, and **`R3` (Enterprise)**. This review targeted **implementation-readiness gaps** and **cross-document contradictions**—without rewriting documents unnecessarily or starting code implementation.

---

## 2. Findings & Changes Applied

| # | Severity | Finding (What Was Wrong / Missing) | Resolution Applied | Files Updated |
| :--- | :--- | :--- | :--- | :--- |
| **1** | **High** | **Ambiguous PDF coordinate system:** `SRS.md` allowed *"unrotated or canonical displayed CropBox"*, with no exact forward/inverse formulas or font-size units—guaranteed to cause drift between PDF.js and PyMuPDF. | Defined **one canonical system (`CNU` — Canonical Normalized Upright CropBox)**: top-left `(0,0)` after clockwise `/Rotate`, `CropBox ∩ MediaBox`, PDF-point font/stroke sizes, exact **forward & inverse transforms**, and `±0.01 pt` round-trip test rule. | `SRS.md` (§1.1, `TC-008`), `ARCHITECTURE.md` (`ADR-004`, `ENT-05`, `ENT-07`) |
| **2** | **High** | **Viewer vs. Editor export contradiction:** `ARCHITECTURE.md` `API-034` & §6.6 allowed `Viewer` to `export`, while `SRS.md` `TC-016` expected `Viewer` attempting `export` to return `403`. `API-028` also lacked a guard hiding unapplied `redaction_mark` layers from `Viewer`. | Unified rule: **`Viewer`** downloads committed immutable versions (`API-026`) and non-draft artifacts (`contains_drafts=false`), reads non-sensitive annotations only (**never** `redaction_mark`), and gets **`403`** on draft-baking exports (`API-034`) or `contains_drafts=true` artifacts (`API-036`). | `PRD.md` (`US-020`), `SRS.md` (`FR-023`, `FR-037`, `TC-016`), `ARCHITECTURE.md` (`ENT-07`, `ENT-10`, `API-028`, `API-034`, `API-036`, §6.6) |
| **3** | **High** | **Unspecified version-creation transaction & failure semantics:** Race conditions on concurrent page ops, DB rollback after storage write, and draft layer handling on `vN → vN+1` were undefined. | Added **write-before-commit** protocol: upload to new UUID key first → single Postgres transaction with `SELECT ... FOR UPDATE` + `expected_base_version_id` check + `UNIQUE(document_id, version_number)` → same-TX audit log (`R2`). Defined rollback cleanup and explicit user prompt for pending `ENT-07` draft layers. Added `draft_revision`, `parent_version_id`, and `text_replace` creation reason. | `SRS.md` (`FR-025`, `TC-021`), `ARCHITECTURE.md` (§4.4, `ENT-05`) |
| **4** | **High** | **Under-specified Celery reliability:** Lacked `acks_late`, Redis `visibility_timeout` vs OCR timeout guard, transient vs permanent retry split, duplicate job prevention, cooperative cancellation, and worker crash recovery. | Added concrete Celery/Redis settings (`task_acks_late`, `task_reject_on_worker_lost`, `prefetch=1`, `max_tasks_per_child=20`, `visibility_timeout=1800 s > 660 s` OCR hard limit), retry matrix, `Idempotency-Key` partial unique index, active mutating-job lock, atomic claim guard, cooperative cancel, and `reconcile_stuck_jobs` Beat sweeper. | `SRS.md` (`FR-027`, `NFR-006`, `TC-022`), `ARCHITECTURE.md` (§4.5, `ENT-09`) |
| **5** | **Medium** | **Incomplete file cleanup & orphan handling:** Only a brief note covered temp files and expired exports; abandoned `R1` multipart writes, abandoned `R2` S3 `upload-init` stubs, unattached assets, and 30-day trash purge were missing. | Added full lifecycle matrix: temp dirs (`2 h`), export artifacts (`24 h` + `48 h` S3 lifecycle backup), abandoned `upload-init` (`1 h`), unattached assets (`7 d`), soft-deleted docs (`30 d`), and daily orphan reconciler with **24 h grace window** and `legal_hold` guard. | `SRS.md` (`NFR-016`, `TC-023`), `ARCHITECTURE.md` (§4.6, `ENT-04`, `ENT-06`, `ENT-10`) |
| **6** | **Medium** | **Cross-reference drift across diagrams & tables:** (a) `RISK-010` cited `TC-017` (audit log test) instead of `TC-012` (IDOR); (b) Backend diagram showed `MOD-01..MOD-10` instead of `MOD-02..MOD-13`; (c) Sequence diagrams omitted `/workspaces/{wid}` and used `/draft` instead of `/layers`; (d) `FR-009`, `FR-013`, `FR-033`, `FR-043`, `FR-045`, `FR-046` lacked explicit API notes; (e) `ENT-05` lacked `text_replace`. | Fixed every mismatch directly in place and documented client-only (`FR-013`) and future `R3` endpoint placeholders explicitly. | `SRS.md`, `ARCHITECTURE.md`, `PRD.md`, `ROADMAP.md` |
| **7** | **Medium** | **Compatibility & milestone dependency details:** `TECH_STACK.md` and `ROADMAP.md` already existed and were well-structured, but lacked an explicit runtime compatibility table (e.g., Debian slim vs Alpine, PDF.js worker matching, async/sync SQLAlchemy with Celery) and a milestone dependency table. | Added §8 **Version Compatibility Matrix** to `TECH_STACK.md` and §5.1 **Milestone Dependency Matrix** plus tightened numeric exit criteria (`TC-021`–`TC-023`) to `ROADMAP.md`. | `TECH_STACK.md`, `ROADMAP.md` |

---

## 3. Major Decisions Explained in Simple English

1. **One Coordinate System (`CNU`):** PDFs can be stored upside down, sideways, or with hidden margins (`MediaBox` vs `CropBox`). Instead of making every developer guess, we measure from the **top-left corner of the page as a human sees it right-side up**, from `0` to `1`. That way a highlight stays locked to the exact same words at any zoom or on any server export.
2. **Viewers Download; Editors Export Drafts:** A `Viewer` should always be able to download the approved PDF (`v1`, `v2`, etc.). They should *not* be able to bake someone else's half-finished draft notes—or peek at unapplied redaction boxes—into a new file.
3. **Upload File First, Flip DB Pointer Second:** Writing a new PDF to a brand-new unique filename *before* updating PostgreSQL ensures that if the server crashes halfway, the previous version is completely safe.
4. **Safe Retries & Stuck-Job Sweeper:** Double-clicking "Run OCR" won't run two identical jobs, Redis waits long enough (`30 min`) before assuming an OCR worker died, and a background sweeper rescues jobs whose worker actually crashed.
5. **Cleanup With a Safety Grace Period:** Deleting unreferenced files immediately could accidentally wipe an upload that is still in flight. Waiting **24 hours** before sweeping orphaned binaries keeps storage clean with zero risk to live uploads.

---

## 4. Cross-Reference Audit Summary

Automated check across all six `docs/*.md` files after updates:
- `PER-01`–`04`, `US-001`–`028`, `FR-001`–`046`, `AC-001`–`041`, `NFR-001`–`018`, `SEC-001`–`020`, `MOD-01`–`13`, `ADR-001`–`010`, `ENT-01`–`16`, `API-001`–`048`, `RISK-001`–`015`, `TC-001`–`023`, `OQ-01`–`03`.
- Zero dangling `API-`, `ENT-`, `TC-`, `US-`, or `FR-` references. All `FR`s are accounted for (explicit backend API, client-only `FR-013`, or marked `R3` placeholder).
- Zero application code or packages added; `R1`, `R2`, and `R3` boundaries preserved intact.

---

## 5. Unresolved Decisions (Action Required Before Respective Gates)

| ID | Decision Needed | Owner | Needed By | Current Safe Default |
| :--- | :--- | :--- | :--- | :--- |
| **`OQ-01`** | **PyMuPDF / Ghostscript AGPLv3 licensing (`RISK-001`):** Buy Artifex commercial license vs. swap `MOD-08` to permissive libraries (`pypdfium2` + `pypdf` + `reportlab`). | Legal / Exec / Arch | Before `R2` public commercial launch | Keep `MOD-08` isolated behind adapter interface. |
| **`OQ-02`** | **Default `R1` export mode:** Flattened only vs. flattened default + interactive PDF annotation toggle. | Product | Before `M3` | Default flattened; checkbox toggle for standard PDF annotations on highlights/notes. |
| **`OQ-03`** | **Storage & OCR quotas:** Free vs. paid workspace limits (`storage_quota_bytes`, `ocr_pages_quota`). | Product / Finance | Before `M4` | Configurable per-workspace columns already in `ENT-02`. |
| **`OQ-04`** *(New)* | **Draft visibility for `Viewer` in `R2`:** Should `Viewer` see non-redaction draft overlays (`API-028`), or *only* committed PDFs? | Product / Security | Before `M5` | Default: `Viewer` reads non-sensitive annotations (comments/highlights), **never** `redaction_mark`, and cannot export drafts. |
| **`OQ-05`** *(New)* | **SQLAlchemy session mode (`R1`):** Pure sync SQLAlchemy everywhere (simplest with Celery) vs. async FastAPI + sync Celery factories. | Tech Lead | Start of `M0` | Sync SQLAlchemy 2.x across FastAPI threadpool + Celery for lowest complexity in `R1`. |
| **`OQ-06`** *(New)* | **Trash retention & export TTL tuning:** Confirm `30-day` soft-delete purge and `24-hour` export artifact TTL match legal/customer expectations. | Product / Legal | Before `M3` / `M4` | `30 d` trash / `24 h` exports (`48 h` S3 lifecycle backup). |
