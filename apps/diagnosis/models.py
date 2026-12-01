import uuid
from collections import deque
from datetime import date
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone


PATIENT_MODEL = getattr(settings, 'DIAGNOSIS_PATIENT_MODEL', 'patients.Patient')


class PatientDiagnosis(models.Model):
    """
    Core longitudinal patient diagnosis record.
    Supports unlimited independent diagnoses per patient (primary malignancies,
    metastases, comorbidities, benign neoplasms, and treatment complications).
    """
    CATEGORY_SOLID = 'solid_tumour'
    CATEGORY_HAEM = 'haematolymphoid'
    CATEGORY_CNS = 'cns_tumour'
    CATEGORY_OTHER = 'other_medical'

    CATEGORY_CHOICES = [
        (CATEGORY_SOLID, 'Solid tumour'),
        (CATEGORY_HAEM, 'Haematolymphoid neoplasm'),
        (CATEGORY_CNS, 'CNS tumour'),
        (CATEGORY_OTHER, 'Other medical condition'),
    ]

    DATE_PRECISION_CHOICES = [
        ('exact', 'Exact date'),
        ('month_year', 'Month & year only'),
        ('year_only', 'Year only'),
        ('unknown', 'Date unknown'),
    ]

    WORKFLOW_CHOICES = [
        ('diagnosis_first', 'Diagnosis-first'),
        ('site_first', 'Site-first'),
        ('histology_first', 'Histology-first'),
    ]

    diagnosis_id = models.BigAutoField(primary_key=True)
    diagnosis_uid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    patient = models.ForeignKey(
        PATIENT_MODEL,
        on_delete=models.PROTECT,
        related_name='patient_diagnoses',
    )
    diagnosis_category = models.CharField(
        max_length=32,
        choices=CATEGORY_CHOICES,
        db_index=True,
    )
    icd11_entity = models.ForeignKey(
        'terminology.ICD11Entity',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='patient_diagnoses',
    )
    selected_diagnosis_term = models.CharField(max_length=500)
    selected_icd11_code = models.CharField(max_length=32, blank=True, default='', db_index=True)
    selected_icd11_version = models.CharField(max_length=120, blank=True, default='')

    date_of_diagnosis = models.DateField(null=True, blank=True, db_index=True)
    date_precision = models.CharField(
        max_length=16,
        choices=DATE_PRECISION_CHOICES,
        default='exact',
    )
    diagnostic_certainty = models.ForeignKey(
        'terminology.DiagnosticCertainty',
        on_delete=models.PROTECT,
        related_name='diagnoses',
    )
    clinical_status = models.ForeignKey(
        'terminology.ClinicalStatus',
        on_delete=models.PROTECT,
        related_name='diagnoses',
    )
    bases_of_diagnosis = models.ManyToManyField(
        'terminology.BasisOfDiagnosis',
        blank=True,
        related_name='diagnoses',
    )

    diagnosing_department = models.CharField(max_length=150, blank=True, default='')
    diagnosing_clinician = models.CharField(max_length=150, blank=True, default='')
    clinical_remarks = models.TextField(blank=True, default='')
    generated_preview = models.CharField(max_length=700, blank=True, default='')
    preview_confirmed = models.BooleanField(default=False)
    entry_workflow = models.CharField(
        max_length=24,
        choices=WORKFLOW_CHOICES,
        default='diagnosis_first',
    )

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='+',
    )
    created_by_name = models.CharField(max_length=150, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    last_modified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='+',
    )
    last_modified_by_name = models.CharField(max_length=150, blank=True, default='')
    last_modified_at = models.DateTimeField(auto_now=True)

    is_active = models.BooleanField(default=True, db_index=True)
    inactivation_reason = models.CharField(max_length=255, blank=True, default='')
    corrected_from = models.ForeignKey(
        'self',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='corrections',
    )

    class Meta:
        db_table = 'dx_patient_diagnosis'
        ordering = ['-date_of_diagnosis', '-created_at']
        permissions = [
            ('export_diagnosis_data', 'Can export structured clinical & research diagnosis data'),
            ('override_pathchart_validation', 'Can document clinical override for Cancer PathCHART warnings'),
            ('review_coding_discrepancies', 'Can review and resolve Cancer PathCHART coding discrepancies'),
        ]
        indexes = [
            models.Index(fields=['patient', 'is_active', '-date_of_diagnosis'], name='idx_dx_patient_active'),
            models.Index(fields=['diagnosis_category', 'is_active'], name='idx_dx_cat_active'),
        ]

    def clean(self):
        errors = {}
        if self.icd11_entity_id:
            ent = self.icd11_entity
            if ent.is_extension_code:
                errors['icd11_entity'] = 'Chapter X extension codes cannot be selected as standalone diagnoses.'
            elif not ent.is_selectable or ent.class_kind in ('chapter', 'block'):
                errors['icd11_entity'] = 'ICD-11 chapters and classification blocks cannot be selected as clinical diagnoses.'
        if self.date_of_diagnosis and self.date_of_diagnosis > date.today():
            errors['date_of_diagnosis'] = 'Date of diagnosis cannot be in the future.'
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        if self.icd11_entity_id:
            ent = self.icd11_entity
            if not self.selected_diagnosis_term:
                self.selected_diagnosis_term = ent.clean_title
            if not self.selected_icd11_code:
                self.selected_icd11_code = ent.code
            if not self.selected_icd11_version:
                self.selected_icd11_version = ent.source_version
        super().save(*args, **kwargs)

    @property
    def is_oncological(self):
        return self.diagnosis_category in (
            self.CATEGORY_SOLID,
            self.CATEGORY_HAEM,
            self.CATEGORY_CNS,
        )

    @property
    def is_independent_primary_malignancy(self):
        """
        Identifies independent primary malignancies for registry & research counts,
        excluding metastases, recurrences, progressions, and complications.
        """
        if not self.is_active or not self.is_oncological:
            return False
        if self.diagnostic_certainty.code == 'refuted':
            return False
        # Check outgoing secondary relationships
        non_primary_rel_types = {'metastasis_from', 'recurrence_of', 'progression_of', 'treatment_complication'}
        if self.outgoing_relationships.filter(
            is_active=True,
            relationship_type__in=non_primary_rel_types,
        ).exists():
            return False
        # Check behaviour code if histology is available (6 = metastatic, 0 = benign)
        details = getattr(self, 'oncology_details', None)
        if details and details.selected_behaviour_code in ('0', '6'):
            return False
        return True

    @property
    def short_display(self):
        if self.generated_preview:
            return self.generated_preview
        return self.selected_diagnosis_term

    def __str__(self):
        code_part = f" [{self.selected_icd11_code}]" if self.selected_icd11_code else ""
        return f"{self.selected_diagnosis_term}{code_part} ({self.patient_id})"


class OncologyDiagnosisDetails(models.Model):
    """
    Oncology-specific anatomical, histopathological, and molecular details
    linked 1:1 to a PatientDiagnosis record.
    """
    LATERALITY_CHOICES = [
        ('left', 'Left'),
        ('right', 'Right'),
        ('bilateral', 'Bilateral'),
        ('midline', 'Midline'),
        ('not_applicable', 'Not applicable'),
        ('unknown', 'Unknown'),
    ]

    diagnosis = models.OneToOneField(
        PatientDiagnosis,
        on_delete=models.CASCADE,
        related_name='oncology_details',
        primary_key=True,
    )
    primary_site = models.ForeignKey(
        'terminology.AnatomicalSite',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='oncology_diagnoses',
    )
    anatomical_subsite = models.ForeignKey(
        'terminology.AnatomicalSubsite',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='oncology_diagnoses',
    )
    icdo_topography = models.ForeignKey(
        'terminology.ICDOTopography',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='oncology_diagnoses',
    )
    selected_topography_code = models.CharField(max_length=16, blank=True, default='', db_index=True)
    selected_topography_term = models.CharField(max_length=300, blank=True, default='')
    selected_topography_version = models.CharField(max_length=120, blank=True, default='')
    CODING_STATUS_CHOICES = [
        ('unassigned', 'Not Coded'),
        ('auto_mapped', 'Populated via Approved Mapping'),
        ('direct_official', 'Direct Official Selection'),
        ('overridden', 'Clinician Override with Justification'),
        ('retrospective_corrected', 'Retrospective Coding Correction'),
    ]
    topography_coding_status = models.CharField(
        max_length=32,
        choices=CODING_STATUS_CHOICES,
        default='unassigned',
        db_index=True,
    )
    topography_override_reason = models.CharField(max_length=255, blank=True, default='')
    laterality = models.CharField(
        max_length=24,
        choices=LATERALITY_CHOICES,
        default='not_applicable',
    )

    histopathology_availability = models.ForeignKey(
        'terminology.HistopathologyAvailability',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='oncology_diagnoses',
    )
    histology_term = models.ForeignKey(
        'terminology.HistologyTerm',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='oncology_diagnoses',
    )
    histology_code = models.ForeignKey(
        'terminology.HistologyCode',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='oncology_diagnoses',
    )

    # Preserved historical snapshots derived solely from linked terminology
    selected_histology_term_text = models.CharField(max_length=500, blank=True, default='')
    selected_morphology_code = models.CharField(max_length=10, blank=True, default='', db_index=True)
    selected_behaviour_code = models.CharField(max_length=4, blank=True, default='', db_index=True)
    selected_combined_code = models.CharField(max_length=16, blank=True, default='', db_index=True)
    selected_behaviour_description = models.CharField(max_length=200, blank=True, default='')
    selected_histology_version = models.CharField(max_length=120, blank=True, default='')

    histological_grade = models.ForeignKey(
        'terminology.HistologicalGrade',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='oncology_diagnoses',
    )
    grading_system_used = models.CharField(max_length=100, blank=True, default='')

    integrated_diagnosis = models.CharField(max_length=500, blank=True, default='')
    immunophenotypic_findings = models.TextField(blank=True, default='')
    molecular_findings = models.TextField(blank=True, default='')

    biopsy_date = models.DateField(null=True, blank=True)
    histopathology_confirmation_date = models.DateField(null=True, blank=True)
    histopathology_report_ref = models.CharField(max_length=150, blank=True, default='')
    histopathology_report_text = models.TextField(blank=True, default='')
    partial_pathology_findings = models.TextField(blank=True, default='')
    pathology_remarks = models.TextField(blank=True, default='')

    # Phase 3 Cancer PathCHART Site-Morphology-Behaviour validation & governance
    PATHCHART_STATUS_CHOICES = [
        ('valid', 'Valid'),
        ('unlikely', 'Unlikely / Rare (Requires Review)'),
        ('impossible', 'Impossible Combination'),
        ('not_yet_reviewed', 'Not Yet Reviewed by Cancer PathCHART'),
        ('missing_combination', 'Not Present in Cancer PathCHART'),
        ('release_unavailable', 'No PathCHART Release for Diagnosis Year'),
        ('insufficient_data', 'Insufficient Topography / Histology / Year Data'),
        ('not_applicable', 'Not Applicable (Non-Tumour)'),
        ('not_evaluated', 'Not Evaluated'),
    ]
    PATHCHART_OVERRIDE_REASON_CHOICES = [
        ('', '— Select Override Reason —'),
        ('pathology_confirmed', 'Confirmed by Histopathology / IHC / Molecular Testing'),
        ('mdt_consensus', 'Confirmed by Multidisciplinary Tumour Board (MDT)'),
        ('rare_entity', 'Documented Rare / Emerging Clinicopathological Entity'),
        ('provisional_working_dx', 'Provisional Working Diagnosis Awaiting Final Pathology'),
        ('unreviewed_site_fallback', 'Site Not Yet Reviewed by Cancer PathCHART for Target Year'),
        ('coding_review_pending', 'Pending Joint Clinician & Cancer Registrar Coding Review'),
        ('other', 'Other Documented Clinical Justification'),
    ]
    PATHCHART_REVIEW_CHOICES = [
        ('not_required', 'Review Not Required'),
        ('pending_review', 'Pending Coding Review'),
        ('verified_override', 'Reviewed — Clinical Override Upheld'),
        ('corrected', 'Reviewed — Coding Corrected'),
        ('escalated_registry', 'Escalated to Cancer Registry'),
    ]
    REGISTRY_DISCREPANCY_CHOICES = [
        ('concordant', 'Valid (Concordant with Cancer PathCHART)'),
        ('unlikely_awaiting_review', 'Unlikely — Awaiting Clinical Override / Review'),
        ('unlikely_overridden', 'Unlikely — Clinically Overridden'),
        ('impossible_unresolved', 'Impossible — Unresolved Registry Discrepancy'),
        ('impossible_exceptionally_documented', 'Impossible — Exceptionally Documented Override (Discrepancy Retained)'),
        ('not_yet_reviewed', 'Not Yet Reviewed by Cancer PathCHART (Status 9)'),
        ('validation_unavailable', 'Validation Unavailable (Year / Edition / Release Mismatch)'),
        ('coding_incomplete', 'Coding Incomplete (Pending Topography / Histology)'),
        ('not_applicable', 'Not Applicable'),
        ('not_evaluated', 'Not Evaluated'),
    ]

    pathchart_release = models.ForeignKey(
        'terminology.TerminologyRelease',
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name='oncology_diagnoses',
    )
    pathchart_diagnosis_year = models.PositiveIntegerField(null=True, blank=True, db_index=True)
    pathchart_full_key = models.CharField(max_length=32, blank=True, default='', db_index=True)
    pathchart_raw_status = models.CharField(max_length=16, blank=True, default='')
    pathchart_interpreted_status = models.CharField(
        max_length=32,
        choices=PATHCHART_STATUS_CHOICES,
        default='not_evaluated',
        db_index=True,
    )
    pathchart_validation_source = models.CharField(max_length=120, blank=True, default='')
    pathchart_target_edition = models.CharField(max_length=16, blank=True, default='')
    pathchart_interpretation_version = models.CharField(max_length=64, blank=True, default='')
    pathchart_validated_at = models.DateTimeField(null=True, blank=True)
    pathchart_is_overridden = models.BooleanField(default=False, db_index=True)
    pathchart_override_reason = models.CharField(
        max_length=64,
        choices=PATHCHART_OVERRIDE_REASON_CHOICES,
        blank=True,
        default='',
    )
    pathchart_override_justification = models.TextField(blank=True, default='')
    pathchart_overridden_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='pathchart_overrides',
    )
    pathchart_overridden_at = models.DateTimeField(null=True, blank=True)
    pathchart_review_status = models.CharField(
        max_length=32,
        choices=PATHCHART_REVIEW_CHOICES,
        default='not_required',
        db_index=True,
    )
    pathchart_reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='pathchart_reviews',
    )
    pathchart_reviewed_at = models.DateTimeField(null=True, blank=True)
    pathchart_review_notes = models.TextField(blank=True, default='')
    registry_discrepancy_status = models.CharField(
        max_length=48,
        choices=REGISTRY_DISCREPANCY_CHOICES,
        default='not_evaluated',
        db_index=True,
    )

    # Phase 4 future oncology classification extension point (unused in Phase 1)
    future_classification_payload = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = 'dx_oncology_details'
        verbose_name = 'Oncology Diagnosis Details'
        verbose_name_plural = 'Oncology Diagnosis Details'

    def clean(self):
        errors = {}
        if self.anatomical_subsite_id and self.primary_site_id:
            if self.anatomical_subsite.anatomical_site_id != self.primary_site_id:
                errors['anatomical_subsite'] = 'Selected anatomical subsite does not belong to the chosen primary site.'
        elif self.anatomical_subsite_id and not self.primary_site_id:
            errors['primary_site'] = 'Please select a primary anatomical site when specifying a subsite.'

        if self.icdo_topography_id:
            if not self.icdo_topography.is_selectable or self.icdo_topography.classification_level == 'category':
                errors['icdo_topography'] = 'ICD-O category headings (e.g. C50) cannot be assigned as complete patient topography codes; select an assignable subcategory.'
            # Enforce active & validated release only when newly assigning or changing icdo_topography
            orig_topo_id = None
            if self.pk:
                orig_topo_id = (
                    OncologyDiagnosisDetails.objects.filter(pk=self.pk)
                    .values_list('icdo_topography_id', flat=True)
                    .first()
                )
            if orig_topo_id != self.icdo_topography_id:
                topo = self.icdo_topography
                if not topo.is_active:
                    errors['icdo_topography'] = f"Selected ICD-O topography '{topo.code}' is inactive and cannot be newly assigned."
                elif not topo.release.is_active:
                    errors['icdo_topography'] = f"Terminology release '{topo.release.release_version}' is inactive and cannot be newly assigned."
                elif topo.release.validation_status != 'validated':
                    errors['icdo_topography'] = f"Terminology release '{topo.release.release_version}' is not validated."

        if self.histopathology_availability_id and not self.histopathology_availability.allows_histology_selection:
            if self.histology_term_id:
                errors['histology_term'] = (
                    'A definitive histology term cannot be assigned when histopathology availability is '
                    f"'{self.histopathology_availability.name}'. Record partial findings instead."
                )

        if self.biopsy_date and self.biopsy_date > date.today():
            errors['biopsy_date'] = 'Biopsy date cannot be in the future.'
        if self.histopathology_confirmation_date and self.histopathology_confirmation_date > date.today():
            errors['histopathology_confirmation_date'] = 'Histopathology confirmation date cannot be in the future.'
        if errors:
            raise ValidationError(errors)

    def sync_derived_histology_fields(self):
        """Derive morphology & behaviour codes solely from selected HistologyTerm; never fabricate."""
        if self.histology_term_id:
            term = self.histology_term
            code_obj = term.histology_code
            self.histology_code = code_obj
            self.selected_histology_term_text = term.histology_term
            self.selected_morphology_code = code_obj.morphology_code
            self.selected_behaviour_code = code_obj.behaviour_code
            self.selected_combined_code = code_obj.combined_code
            self.selected_behaviour_description = code_obj.behaviour.description
            self.selected_histology_version = term.source_version
        else:
            self.histology_code = None
            self.selected_histology_term_text = ''
            self.selected_morphology_code = ''
            self.selected_behaviour_code = ''
            self.selected_combined_code = ''
            self.selected_behaviour_description = ''
            self.selected_histology_version = ''

    def sync_derived_topography_fields(self):
        """Derive official topography code/term snapshots solely from linked ICDOTopography."""
        if self.icdo_topography_id:
            topo = self.icdo_topography
            self.selected_topography_code = topo.code
            self.selected_topography_term = topo.clean_display_term
            self.selected_topography_version = topo.release.release_version
            if self.topography_coding_status == 'unassigned':
                self.topography_coding_status = 'direct_official'
        else:
            self.selected_topography_code = ''
            self.selected_topography_term = ''
            self.selected_topography_version = ''
            self.topography_coding_status = 'unassigned'
            self.topography_override_reason = ''

    def save(self, *args, **kwargs):
        self.sync_derived_histology_fields()
        self.sync_derived_topography_fields()
        if self.histological_grade_id and not self.grading_system_used:
            self.grading_system_used = self.histological_grade.grading_system
        super().save(*args, **kwargs)

    def __str__(self):
        parts = []
        if self.primary_site_id:
            parts.append(self.primary_site.site_name)
        if self.selected_combined_code:
            parts.append(self.selected_combined_code)
        return " — ".join(parts) if parts else f"Oncology details #{self.diagnosis_id}"


class DiagnosisRelationship(models.Model):
    """
    Directed relationship between two PatientDiagnosis records belonging to the same patient.
    Prevents self-links, cross-patient links, and circular chains.
    """
    REL_METASTASIS = 'metastasis_from'
    REL_COMPLICATION = 'complication_of'
    REL_TX_COMPLICATION = 'treatment_complication'
    REL_RECURRENCE = 'recurrence_of'
    REL_PROGRESSION = 'progression_of'
    REL_OTHER = 'other'

    RELATIONSHIP_CHOICES = [
        (REL_METASTASIS, 'Metastasis from another diagnosis'),
        (REL_COMPLICATION, 'Complication of another diagnosis'),
        (REL_TX_COMPLICATION, 'Treatment-related complication'),
        (REL_RECURRENCE, 'Recurrence of another diagnosis'),
        (REL_PROGRESSION, 'Progression of another diagnosis'),
        (REL_OTHER, 'Other clinically relevant relationship'),
    ]

    id = models.BigAutoField(primary_key=True)
    source_diagnosis = models.ForeignKey(
        PatientDiagnosis,
        on_delete=models.PROTECT,
        related_name='outgoing_relationships',
    )
    target_diagnosis = models.ForeignKey(
        PatientDiagnosis,
        on_delete=models.PROTECT,
        related_name='incoming_relationships',
    )
    relationship_type = models.CharField(max_length=32, choices=RELATIONSHIP_CHOICES)
    notes = models.TextField(blank=True, default='')
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='+',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        db_table = 'dx_diagnosis_relationship'
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(
                fields=['source_diagnosis', 'target_diagnosis', 'relationship_type'],
                name='uniq_dx_rel_source_target_type',
            ),
        ]

    def clean(self):
        errors = {}
        if not self.source_diagnosis_id or not self.target_diagnosis_id:
            return
        if self.source_diagnosis_id == self.target_diagnosis_id:
            errors['target_diagnosis'] = 'A diagnosis cannot reference itself.'
        elif self.source_diagnosis.patient_id != self.target_diagnosis.patient_id:
            errors['target_diagnosis'] = 'Cross-patient diagnosis relationships are not permitted.'
        else:
            # Cycle detection: verify source_diagnosis is not reachable from target_diagnosis
            visited = set()
            queue = deque([self.target_diagnosis_id])
            while queue:
                curr = queue.popleft()
                if curr == self.source_diagnosis_id:
                    errors['target_diagnosis'] = 'Circular diagnosis relationships are not permitted.'
                    break
                if curr in visited:
                    continue
                visited.add(curr)
                next_ids = DiagnosisRelationship.objects.filter(
                    source_diagnosis_id=curr,
                    is_active=True,
                ).exclude(pk=self.pk).values_list('target_diagnosis_id', flat=True)
                queue.extend(next_ids)
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.source_diagnosis_id} [{self.get_relationship_type_display()}] -> {self.target_diagnosis_id}"


class DiagnosisAuditHistory(models.Model):
    """Append-only field-level audit trail for clinically important diagnosis changes."""
    id = models.BigAutoField(primary_key=True)
    diagnosis = models.ForeignKey(
        PatientDiagnosis,
        on_delete=models.PROTECT,
        related_name='audit_history',
    )
    modified_field = models.CharField(max_length=100, db_index=True)
    previous_value = models.TextField(blank=True, default='')
    new_value = models.TextField(blank=True, default='')
    modified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='+',
    )
    modified_by_name = models.CharField(max_length=150, blank=True, default='')
    modified_at = models.DateTimeField(default=timezone.now, db_index=True)
    reason = models.CharField(max_length=255, blank=True, default='')

    class Meta:
        db_table = 'dx_audit_history'
        ordering = ['-modified_at', '-id']

    def __str__(self):
        return f"Dx #{self.diagnosis_id}: {self.modified_field} ({self.modified_at:%Y-%m-%d %H:%M})"


class DiagnosisStatusHistory(models.Model):
    """Dedicated longitudinal history of clinical status transitions (never overwrites date_of_diagnosis)."""
    id = models.BigAutoField(primary_key=True)
    diagnosis = models.ForeignKey(
        PatientDiagnosis,
        on_delete=models.PROTECT,
        related_name='status_history',
    )
    previous_status = models.ForeignKey(
        'terminology.ClinicalStatus',
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name='+',
    )
    new_status = models.ForeignKey(
        'terminology.ClinicalStatus',
        on_delete=models.PROTECT,
        related_name='+',
    )
    effective_date = models.DateField(default=date.today)
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='+',
    )
    changed_by_name = models.CharField(max_length=150, blank=True, default='')
    changed_at = models.DateTimeField(default=timezone.now)
    reason = models.CharField(max_length=255, blank=True, default='')

    class Meta:
        db_table = 'dx_status_history'
        ordering = ['-changed_at', '-id']

    def __str__(self):
        return f"Dx #{self.diagnosis_id} -> {self.new_status.name} ({self.effective_date})"


class TreatmentModuleLink(models.Model):
    """
    Architectural integration table linking PatientDiagnosis (by stable diagnosis_uid/PK)
    to downstream hospital modules (OPD, IPD, EBRT, Brachytherapy, Chemotherapy, Surgery, MDT)
    with encounter-specific primary/secondary designation.
    """
    MODULE_CHOICES = [
        ('opd_encounter', 'OPD Encounter'),
        ('ipd_admission', 'IPD Admission'),
        ('ebrt_course', 'EBRT Treatment Course'),
        ('brachytherapy_course', 'Brachytherapy Course'),
        ('chemotherapy_regimen', 'Chemotherapy Regimen'),
        ('surgical_procedure', 'Surgical Procedure'),
        ('mdt_discussion', 'MDT Discussion'),
    ]
    DESIGNATION_CHOICES = [
        ('primary', 'Encounter Primary Diagnosis'),
        ('secondary', 'Secondary Diagnosis'),
        ('comorbidity', 'Comorbidity'),
    ]

    id = models.BigAutoField(primary_key=True)
    diagnosis = models.ForeignKey(
        PatientDiagnosis,
        on_delete=models.PROTECT,
        related_name='treatment_links',
    )
    module_type = models.CharField(max_length=32, choices=MODULE_CHOICES, db_index=True)
    external_record_id = models.CharField(max_length=100, db_index=True)
    designation = models.CharField(max_length=24, choices=DESIGNATION_CHOICES, default='primary')
    notes = models.CharField(max_length=255, blank=True, default='')
    linked_by = models.CharField(max_length=150, blank=True, default='')
    linked_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'dx_treatment_module_link'
        ordering = ['-linked_at']
        constraints = [
            models.UniqueConstraint(
                fields=['diagnosis', 'module_type', 'external_record_id'],
                name='uniq_dx_treatment_link',
            ),
        ]

    def __str__(self):
        return f"{self.get_module_type_display()} #{self.external_record_id} -> Dx #{self.diagnosis_id}"


class DiseaseEventRecord(models.Model):
    """
    Architectural extension point for Phase 4 longitudinal disease event management
    (recurrence, progression, metastatic event tracking linked to PatientDiagnosis).
    """
    EVENT_TYPE_CHOICES = [
        ('initial', 'Initial Presentation'),
        ('response_assessment', 'Response Assessment'),
        ('recurrence', 'Recurrence'),
        ('progression', 'Progression'),
        ('metastatic_event', 'Metastatic Event'),
    ]

    id = models.BigAutoField(primary_key=True)
    diagnosis = models.ForeignKey(
        PatientDiagnosis,
        on_delete=models.PROTECT,
        related_name='disease_events',
    )
    event_type = models.CharField(max_length=32, choices=EVENT_TYPE_CHOICES)
    event_date = models.DateField(null=True, blank=True)
    summary = models.TextField(blank=True, default='')
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'dx_disease_event_ext'
        ordering = ['-event_date', '-id']


class DiagnosisPathchartSnapshot(models.Model):
    """
    Immutable historical record of Cancer PathCHART site-morphology-behaviour validation,
    clinical overrides, and coding reviews for a PatientDiagnosis.
    Preserves the exact evaluation context over time as releases evolve.
    """
    TRIGGER_CHOICES = [
        ('live_entry', 'Live Clinical Diagnosis Entry'),
        ('edit', 'Diagnosis Edit'),
        ('override_action', 'Documented Clinical Override'),
        ('coding_review', 'Registrar / Clinical Coding Review'),
        ('retrospective_batch', 'Retrospective Validation Batch'),
    ]

    id = models.BigAutoField(primary_key=True)
    diagnosis = models.ForeignKey(
        PatientDiagnosis,
        on_delete=models.PROTECT,
        related_name='pathchart_snapshots',
    )
    topography_code = models.CharField(max_length=16, blank=True, default='')
    morphology_code = models.CharField(max_length=10, blank=True, default='')
    behaviour_code = models.CharField(max_length=4, blank=True, default='')
    diagnosis_year = models.PositiveIntegerField(null=True, blank=True)

    pathchart_release = models.ForeignKey(
        'terminology.TerminologyRelease',
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name='diagnosis_snapshots',
    )
    release_version_snapshot = models.CharField(max_length=120, blank=True, default='')
    target_icdo_edition = models.CharField(max_length=16, blank=True, default='')
    interpretation_version = models.CharField(max_length=64, blank=True, default='')
    combination = models.ForeignKey(
        'terminology.CancerPathchartCombination',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='diagnosis_snapshots',
    )
    full_key = models.CharField(max_length=32, blank=True, default='', db_index=True)
    raw_status_code = models.CharField(max_length=16, blank=True, default='')
    interpreted_status = models.CharField(max_length=32, default='not_evaluated', db_index=True)
    registry_discrepancy_status = models.CharField(max_length=48, default='not_evaluated')
    validation_trigger = models.CharField(max_length=32, choices=TRIGGER_CHOICES, default='live_entry')

    is_overridden = models.BooleanField(default=False)
    override_reason = models.CharField(max_length=64, blank=True, default='')
    override_justification = models.TextField(blank=True, default='')
    overridden_by_name = models.CharField(max_length=150, blank=True, default='')

    review_status = models.CharField(max_length=32, default='not_required')
    review_notes = models.TextField(blank=True, default='')
    reviewed_by_name = models.CharField(max_length=150, blank=True, default='')

    validated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='pathchart_validations_performed',
    )
    validated_by_name = models.CharField(max_length=150, blank=True, default='')
    validated_at = models.DateTimeField(default=timezone.now, db_index=True)
    snapshot_payload = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = 'dx_pathchart_snapshot'
        ordering = ['-validated_at', '-id']
        indexes = [
            models.Index(fields=['diagnosis', '-validated_at'], name='idx_dx_pc_snap_dx_dt'),
        ]

    def __str__(self):
        return (
            f"Dx #{self.diagnosis_id} [{self.release_version_snapshot or 'N/A'}] "
            f"{self.full_key or 'UNKEYED'} -> {self.interpreted_status}"
        )
