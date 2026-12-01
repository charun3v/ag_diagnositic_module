# Clinical Override & Coding Review Governance Guide

## 1. Clinical Safety Principles
1. **Pathology & Clinical Diagnosis Preservation**: Cancer PathCHART never deletes, mutates, or overwrites pathology reports, histology selections, or original `date_of_diagnosis`.
2. **Override Permissions (`can_override_pathchart`)**: Controlled by `Role.cap_override_pathchart` (or Django permission `diagnosis.override_pathchart_validation`). Junior / restricted entry roles lacking override permission must either align site/histology or escalate to an authorized clinician/reviewer.
3. **Structured Override Requirements**:
   - **Unlikely (`2`)**: Explicit confirmation checkbox + structured `pathchart_override_reason` + >=5 char clinical justification.
   - **Impossible (`3`)**: Explicit confirmation checkbox + structured `pathchart_override_reason` + >=10 char pathology/MDT justification + mandatory `pending_review` workflow state.
4. **Clinical vs Cancer Registry Status Distinction**:
   - An un-overridden `Unlikely` record sets `registry_discrepancy_status = 'unlikely_awaiting_review'`; when clinically overridden, `'unlikely_overridden'`.
   - An un-overridden `Impossible` record sets `registry_discrepancy_status = 'impossible_unresolved'`; when exceptionally overridden with mandatory pathology/MDT justification, `'impossible_exceptionally_documented'`.
   - Overridden records are **NEVER** rewritten as `'valid'` or `'concordant'`.
5. **Stale Override & Review Invalidation**: Changing `icdo_topography`, `histology_term`, `diagnosis_year`, `pathchart_release`, `target_icdo_edition`, `status_interpretation_version`, `raw_status_code`, or `interpreted_status` automatically invalidates prior overrides unless explicitly re-confirmed and re-justified. Completed clinical reviews are preserved on unrelated clinical edits (and never trigger unintended revalidation).

## 2. Registrar Coding Review Workflow
Authorized reviewers (`Role.cap_review_coding_discrepancies` / `can_review_coding_discrepancies`) access **Coding Review Worklist** (`/diagnosis/coding-review/`) to filter `impossible`, `unlikely`, `not_yet_reviewed`, `missing_combination`, or `overridden` cases, resolve or escalate them (`/diagnosis/<id>/coding-review/`), and append immutable `DiagnosisPathchartSnapshot` & `DiagnosisAuditHistory` entries.

## 3. De-Identified Export Redaction
Free-text `pathchart_override_justification` is automatically replaced with `'[REDACTED IN DE-IDENTIFIED EXPORT]'` in de-identified CSV/JSON exports to prevent accidental leakage of clinician names or patient details.
