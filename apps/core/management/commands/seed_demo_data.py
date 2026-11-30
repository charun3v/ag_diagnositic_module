from datetime import date
from django.core.management.base import BaseCommand
from django.contrib.auth.models import User

from core.models import Role, UserProfile, Department, Consultant
from diagnosis.models import PatientDiagnosis, OncologyDiagnosisDetails, DiagnosisRelationship, DiagnosisStatusHistory
from diagnosis.services import record_audit_diff, snapshot_diagnosis_state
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
from terminology.services.reference_seeder import ensure_reference_lookups, seed_validated_clinical_aliases


class Command(BaseCommand):
    help = 'Seed demo roles, users, departments, consultants, and sample oncology patients for UAT.'

    def handle(self, *args, **options):
        ensure_reference_lookups()
        seed_validated_clinical_aliases()

        role_admin, _ = Role.objects.update_or_create(
            role_id=1,
            defaults={
                'role_name': 'Terminology Administrator',
                'role_description': 'Full clinical, terminology import, and research export access',
                'cap_login': True,
                'cap_view_patients': True,
                'cap_register_patient': True,
                'cap_edit_demographics': True,
                'cap_enter_clinical': True,
                'cap_manage_terminology': True,
                'cap_approve': True,
                'cap_manage_users': True,
                'cap_manage_roles': True,
                'cap_view_reports': True,
                'cap_export_data': True,
            },
        )
        role_clinician, _ = Role.objects.update_or_create(
            role_id=2,
            defaults={
                'role_name': 'Oncology Clinician',
                'role_description': 'Create and update patient diagnoses without modifying official terminology',
                'cap_login': True,
                'cap_view_patients': True,
                'cap_register_patient': True,
                'cap_edit_demographics': True,
                'cap_enter_clinical': True,
                'cap_manage_terminology': False,
                'cap_approve': True,
                'cap_manage_users': False,
                'cap_manage_roles': False,
                'cap_view_reports': True,
                'cap_export_data': True,
            },
        )
        role_viewer, _ = Role.objects.update_or_create(
            role_id=3,
            defaults={
                'role_name': 'Read-Only Viewer',
                'role_description': 'View patient records only; cannot edit diagnoses or terminology',
                'cap_login': True,
                'cap_view_patients': True,
                'cap_register_patient': False,
                'cap_edit_demographics': False,
                'cap_enter_clinical': False,
                'cap_manage_terminology': False,
                'cap_approve': False,
                'cap_manage_users': False,
                'cap_manage_roles': False,
                'cap_view_reports': True,
                'cap_export_data': False,
            },
        )

        admin_user, created = User.objects.get_or_create(
            username='admin',
            defaults={'first_name': 'System', 'last_name': 'Administrator', 'is_staff': True, 'is_superuser': True},
        )
        if created:
            admin_user.set_password('admin123')
            admin_user.save()
        UserProfile.objects.update_or_create(user=admin_user, defaults={'role': role_admin, 'department': 'Medical Informatics'})

        clin_user, created = User.objects.get_or_create(
            username='clinician',
            defaults={'first_name': 'Dr. Ananya', 'last_name': 'Rao'},
        )
        if created:
            clin_user.set_password('clinician123')
            clin_user.save()
        UserProfile.objects.update_or_create(user=clin_user, defaults={'role': role_clinician, 'department': 'Radiation Oncology'})

        view_user, created = User.objects.get_or_create(
            username='viewer',
            defaults={'first_name': 'Registry', 'last_name': 'Observer'},
        )
        if created:
            view_user.set_password('viewer123')
            view_user.save()
        UserProfile.objects.update_or_create(user=view_user, defaults={'role': role_viewer, 'department': 'Cancer Registry'})

        for idx, dept_name in enumerate([
            'Radiation Oncology', 'Medical Oncology', 'Surgical Oncology',
            'Gynaecologic Oncology', 'Haematology', 'Neuro-Oncology',
        ], start=1):
            Department.objects.get_or_create(name=dept_name, defaults={'display_order': idx})

        rad_dept = Department.objects.filter(name='Radiation Oncology').first()
        cons, _ = Consultant.objects.get_or_create(
            consultant_name='Dr. Ananya Rao',
            defaults={'department': rad_dept},
        )

        sample_patients = [
            ('MR2026001', 'Lakshmi Devi', 'Female', date(1972, 5, 14)),
            ('MR2026002', 'Raghavendra Kulkarni', 'Male', date(1961, 11, 3)),
            ('MR2026003', 'Aarav Sharma', 'Male', date(2014, 8, 22)),
        ]
        for mr, name, sex, dob in sample_patients:
            Patient.objects.get_or_create(
                mr_no=mr,
                defaults={
                    'pt_name': name,
                    'sex': sex,
                    'date_of_birth': dob,
                    'primary_consultant': cons,
                    'entered_by': 'seed_demo_data',
                },
            )

        self._seed_sample_diagnoses(clin_user)

        self.stdout.write(self.style.SUCCESS(
            'Demo users (admin/admin123, clinician/clinician123, viewer/viewer123), sample patients, and demo diagnoses seeded.'
        ))

    def _seed_sample_diagnoses(self, clinician_user):
        confirmed = DiagnosticCertainty.objects.get(code='confirmed')
        active = ClinicalStatus.objects.get(code='active')
        remission = ClinicalStatus.objects.get(code='remission')
        avail = HistopathologyAvailability.objects.get(code='available')
        not_perf = HistopathologyAvailability.objects.get(code='not_performed')
        basis_hist = BasisOfDiagnosis.objects.get(code='histopathological')
        basis_clin = BasisOfDiagnosis.objects.get(code='clinical')
        basis_rad = BasisOfDiagnosis.objects.get(code='radiological')

        def icd(code):
            return ICD11Entity.objects.filter(code=code, is_selectable=True, is_active=True).first()

        def hist(comb):
            return HistologyTerm.objects.filter(histology_code__combined_code=comb, is_preferred=True, is_active=True).first()

        # Patient 1: Breast carcinoma + bone metastasis + T2DM
        pt1 = Patient.objects.filter(mr_no='MR2026001').first()
        if pt1 and not pt1.patient_diagnoses.exists() and icd('2C61.0') and hist('8500/3'):
            breast = AnatomicalSite.objects.get(site_name='Breast')
            uoq = AnatomicalSubsite.objects.get(anatomical_site=breast, subsite_name='Upper outer quadrant')
            dx1 = PatientDiagnosis.objects.create(
                patient=pt1,
                diagnosis_category=PatientDiagnosis.CATEGORY_SOLID,
                icd11_entity=icd('2C61.0'),
                date_of_diagnosis=date(2026, 4, 12),
                diagnostic_certainty=confirmed,
                clinical_status=active,
                diagnosing_department='Surgical Oncology',
                diagnosing_clinician='Dr. Ananya Rao',
                generated_preview='Invasive ductal carcinoma of breast (left Breast, upper outer quadrant) — Invasive carcinoma of no special type',
                preview_confirmed=True,
                created_by=clinician_user,
                created_by_name=clinician_user.username,
            )
            dx1.bases_of_diagnosis.set([basis_hist])
            OncologyDiagnosisDetails.objects.create(
                diagnosis=dx1,
                primary_site=breast,
                anatomical_subsite=uoq,
                laterality='left',
                histopathology_availability=avail,
                histology_term=hist('8500/3'),
                histological_grade=HistologicalGrade.objects.get(code='g2'),
                biopsy_date=date(2026, 4, 5),
                histopathology_report_ref='HPE-2026-1042',
            )
            dx1.refresh_from_db()
            record_audit_diff(dx1, {}, snapshot_diagnosis_state(dx1), user=clinician_user, reason='Demo seed')

            met_icd = ICD11Entity.objects.filter(is_selectable=True, clean_title__icontains='metastasis in bone').first() or icd('2D50')
            if met_icd:
                bone = AnatomicalSite.objects.get(site_name='Bone')
                dx_met = PatientDiagnosis.objects.create(
                    patient=pt1,
                    diagnosis_category=PatientDiagnosis.CATEGORY_SOLID,
                    icd11_entity=met_icd,
                    date_of_diagnosis=date(2026, 9, 18),
                    diagnostic_certainty=confirmed,
                    clinical_status=active,
                    diagnosing_department='Radiation Oncology',
                    diagnosing_clinician='Dr. Ananya Rao',
                    generated_preview=f"{met_icd.clean_title} (Bone — Vertebral column)",
                    preview_confirmed=True,
                    created_by=clinician_user,
                    created_by_name=clinician_user.username,
                )
                dx_met.bases_of_diagnosis.set([basis_rad])
                OncologyDiagnosisDetails.objects.create(
                    diagnosis=dx_met,
                    primary_site=bone,
                    anatomical_subsite=AnatomicalSubsite.objects.filter(anatomical_site=bone, subsite_name='Vertebral column').first(),
                    laterality='midline',
                    histopathology_availability=not_perf,
                )
                DiagnosisRelationship.objects.create(
                    source_diagnosis=dx_met,
                    target_diagnosis=dx1,
                    relationship_type=DiagnosisRelationship.REL_METASTASIS,
                    notes='Skeletal staging PET-CT confirmed',
                    created_by=clinician_user,
                )

            if icd('5A11'):
                dx_dm = PatientDiagnosis.objects.create(
                    patient=pt1,
                    diagnosis_category=PatientDiagnosis.CATEGORY_OTHER,
                    icd11_entity=icd('5A11'),
                    date_of_diagnosis=date(2019, 1, 1),
                    date_precision='year_only',
                    diagnostic_certainty=confirmed,
                    clinical_status=active,
                    clinical_remarks='On oral hypoglycaemic therapy',
                    created_by=clinician_user,
                    created_by_name=clinician_user.username,
                )
                dx_dm.bases_of_diagnosis.set([basis_clin])

        # Patient 2: Lung adenocarcinoma in remission + HTN
        pt2 = Patient.objects.filter(mr_no='MR2026002').first()
        if pt2 and not pt2.patient_diagnoses.exists() and icd('2C25.0') and hist('8140/3'):
            lung = AnatomicalSite.objects.get(site_name='Lung')
            dx2 = PatientDiagnosis.objects.create(
                patient=pt2,
                diagnosis_category=PatientDiagnosis.CATEGORY_SOLID,
                icd11_entity=icd('2C25.0'),
                date_of_diagnosis=date(2025, 11, 20),
                diagnostic_certainty=confirmed,
                clinical_status=remission,
                diagnosing_department='Medical Oncology',
                diagnosing_clinician='Dr. Ananya Rao',
                generated_preview='Adenocarcinoma of bronchus or lung (right Lung, upper lobe) — Adenocarcinoma, NOS',
                preview_confirmed=True,
                created_by=clinician_user,
                created_by_name=clinician_user.username,
            )
            dx2.bases_of_diagnosis.set([basis_hist])
            OncologyDiagnosisDetails.objects.create(
                diagnosis=dx2,
                primary_site=lung,
                anatomical_subsite=AnatomicalSubsite.objects.filter(anatomical_site=lung, subsite_name='Upper lobe').first(),
                laterality='right',
                histopathology_availability=avail,
                histology_term=hist('8140/3'),
            )
            DiagnosisStatusHistory.objects.create(
                diagnosis=dx2,
                previous_status=active,
                new_status=remission,
                effective_date=date(2026, 8, 10),
                changed_by=clinician_user,
                changed_by_name=clinician_user.username,
                reason='Complete radiological response post-chemoradiation',
            )
            if icd('BA00'):
                PatientDiagnosis.objects.create(
                    patient=pt2,
                    diagnosis_category=PatientDiagnosis.CATEGORY_OTHER,
                    icd11_entity=icd('BA00'),
                    date_of_diagnosis=date(2018, 6, 1),
                    date_precision='month_year',
                    diagnostic_certainty=confirmed,
                    clinical_status=active,
                    created_by=clinician_user,
                    created_by_name=clinician_user.username,
                )

        # Patient 3: Clinically & radiologically confirmed brainstem glioma without biopsy
        pt3 = Patient.objects.filter(mr_no='MR2026003').first()
        if pt3 and not pt3.patient_diagnoses.exists() and icd('2A00.0Z'):
            brain = AnatomicalSite.objects.get(site_name='Brain')
            dx3 = PatientDiagnosis.objects.create(
                patient=pt3,
                diagnosis_category=PatientDiagnosis.CATEGORY_CNS,
                icd11_entity=icd('2A00.0Z'),
                date_of_diagnosis=date(2026, 10, 28),
                diagnostic_certainty=confirmed,
                clinical_status=active,
                diagnosing_department='Neuro-Oncology',
                diagnosing_clinician='Dr. Ananya Rao',
                generated_preview='Gliomas of brain, unspecified (midline Brain, brainstem) — Diffuse midline brainstem glioma (clinical/radiological)',
                preview_confirmed=True,
                created_by=clinician_user,
                created_by_name=clinician_user.username,
            )
            dx3.bases_of_diagnosis.set([basis_clin, basis_rad])
            OncologyDiagnosisDetails.objects.create(
                diagnosis=dx3,
                primary_site=brain,
                anatomical_subsite=AnatomicalSubsite.objects.filter(anatomical_site=brain, subsite_name='Brainstem').first(),
                laterality='midline',
                histopathology_availability=not_perf,
                integrated_diagnosis='Diffuse midline brainstem glioma (radiologically diagnosed; biopsy deferred)',
                partial_pathology_findings='Surgical biopsy not performed due to eloquent pontine location.',
            )
