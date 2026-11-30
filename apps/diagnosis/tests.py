from datetime import date
from pathlib import Path
import tempfile

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.test import Client, TestCase
from django.urls import reverse

from core.models import Role, UserProfile
from diagnosis.models import (
    DiagnosisAuditHistory,
    DiagnosisRelationship,
    DiagnosisStatusHistory,
    OncologyDiagnosisDetails,
    PatientDiagnosis,
    TreatmentModuleLink,
)
from patients.models import Patient
from terminology.models import (
    AnatomicalSite,
    AnatomicalSubsite,
    BasisOfDiagnosis,
    ClinicalStatus,
    DiagnosticCertainty,
    HistologicalGrade,
    HistologyTerm,
    HistopathologyAvailability,
    ICD11Entity,
)
from terminology.services.importers import import_histology_workbook, import_icd11_workbook
from terminology.services.reference_seeder import ensure_reference_lookups
from terminology.tests import ICD11_HEADERS, _write_minimal_xlsx


class DiagnosisWorkflowAndSecurityTests(TestCase):
    def setUp(self):
        ensure_reference_lookups()
        self.tmpdir = tempfile.TemporaryDirectory()
        tmp = Path(self.tmpdir.name)

        icd_rows = [
            ICD11_HEADERS,
            ['http://id.who.int/ent/ch2', 'http://id.who.int/mms/ch2', '', '', 'Neoplasms', 'chapter', '1', 'False', '02', '', 'False', '', ''],
            ['http://id.who.int/ent/2C61.0', 'http://id.who.int/mms/2C61.0', '2C61.0', '', '- Invasive ductal carcinoma of breast', 'category', '1', 'False', '02', '', 'True', 'True', ''],
            ['http://id.who.int/ent/2C25.0', 'http://id.who.int/mms/2C25.0', '2C25.0', '', '- Adenocarcinoma of bronchus or lung', 'category', '1', 'False', '02', '', 'True', 'True', ''],
            ['http://id.who.int/ent/2A00.0Z', 'http://id.who.int/mms/2A00.0Z', '2A00.0Z', '', '- Gliomas of brain, unspecified', 'category', '1', 'True', '02', '', 'True', 'True', ''],
            ['http://id.who.int/ent/2D50', 'http://id.who.int/mms/2D50', '2D50', '', '- Malignant neoplasm metastasis in brain', 'category', '1', 'False', '02', '', 'True', 'True', ''],
            ['http://id.who.int/ent/5A11', 'http://id.who.int/mms/5A11', '5A11', '', '- Type 2 diabetes mellitus', 'category', '1', 'False', '05', '', 'True', 'True', ''],
            ['http://id.who.int/ent/8B92.0', 'http://id.who.int/mms/8B92.0', '8B92.0', '', '- Post radiation lumbosacral plexopathy', 'category', '1', 'False', '08', '', 'True', 'True', ''],
            ['http://id.who.int/ent/chX', 'http://id.who.int/mms/chX', '', '', 'Extension Codes', 'chapter', '1', 'False', 'X', '', 'False', '', ''],
            ['http://id.who.int/ent/XS5W', 'http://id.who.int/mms/XS5W', 'XS5W', '', '- Mild', 'category', '1', 'False', 'X', '', 'True', 'False', ''],
        ]
        hist_rows = [
            ['Value', 'strHistologyBehaviour', 'Preferred', 'label'],
            ['8500', '3', True, 'Invasive carcinoma of no special type'],
            ['8520', '3', True, 'Lobular carcinoma, NOS'],
            ['8140', '3', True, 'Adenocarcinoma, NOS'],
            ['8000', '0', True, 'Neoplasm, benign'],
        ]
        icd_path = tmp / 'icd.xlsx'
        hist_path = tmp / 'hist.xlsx'
        _write_minimal_xlsx(icd_path, 'SimpleTabulation-ICD-11-MMS-en', icd_rows)
        _write_minimal_xlsx(hist_path, 'Histology3', hist_rows)
        import_icd11_workbook(icd_path)
        import_histology_workbook(hist_path)

        role_clin = Role.objects.create(
            role_id=2, role_name='Clinician', cap_view_patients=True,
            cap_enter_clinical=True, cap_manage_terminology=False, cap_export_data=True,
        )
        role_view = Role.objects.create(
            role_id=3, role_name='Viewer', cap_view_patients=True,
            cap_enter_clinical=False, cap_manage_terminology=False, cap_export_data=False,
        )
        self.clinician = User.objects.create_user('clin1', password='pw')
        UserProfile.objects.create(user=self.clinician, role=role_clin)
        self.viewer = User.objects.create_user('view1', password='pw')
        UserProfile.objects.create(user=self.viewer, role=role_view)

        self.patient_a = Patient.objects.create(mr_no='MRA1', pt_name='Patient Alpha', sex='Female')
        self.patient_b = Patient.objects.create(mr_no='MRB1', pt_name='Patient Beta', sex='Male')

        self.client = Client()
        self.client.force_login(self.clinician)

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_multiple_primary_malignancies_provisional_cns_and_non_oncology(self):
        breast_site = AnatomicalSite.objects.get(site_name='Breast')
        uoq = AnatomicalSubsite.objects.get(anatomical_site=breast_site, subsite_name='Upper outer quadrant')
        lung_site = AnatomicalSite.objects.get(site_name='Lung')
        brain_site = AnatomicalSite.objects.get(site_name='Brain')
        brainstem = AnatomicalSubsite.objects.get(anatomical_site=brain_site, subsite_name='Brainstem')

        confirmed = DiagnosticCertainty.objects.get(code='confirmed')
        provisional = DiagnosticCertainty.objects.get(code='provisional')
        active = ClinicalStatus.objects.get(code='active')
        avail = HistopathologyAvailability.objects.get(code='available')
        not_perf = HistopathologyAvailability.objects.get(code='not_performed')
        pending = HistopathologyAvailability.objects.get(code='pending')
        basis_hist = BasisOfDiagnosis.objects.get(code='histopathological')
        basis_rad = BasisOfDiagnosis.objects.get(code='radiological')
        basis_clin = BasisOfDiagnosis.objects.get(code='clinical')

        icd_breast = ICD11Entity.objects.get(code='2C61.0')
        icd_lung = ICD11Entity.objects.get(code='2C25.0')
        icd_glioma = ICD11Entity.objects.get(code='2A00.0Z')
        icd_dm = ICD11Entity.objects.get(code='5A11')
        hist_nst = HistologyTerm.objects.get(histology_code__combined_code='8500/3')
        hist_adeno = HistologyTerm.objects.get(histology_code__combined_code='8140/3')

        # 1. Left breast invasive carcinoma NST via HTTP POST
        resp = self.client.post(
            reverse('diagnosis_create', args=[self.patient_a.mr_no]),
            {
                'diagnosis_category': 'solid_tumour',
                'entry_workflow': 'diagnosis_first',
                'icd11_entity_id': icd_breast.id,
                'primary_site': breast_site.id,
                'anatomical_subsite': uoq.id,
                'laterality': 'left',
                'histopathology_availability': avail.id,
                'histology_term_id': hist_nst.id,
                'histological_grade': HistologicalGrade.objects.get(code='g2').id,
                'date_of_diagnosis': '2026-10-01',
                'date_precision': 'exact',
                'diagnostic_certainty': confirmed.id,
                'clinical_status': active.id,
                'bases_of_diagnosis': [basis_hist.id],
                'save_diagnosis': '1',
            },
        )
        self.assertEqual(resp.status_code, 302)
        dx_breast = PatientDiagnosis.objects.get(patient=self.patient_a, selected_icd11_code='2C61.0')
        self.assertEqual(dx_breast.oncology_details.selected_combined_code, '8500/3')
        self.assertEqual(dx_breast.oncology_details.selected_morphology_code, '8500')
        self.assertEqual(dx_breast.oncology_details.selected_behaviour_code, '3')

        # 2. Second independent primary malignancy (Right lung adenocarcinoma)
        resp2 = self.client.post(
            reverse('diagnosis_create', args=[self.patient_a.mr_no]),
            {
                'diagnosis_category': 'solid_tumour',
                'entry_workflow': 'site_first',
                'icd11_entity_id': icd_lung.id,
                'primary_site': lung_site.id,
                'laterality': 'right',
                'histopathology_availability': avail.id,
                'histology_term_id': hist_adeno.id,
                'date_of_diagnosis': '2026-10-15',
                'date_precision': 'exact',
                'diagnostic_certainty': confirmed.id,
                'clinical_status': active.id,
                'bases_of_diagnosis': [basis_hist.id],
                'save_diagnosis': '1',
            },
        )
        self.assertEqual(resp2.status_code, 302)

        # 3. Clinically confirmed brainstem glioma WITHOUT biopsy (no histology code invented)
        resp3 = self.client.post(
            reverse('diagnosis_create', args=[self.patient_a.mr_no]),
            {
                'diagnosis_category': 'cns_tumour',
                'entry_workflow': 'diagnosis_first',
                'icd11_entity_id': icd_glioma.id,
                'primary_site': brain_site.id,
                'anatomical_subsite': brainstem.id,
                'laterality': 'midline',
                'histopathology_availability': not_perf.id,
                'date_of_diagnosis': '2026-11-01',
                'date_precision': 'exact',
                'diagnostic_certainty': confirmed.id,
                'clinical_status': active.id,
                'bases_of_diagnosis': [basis_clin.id, basis_rad.id],
                'save_diagnosis': '1',
            },
        )
        self.assertEqual(resp3.status_code, 302)
        dx_cns = PatientDiagnosis.objects.get(patient=self.patient_a, selected_icd11_code='2A00.0Z')
        self.assertIsNone(dx_cns.oncology_details.histology_term)
        self.assertEqual(dx_cns.oncology_details.selected_combined_code, '')

        # 4. Non-oncology diagnosis (Type 2 Diabetes Mellitus) without OncologyDiagnosisDetails
        resp4 = self.client.post(
            reverse('diagnosis_create', args=[self.patient_a.mr_no]),
            {
                'diagnosis_category': 'other_medical',
                'icd11_entity_id': icd_dm.id,
                'date_of_diagnosis': '2020-01-01',
                'date_precision': 'year_only',
                'diagnostic_certainty': confirmed.id,
                'clinical_status': active.id,
                'bases_of_diagnosis': [basis_clin.id],
                'save_diagnosis': '1',
            },
        )
        self.assertEqual(resp4.status_code, 302)
        dx_dm = PatientDiagnosis.objects.get(patient=self.patient_a, selected_icd11_code='5A11')
        self.assertFalse(hasattr(dx_dm, 'oncology_details'))

        # 5. Provisional diagnosis awaiting histopathology
        dx_prov = PatientDiagnosis.objects.create(
            patient=self.patient_a,
            diagnosis_category=PatientDiagnosis.CATEGORY_SOLID,
            icd11_entity=icd_breast,
            date_of_diagnosis=date(2026, 11, 20),
            diagnostic_certainty=provisional,
            clinical_status=active,
        )
        OncologyDiagnosisDetails.objects.create(
            diagnosis=dx_prov,
            primary_site=breast_site,
            laterality='right',
            histopathology_availability=pending,
        )
        self.assertEqual(dx_prov.oncology_details.selected_combined_code, '')

    def test_extension_code_rejected_and_subsite_mismatch_rejected(self):
        ext = ICD11Entity.objects.get(code='XS5W')
        breast = AnatomicalSite.objects.get(site_name='Breast')
        lung_sub = AnatomicalSubsite.objects.filter(anatomical_site__site_name='Lung').first()

        resp = self.client.post(
            reverse('diagnosis_create', args=[self.patient_a.mr_no]),
            {
                'diagnosis_category': 'solid_tumour',
                'icd11_entity_id': ext.id,
                'primary_site': breast.id,
                'anatomical_subsite': lung_sub.id,
                'date_of_diagnosis': '2026-11-01',
                'date_precision': 'exact',
                'diagnostic_certainty': DiagnosticCertainty.objects.get(code='provisional').id,
                'clinical_status': ClinicalStatus.objects.get(code='active').id,
            },
        )
        self.assertEqual(resp.status_code, 200)  # Form re-rendered with validation errors
        self.assertEqual(PatientDiagnosis.objects.filter(patient=self.patient_a).count(), 0)

    def test_relationships_cycle_cross_patient_self_and_metastasis_exclusion(self):
        confirmed = DiagnosticCertainty.objects.get(code='confirmed')
        active = ClinicalStatus.objects.get(code='active')
        icd_breast = ICD11Entity.objects.get(code='2C61.0')
        icd_met = ICD11Entity.objects.get(code='2D50')
        icd_comp = ICD11Entity.objects.get(code='8B92.0')

        dx_primary = PatientDiagnosis.objects.create(
            patient=self.patient_a, diagnosis_category='solid_tumour',
            icd11_entity=icd_breast, date_of_diagnosis=date(2026, 1, 10),
            diagnostic_certainty=confirmed, clinical_status=active,
        )
        dx_met = PatientDiagnosis.objects.create(
            patient=self.patient_a, diagnosis_category='solid_tumour',
            icd11_entity=icd_met, date_of_diagnosis=date(2026, 6, 10),
            diagnostic_certainty=confirmed, clinical_status=active,
        )
        dx_other_pt = PatientDiagnosis.objects.create(
            patient=self.patient_b, diagnosis_category='solid_tumour',
            icd11_entity=icd_breast, date_of_diagnosis=date(2026, 2, 1),
            diagnostic_certainty=confirmed, clinical_status=active,
        )

        # Valid metastasis link
        DiagnosisRelationship.objects.create(
            source_diagnosis=dx_met,
            target_diagnosis=dx_primary,
            relationship_type=DiagnosisRelationship.REL_METASTASIS,
        )
        self.assertTrue(dx_primary.is_independent_primary_malignancy)
        self.assertFalse(dx_met.is_independent_primary_malignancy)

        # Self-reference blocked
        with self.assertRaises(ValidationError):
            DiagnosisRelationship.objects.create(
                source_diagnosis=dx_primary, target_diagnosis=dx_primary, relationship_type='other'
            )

        # Cross-patient blocked
        with self.assertRaises(ValidationError):
            DiagnosisRelationship.objects.create(
                source_diagnosis=dx_primary, target_diagnosis=dx_other_pt, relationship_type='other'
            )

        # Circular relationship blocked (dx_primary -> dx_met creates cycle with dx_met -> dx_primary)
        with self.assertRaises(ValidationError):
            DiagnosisRelationship.objects.create(
                source_diagnosis=dx_primary, target_diagnosis=dx_met, relationship_type='complication_of'
            )

        # Treatment-related complication
        dx_comp = PatientDiagnosis.objects.create(
            patient=self.patient_a, diagnosis_category='other_medical',
            icd11_entity=icd_comp, date_of_diagnosis=date(2026, 9, 1),
            diagnostic_certainty=confirmed, clinical_status=active,
        )
        DiagnosisRelationship.objects.create(
            source_diagnosis=dx_comp, target_diagnosis=dx_primary,
            relationship_type=DiagnosisRelationship.REL_TX_COMPLICATION,
        )
        # Treatment module linkage
        TreatmentModuleLink.objects.create(
            diagnosis=dx_primary, module_type='ebrt_course', external_record_id='EBRT-101', designation='primary'
        )

    def test_audit_history_and_status_transition_preserve_original_date(self):
        confirmed = DiagnosticCertainty.objects.get(code='confirmed')
        active = ClinicalStatus.objects.get(code='active')
        remission = ClinicalStatus.objects.get(code='remission')
        avail = HistopathologyAvailability.objects.get(code='available')
        hist1 = HistologyTerm.objects.get(histology_code__combined_code='8500/3')
        hist2 = HistologyTerm.objects.get(histology_code__combined_code='8520/3')
        icd_breast = ICD11Entity.objects.get(code='2C61.0')
        breast = AnatomicalSite.objects.get(site_name='Breast')

        dx = PatientDiagnosis.objects.create(
            patient=self.patient_a, diagnosis_category='solid_tumour',
            icd11_entity=icd_breast, date_of_diagnosis=date(2026, 3, 15),
            diagnostic_certainty=confirmed, clinical_status=active,
        )
        OncologyDiagnosisDetails.objects.create(
            diagnosis=dx, primary_site=breast, laterality='left',
            histopathology_availability=avail, histology_term=hist1,
        )

        # Revise histology via edit endpoint (expert pathology review)
        resp = self.client.post(
            reverse('diagnosis_edit', args=[dx.diagnosis_id]),
            {
                'diagnosis_category': 'solid_tumour',
                'entry_workflow': 'diagnosis_first',
                'icd11_entity_id': icd_breast.id,
                'primary_site': breast.id,
                'laterality': 'left',
                'histopathology_availability': avail.id,
                'histology_term_id': hist2.id,
                'date_of_diagnosis': '2026-03-15',
                'date_precision': 'exact',
                'diagnostic_certainty': confirmed.id,
                'clinical_status': active.id,
                'modification_reason': 'Expert pathology slide review revised NST to Lobular',
                'save_diagnosis': '1',
            },
        )
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(
            DiagnosisAuditHistory.objects.filter(diagnosis=dx, modified_field='histopathology').exists()
        )

        # Update status to Remission -> original date_of_diagnosis preserved!
        self.client.post(
            reverse('diagnosis_status_update', args=[dx.diagnosis_id]),
            {
                'clinical_status': remission.id,
                'effective_date': '2026-11-25',
                'reason': 'Complete clinical & radiological response',
            },
        )
        dx.refresh_from_db()
        self.assertEqual(dx.clinical_status, remission)
        self.assertEqual(dx.date_of_diagnosis, date(2026, 3, 15))
        self.assertEqual(DiagnosisStatusHistory.objects.filter(diagnosis=dx).count(), 1)

    def test_permissions_and_research_export(self):
        # Clinician cannot access terminology admin
        self.assertEqual(self.client.get(reverse('terminology_admin_dashboard')).status_code, 403)
        # Clinician CAN export research CSV
        resp_csv = self.client.get(reverse('diagnosis_research_export'), {'format': 'csv'})
        self.assertEqual(resp_csv.status_code, 200)
        self.assertIn('diagnosis_identifier', resp_csv.content.decode())

        # Viewer can view patient, cannot create diagnosis, cannot export research
        self.client.force_login(self.viewer)
        self.assertEqual(self.client.get(reverse('patient_detail', args=[self.patient_a.mr_no])).status_code, 200)
        self.assertEqual(self.client.get(reverse('diagnosis_choose_category', args=[self.patient_a.mr_no])).status_code, 403)
        self.assertEqual(self.client.get(reverse('diagnosis_research_export')).status_code, 403)
