# Phase 3 Implementation Summary — Cancer PathCHART Integration

## 1. Architecture Extensions
- **`apps/core`**: Added `Role.cap_override_pathchart` & `Role.cap_review_coding_discrepancies`, migration `0003_populate_pathchart_role_caps`, permission helpers (`can_override_pathchart`, `can_review_coding_discrepancies`), and template context flags.
- **`apps/terminology`**:
  - Extended `TerminologyRelease` (`applicable_year`, `source_worksheet`, `source_column`, `status_interpretation_version`, `combination_count`) and `TerminologyImportHistory.TYPE_CHOICES` (`cancer_pathchart`).
  - Added normalized `CancerPathchartCombination` (199,129 rows) and per-release `CancerPathchartValidity` (796,516 rows) linked non-destructively to `ICDOTopography` and `HistologyCode`.
  - Added `services/pathchart_importer.py`, `management/commands/import_cancer_pathchart.py`, and `services/pathchart_validator.py`.
  - Added API endpoints: `/terminology/api/pathchart/validate/`, `histologies/`, `sites/`, `releases/`, `combination-detail/`, plus `/terminology/admin-console/pathchart/`.
- **`apps/diagnosis`**:
  - Extended `OncologyDiagnosisDetails` with year/release/raw/interpreted status, override metadata, coding review workflow fields, and `registry_discrepancy_status`.
  - Added immutable `DiagnosisPathchartSnapshot` model recording every clinical entry, edit, override, review, or retrospective validation event.
  - Updated `DiagnosisEntryForm`, `services.py` (`apply_pathchart_validation_to_details`), `views.py` (coding review dashboard/action & research CSV/JSON exports), `static/js/diagnosis_form.js`, and `management/commands/validate_existing_diagnoses.py`.

## 2. Dual-Mode Clinical Entry & Histology-First Recommendations
- **Mode A (Site-Specific PathCHART)**: Filters histopathology search to biologically validated candidates for selected site + diagnosis year, ranking `Valid` ahead of `Unlikely` while handling Status `9` sites transparently.
- **Mode B (All Histologies)**: Searches across all 7,823 local histology terms while preserving live PathCHART compatibility badges on every row.
- **Histology-First Workflow**: Surfaces advisory valid & unlikely primary anatomical sites from Cancer PathCHART for the selected morphology/behaviour without ever auto-assigning primary site.
