import csv
import json
import tempfile
from pathlib import Path

from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import Client, TestCase
from django.urls import reverse

from core.models import Role, UserProfile
from terminology.models import (
    CancerPathchartCombination,
    CancerPathchartValidity,
    HistologyCode,
    HistologyTerm,
    ICDOTopography,
    MissingHistologyReconciliation,
    TerminologyRelease,
)
from terminology.services.importers import import_histology_workbook
from terminology.services.pathchart_importer import import_cancer_pathchart_file
from terminology.services.pathchart_validator import (
    _derive_registry_status,
    compare_combination_across_releases,
    get_recommended_sites_for_histology,
    search_pathchart_histologies,
    select_pathchart_release_for_year,
    validate_site_morphology_behaviour,
)
from terminology.services.reference_seeder import ensure_reference_lookups
from terminology.services.topography_importer import import_icdo_topography_file
from terminology.tests import _write_minimal_xlsx


class CancerPathchartTerminologyTests(TestCase):
    def setUp(self):
        ensure_reference_lookups()
        self.tmpdir = tempfile.TemporaryDirectory()
        self.tmp = Path(self.tmpdir.name)

        topo_rows = [
            ['code', 'parent_code', 'preferred_term', 'printed_page'],
            ['C00.1', 'C00', 'External lower lip', '42'],
            ['C50.4', 'C50', 'Upper-outer quadrant of breast', '60'],
            ['C34.1', 'C34', 'Upper lobe, lung', '52'],
        ]
        topo_path = self.tmp / 'topo.csv'
        with open(topo_path, 'w', newline='', encoding='utf-8') as f:
            csv.writer(f).writerows(topo_rows)
        import_icdo_topography_file(topo_path, release_version='ICD-O-3 Rev.1 (2013)')

        hist_rows = [
            ['Value', 'strHistologyBehaviour', 'Preferred', 'label'],
            ['8500', '3', True, 'Infiltrating duct carcinoma, NOS'],
            ['8070', '3', True, 'Squamous cell carcinoma, NOS'],
            ['8015', '3', True, 'Glassy cell carcinoma'],
            ['8140', '3', True, 'Adenocarcinoma, NOS'],
            ['8999', '3', True, 'Local-only unmapped sarcoma'],
        ]
        hist_path = self.tmp / 'hist.xlsx'
        _write_minimal_xlsx(hist_path, 'Histology3', hist_rows)
        import_histology_workbook(hist_path)

        # Synthetic PathCHART fixture testing statuses 1, 2, 3, 9, year changes, and unmatched histology
        self.cpc_rows = [
            ['Key', 'FullKey', 'Site', 'Hist', 'Beh', 'CPC2024C', 'CPC2025C', 'CPC2026B', 'CPC2027'],
            ['50485003', 'C50485003', 'C504', '8500', '3', '1', '1', '1', '1'],
            ['50480703', 'C50480703', 'C504', '8070', '3', '2', '2', '2', '2'],
            ['50481403', 'C50481403', 'C504', '8140', '3', '2', '2', '2', '2'],
            ['180153', 'C00180153', 'C001', '8015', '3', '1', '1', '3', '3'],
            ['180703', 'C00180703', 'C001', '8070', '3', '9', '9', '1', '1'],
            ['34181403', 'C34181403', 'C341', '8140', '3', '1', '1', '1', '1'],
            ['50485002', 'C50485002', 'C504', '8500', '2', '1', '1', '1', '1'],
        ]
        self.cpc_csv = self.tmp / 'cpc.csv'
        with open(self.cpc_csv, 'w', newline='', encoding='utf-8') as f:
            csv.writer(f).writerows(self.cpc_rows)
        import_cancer_pathchart_file(self.cpc_csv)

        role_admin = Role.objects.create(
            role_id=1, role_name='Admin', cap_view_patients=True,
            cap_enter_clinical=True, cap_manage_terminology=True,
            cap_approve=True, cap_export_data=True,
            cap_override_pathchart=True, cap_review_coding_discrepancies=True,
        )
        self.admin = User.objects.create_user('pcadmin', password='pw')
        UserProfile.objects.create(user=self.admin, role=role_admin)
        self.client = Client()
        self.client.force_login(self.admin)

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_importer_counts_reconciliation_and_idempotency(self):
        self.assertEqual(CancerPathchartCombination.objects.count(), 7)
        self.assertEqual(CancerPathchartValidity.objects.count(), 7 * 4)
        self.assertEqual(TerminologyRelease.objects.filter(classification_system='PathCHART', is_active=True).count(), 4)
        # Unmatched morphology/behaviour (8500/2) retained safely with is_histology_matched=False
        c_insitu = CancerPathchartCombination.objects.get(full_key='C50485002')
        self.assertTrue(c_insitu.is_site_matched)
        self.assertFalse(c_insitu.is_histology_matched)

        # Idempotent re-run produces 0 new/updated and 7+28 unchanged
        res2 = import_cancer_pathchart_file(self.cpc_csv)
        self.assertEqual(res2['combinations_created'], 0)
        self.assertEqual(res2['combinations_updated'], 0)
        self.assertEqual(res2['validities_created'], 0)
        self.assertEqual(res2['validities_updated'], 0)

    def test_importer_rejects_duplicate_or_corrupt_fullkey_and_dry_run_no_writes(self):
        bad_csv = self.tmp / 'bad_cpc.csv'
        with open(bad_csv, 'w', newline='', encoding='utf-8') as f:
            csv.writer(f).writerows([
                ['Key', 'FullKey', 'Site', 'Hist', 'Beh', 'CPC2024C'],
                ['180003', 'C99999999', 'C001', '8000', '3', '1'],  # FullKey mismatch
            ])
        before = CancerPathchartCombination.objects.count()
        res = import_cancer_pathchart_file(bad_csv)
        self.assertEqual(res['status'], 'failed')
        self.assertEqual(CancerPathchartCombination.objects.count(), before)

        # Dry run on valid new file writes 0 combinations
        new_csv = self.tmp / 'new_cpc.csv'
        with open(new_csv, 'w', newline='', encoding='utf-8') as f:
            csv.writer(f).writerows([
                ['Key', 'FullKey', 'Site', 'Hist', 'Beh', 'CPC2024C'],
                ['34185003', 'C34185003', 'C341', '8500', '3', '3'],
            ])
        res_dry = import_cancer_pathchart_file(new_csv, dry_run=True)
        self.assertEqual(res_dry['status'], 'dry_run')
        self.assertFalse(CancerPathchartCombination.objects.filter(full_key='C34185003').exists())

    def test_year_specific_validation_and_boundary_safety(self):
        # Cross-year transition: C00.1 + 8015/3 is Valid (1) in 2024/2025, Impossible (3) in 2026/2027
        v24 = validate_site_morphology_behaviour(topography_code='C00.1', morphology_code='8015', behaviour_code='3', diagnosis_year=2024)
        self.assertEqual(v24['interpreted_status'], 'valid')
        self.assertEqual(v24['raw_status_code'], '1')
        self.assertEqual(v24['release_version'], 'CPC2024C')

        v26 = validate_site_morphology_behaviour(topography_code='C00.1', morphology_code='8015', behaviour_code='3', diagnosis_year=2026)
        self.assertEqual(v26['interpreted_status'], 'impossible')
        self.assertEqual(v26['raw_status_code'], '3')
        self.assertEqual(v26['release_version'], 'CPC2026B')
        self.assertTrue(v26['requires_override'])

        # Status '9' (not_yet_reviewed) separated cleanly from valid/impossible
        v_unrev = validate_site_morphology_behaviour(topography_code='C00.1', morphology_code='8070', behaviour_code='3', diagnosis_year=2025)
        self.assertEqual(v_unrev['raw_status_code'], '9')
        self.assertEqual(v_unrev['interpreted_status'], 'not_yet_reviewed')
        self.assertEqual(v_unrev['registry_discrepancy_status'], 'not_yet_reviewed')

        # Pre-2024 and Post-2027 never extrapolate!
        v23 = validate_site_morphology_behaviour(topography_code='C50.4', morphology_code='8500', behaviour_code='3', diagnosis_year=2023)
        self.assertEqual(v23['interpreted_status'], 'release_unavailable')
        self.assertEqual(v23['release_selection_reason'], 'year_before_supported')

        v28 = validate_site_morphology_behaviour(topography_code='C50.4', morphology_code='8500', behaviour_code='3', diagnosis_year=2028)
        self.assertEqual(v28['interpreted_status'], 'release_unavailable')
        self.assertEqual(v28['release_selection_reason'], 'year_after_supported')

        # Category heading rejected for combination validation
        v_cat = validate_site_morphology_behaviour(topography_code='C50', morphology_code='8500', behaviour_code='3', diagnosis_year=2025)
        self.assertEqual(v_cat['interpreted_status'], 'category_heading')

        # Non-tumour skipped cleanly
        v_other = validate_site_morphology_behaviour(topography_code='C50.4', morphology_code='8500', behaviour_code='3', diagnosis_year=2025, diagnosis_category='other_medical')
        self.assertEqual(v_other['interpreted_status'], 'not_applicable')

        # Unlisted ICD-O-3 combination omitted from CPC SMVL -> treated as Unlikely per Sept 2026 SEER Release Notes
        v_miss = validate_site_morphology_behaviour(topography_code='C50.4', morphology_code='8999', behaviour_code='3', diagnosis_year=2025)
        self.assertEqual(v_miss['interpreted_status'], 'unlikely')
        self.assertEqual(v_miss['raw_status_code'], 'omitted')
        self.assertTrue(v_miss['is_omitted_default'])
        self.assertEqual(v_miss['registry_discrepancy_status'], 'unlikely_awaiting_review')

    def test_release_selection_rules_multiple_releases_and_editions(self):
        rel_2025 = TerminologyRelease.objects.get(classification_system='PathCHART', release_version='CPC2025C')
        rel_2027 = TerminologyRelease.objects.get(classification_system='PathCHART', release_version='CPC2027')

        # 1. Explicit release with incorrect diagnosis year rejected
        r, reason, _ = select_pathchart_release_for_year(2024, preferred_release_id=rel_2027.id)
        self.assertIsNone(r)
        self.assertEqual(reason, 'explicit_release_year_mismatch')

        # 2. Explicit release with unknown diagnosis year rejected
        r, reason, _ = select_pathchart_release_for_year(None, preferred_release_id=rel_2027.id)
        self.assertIsNone(r)
        self.assertEqual(reason, 'year_unknown')

        # 3 & 4. Multiple active validated releases for 2025: explicit default (CPC2025C) beats non-default/older even if newer/older inserted
        older_rel = TerminologyRelease.objects.create(
            classification_system='PathCHART',
            edition='SMVL',
            revision='B',
            release_version='CPC2025B',
            applicable_year=2025,
            target_icdo_edition='3',
            validation_status='validated',
            clinical_interpretation_verified=True,
            is_active=True,
            is_default=False,
        )
        chosen, reason, _ = select_pathchart_release_for_year(2025)
        self.assertEqual(chosen.id, rel_2025.id)

        # If neither were default, newer imported release wins deterministically
        TerminologyRelease.objects.filter(pk=rel_2025.pk).update(is_default=False)
        chosen2, _, _ = select_pathchart_release_for_year(2025)
        self.assertEqual(chosen2.id, older_rel.id)  # older_rel created later has newer timestamp & id

        # Restore default cleanly
        TerminologyRelease.objects.filter(pk=rel_2025.pk).update(is_default=True)

        # 5. Inactive release rejected
        inactive_rel = TerminologyRelease.objects.create(
            classification_system='PathCHART',
            edition='SMVL',
            release_version='CPC2025_INACTIVE',
            applicable_year=2025,
            target_icdo_edition='3',
            validation_status='validated',
            clinical_interpretation_verified=True,
            is_active=False,
        )
        r, reason, _ = select_pathchart_release_for_year(2025, preferred_release_id=inactive_rel.id)
        self.assertIsNone(r)
        self.assertEqual(reason, 'release_inactive')

        # 6. Unverified release (draft / unverified interpretation) rejected & importer prevents activation
        unver_csv = self.tmp / 'unver.csv'
        with open(unver_csv, 'w', newline='', encoding='utf-8') as f:
            csv.writer(f).writerows([
                ['Key', 'FullKey', 'Site', 'Hist', 'Beh', 'CPC2025X'],
                ['50485003', 'C50485003', 'C504', '8500', '3', '7'],  # unknown status 7
            ])
        import_cancer_pathchart_file(unver_csv)
        unver_rel = TerminologyRelease.objects.get(release_version='CPC2025X')
        self.assertFalse(unver_rel.clinical_interpretation_verified)
        self.assertFalse(unver_rel.is_active)
        r, reason, _ = select_pathchart_release_for_year(2025, preferred_release_id=unver_rel.id)
        self.assertIsNone(r)
        self.assertEqual(reason, 'release_unverified')

        # 15. Incompatible classification editions (ICD-O-4 vs ICD-O-3 PathCHART) blocked cleanly
        rel_ed4 = TerminologyRelease.objects.create(
            classification_system='ICD-O-Topography',
            edition='4',
            release_version='ICD-O-4 Prototype',
            validation_status='validated',
            is_active=True,
        )
        topo_ed4 = ICDOTopography.objects.create(
            code='C50.4-ED4',
            dotless_code='C504ED4',
            preferred_term='Breast UOQ Ed4',
            clean_display_term='Breast UOQ Ed4',
            classification_level=ICDOTopography.LEVEL_SUBCATEGORY,
            is_selectable=True,
            release=rel_ed4,
        )
        ed_res = validate_site_morphology_behaviour(
            topography=topo_ed4,
            histology_code=HistologyCode.objects.get(morphology_code='8500', behaviour_code='3'),
            diagnosis_year=2025,
        )
        self.assertEqual(ed_res['interpreted_status'], 'release_unavailable')
        self.assertEqual(ed_res['release_selection_reason'], 'edition_mismatch')
        self.assertEqual(ed_res['registry_discrepancy_status'], 'validation_unavailable')

        # Registry discrepancy distinction checks (Section 6)
        self.assertEqual(_derive_registry_status('unlikely', is_overridden=False), 'unlikely_awaiting_review')
        self.assertEqual(_derive_registry_status('unlikely', is_overridden=True), 'unlikely_overridden')
        self.assertEqual(_derive_registry_status('impossible', is_overridden=False), 'impossible_unresolved')
        self.assertEqual(_derive_registry_status('impossible', is_overridden=True), 'impossible_exceptionally_documented')

    def test_missing_histology_reconciliation_and_selective_import_and_compare(self):
        # 16 & 17. Unmatched valid pair 8500/2 reconciled in queue without auto-adding to HistologyCode
        call_command('reconcile_pathchart_histology', changelist='nonexistent.xlsx', export_dir=str(self.tmp))
        self.assertFalse(HistologyCode.objects.filter(morphology_code='8500', behaviour_code='2').exists())
        rec = MissingHistologyReconciliation.objects.get(combined_code='8500/2')
        self.assertEqual(rec.valid_count, 4)
        self.assertEqual(rec.recommended_action, 'priority_verified_import')

        # Admin explicitly verifies & imports ONLY 8500/2
        resp = self.client.post(reverse('terminology_missing_histologies'), {
            'rec_id': rec.id,
            'action': 'import_verified',
            'verified_official_term': 'Intraductal carcinoma, noninfiltrating, NOS',
            'official_term_source': 'ICD-O-3.2 SEER Reviewed',
            'review_notes': 'Verified for breast DCIS.',
        })
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(HistologyCode.objects.filter(morphology_code='8500', behaviour_code='2').exists())
        self.assertTrue(CancerPathchartCombination.objects.get(full_key='C50485002').is_histology_matched)

        # Non-authoritative comparison API explicitly marks is_authoritative_clinical_validation=False
        cmp_r = self.client.get(reverse('api_pathchart_compare'), {
            'topography_code': 'C00.1', 'morphology_code': '8015', 'behaviour_code': '3'
        })
        self.assertEqual(cmp_r.status_code, 200)
        self.assertFalse(cmp_r.json()['is_authoritative_clinical_validation'])

    def test_site_specific_histology_and_histology_first_recommendations(self):
        # Mode A for C50.4 in 2025 includes 8500/3 (Valid) and 8070/3 (Unlikely) and excludes 8015/3
        res_a = search_pathchart_histologies(topography_code='C50.4', diagnosis_year=2025, mode='site_specific')
        codes_a = [r['combined_code'] for r in res_a['results']]
        self.assertIn('8500/3', codes_a)
        self.assertNotIn('8015/3', codes_a)
        # Valid ranked before unlikely
        self.assertEqual(res_a['results'][0]['pathchart_interpreted_status'], 'valid')

        # Mode B returns 8999/3 annotated with missing_combination
        res_b = search_pathchart_histologies(query='8999', topography_code='C50.4', diagnosis_year=2025, mode='all')
        self.assertEqual(res_b['results'][0]['combined_code'], '8999/3')
        self.assertEqual(res_b['results'][0]['pathchart_interpreted_status'], 'missing_combination')

        # Histology-first reverse site recommendations
        rec = get_recommended_sites_for_histology(morphology_code='8140', behaviour_code='3', diagnosis_year=2026)
        self.assertEqual([s['topography_code'] for s in rec['valid_sites']], ['C34.1'])
        self.assertEqual([s['topography_code'] for s in rec['unlikely_sites']], ['C50.4'])

    def test_pathchart_apis_and_explorer_view(self):
        r1 = self.client.get(reverse('api_pathchart_validate'), {
            'topography_code': 'C00.1', 'morphology_code': '8015', 'behaviour_code': '3', 'diagnosis_year': '2026'
        })
        self.assertEqual(r1.status_code, 200)
        d1 = r1.json()
        self.assertEqual(d1['interpreted_status'], 'impossible')
        self.assertEqual(len(d1['timeline']), 4)

        r2 = self.client.get(reverse('api_pathchart_releases'))
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(r2.json()['supported_years'], [2024, 2025, 2026, 2027])

        r3 = self.client.get(reverse('api_pathchart_combination_detail'), {'full_key': 'C00180153'})
        self.assertEqual(r3.status_code, 200)
        self.assertTrue(r3.json()['found'])

        r4 = self.client.get(reverse('terminology_pathchart_explorer'), {'site': 'C001'})
        self.assertEqual(r4.status_code, 200)
        self.assertContains(r4, 'C00180153')
