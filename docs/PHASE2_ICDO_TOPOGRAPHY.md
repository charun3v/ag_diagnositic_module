# Phase 2 — Official ICD-O Topography Integration & Anatomical Enhancement

## 1. Terminology Release & Source Governance

- **Model**: `terminology.TerminologyRelease`
- **Registered Releases**:
  - `ICD-11`: `2025 Jan 24 - 22:30 UTC` (Edition 11 MMS, WHO)
  - `ICD-O-Morphology`: `ICD-O-3 v27_20260821` (Edition 3)
  - `ICD-O-Topography`: `ICD-O-3 Rev.1 (2013)` (Edition 3, Revision 1, 2013, WHO — *PDF-derived terminology verified against printed pages 33–51 of `ICD 0_eng.pdf`*)
- Historical terminology releases are preserved without overwriting existing patient diagnoses. Releases cannot be marked default unless `validation_status == 'validated'`.

## 2. Validated Topography Dataset (`reference_data/`)

- **Original CSV (`ICDO3_topography.csv`)**: 329 rows (`C57.4` was merged inside `C57.3`'s text via tab-concatenation).
- **Validated Dataset (`ICDO3_topography_validated.xlsx` / `.csv`)**:
  - **70** 3-character anatomical category headings (`C00`–`C80`, `is_selectable=False`)
  - **330** assignable 4-character topography codes (`C00.0`–`C80.9`, `is_selectable=True`, including restored `C57.4 Uterine adnexa`)
  - **1,269** official preferred and official related terms extracted from the WHO numerical list, plus **14** validated UK/US spelling variants and unambiguous abbreviations (`oesophagus`, `brainstem`, `UOQ`, `BOT`, `RMT`)
- **Validation Report**: [ICDO3_topography_validation_report.md](file:///D:/n3v/My%20projects/Databases/Diagnostic%20module/AG-Project%20Dx%20Module/reference_data/ICDO3_topography_validation_report.md)

## 3. Local-to-Official Anatomical Mapping

- Existing local clinical tables (`AnatomicalSite` — 28 sites, `AnatomicalSubsite` — 175 subsites) remain fully intact and coexist alongside official ICD-O coding (`ICDOTopography`).
- Candidate mappings are stored in `AnatomicalSiteMapping` and `AnatomicalSubsiteMapping` (`exact`, `broader`, `narrower`, `related`, `unmapped`) with governance statuses (`suggested`, `pending_review`, `approved`, `rejected`, `requires_clarification`).
- Only explicitly **approved** unambiguous mappings to assignable 4-character codes auto-populate patient topography codes.
- **Mapping Review Report**: [local_to_icdo_mapping_review_report.md](file:///D:/n3v/My%20projects/Databases/Diagnostic%20module/AG-Project%20Dx%20Module/reference_data/local_to_icdo_mapping_review_report.md)

## 4. Management Commands & Endpoints

- Import command: `python manage.py import_icdo_topography <file_path> [--dry-run] [--release-version ...]`
- Mapping review command: `python manage.py review_local_mappings`
- APIs:
  - `/terminology/api/topography/search/` (dotted, dotless, synonym, and validated alias search)
  - `/terminology/api/topography/tree/` (C00–C80 hierarchical browser)
  - `/terminology/api/topography/mapping-lookup/`
- Admin & Browser UI:
  - `/terminology/icdo-topography/browser/`
  - `/terminology/admin-console/releases/`
  - `/terminology/admin-console/topography-mappings/`
- Research export (`/diagnosis/export/research/`) now includes `icdo_topography_code`, `icdo_topography_term`, and `topo_code` filtering.
