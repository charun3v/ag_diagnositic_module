from django import forms
from django.core.exceptions import ValidationError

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
    ICDOTopography,
)
from terminology.services.mapping_service import get_approved_topography_candidates
from terminology.services.pathchart_validator import validate_site_morphology_behaviour
from core.permissions import can_override_pathchart
from diagnosis.models import (
    DiagnosisRelationship,
    OncologyDiagnosisDetails,
    PatientDiagnosis,
)
from diagnosis.services import validate_basis_vs_histopathology


class DiagnosisEntryForm(forms.Form):
    """
    Unified dynamic diagnosis entry/edit form supporting Solid Tumours,
    Haematolymphoid Neoplasms, CNS Tumours, and Other Medical Conditions
    across Diagnosis-first, Site-first, and Histology-first workflows.
    """
    diagnosis_category = forms.ChoiceField(choices=PatientDiagnosis.CATEGORY_CHOICES)
    entry_workflow = forms.ChoiceField(
        choices=PatientDiagnosis.WORKFLOW_CHOICES,
        initial='diagnosis_first',
        required=False,
    )

    icd11_entity_id = forms.IntegerField(widget=forms.HiddenInput(), required=True)
    selected_diagnosis_term = forms.CharField(max_length=500, required=False, widget=forms.HiddenInput())

    # Oncology-specific fields (conditionally required/visible by category)
    primary_site = forms.ModelChoiceField(
        queryset=AnatomicalSite.objects.filter(is_active=True),
        required=False,
        empty_label='-- Select local anatomical site --',
    )
    anatomical_subsite = forms.ModelChoiceField(
        queryset=AnatomicalSubsite.objects.filter(is_active=True),
        required=False,
        empty_label='-- Select anatomical subsite --',
    )
    icdo_topography_id = forms.IntegerField(widget=forms.HiddenInput(), required=False)
    topography_override_reason = forms.CharField(max_length=255, required=False)
    laterality = forms.ChoiceField(
        choices=OncologyDiagnosisDetails.LATERALITY_CHOICES,
        required=False,
        initial='not_applicable',
    )

    histopathology_availability = forms.ModelChoiceField(
        queryset=HistopathologyAvailability.objects.filter(is_active=True),
        required=False,
        empty_label='-- Select histopathology availability --',
    )
    histology_term_id = forms.IntegerField(widget=forms.HiddenInput(), required=False)

    histological_grade = forms.ModelChoiceField(
        queryset=HistologicalGrade.objects.filter(is_active=True),
        required=False,
        empty_label='-- Select grade (if assessed) --',
    )
    grading_system_used = forms.CharField(max_length=100, required=False)

    integrated_diagnosis = forms.CharField(max_length=500, required=False)
    immunophenotypic_findings = forms.CharField(widget=forms.Textarea(attrs={'rows': 2}), required=False)
    molecular_findings = forms.CharField(widget=forms.Textarea(attrs={'rows': 2}), required=False)

    biopsy_date = forms.DateField(required=False, widget=forms.DateInput(attrs={'type': 'date'}))
    histopathology_confirmation_date = forms.DateField(required=False, widget=forms.DateInput(attrs={'type': 'date'}))
    histopathology_report_ref = forms.CharField(max_length=150, required=False)
    histopathology_report_text = forms.CharField(widget=forms.Textarea(attrs={'rows': 3}), required=False)
    partial_pathology_findings = forms.CharField(widget=forms.Textarea(attrs={'rows': 2}), required=False)
    pathology_remarks = forms.CharField(widget=forms.Textarea(attrs={'rows': 2}), required=False)

    # Clinical metadata fields
    date_of_diagnosis = forms.DateField(required=False, widget=forms.DateInput(attrs={'type': 'date'}))
    date_precision = forms.ChoiceField(
        choices=PatientDiagnosis.DATE_PRECISION_CHOICES,
        initial='exact',
    )
    diagnostic_certainty = forms.ModelChoiceField(
        queryset=DiagnosticCertainty.objects.filter(is_active=True),
        required=True,
        empty_label=None,
    )
    bases_of_diagnosis = forms.ModelMultipleChoiceField(
        queryset=BasisOfDiagnosis.objects.filter(is_active=True),
        widget=forms.CheckboxSelectMultiple(),
        required=False,
    )
    clinical_status = forms.ModelChoiceField(
        queryset=ClinicalStatus.objects.filter(is_active=True),
        required=True,
        empty_label=None,
    )
    diagnosing_department = forms.CharField(max_length=150, required=False)
    diagnosing_clinician = forms.CharField(max_length=150, required=False)
    clinical_remarks = forms.CharField(widget=forms.Textarea(attrs={'rows': 2}), required=False)

    generated_preview = forms.CharField(max_length=700, required=False)
    preview_confirmed = forms.BooleanField(required=False)
    modification_reason = forms.CharField(max_length=255, required=False)

    pathchart_override_confirmed = forms.BooleanField(required=False)
    pathchart_override_reason = forms.ChoiceField(
        choices=OncologyDiagnosisDetails.PATHCHART_OVERRIDE_REASON_CHOICES,
        required=False,
    )
    pathchart_override_justification = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={
            'rows': 2,
            'placeholder': 'Document clinical/pathology/MDT evidence justifying this Rare/Unlikely or Impossible site-morphology combination...',
        }),
    )

    def __init__(self, *args, **kwargs):
        self.instance = kwargs.pop('instance', None)
        self.user = kwargs.pop('user', None)
        super().__init__(*args, **kwargs)
        for name, field in self.fields.items():
            if isinstance(field.widget, (forms.Select, forms.TextInput, forms.DateInput, forms.Textarea)):
                existing_cls = field.widget.attrs.get('class', '')
                field.widget.attrs['class'] = f"{existing_cls} form-control".strip()

    def clean_icd11_entity_id(self):
        ent_id = self.cleaned_data.get('icd11_entity_id')
        try:
            ent = ICD11Entity.objects.get(pk=ent_id)
        except ICD11Entity.DoesNotExist:
            raise ValidationError('Selected ICD-11 diagnosis record does not exist.')
        if ent.is_extension_code:
            raise ValidationError('Chapter X extension codes cannot be selected as standalone diagnoses.')
        if not ent.is_selectable or ent.class_kind in ('chapter', 'block'):
            raise ValidationError('Chapters and classification blocks cannot be selected as clinical diagnoses.')
        self.cleaned_data['icd11_entity'] = ent
        return ent_id

    def clean_histology_term_id(self):
        term_id = self.cleaned_data.get('histology_term_id')
        if not term_id:
            self.cleaned_data['histology_term'] = None
            return None
        try:
            term = HistologyTerm.objects.select_related('histology_code', 'histology_code__behaviour').get(pk=term_id)
        except HistologyTerm.DoesNotExist:
            raise ValidationError('Selected histopathology term does not exist.')
        self.cleaned_data['histology_term'] = term
        return term_id

    def clean_icdo_topography_id(self):
        topo_id = self.cleaned_data.get('icdo_topography_id')
        if not topo_id:
            self.cleaned_data['icdo_topography'] = None
            return None
        try:
            topo = ICDOTopography.objects.select_related('release', 'parent_category').get(pk=topo_id)
        except ICDOTopography.DoesNotExist:
            raise ValidationError('Selected ICD-O topography record does not exist.')
        if not topo.is_selectable or topo.classification_level == ICDOTopography.LEVEL_CATEGORY:
            raise ValidationError(
                f"ICD-O category heading '{topo.code}' cannot be assigned directly; select an assignable 4-character subcategory."
            )

        # Allow preserving an unchanged historical topography on existing records,
        # while blocking inactive/unvalidated releases for newly selected or changed codes.
        existing_topo_id = None
        if self.instance and getattr(self.instance, 'oncology_details', None):
            existing_topo_id = self.instance.oncology_details.icdo_topography_id

        if existing_topo_id != topo.id:
            if not topo.is_active:
                raise ValidationError(f"ICD-O topography '{topo.code}' is inactive and cannot be newly assigned.")
            if not topo.release.is_active:
                raise ValidationError(f"Terminology release '{topo.release.release_version}' is inactive and cannot be newly assigned.")
            if topo.release.validation_status != 'validated':
                raise ValidationError(f"Terminology release '{topo.release.release_version}' is not validated.")

        self.cleaned_data['icdo_topography'] = topo
        return topo_id

    def clean(self):
        cleaned = super().clean()
        category = cleaned.get('diagnosis_category')
        primary_site = cleaned.get('primary_site')
        subsite = cleaned.get('anatomical_subsite')
        histo_avail = cleaned.get('histopathology_availability')
        histo_term = cleaned.get('histology_term')
        bases = cleaned.get('bases_of_diagnosis')
        date_prec = cleaned.get('date_precision')
        diag_date = cleaned.get('date_of_diagnosis')

        if diag_date:
            from datetime import date
            if diag_date > date.today():
                self.add_error('date_of_diagnosis', 'Date of diagnosis cannot be in the future.')
        elif date_prec == 'exact':
            self.add_error('date_of_diagnosis', "Provide diagnosis date or change Date Precision to 'Date unknown'.")

        if category != PatientDiagnosis.CATEGORY_OTHER:
            if subsite and primary_site and subsite.anatomical_site_id != primary_site.id:
                self.add_error('anatomical_subsite', 'Selected subsite does not belong to the chosen primary anatomical site.')
            elif subsite and not primary_site:
                self.add_error('primary_site', 'Select a primary anatomical site before choosing a subsite.')

            icdo_topo = cleaned.get('icdo_topography')
            override_reason = (cleaned.get('topography_override_reason') or '').strip()
            if icdo_topo and (primary_site or subsite):
                approved_candidates = get_approved_topography_candidates(
                    primary_site.id if primary_site else None,
                    subsite.id if subsite else None,
                )
                if approved_candidates and icdo_topo.id not in {c.id for c in approved_candidates}:
                    if not override_reason:
                        expected_codes = ', '.join(c.code for c in approved_candidates)
                        self.add_error(
                            'icdo_topography_id',
                            f"Selected ICD-O topography '{icdo_topo.code}' is inconsistent with approved mapping(s) "
                            f"({expected_codes}) for this local site/subsite. Provide a clinical override justification or clear/align the code.",
                        )
                        self.add_error(
                            'topography_override_reason',
                            'Required when overriding an approved local-to-ICD-O anatomical mapping.',
                        )

            for msg in validate_basis_vs_histopathology(bases, histo_avail, histo_term):
                self.add_error(None, msg)

            if histo_term and not histo_avail:
                # Default availability to 'Available' if user picked a histology term via histology-first workflow
                avail_obj = HistopathologyAvailability.objects.filter(code='available').first()
                if avail_obj:
                    cleaned['histopathology_availability'] = avail_obj

            # Phase 3 Cancer PathCHART Site-Morphology-Behaviour validation & override check
            pc_topo = icdo_topo
            if pc_topo is None and (primary_site or subsite):
                cands = get_approved_topography_candidates(
                    primary_site.id if primary_site else None,
                    subsite.id if subsite else None,
                )
                if len(cands) == 1:
                    pc_topo = cands[0]

            # Check whether underlying coded diagnosis fields actually changed on an existing edit
            skip_live_pc_check = False
            if self.instance and getattr(self.instance, 'oncology_details', None):
                ex_det = self.instance.oncology_details
                if ex_det.pathchart_validated_at is not None:
                    ex_topo_id = ex_det.icdo_topography_id
                    ex_hist_id = ex_det.histology_term_id
                    ex_year = ex_det.pathchart_diagnosis_year
                    new_topo_id = pc_topo.id if pc_topo else None
                    new_hist_id = histo_term.id if histo_term else None
                    new_year = diag_date.year if diag_date else None
                    if ex_topo_id == new_topo_id and ex_hist_id == new_hist_id and ex_year == new_year:
                        skip_live_pc_check = True

            if not skip_live_pc_check and pc_topo and histo_term and getattr(histo_term, 'histology_code_id', None):
                pc_res = validate_site_morphology_behaviour(
                    topography=pc_topo,
                    histology_code=histo_term.histology_code,
                    date_of_diagnosis=diag_date,
                    diagnosis_category=category,
                    include_timeline=False,
                )
                cleaned['_pathchart_eval'] = pc_res
                pc_status = pc_res['interpreted_status']
                if pc_status in ('unlikely', 'impossible'):
                    ov_confirmed = bool(cleaned.get('pathchart_override_confirmed'))
                    ov_reason = (cleaned.get('pathchart_override_reason') or '').strip()
                    ov_just = (cleaned.get('pathchart_override_justification') or '').strip()

                    if self.user and not can_override_pathchart(self.user):
                        self.add_error(
                            None,
                            f"Cancer PathCHART flagged {pc_res['full_key']} as {pc_status.upper()} "
                            f"in {pc_res['release_version']}. Your role lacks override permission; "
                            "correct the primary site/histology or escalate to an authorized clinician/terminology reviewer.",
                        )
                    else:
                        if not ov_confirmed:
                            self.add_error(
                                'pathchart_override_confirmed',
                                f"Cancer PathCHART flagged {pc_topo.code} + {histo_term.histology_code.combined_code} as "
                                f"{pc_status.upper()} ({pc_res['release_version']}). Correct coding or explicitly confirm override.",
                            )
                        if not ov_reason:
                            self.add_error(
                                'pathchart_override_reason',
                                'Select a structured clinical override reason.',
                            )
                        min_len = 10 if pc_status == 'impossible' else 5
                        if len(ov_just) < min_len:
                            self.add_error(
                                'pathchart_override_justification',
                                f"Document clinical/pathology justification (at least {min_len} characters) to override this {pc_status} combination.",
                            )
        else:
            # Other medical condition: validate basis without oncology histopathology
            for msg in validate_basis_vs_histopathology(bases, None, None):
                self.add_error(None, msg)

        return cleaned


class ClinicalStatusUpdateForm(forms.Form):
    clinical_status = forms.ModelChoiceField(
        queryset=ClinicalStatus.objects.filter(is_active=True),
        empty_label=None,
        widget=forms.Select(attrs={'class': 'form-control'}),
    )
    effective_date = forms.DateField(
        required=True,
        widget=forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}),
    )
    reason = forms.CharField(
        max_length=255,
        required=True,
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Clinical reason for status change'}),
    )


class DiagnosisRelationshipForm(forms.ModelForm):
    class Meta:
        model = DiagnosisRelationship
        fields = ['target_diagnosis', 'relationship_type', 'notes']
        widgets = {
            'target_diagnosis': forms.Select(attrs={'class': 'form-control'}),
            'relationship_type': forms.Select(attrs={'class': 'form-control'}),
            'notes': forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
        }

    def __init__(self, *args, source_diagnosis: PatientDiagnosis, **kwargs):
        super().__init__(*args, **kwargs)
        self.source_diagnosis = source_diagnosis
        self.instance.source_diagnosis = source_diagnosis
        self.fields['target_diagnosis'].queryset = (
            PatientDiagnosis.objects.filter(patient=source_diagnosis.patient, is_active=True)
            .exclude(pk=source_diagnosis.pk)
            .order_by('-date_of_diagnosis', '-created_at')
        )
        self.fields['target_diagnosis'].label_from_instance = (
            lambda obj: f"[{obj.selected_icd11_code or obj.get_diagnosis_category_display()}] {obj.short_display}"
        )


class DiagnosisInactivateForm(forms.Form):
    inactivation_reason = forms.CharField(
        max_length=255,
        required=True,
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Reason for marking record inactive / erroneous'}),
    )


class RetrospectiveCodingForm(forms.Form):
    """Controlled retrospective coding workflow preserving original diagnosis date and audit trail."""
    icdo_topography_id = forms.IntegerField(widget=forms.HiddenInput(), required=True)
    reason = forms.CharField(
        max_length=255,
        required=True,
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Clinical / registry reason for retrospective topography coding'}),
    )

    def clean_icdo_topography_id(self):
        topo_id = self.cleaned_data.get('icdo_topography_id')
        try:
            topo = ICDOTopography.objects.select_related('release', 'parent_category').get(pk=topo_id)
        except ICDOTopography.DoesNotExist:
            raise ValidationError('Selected ICD-O topography record does not exist.')
        if not topo.is_selectable or topo.classification_level == ICDOTopography.LEVEL_CATEGORY:
            raise ValidationError('Category headings cannot be assigned; select an assignable 4-character subcategory.')
        if not topo.is_active or not topo.release.is_active or topo.release.validation_status != 'validated':
            raise ValidationError('Retrospective coding must target an active code in a validated active terminology release.')
        self.cleaned_data['icdo_topography'] = topo
        return topo_id


class PathchartCodingReviewForm(forms.Form):
    """Registrar & clinical coding discrepancy review resolution form."""
    REVIEW_CHOICES = [
        ('verified_override', 'Reviewed — Clinical Override Upheld'),
        ('corrected', 'Reviewed — Coding Corrected'),
        ('escalated_registry', 'Escalated to Central Cancer Registry'),
        ('pending_review', 'Keep Pending Review'),
    ]
    review_status = forms.ChoiceField(
        choices=REVIEW_CHOICES,
        widget=forms.Select(attrs={'class': 'form-control'}),
    )
    review_notes = forms.CharField(
        required=True,
        widget=forms.Textarea(attrs={
            'rows': 3,
            'class': 'form-control',
            'placeholder': 'Document registry/pathology review findings or rationale for upholding/escalating discrepancy...',
        }),
    )
