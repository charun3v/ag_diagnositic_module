# Phase 4 Readiness Notes

With Phases 1, 2, 2.1, 3, and 3.1 complete, the module is architecturally ready for Phase 4 oncology clinical staging and longitudinal extensions:
- **Preserved Extension Points**: `OncologyDiagnosisDetails.future_classification_payload` (JSON), `TreatmentModuleLink` (OPD/IPD/EBRT/Brachytherapy/Chemo/Surgery/MDT), and `DiseaseEventRecord` (initial presentation, response, recurrence, progression, metastatic events).
- **ICD-O-4 Readiness**: `TerminologyRelease.target_icdo_edition` and cross-edition compatibility checks cleanly isolate ICD-O-3/3.2 PathCHART releases from future ICD-O-4 releases (`edition_mismatch` / `validation_unavailable`).
- **Recommended Phase 4 Additions**: Site-specific TNM / AJCC 8th/9th Ed., FIGO, Ann Arbor / Lugano, CNS WHO 5th Ed. molecular-integrated entities, pediatric staging, and predictive biomarkers (ER/PR/HER2, EGFR/ALK/PD-L1, MSI/MMR) keyed safely to `PatientDiagnosis.diagnosis_uid` and validated ICD-O topography + PathCHART-checked histology/behaviour tuples.
- **Pre-Production Governance Reminders**:
  1. Complete clinician review of the `203` unapproved Phase 2 local-to-ICD-O mappings before enabling auto-population.
  2. Adjudicate the `57` prioritized missing histology pairs (and `348` total in `/terminology/admin-console/missing-histologies/`).
  3. Execute target PostgreSQL deployment tests & 100-concurrent-user load benchmark, plus oncology/registrar UAT sign-off.
