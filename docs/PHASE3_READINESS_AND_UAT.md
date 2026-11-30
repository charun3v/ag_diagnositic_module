# Phase 3 Readiness Report & Clinical UAT Checklist

## 1. Phase 3 (Cancer PathCHART) Readiness Assessment

The Phase 2.1 terminology architecture supports direct Phase 3 integration without restructuring existing patient records:

- **Topography Key**: `ICDOTopography` exposes `code` (`C50.4`, indexed), `dotless_code` (`C504`, indexed), `classification_level`, `is_selectable`, and `release` (`TerminologyRelease`, `classification_system='ICD-O-Topography'`).
- **Morphology & Behaviour Keys**: `HistologyCode` exposes `morphology_code` (`8500`, indexed), `behaviour_code` (`3`, indexed), `combined_code` (`8500/3`, indexed), and `source_version`.
- **Release Registry**: `TerminologyRelease.SYSTEM_CHOICES` already includes `'PathCHART'` (`Cancer PathCHART`) with `edition`, `revision`, `release_version`, `release_year`, `validation_status`, `is_active`, and `is_default`.
- **Diagnosis Compatibility**: `OncologyDiagnosisDetails` links cleanly to `icdo_topography` (`ICDOTopography`), `histology_code` (`HistologyCode`), and `date_of_diagnosis` (`PatientDiagnosis`), enabling future year-aware `(topography_code, morphology_code, behaviour_code)` validation and clinical override warnings without schema disruption.
- **Boundary Maintained**: No Cancer PathCHART import or site-restricted histology filtering has been implemented in Phase 2.1.

## 2. Outstanding Clinical Mapping Review Requirements

- **28 Local Anatomical Sites**: `19` suggested, `9` requiring clarification, **`0` approved**.
- **175 Local Anatomical Subsites**: `114` suggested, `17` pending review, `44` requiring clarification, **`0` approved**.
- Action Required: Clinical/registry reviewers should open `/terminology/admin-console/topography-mappings/` to review, adjust, and explicitly approve unambiguous local-to-ICD-O mappings grouped by anatomical system.

## 3. Clinical User Acceptance Testing (UAT) Checklist

1. **Terminology & Mapping Governance**
   - [ ] Verify `/terminology/admin-console/releases/` shows `ICD-11`, `ICD-O-Morphology`, and `ICD-O-Topography` releases as `Validated`, `Active`, and `Default`.
   - [ ] Open `/terminology/admin-console/topography-mappings/`, filter by Anatomical System (e.g. `Breast`), approve `Upper outer quadrant` -> `C50.4` using **Save & Next**, and verify progress indicator updates.
   - [ ] Attempt to approve a 3-character category heading (`C50`) and confirm server-side rejection.
2. **Dynamic Diagnosis Entry & Validation**
   - [ ] Open Solid Tumour entry form; select `Breast` -> `Upper outer quadrant` (when approved) and verify `C50.4` auto-populates with coding status `Populated via Approved Mapping`.
   - [ ] Change site to `Lung` and verify stale `C50.4` selection clears automatically.
   - [ ] Select an unapproved site/subsite, search `C34.1` directly via Official ICD-O Topography search, and confirm direct official coding saves cleanly.
   - [ ] Attempt to submit a mismatched official code against an approved mapping without justification; confirm server-side error, then supply override justification and confirm save with `Clinician Override with Justification`.
   - [ ] Confirm non-oncology (`Other medical condition`) and biopsy-free CNS tumour workflows require neither oncology site nor histopathology.
3. **Historical Preservation & Retrospective Coding**
   - [ ] Confirm editing `clinical_remarks` or updating `Clinical Status` leaves original `date_of_diagnosis` and historical ICD-O topography untouched.
   - [ ] Use **Retrospective Coding** on an existing oncology diagnosis, provide a reason, and verify both old and new codes appear in **Audit History**.
4. **Research Exports & Access Controls**
   - [ ] Open `/diagnosis/export/research/`, verify exact total record count display, download **Identifiable** and **De-identified** CSV/JSON exports, and verify export events appear in `tblAuditLog`.
   - [ ] Verify a viewer without `cap_export_data` receives HTTP 403 on export routes, and a researcher without `cap_view_patients` cannot export identifiable mode.
