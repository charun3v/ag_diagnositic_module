import csv
import json
import tempfile
from datetime import date
from pathlib import Path

from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import Client, TestCase
from django.urls import reverse

from core.models import Role, UserProfile
from diagnosis.models import (
    DiagnosisPathchartSnapshot,
    OncologyDiagnosisDetails,
    PatientDiagnosis,
)
from diagnosis.services import apply_pathchart_validation_to_details
from patients.models import Patient
from terminology.models import (
    BasisOfDiagnosis,
    ClinicalStatus,
    DiagnosticCertainty,
    HistologyTerm,
    HistopathologyAvailability,
    ICD11Entity,
    ICDOTopography,
    TerminologyRelease,
)
from terminology.services.importers import import_histology_workbook, import_icd11_workbook
from terminology.services.pathchart_importer import import_cancer_pathchart_file
from terminology.services.reference_seeder import ensure_reference_lookups
from terminology.services.topography_importer import import_icdo_topography_file
from terminology.tests import ICD11_HEADERS, _write_minimal_xlsx


class DiagnosisPathchartWorkflowTests(TestCase):
    def setUp(self):
        ensure_reference_lookups()
        self.tmpdir = tempfile.TemporaryDirectory()
        tmp = Path(self.tmpdir.name)

        icd_rows = [
            ICD11_HEADERS,
            ['http://id.who.int/ent/2C61.0', 'http://id.who.int/mms/2C61.0', '2C61.0', '', '- Breast ductal carcinoma', 'category', '1', 'False', '02', '', 'True', 'True', ''],
            ['http://id.who.int/ent/2B60.0', 'http://id.who.int/mms/2B60.0', '2B60.0', '', '- Malignant neoplasm of lip', 'category', '1', 'False', '02', '', 'True', 'True', ''],
        ]
        _write_minimal_xlsx(tmp / 'icd.xlsx', 'SimpleTabulation-ICD-11-MMS-en', icd_rows)
        import_icd11_workbook(tmp / 'icd.xlsx')

        hist_rows = [
            ['Value', 'strHistologyBehaviour', 'Preferred', 'label'],
            ['8500', '3', True, 'Invasive carcinoma of no special type'],
            ['8070', '3', True, 'Squamous cell carcinoma, NOS'],
            ['8015', '3', True, 'Glassy cell carcinoma'],
        ]
        _write_minimal_xlsx(tmp / 'hist.xlsx', 'Histology3', hist_rows)
        import_histology_workbook(tmp / 'hist.xlsx')

        topo_path = tmp / 'topo.csv'
        with open(topo_path, 'w', newline='', encoding='utf-8') as f:
            csv.writer(f).writerows([
                ['code', 'parent_code', 'preferred_term', 'printed_page'],
                ['C00.1', 'C00', 'External lower lip', '42'],
                ['C50.4', 'C50', 'Upper-outer quadrant of breast', '60'],
            ])
        import_icdo_topography_file(topo_path, release_version='ICD-O-3 Rev.1 (2013)')

        cpc_path = tmp / 'cpc.csv'
        with open(cpc_path, 'w', newline='', encoding='utf-8') as f:
            csv.writer(f).writerows([
                ['Key', 'FullKey', 'Site', 'Hist', 'Beh', 'CPC2024C', 'CPC2025C', 'CPC2026B', 'CPC2027'],
                ['50485003', 'C50485003', 'C504', '8500', '3', '1', '1', '1', '1'],
                ['50480703', 'C50480703', 'C504', '8070', '3', '2', '2', '2', '2'],
                ['180153', 'C00180153', 'C001', '8015', '3', '1', '1', '3', '3'],
            ])
        import_cancer_pathchart_file(cpc_path)

        role_clin = Role.objects.create(
            role_id=2, role_name='Clinician', cap_view_patients=True,
            cap_enter_clinical=True, cap_manage_terminology=False, cap_export_data=True,
            cap_override_pathchart=True, cap_review_coding_discrepancies=True,
        )
        role_junior = Role.objects.create(
            role_id=4, role_name='Junior Entry', cap_view_patients=True,
            cap_enter_clinical=True, cap_manage_terminology=False, cap_export_data=True,
            cap_override_pathchart=False, cap_review_coding_discrepancies=False,
        )
        self.clinician = User.objects.create_user('clin_pc', password='pw')
        UserProfile.objects.create(user=self.clinician, role=role_clin)
        self.junior = User.objects.create_user('junior_pc', password='pw')
        UserProfile.objects.create(user=self.junior, role=role_junior)

        self.patient = Patient.objects.create(mr_no='MRPC1', pt_name='Jane Doe', sex='Female')
        self.icd_breast = ICD11Entity.objects.get(code='2C61.0')
        self.icd_lip = ICD11Entity.objects.get(code='2B60.0')
        self.topo_breast = ICDOTopography.objects.get(code='C50.4')
        self.topo_lip = ICDOTopography.objects.get(code='C00.1')
        self.h_8500 = HistologyTerm.objects.get(histology_code__combined_code='8500/3')
        self.h_8070 = HistologyTerm.objects.get(histology_code__combined_code='8070/3')
        self.h_8015 = HistologyTerm.objects.get(histology_code__combined_code='8015/3')
        self.cert = DiagnosticCertainty.objects.get(code='confirmed')
        self.status = ClinicalStatus.objects.get(code='active')
        self.avail = HistopathologyAvailability.objects.get(code='available')
        self.basis = BasisOfDiagnosis.objects.filter(is_active=True, requires_pathology_evidence=True).first()

        self.client = Client()
        self.client.force_login(self.clinician)

    def tearDown(self):
        self.tmpdir.cleanup()

    def _base_post(self, **overrides):
        data = {
            'diagnosis_category': PatientDiagnosis.CATEGORY_SOLID,
            'entry_workflow': 'diagnosis_first',
            'icd11_entity_id': self.icd_breast.id,
            'icdo_topography_id': self.topo_breast.id,
            'laterality': 'left',
            'histopathology_availability': self.avail.id,
            'histology_term_id': self.h_8500.id,
            'date_of_diagnosis': '2025-05-10',
            'date_precision': 'exact',
            'diagnostic_certainty': self.cert.id,
            'clinical_status': self.status.id,
            'bases_of_diagnosis': [self.basis.id],
            'preview_confirmed': 'on',
        }
        data.update(overrides)
        return data

    def test_valid_diagnosis_entry_and_snapshot(self):
        url = reverse('diagnosis_create', args=[self.patient.mr_no])
        resp = self.client.post(url, self._base_post())
        self.assertEqual(resp.status_code, 302)
        dx = PatientDiagnosis.objects.get(patient=self.patient)
        det = dx.oncology_details
        self.assertEqual(det.pathchart_interpreted_status, 'valid')
        self.assertEqual(det.pathchart_raw_status, '1')
        self.assertEqual(det.pathchart_release.release_version, 'CPC2025C')
        self.assertEqual(det.registry_discrepancy_status, 'concordant')
        self.assertFalse(det.pathchart_is_overridden)
        self.assertEqual(dx.pathchart_snapshots.count(), 1)

    def test_unlikely_and_impossible_require_override_and_permissions(self):
        url = reverse('diagnosis_create', args=[self.patient.mr_no])

        # Unlikely without override blocked cleanly
        r_block = self.client.post(url, self._base_post(histology_term_id=self.h_8070.id))
        self.assertEqual(r_block.status_code, 200)
        self.assertEqual(PatientDiagnosis.objects.count(), 0)

        # Junior role without cap_override_pathchart blocked even if supplying override fields
        self.client.force_login(self.junior)
        r_unauth = self.client.post(
            url,
            self._base_post(
                histology_term_id=self.h_8070.id,
                pathchart_override_confirmed='on',
                pathchart_override_reason='pathology_confirmed',
                pathchart_override_justification='Confirming rare squamous differentiation on IHC.',
            ),
        )
        self.assertEqual(r_unauth.status_code, 200)
        self.assertEqual(PatientDiagnosis.objects.count(), 0)

        # Authorized clinician can document impossible override -> saved but flagged as impossible_flagged
        self.client.force_login(self.clinician)
        r_imp = self.client.post(
            url,
            self._base_post(
                icd11_entity_id=self.icd_lip.id,
                icdo_topography_id=self.topo_lip.id,
                histology_term_id=self.h_8015.id,
                date_of_diagnosis='2026-03-15',
                pathchart_override_confirmed='on',
                pathchart_override_reason='mdt_consensus',
                pathchart_override_justification='MDT pathology review verified glassy cell carcinoma (patient ID note hidden in PHI tests).',
            ),
        )
        self.assertEqual(r_imp.status_code, 302)
        dx = PatientDiagnosis.objects.get(patient=self.patient)
        det = dx.oncology_details
        self.assertEqual(det.pathchart_interpreted_status, 'impossible')
        self.assertTrue(det.pathchart_is_overridden)
        self.assertEqual(det.pathchart_review_status, 'pending_review')
        # Registry discrepancy stays strictly flagged — NEVER concordant!
        self.assertEqual(det.registry_discrepancy_status, 'impossible_exceptionally_documented')

        # Coding review workflow updates status and records new snapshot
        rev_url = reverse('diagnosis_coding_review_action', args=[dx.diagnosis_id])
        r_rev = self.client.post(rev_url, {
            'review_status': 'verified_override',
            'review_notes': 'Confirmed exceptional clinicopathological documentation.',
        })
        self.assertEqual(r_rev.status_code, 302)
        det.refresh_from_db()
        self.assertEqual(det.pathchart_review_status, 'verified_override')
        self.assertEqual(dx.pathchart_snapshots.count(), 2)

        # Unrelated clinical edit (e.g. changing clinical_remarks) MUST NOT revalidate or reset completed review!
        r_unrel = self.client.post(
            reverse('diagnosis_edit', args=[dx.diagnosis_id]),
            self._base_post(
                icd11_entity_id=self.icd_lip.id,
                icdo_topography_id=self.topo_lip.id,
                histology_term_id=self.h_8015.id,
                date_of_diagnosis='2026-03-15',
                clinical_remarks='Updated clinic follow-up note.',
                pathchart_override_confirmed='on',
                pathchart_override_reason='mdt_consensus',
                pathchart_override_justification='MDT pathology review verified glassy cell carcinoma (patient ID note hidden in PHI tests).',
            ),
        )
        self.assertEqual(r_unrel.status_code, 302)
        det.refresh_from_db()
        self.assertEqual(det.pathchart_review_status, 'verified_override')
        self.assertEqual(det.pathchart_review_notes, 'Confirmed exceptional clinicopathological documentation.')
        self.assertEqual(dx.pathchart_snapshots.count(), 2)  # No spurious revalidation snapshot!

    def test_historical_year_change_invalidates_stale_override_and_exports_redact_phi(self):
        # First save 2024 Valid for C00.1 + 8015/3
        url = reverse('diagnosis_create', args=[self.patient.mr_no])
        self.client.post(
            url,
            self._base_post(
                icd11_entity_id=self.icd_lip.id,
                icdo_topography_id=self.topo_lip.id,
                histology_term_id=self.h_8015.id,
                date_of_diagnosis='2024-06-01',
            ),
        )
        dx = PatientDiagnosis.objects.get(patient=self.patient)
        self.assertEqual(dx.oncology_details.pathchart_interpreted_status, 'valid')
        self.assertEqual(dx.oncology_details.pathchart_release.release_version, 'CPC2024C')

        # Edit date_of_diagnosis to 2026 without override -> must block & require explicit override
        edit_url = reverse('diagnosis_edit', args=[dx.diagnosis_id])
        r_ed_block = self.client.post(
            edit_url,
            self._base_post(
                icd11_entity_id=self.icd_lip.id,
                icdo_topography_id=self.topo_lip.id,
                histology_term_id=self.h_8015.id,
                date_of_diagnosis='2026-06-01',
            ),
        )
        self.assertEqual(r_ed_block.status_code, 200)

        # Save with explicit override -> retains 2024 snapshot AND creates 2026 Impossible snapshot
        r_ed_ok = self.client.post(
            edit_url,
            self._base_post(
                icd11_entity_id=self.icd_lip.id,
                icdo_topography_id=self.topo_lip.id,
                histology_term_id=self.h_8015.id,
                date_of_diagnosis='2026-06-01',
                pathchart_override_confirmed='on',
                pathchart_override_reason='pathology_confirmed',
                pathchart_override_justification='Dr. Sharma reviewed slide showing glassy cell neoplasm.',
            ),
        )
        self.assertEqual(r_ed_ok.status_code, 302)
        self.assertEqual(dx.pathchart_snapshots.count(), 2)

        # Verify de-identified JSON export redacts free-text override justification while preserving registry flag
        r_exp = self.client.get(reverse('diagnosis_research_export'), {'mode': 'deidentified', 'format': 'json'})
        self.assertEqual(r_exp.status_code, 200)
        row = json.loads(r_exp.content)['results'][0]
        self.assertEqual(row['pathchart_interpreted_status'], 'impossible')
        self.assertEqual(row['registry_discrepancy_status'], 'impossible_exceptionally_documented')
        self.assertEqual(row['pathchart_classification_edition'], 'ICD-O-3')
        self.assertTrue(row['pathchart_override_flag'])
        self.assertEqual(row['pathchart_override_justification'], '[REDACTED IN DE-IDENTIFIED EXPORT]')

    def test_release_and_interpretation_change_invalidate_overrides_and_preserve_snapshots(self):
        # Enter overridden Unlikely 2025 diagnosis under CPC2025C
        url = reverse('diagnosis_create', args=[self.patient.mr_no])
        self.client.post(
            url,
            self._base_post(
                histology_term_id=self.h_8070.id,
                date_of_diagnosis='2025-05-10',
                pathchart_override_confirmed='on',
                pathchart_override_reason='pathology_confirmed',
                pathchart_override_justification='IHC p40/p63 strongly positive.',
            ),
        )
        dx = PatientDiagnosis.objects.get(patient=self.patient)
        det = dx.oncology_details
        self.assertTrue(det.pathchart_is_overridden)
        self.assertEqual(det.registry_discrepancy_status, 'unlikely_overridden')

        # Complete review
        self.client.post(reverse('diagnosis_coding_review_action', args=[dx.diagnosis_id]), {
            'review_status': 'verified_override',
            'review_notes': 'Verified rare squamous carcinoma of breast.',
        })
        det.refresh_from_db()
        self.assertEqual(det.pathchart_review_status, 'verified_override')

        # 11. Explicit revalidation against a DIFFERENT release (CPC2025D) invalidates stale override & review!
        rel_d = TerminologyRelease.objects.create(
            classification_system='PathCHART',
            edition='SMVL',
            revision='D',
            release_version='CPC2025D',
            applicable_year=2025,
            target_icdo_edition='3',
            status_interpretation_version='CPC-SMVL-v1.1-SEER-Sept2026',
            validation_status='validated',
            clinical_interpretation_verified=True,
            is_active=True,
            is_default=False,
        )
        apply_pathchart_validation_to_details(
            dx,
            details=det,
            user=self.clinician,
            trigger='retrospective_batch',
            preferred_release_id=rel_d.id,
        )
        det.refresh_from_db()
        self.assertFalse(det.pathchart_is_overridden)
        self.assertEqual(det.pathchart_review_status, 'pending_review')
        self.assertEqual(det.registry_discrepancy_status, 'unlikely_awaiting_review')

        # 12. Status interpretation version change also invalidates stale override cleanly
        rel_d.status_interpretation_version = 'CPC-SMVL-v2.0-Revised'
        rel_d.save(update_fields=['status_interpretation_version'])
        apply_pathchart_validation_to_details(
            dx,
            details=det,
            user=self.clinician,
            trigger='override_action',
            explicit_override=True,
            override_reason='pathology_confirmed',
            override_justification='Re-confirmed after CPC2025D release.',
            preferred_release_id=rel_d.id,
        )
        det.refresh_from_db()
        self.assertTrue(det.pathchart_is_overridden)
        rel_d.status_interpretation_version = 'CPC-SMVL-v3.0-NewInterp'
        rel_d.save(update_fields=['status_interpretation_version'])
        apply_pathchart_validation_to_details(
            dx,
            details=det,
            user=self.clinician,
            trigger='retrospective_batch',
            preferred_release_id=rel_d.id,
        )
        det.refresh_from_db()
        self.assertFalse(det.pathchart_is_overridden)
        # Historical snapshots preserved across all transitions!
        self.assertGreaterEqual(dx.pathchart_snapshots.count(), 4)

    def test_retrospective_command_preserves_original_dates(self):
        # Create valid diagnosis, clear its PathCHART fields, then re-evaluate via CLI command
        self.client.post(reverse('diagnosis_create', args=[self.patient.mr_no]), self._base_post())
        dx = PatientDiagnosis.objects.get(patient=self.patient)
        det = dx.oncology_details
        OncologyDiagnosisDetails.objects.filter(pk=det.pk).update(
            pathchart_release=None,
            pathchart_interpreted_status='not_evaluated',
            pathchart_raw_status='',
        )
        call_command('validate_existing_diagnoses', '--dry-run')
        det.refresh_from_db()
        self.assertEqual(det.pathchart_interpreted_status, 'not_evaluated')

        call_command('validate_existing_diagnoses', f'--diagnosis-id={dx.diagnosis_id}')
        dx.refresh_from_db()
        det.refresh_from_db()
        self.assertEqual(dx.date_of_diagnosis, date(2025, 5, 10))
        self.assertEqual(det.pathchart_interpreted_status, 'valid')
        self.assertEqual(det.pathchart_release.release_version, 'CPC2025C')
