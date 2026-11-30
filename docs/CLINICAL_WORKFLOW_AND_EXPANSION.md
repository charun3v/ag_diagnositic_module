# Clinical Workflows, Known Limitations & Future Expansion Plan

## 1. Clinical Workflows Supported in Phase 1

- **Four Category-Specific Entry Forms**:
  - **Solid tumour**: ICD-11 diagnosis, local primary anatomical site & dependent subsite, laterality, histopathology availability (`Available`, `Pending`, `Not performed`, `Inconclusive`, `Unknown`), auto-populated read-only morphology/behaviour codes, grade, biopsy/report details, clinical info, and human-readable preview.
  - **Haematolymphoid neoplasm**: Supports histology-first or diagnosis-first entry without forcing site/subsite/laterality; includes optional integrated diagnosis, immunophenotypic findings, and molecular findings.
  - **CNS tumour**: Supports biopsy-proven and clinically/radiologically diagnosed CNS tumours (e.g. brainstem glioma) without requiring histopathology; includes optional CNS WHO grade, integrated diagnosis, and molecular findings.
  - **Other medical condition**: Simplified ICD-11 form for comorbidities (diabetes, hypertension, CKD, hypothyroidism, anaemia) and complications, hiding oncology/histopathology fields.
- **Three Flexible Entry Workflows**: Diagnosis-first, Site-first, and Histology-first reorder sections dynamically while preserving all entered values.
- **Independent Clinical Dimensions**:
  - `DiagnosticCertainty` (Provisional, Differential, Confirmed, Refuted, Unknown) is independent of histopathology availability.
  - `ClinicalStatus` (Active, Inactive, Remission, Resolved, Unknown) is independent of certainty and maintains a dedicated transition history without overwriting original `date_of_diagnosis`.
  - Multiple independent primary malignancies, metastatic lesions (`metastasis_from`), complications, and treatment-related complications are supported with cycle/cross-patient/self-reference validation.

## 2. Known Limitations (Intentional Phase 1 Boundaries)

- Anatomical sites and subsites are locally maintained (`terminology_source = 'LOCAL_PHASE1'`) and are **not** official ICD-O topography codes.
- All active histologies remain searchable regardless of anatomical site (no Cancer PathCHART filtering).
- No automated ICD-O ↔ ICD-11 mapping, no TNM/FIGO/Lymphoma/Paediatric staging calculators, no automated molecular classification, no SNOMED CT, and no ICD-11 postcoordination engine.
- Search uses B-tree indexed normalized lowercase columns (`clean_title_lower`, `histology_term_lower`) for cross-compatibility between PostgreSQL and SQLite; PostgreSQL-specific trigram (`pg_trgm`) GIN indexes can be added optionally for very high concurrency.

## 3. Future Expansion Plan (Phases 2–4)

- **Phase 2 (ICD-O Topography)**: Populate `AnatomicalSite.icdo_topography_code` / `AnatomicalSubsite.icdo_topography_subcode` or add an official `ICDOTopography` model mapped cleanly to local sites without altering `PatientDiagnosis` FKs.
- **Phase 3 (Cancer PathCHART)**: Add a versioned `SiteHistologyValidity` mapping table linking ICD-O topography + `HistologyCode` to rank/flag site-specific combinations in `search_histology()` while keeping clinical override capability.
- **Phase 4 (Advanced Oncology Classification)**: Extend `OncologyDiagnosisDetails.future_classification_payload` / dedicated staging tables (`TNM`, `FIGO`, `Ann Arbor`, `INRG`) and populate `DiseaseEventRecord` for longitudinal recurrence/progression tracking, SNOMED CT, and ICD-11 Chapter X postcoordination (`ICD11Entity` extension codes already preserved in DB).
