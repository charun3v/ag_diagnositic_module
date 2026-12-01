# Phase 3.1 Stabilisation, UAT & Modified Files Report

## 1. Key Corrections Completed in Phase 3.1
1. **Official SEER Sept 2026 Documentation Preserved**: Downloaded `products.html`, DOCX Release Notes (`2024A..2027`), `ChangeList.xlsx`, and `sitetype.icdo3.d20220429.xlsx` to `reference_data/official_seer_docs/`.
2. **Absent Combination Rule Aligned with SEER Release Notes**: Combinations absent/omitted from the 199,129-row CPC SMVL in ICD-O-3 are now evaluated as `'unlikely'` (`raw_status_code='omitted'`, `is_omitted_default=True`) rather than unverified neutral status.
3. **Strict Diagnosis-Year & Deterministic Release Selection (`select_pathchart_release_for_year`)**:
   - Rejects unknown diagnosis years (`year_unknown`), inactive releases (`release_inactive`), unverified releases (`release_unverified`), and year mismatches (`explicit_release_year_mismatch`).
   - Enforces deterministic ordering `(-is_default, -imported_at, -id)` per `(applicable_year, edition)` with conditional DB unique constraint `uniq_term_release_active_default_year_ed`.
   - Separates `compare_combination_across_releases()` (`/terminology/api/pathchart/compare/`) clearly as non-authoritative reference comparison.
4. **Corrected Registry Discrepancy Status (`_derive_registry_status`)**: Fixed `'unlikely_overridden' if is_overridden else 'unlikely_overridden'` to strictly separate `'unlikely_awaiting_review'` vs `'unlikely_overridden'`, `'impossible_unresolved'` vs `'impossible_exceptionally_documented'`, `'validation_unavailable'`, and `'coding_incomplete'`.
5. **Historical Preservation & Full Stale-Context Invalidation (`apply_pathchart_validation_to_details`)**:
   - Unrelated clinical edits no longer revalidate or wipe completed clinical reviews.
   - Tracks 7 validation dimensions (`full_key`, `diagnosis_year`, `release_id`, `target_icdo_edition`, `status_interpretation_version`, `raw_status_code`, `interpreted_status`) so release/interpretation/status changes invalidate stale overrides.
6. **Classification Edition Compatibility Check**: Blocks cross-edition validation between ICD-O-3 and ICD-O-4 (`edition_mismatch`).
7. **Missing Histology Reconciliation Queue (`MissingHistologyReconciliation`)**: Reconciled all 348 unmatched `(Hist, Beh)` pairs (including `57` priority pairs with &ge;1 status `1` combination) with verbatim NCI SEER ChangeList ICD-O-3.2 terms and administrative verification/selective-import UI (`/terminology/admin-console/missing-histologies/`).

## 2. Clinical UAT Verification Results (Verified Against Live 796,516-Row Dataset)
- Breast carcinoma (`C50.4 + 8500/3`, `2025`): `valid` (`1`, `CPC2025C`, `concordant`)
- Lung carcinoma (`C34.1 + 8140/3`, `2025`): `valid` (`1`, `CPC2025C`, `concordant`)
- Head & neck SCC (`C00.1 + 8070/3`, `2026`): `valid` (`1`, `CPC2026B`, `concordant`)
- CNS glioblastoma (`C71.1 + 9440/3`, `2025`): `valid` (`1`, `CPC2025C`, `concordant`)
- CNS benign meningioma (`C70.0 + 9530/0`, `2025`): `valid` (`1`, `CPC2025C`, `concordant`)
- Non-CNS benign tumour (`C50.4 + 9530/0`, `2025`): `unlikely` (`raw=omitted`, `CPC2025C`, `unlikely_awaiting_review`)
- Pediatric nephroblastoma (`C64.9 + 8960/3`, `2025`): `valid` (`1`, `CPC2025C`, `concordant`)
- Haematolymphoid DLBCL (`C77.9 + 9680/3`, `2026` & `2027`): `valid` (`1`, `CPC2026B` & `CPC2027`)
- Unknown primary neoplasm (`C80.9 + 8000/3`, `2025`): `valid` (`1`, `CPC2025C`, `concordant`)
- Pending histopathology (empty histology): `insufficient_data` (`coding_incomplete`)
- Unlikely real combination (`C50.4 + 9597/3`, `2025`): `unlikely` (`2`, `CPC2025C`, `unlikely_awaiting_review`)
- Impossible real combination (`C00.1 + 8015/3`, `2026`): `impossible` (`3`, `CPC2026B`, `impossible_unresolved`) vs `2024`: `valid` (`1`, `CPC2024C`, `concordant`)
- Pre-2024 diagnosis (`C50.4 + 8500/3`, `2022`): `release_unavailable` (`validation_unavailable`)
- Top unmatched priority histology (`8941/2`): Queued in `MissingHistologyReconciliation` (`108` valid combinations, verbatim SEER term `Carcinoma in situ in pleomorphic adenoma`, not auto-imported).

## 3. Outstanding Clinical Review Requirements Before Production Go-Live
1. Review and adjudicate the remaining `203` unapproved Phase 2 local-to-ICD-O anatomical mappings (`0/203` approved currently).
2. Review prioritized `57` missing histology pairs (`>=1` Valid combination, `348` total in `MissingHistologyReconciliation`) at `/terminology/admin-console/missing-histologies/`.
3. Execute target PostgreSQL deployment tests & 100-concurrent-user load benchmark (Section 14 readiness; current host has SQLite only).
