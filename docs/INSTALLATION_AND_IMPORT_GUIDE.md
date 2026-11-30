# Installation, Terminology Import & Integration Guide

## 1. Environment & Database Setup

1. Python 3.11+ (verified on Python 3.15.2) and Django 4.2+ (verified on Django 6.1.3).
2. Install optional packages from `requirements.txt` (`psycopg2-binary` for PostgreSQL, `openpyxl` if desired; note that the module includes a built-in zero-dependency XLSX streaming reader fallback).
3. Copy `.env.example` to `.env` and configure `DB_ENGINE=postgresql` (or `sqlite` for local development):
   ```env
   DB_ENGINE=postgresql
   DB_NAME=oncology_dx
   DB_USER=postgres
   DB_PASSWORD=your_password
   DB_HOST=localhost
   DB_PORT=5432
   ```
4. Apply migrations and seed standardised reference tables:
   ```bash
   python manage.py migrate
   python manage.py seed_terminology_lookups
   ```

## 2. Importing Official Terminology Workbooks

Always run `--dry-run` first to review validation summaries before committing:

```bash
# 1. Dry-run and live import for Histology
python manage.py import_histology "D:\n3v\My projects\Databases\Diagnostic module\Base Files\Histology3_v27_20260821.xlsx" --dry-run
python manage.py import_histology "D:\n3v\My projects\Databases\Diagnostic module\Base Files\Histology3_v27_20260821.xlsx"

# 2. Dry-run and live import for ICD-11 MMS
python manage.py import_icd11 "D:\n3v\My projects\Databases\Diagnostic module\Base Files\SimpleTabulation-ICD-11-MMS-en.xlsx" --dry-run
python manage.py import_icd11 "D:\n3v\My projects\Databases\Diagnostic module\Base Files\SimpleTabulation-ICD-11-MMS-en.xlsx"

# 3. Re-run validated aliases (SCC, DLBCL, GBM, SCLC, T2DM, HTN, CKD) after terminology import
python manage.py seed_terminology_lookups
```

Optional flags:
- `--source-version "<version>"`: Override auto-detected version label.
- `--keep-previous-active`: Keep earlier imported releases active for search alongside the new release. Historical `PatientDiagnosis` references are always preserved regardless of this flag.

## 3. Demo Users & Running Server (UAT)

```bash
python manage.py seed_demo_data
python manage.py runserver
```

Demo accounts created by `seed_demo_data`:
- `admin` / `admin123` (Terminology Administrator + Clinician + Export)
- `clinician` / `clinician123` (Oncology Clinician + Export, no terminology admin)
- `viewer` / `viewer123` (Read-Only Viewer)

## 4. Incorporating Into Your Existing Oncology HMS App

1. Copy `apps/terminology` and `apps/diagnosis` into your host project's `apps/` directory.
2. Add `'terminology.apps.TerminologyConfig'` and `'diagnosis.apps.DiagnosisConfig'` to `INSTALLED_APPS`.
3. Set `DIAGNOSIS_PATIENT_MODEL = 'patients.Patient'` in `settings.py`.
4. Include `path('terminology/', include('terminology.urls'))` and `path('diagnosis/', include('diagnosis.urls'))` in `urls.py`.
5. Embed `templates/diagnosis/patient_diagnoses_tab.html` inside your existing patient summary/details template using `diagnosis.services.get_patient_diagnoses_context(patient, status_filter=...)`.
