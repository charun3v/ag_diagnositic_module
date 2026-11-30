# Architecture Assessment & Database Relationship Diagram

## 1. Existing Oncology HMS Architecture Alignment

Inspection of the companion Oncology HMS projects (`AG project - Gyne`, `AG project - Pead MDT`, `AG project - Scheduler`) established the shared architectural conventions used across this system:

- **Application layout**: Modular domain apps grouped under `apps/` on `sys.path`, orchestrated by a project configuration package (`config/`).
- **Database compatibility**: PostgreSQL primary target (`DB_ENGINE=postgresql`) with seamless SQLite development fallback (`DB_ENGINE=sqlite`).
- **Central Patient Entity**: `patients.Patient` mapped to `tblPtDetails` with `mr_no` (`CharField`, primary key) and non-destructive `soft_deleted` flags.
- **Role-Based Access Control (RBAC)**: `core.Role` (`sbtblRole`) and `core.UserProfile` (`tblUsers`) providing server-side capability checks (`cap_view_patients`, `cap_enter_clinical`, `cap_manage_terminology`, `cap_export_data`), compatible with Django's built-in `User` permissions.
- **Design Language**: MS Access Clinical Workstation theme (`static/css/access_theme.css`, `#003366` header bar, ribbon action toolbar, structured data grids, high-contrast status badges with non-colour symbols).

## 2. Modular Plug-and-Play Design (`terminology` + `diagnosis`)

- `apps/terminology/` has **zero dependencies** on `patients` or any treatment module. It centrally manages ICD-11 MMS entities, ICD-11 synonyms, ICD-O-3 histology codes/terms/aliases, tumour behaviour, local Phase 1 anatomical sites/subsites, and standardised clinical reference lookups.
- `apps/diagnosis/` references the host patient model via `settings.DIAGNOSIS_PATIENT_MODEL` (default `'patients.Patient'`), allowing direct integration into `AG project - Gyne`, `AG project - HnN`, `AG project - Pead MDT`, or any Oncology HMS without duplicating patient or terminology tables.

## 3. Entity Relationship Diagram

```mermaid
erDiagram
    Patient ||--o{ PatientDiagnosis : "has many (1:N)"
    PatientDiagnosis ||--o| OncologyDiagnosisDetails : "optional 1:1"
    PatientDiagnosis }o--|| ICD11Entity : "selected ICD-11"
    PatientDiagnosis }o--|| DiagnosticCertainty : "certainty"
    PatientDiagnosis }o--|| ClinicalStatus : "status"
    PatientDiagnosis }o--o{ BasisOfDiagnosis : "M2M bases"
    PatientDiagnosis ||--o{ DiagnosisAuditHistory : "immutable audit"
    PatientDiagnosis ||--o{ DiagnosisStatusHistory : "status transitions"
    PatientDiagnosis ||--o{ DiagnosisRelationship : "source/target"
    PatientDiagnosis ||--o{ TreatmentModuleLink : "OPD/IPD/EBRT/Chemo/MDT"
    PatientDiagnosis ||--o{ DiseaseEventRecord : "Phase 4 hook"

    ICD11Entity ||--o{ ICD11Entity : "parent hierarchy"
    ICD11Entity ||--o{ ICD11Synonym : "validated synonyms"

    TumourBehaviour ||--o{ HistologyCode : "behaviour"
    HistologyCode ||--o{ HistologyTerm : "preferred & synonyms"
    HistologyTerm ||--o{ HistologyAlias : "validated aliases"

    AnatomicalSite ||--o{ AnatomicalSubsite : "local subsites"
    OncologyDiagnosisDetails }o--o| AnatomicalSite : "local site"
    OncologyDiagnosisDetails }o--o| AnatomicalSubsite : "local subsite"
    OncologyDiagnosisDetails }o--o| HistopathologyAvailability : "availability"
    OncologyDiagnosisDetails }o--o| HistologyTerm : "selected term"
    OncologyDiagnosisDetails }o--o| HistologyCode : "derived code"
    OncologyDiagnosisDetails }o--o| HistologicalGrade : "grade"

    TerminologyImportHistory ||--o{ TerminologyImportIssue : "validation log"
```

## 4. Integration with Downstream Treatment Modules

`TreatmentModuleLink` links `PatientDiagnosis` (via primary key and stable `diagnosis_uid` UUID) to:
- `opd_encounter` (OPD Encounters)
- `ipd_admission` (IPD Admissions)
- `ebrt_course` (EBRT Treatment Courses)
- `brachytherapy_course` (Brachytherapy Courses)
- `chemotherapy_regimen` (Chemotherapy Regimens)
- `surgical_procedure` (Surgical Procedures)
- `mdt_discussion` (MDT Discussions)

Each link supports encounter-specific `designation` (`primary`, `secondary`, `comorbidity`) without restricting a patient to a single permanent primary diagnosis.
