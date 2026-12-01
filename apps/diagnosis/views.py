import csv
import hashlib
import io
import json
from datetime import date

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.http import HttpResponse, JsonResponse, StreamingHttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from core.models import AuditLog
from core.permissions import (
    can_enter_clinical,
    can_export_identifiable,
    can_export_research,
    can_override_pathchart,
    can_review_coding_discrepancies,
    can_view_patients,
    capability_required,
)
from diagnosis.forms import (
    ClinicalStatusUpdateForm,
    DiagnosisEntryForm,
    DiagnosisInactivateForm,
    DiagnosisRelationshipForm,
    PathchartCodingReviewForm,
    RetrospectiveCodingForm,
)
from diagnosis.models import (
    DiagnosisPathchartSnapshot,
    DiagnosisRelationship,
    DiagnosisStatusHistory,
    OncologyDiagnosisDetails,
    PatientDiagnosis,
)
from diagnosis.services import (
    apply_pathchart_validation_to_details,
    build_diagnosis_preview,
    record_audit_diff,
    snapshot_diagnosis_state,
    update_clinical_status,
)
from patients.models import Patient
from terminology.models import (
    AnatomicalSite,
    AnatomicalSubsite,
    ClinicalStatus,
    DiagnosticCertainty,
    HistologyTerm,
    HistopathologyAvailability,
    ICD11Entity,
    ICDOTopography,
)
from terminology.services.mapping_service import (
    get_approved_topography_candidates,
    get_approved_topography_for_location,
)


def _get_default_lookups():
    return {
        'certainty': DiagnosticCertainty.objects.filter(code='provisional').first()
        or DiagnosticCertainty.objects.filter(is_active=True).first(),
        'status': ClinicalStatus.objects.filter(code='active').first()
        or ClinicalStatus.objects.filter(is_active=True).first(),
        'availability': HistopathologyAvailability.objects.filter(code='pending').first()
        or HistopathologyAvailability.objects.filter(is_active=True).first(),
    }


@capability_required(can_enter_clinical)
def diagnosis_choose_category_view(request, mr_no):
    patient = get_object_or_404(Patient, mr_no=mr_no, soft_deleted=False)
    return render(request, 'diagnosis/diagnosis_choose_category.html', {'patient': patient})


def _populate_diagnosis_from_form(dx: PatientDiagnosis, form: DiagnosisEntryForm, user, is_new: bool):
    cd = form.cleaned_data
    ent = cd['icd11_entity']
    category = cd['diagnosis_category']

    dx.diagnosis_category = category
    dx.entry_workflow = cd.get('entry_workflow') or 'diagnosis_first'
    dx.icd11_entity = ent
    dx.selected_diagnosis_term = ent.clean_title
    dx.selected_icd11_code = ent.code
    dx.selected_icd11_version = ent.source_version
    dx.date_of_diagnosis = cd.get('date_of_diagnosis')
    dx.date_precision = cd.get('date_precision') or 'exact'
    dx.diagnostic_certainty = cd['diagnostic_certainty']
    dx.clinical_status = cd['clinical_status']
    dx.diagnosing_department = cd.get('diagnosing_department', '').strip()
    dx.diagnosing_clinician = cd.get('diagnosing_clinician', '').strip()
    dx.clinical_remarks = cd.get('clinical_remarks', '').strip()

    site = cd.get('primary_site')
    subsite = cd.get('anatomical_subsite')
    icdo_topo = cd.get('icdo_topography')
    override_reason = (cd.get('topography_override_reason') or '').strip()
    coding_status = 'unassigned'

    if category != PatientDiagnosis.CATEGORY_OTHER:
        approved_candidates = get_approved_topography_candidates(
            site.id if site else None,
            subsite.id if subsite else None,
        )
        if icdo_topo is None:
            # Populate ONLY from clinically approved, unambiguous local-to-official mapping
            if len(approved_candidates) == 1:
                icdo_topo = approved_candidates[0]
                coding_status = 'auto_mapped'
        else:
            if approved_candidates and icdo_topo.id not in {c.id for c in approved_candidates}:
                coding_status = 'overridden'
            elif approved_candidates and len(approved_candidates) == 1 and icdo_topo.id == approved_candidates[0].id:
                coding_status = 'auto_mapped'
            else:
                coding_status = 'direct_official'
    laterality = cd.get('laterality') or 'not_applicable'
    histo_term = cd.get('histology_term')
    integrated = cd.get('integrated_diagnosis', '').strip()

    preview = cd.get('generated_preview', '').strip()
    if not preview:
        preview = build_diagnosis_preview(
            category=category,
            icd11_title=ent.clean_title,
            site_name=site.site_name if site else '',
            subsite_name=subsite.subsite_name if subsite else '',
            topography_term=icdo_topo.clean_display_term if icdo_topo else '',
            laterality=laterality,
            histology_term=histo_term.histology_term if histo_term else '',
            integrated_diagnosis=integrated,
        )
    dx.generated_preview = preview[:700]
    dx.preview_confirmed = bool(cd.get('preview_confirmed'))

    if is_new:
        dx.created_by = user
        dx.created_by_name = user.username
    dx.last_modified_by = user
    dx.last_modified_by_name = user.username
    dx.full_clean()
    dx.save()

    bases = cd.get('bases_of_diagnosis')
    if bases is not None:
        dx.bases_of_diagnosis.set(bases)

    if category == PatientDiagnosis.CATEGORY_OTHER:
        # Remove oncology details if user switched an oncology diagnosis to Other Medical Condition
        OncologyDiagnosisDetails.objects.filter(diagnosis=dx).delete()
    else:
        details, det_created = OncologyDiagnosisDetails.objects.get_or_create(diagnosis=dx)
        prev_topo_id = None if det_created else details.icdo_topography_id
        prev_hist_id = None if det_created else details.histology_term_id
        prev_year = None if det_created else details.pathchart_diagnosis_year
        new_year = dx.date_of_diagnosis.year if dx.date_of_diagnosis else None
        coding_changed = (
            det_created
            or (prev_topo_id != (icdo_topo.id if icdo_topo else None))
            or (prev_hist_id != (histo_term.id if histo_term else None))
            or (prev_year != new_year)
        )
        details.primary_site = site
        details.anatomical_subsite = subsite
        details.icdo_topography = icdo_topo
        details.topography_coding_status = coding_status
        details.topography_override_reason = override_reason if coding_status == 'overridden' else ''
        details.laterality = laterality
        details.histopathology_availability = cd.get('histopathology_availability')
        details.histology_term = histo_term
        details.histological_grade = cd.get('histological_grade')
        details.grading_system_used = cd.get('grading_system_used', '').strip()
        details.integrated_diagnosis = integrated
        details.immunophenotypic_findings = cd.get('immunophenotypic_findings', '').strip()
        details.molecular_findings = cd.get('molecular_findings', '').strip()
        details.biopsy_date = cd.get('biopsy_date')
        details.histopathology_confirmation_date = cd.get('histopathology_confirmation_date')
        details.histopathology_report_ref = cd.get('histopathology_report_ref', '').strip()
        details.histopathology_report_text = cd.get('histopathology_report_text', '').strip()
        details.partial_pathology_findings = cd.get('partial_pathology_findings', '').strip()
        details.pathology_remarks = cd.get('pathology_remarks', '').strip()
        details.full_clean()
        details.save()
        apply_pathchart_validation_to_details(
            dx,
            details=details,
            user=user,
            trigger='live_entry' if is_new else 'edit',
            explicit_override=bool(cd.get('pathchart_override_confirmed')),
            override_reason=(cd.get('pathchart_override_reason') or '').strip(),
            override_justification=(cd.get('pathchart_override_justification') or '').strip(),
            coding_changed=coding_changed,
        )


@capability_required(can_enter_clinical)
def diagnosis_create_view(request, mr_no):
    patient = get_object_or_404(Patient, mr_no=mr_no, soft_deleted=False)
    category = request.GET.get('category', PatientDiagnosis.CATEGORY_SOLID)
    if category not in dict(PatientDiagnosis.CATEGORY_CHOICES):
        category = PatientDiagnosis.CATEGORY_SOLID
    workflow = request.GET.get('workflow', 'diagnosis_first')
    if workflow not in dict(PatientDiagnosis.WORKFLOW_CHOICES):
        workflow = 'diagnosis_first'

    defaults = _get_default_lookups()

    if request.method == 'POST':
        form = DiagnosisEntryForm(request.POST, user=request.user)
        if form.is_valid():
            with transaction.atomic():
                dx = PatientDiagnosis(patient=patient)
                _populate_diagnosis_from_form(dx, form, request.user, is_new=True)
                dx.refresh_from_db()
                DiagnosisStatusHistory.objects.create(
                    diagnosis=dx,
                    previous_status=None,
                    new_status=dx.clinical_status,
                    effective_date=dx.date_of_diagnosis or timezone.localdate(),
                    changed_by=request.user,
                    changed_by_name=request.user.username,
                    reason='Initial diagnosis entry',
                )
                record_audit_diff(
                    dx,
                    {},
                    snapshot_diagnosis_state(dx),
                    user=request.user,
                    reason='Initial diagnosis creation',
                )
            messages.success(request, f"Diagnosis '{dx.short_display}' saved.")
            if 'save_add_another' in request.POST:
                return redirect('diagnosis_choose_category', mr_no=patient.mr_no)
            if 'save_return_patient' in request.POST:
                return redirect(f"/patients/{patient.mr_no}/?tab=diagnoses")
            return redirect('diagnosis_detail', diagnosis_id=dx.diagnosis_id)
        category = request.POST.get('diagnosis_category', category)
        workflow = request.POST.get('entry_workflow', workflow)
    else:
        form = DiagnosisEntryForm(initial={
            'diagnosis_category': category,
            'entry_workflow': workflow,
            'date_of_diagnosis': date.today(),
            'date_precision': 'exact',
            'diagnostic_certainty': defaults['certainty'].pk if defaults['certainty'] else None,
            'clinical_status': defaults['status'].pk if defaults['status'] else None,
            'histopathology_availability': defaults['availability'].pk if defaults['availability'] else None,
            'laterality': 'not_applicable',
        })

    selected_icd11 = None
    selected_histology = None
    selected_topography = None
    icd_id = form.data.get('icd11_entity_id') if form.is_bound else None
    if icd_id and str(icd_id).isdigit():
        selected_icd11 = ICD11Entity.objects.filter(pk=icd_id).first()
    hist_id = form.data.get('histology_term_id') if form.is_bound else None
    if hist_id and str(hist_id).isdigit():
        selected_histology = HistologyTerm.objects.select_related('histology_code__behaviour').filter(pk=hist_id).first()
    topo_id = form.data.get('icdo_topography_id') if form.is_bound else None
    if topo_id and str(topo_id).isdigit():
        selected_topography = ICDOTopography.objects.select_related('release').filter(pk=topo_id).first()

    return render(request, 'diagnosis/diagnosis_form.html', {
        'patient': patient,
        'form': form,
        'is_edit': False,
        'category': category,
        'workflow': workflow,
        'selected_icd11': selected_icd11,
        'selected_histology': selected_histology,
        'selected_topography': selected_topography,
        'can_override_pathchart': can_override_pathchart(request.user),
    })


@capability_required(can_enter_clinical)
def diagnosis_edit_view(request, diagnosis_id):
    dx = get_object_or_404(
        PatientDiagnosis.objects.select_related(
            'patient', 'icd11_entity', 'diagnostic_certainty', 'clinical_status',
            'oncology_details__primary_site', 'oncology_details__anatomical_subsite',
            'oncology_details__icdo_topography__release',
            'oncology_details__histology_term__histology_code__behaviour',
            'oncology_details__histopathology_availability', 'oncology_details__histological_grade',
            'oncology_details__pathchart_release',
        ),
        pk=diagnosis_id,
    )
    patient = dx.patient
    details = getattr(dx, 'oncology_details', None)

    if request.method == 'POST':
        form = DiagnosisEntryForm(request.POST, instance=dx, user=request.user)
        if form.is_valid():
            before = snapshot_diagnosis_state(dx)
            prev_status = dx.clinical_status
            with transaction.atomic():
                _populate_diagnosis_from_form(dx, form, request.user, is_new=False)
                dx.refresh_from_db()
                after = snapshot_diagnosis_state(dx)
                reason = form.cleaned_data.get('modification_reason') or 'Diagnosis updated'
                record_audit_diff(dx, before, after, user=request.user, reason=reason)
                if prev_status.pk != dx.clinical_status.pk:
                    DiagnosisStatusHistory.objects.create(
                        diagnosis=dx,
                        previous_status=prev_status,
                        new_status=dx.clinical_status,
                        effective_date=timezone.localdate(),
                        changed_by=request.user,
                        changed_by_name=request.user.username,
                        reason=reason,
                    )
            messages.success(request, 'Diagnosis updated and audit history recorded.')
            if 'save_add_another' in request.POST:
                return redirect('diagnosis_choose_category', mr_no=patient.mr_no)
            if 'save_return_patient' in request.POST:
                return redirect(f"/patients/{patient.mr_no}/?tab=diagnoses")
            return redirect('diagnosis_detail', diagnosis_id=dx.diagnosis_id)
        category = request.POST.get('diagnosis_category', dx.diagnosis_category)
        workflow = request.POST.get('entry_workflow', dx.entry_workflow)
    else:
        initial = {
            'diagnosis_category': dx.diagnosis_category,
            'entry_workflow': dx.entry_workflow,
            'icd11_entity_id': dx.icd11_entity_id,
            'selected_diagnosis_term': dx.selected_diagnosis_term,
            'date_of_diagnosis': dx.date_of_diagnosis,
            'date_precision': dx.date_precision,
            'diagnostic_certainty': dx.diagnostic_certainty_id,
            'clinical_status': dx.clinical_status_id,
            'bases_of_diagnosis': list(dx.bases_of_diagnosis.values_list('pk', flat=True)),
            'diagnosing_department': dx.diagnosing_department,
            'diagnosing_clinician': dx.diagnosing_clinician,
            'clinical_remarks': dx.clinical_remarks,
            'generated_preview': dx.generated_preview,
            'preview_confirmed': dx.preview_confirmed,
        }
        if details:
            initial.update({
                'primary_site': details.primary_site_id,
                'anatomical_subsite': details.anatomical_subsite_id,
                'icdo_topography_id': details.icdo_topography_id,
                'topography_override_reason': details.topography_override_reason,
                'laterality': details.laterality,
                'histopathology_availability': details.histopathology_availability_id,
                'histology_term_id': details.histology_term_id,
                'histological_grade': details.histological_grade_id,
                'grading_system_used': details.grading_system_used,
                'integrated_diagnosis': details.integrated_diagnosis,
                'immunophenotypic_findings': details.immunophenotypic_findings,
                'molecular_findings': details.molecular_findings,
                'biopsy_date': details.biopsy_date,
                'histopathology_confirmation_date': details.histopathology_confirmation_date,
                'histopathology_report_ref': details.histopathology_report_ref,
                'histopathology_report_text': details.histopathology_report_text,
                'partial_pathology_findings': details.partial_pathology_findings,
                'pathology_remarks': details.pathology_remarks,
                'pathchart_override_confirmed': details.pathchart_is_overridden,
                'pathchart_override_reason': details.pathchart_override_reason,
                'pathchart_override_justification': details.pathchart_override_justification,
            })
        form = DiagnosisEntryForm(initial=initial, instance=dx, user=request.user)
        category = dx.diagnosis_category
        workflow = dx.entry_workflow

    selected_icd11 = dx.icd11_entity
    selected_histology = details.histology_term if details else None
    selected_topography = details.icdo_topography if details else None
    if form.is_bound:
        icd_id = form.data.get('icd11_entity_id')
        if icd_id and str(icd_id).isdigit():
            selected_icd11 = ICD11Entity.objects.filter(pk=icd_id).first()
        hist_id = form.data.get('histology_term_id')
        if hist_id and str(hist_id).isdigit():
            selected_histology = HistologyTerm.objects.select_related('histology_code__behaviour').filter(pk=hist_id).first()
        topo_id = form.data.get('icdo_topography_id')
        if topo_id and str(topo_id).isdigit():
            selected_topography = ICDOTopography.objects.select_related('release').filter(pk=topo_id).first()

    return render(request, 'diagnosis/diagnosis_form.html', {
        'patient': patient,
        'diagnosis': dx,
        'form': form,
        'is_edit': True,
        'category': category,
        'workflow': workflow,
        'selected_icd11': selected_icd11,
        'selected_histology': selected_histology,
        'selected_topography': selected_topography,
        'can_override_pathchart': can_override_pathchart(request.user),
    })


@capability_required(can_view_patients)
def diagnosis_detail_view(request, diagnosis_id):
    dx = get_object_or_404(
        PatientDiagnosis.objects.select_related(
            'patient', 'icd11_entity', 'diagnostic_certainty', 'clinical_status',
            'oncology_details__primary_site', 'oncology_details__anatomical_subsite',
            'oncology_details__icdo_topography__release',
            'oncology_details__histology_term', 'oncology_details__histology_code__behaviour',
            'oncology_details__histopathology_availability', 'oncology_details__histological_grade',
            'oncology_details__pathchart_release', 'oncology_details__pathchart_overridden_by',
            'oncology_details__pathchart_reviewed_by',
        ).prefetch_related(
            'bases_of_diagnosis',
            'outgoing_relationships__target_diagnosis',
            'incoming_relationships__source_diagnosis',
            'treatment_links',
            'pathchart_snapshots',
        ),
        pk=diagnosis_id,
    )
    return render(request, 'diagnosis/diagnosis_detail.html', {
        'dx': dx,
        'patient': dx.patient,
        'details': getattr(dx, 'oncology_details', None),
        'outgoing_rels': dx.outgoing_relationships.filter(is_active=True),
        'incoming_rels': dx.incoming_relationships.filter(is_active=True),
        'pathchart_snapshots': dx.pathchart_snapshots.all()[:10],
        'can_review_coding': can_review_coding_discrepancies(request.user),
    })


@capability_required(can_view_patients)
def diagnosis_history_view(request, diagnosis_id):
    dx = get_object_or_404(PatientDiagnosis.objects.select_related('patient'), pk=diagnosis_id)
    audit_entries = dx.audit_history.all()
    status_entries = dx.status_history.select_related('previous_status', 'new_status').all()
    pathchart_snapshots = dx.pathchart_snapshots.select_related('pathchart_release').all()
    return render(request, 'diagnosis/diagnosis_history.html', {
        'dx': dx,
        'patient': dx.patient,
        'audit_entries': audit_entries,
        'status_entries': status_entries,
        'pathchart_snapshots': pathchart_snapshots,
    })


@capability_required(can_enter_clinical)
def diagnosis_status_update_view(request, diagnosis_id):
    dx = get_object_or_404(PatientDiagnosis.objects.select_related('patient', 'clinical_status'), pk=diagnosis_id)
    if request.method == 'POST':
        form = ClinicalStatusUpdateForm(request.POST)
        if form.is_valid():
            update_clinical_status(
                dx,
                new_status=form.cleaned_data['clinical_status'],
                effective_date=form.cleaned_data['effective_date'],
                reason=form.cleaned_data['reason'],
                user=request.user,
            )
            messages.success(request, f"Clinical status updated to '{dx.clinical_status.name}'.")
            return redirect('diagnosis_detail', diagnosis_id=dx.diagnosis_id)
    else:
        form = ClinicalStatusUpdateForm(initial={
            'clinical_status': dx.clinical_status_id,
            'effective_date': timezone.localdate(),
        })
    return render(request, 'diagnosis/diagnosis_status_update.html', {
        'dx': dx,
        'patient': dx.patient,
        'form': form,
    })


@capability_required(can_enter_clinical)
def diagnosis_relationship_create_view(request, diagnosis_id):
    dx = get_object_or_404(PatientDiagnosis.objects.select_related('patient'), pk=diagnosis_id)
    if request.method == 'POST':
        form = DiagnosisRelationshipForm(request.POST, source_diagnosis=dx)
        if form.is_valid():
            rel = form.save(commit=False)
            rel.created_by = request.user
            try:
                rel.save()
                messages.success(request, 'Diagnosis relationship added.')
                return redirect('diagnosis_detail', diagnosis_id=dx.diagnosis_id)
            except ValidationError as exc:
                for field, errs in exc.message_dict.items():
                    for e in errs:
                        form.add_error(field if field in form.fields else None, e)
    else:
        form = DiagnosisRelationshipForm(source_diagnosis=dx)

    return render(request, 'diagnosis/diagnosis_relationship_form.html', {
        'dx': dx,
        'patient': dx.patient,
        'form': form,
    })


@capability_required(can_enter_clinical)
@require_POST
def diagnosis_relationship_deactivate_view(request, rel_id):
    rel = get_object_or_404(DiagnosisRelationship, pk=rel_id)
    rel.is_active = False
    rel.save(update_fields=['is_active'])
    messages.info(request, 'Diagnosis relationship marked inactive.')
    return redirect('diagnosis_detail', diagnosis_id=rel.source_diagnosis_id)


@capability_required(can_enter_clinical)
def diagnosis_inactivate_view(request, diagnosis_id):
    """Soft-inactivate an erroneous diagnosis without destructive deletion."""
    dx = get_object_or_404(PatientDiagnosis.objects.select_related('patient'), pk=diagnosis_id)
    if request.method == 'POST':
        form = DiagnosisInactivateForm(request.POST)
        if form.is_valid():
            before = snapshot_diagnosis_state(dx)
            reason = form.cleaned_data['inactivation_reason']
            dx.is_active = False
            dx.inactivation_reason = reason
            dx.last_modified_by = request.user
            dx.last_modified_by_name = request.user.username
            dx.save(update_fields=['is_active', 'inactivation_reason', 'last_modified_by', 'last_modified_by_name', 'last_modified_at'])
            record_audit_diff(dx, before, snapshot_diagnosis_state(dx), user=request.user, reason=reason)
            messages.warning(request, 'Diagnosis marked inactive (record preserved in audit history).')
            return redirect(f"/patients/{dx.patient_id}/?tab=diagnoses")
    else:
        form = DiagnosisInactivateForm()
    return render(request, 'diagnosis/diagnosis_inactivate.html', {
        'dx': dx,
        'patient': dx.patient,
        'form': form,
    })


@login_required
@require_GET
def diagnosis_preview_api(request):
    category = request.GET.get('category', PatientDiagnosis.CATEGORY_SOLID)
    icd11_id = request.GET.get('icd11_entity_id')
    site_id = request.GET.get('primary_site_id')
    subsite_id = request.GET.get('anatomical_subsite_id')
    topo_id = request.GET.get('icdo_topography_id')
    laterality = request.GET.get('laterality', '')
    hist_id = request.GET.get('histology_term_id')
    integrated = request.GET.get('integrated_diagnosis', '')

    icd11_title = ''
    if icd11_id and icd11_id.isdigit():
        ent = ICD11Entity.objects.filter(pk=icd11_id).first()
        icd11_title = ent.clean_title if ent else ''

    site_name = ''
    if site_id and site_id.isdigit():
        s = AnatomicalSite.objects.filter(pk=site_id).first()
        site_name = s.site_name if s else ''

    subsite_name = ''
    if subsite_id and subsite_id.isdigit():
        sub = AnatomicalSubsite.objects.filter(pk=subsite_id).first()
        subsite_name = sub.subsite_name if sub else ''

    topo_term = ''
    if topo_id and topo_id.isdigit():
        tp = ICDOTopography.objects.filter(pk=topo_id).first()
        topo_term = tp.clean_display_term if tp else ''

    hist_term = ''
    if hist_id and hist_id.isdigit():
        ht = HistologyTerm.objects.filter(pk=hist_id).first()
        hist_term = ht.histology_term if ht else ''

    preview = build_diagnosis_preview(
        category=category,
        icd11_title=icd11_title,
        site_name=site_name,
        subsite_name=subsite_name,
        topography_term=topo_term,
        laterality=laterality,
        histology_term=hist_term,
        integrated_diagnosis=integrated,
    )
    return JsonResponse({'preview': preview})


@capability_required(can_enter_clinical)
def diagnosis_retrospective_coding_view(request, diagnosis_id):
    """Controlled retrospective ICD-O topography coding preserving original diagnosis date and audit history."""
    dx = get_object_or_404(
        PatientDiagnosis.objects.select_related('patient', 'oncology_details__icdo_topography__release'),
        pk=diagnosis_id,
    )
    if not dx.is_oncological:
        messages.error(request, 'Retrospective oncology topography coding applies only to oncological diagnoses.')
        return redirect('diagnosis_detail', diagnosis_id=dx.diagnosis_id)

    details, _ = OncologyDiagnosisDetails.objects.get_or_create(diagnosis=dx)
    if request.method == 'POST':
        form = RetrospectiveCodingForm(request.POST)
        if form.is_valid():
            before = snapshot_diagnosis_state(dx)
            new_topo = form.cleaned_data['icdo_topography']
            reason = form.cleaned_data['reason']
            with transaction.atomic():
                details.icdo_topography = new_topo
                details.topography_coding_status = 'retrospective_corrected'
                details.topography_override_reason = ''
                details.full_clean()
                details.save()
                apply_pathchart_validation_to_details(
                    dx,
                    details=details,
                    user=request.user,
                    trigger='coding_review',
                )
                dx.last_modified_by = request.user
                dx.last_modified_by_name = request.user.username
                dx.save(update_fields=['last_modified_by', 'last_modified_by_name', 'last_modified_at'])
                dx.refresh_from_db()
                record_audit_diff(
                    dx,
                    before,
                    snapshot_diagnosis_state(dx),
                    user=request.user,
                    reason=f"Retrospective coding: {reason}",
                )
            messages.success(request, f"Retrospective ICD-O topography updated to {new_topo.code} ({new_topo.clean_display_term}).")
            return redirect('diagnosis_detail', diagnosis_id=dx.diagnosis_id)
    else:
        form = RetrospectiveCodingForm(initial={'icdo_topography_id': details.icdo_topography_id})

    selected_topography = details.icdo_topography
    if form.is_bound and form.data.get('icdo_topography_id', '').isdigit():
        selected_topography = ICDOTopography.objects.select_related('release').filter(pk=form.data['icdo_topography_id']).first()

    return render(request, 'diagnosis/diagnosis_retrospective_coding.html', {
        'dx': dx,
        'patient': dx.patient,
        'details': details,
        'form': form,
        'selected_topography': selected_topography,
    })


def _pseudonymize_patient_id(raw_id: str) -> str:
    digest = hashlib.sha256(f"{settings.SECRET_KEY}:{raw_id}".encode('utf-8')).hexdigest()[:10].upper()
    return f"PT-{digest}"


@capability_required(can_review_coding_discrepancies)
def coding_review_dashboard_view(request):
    """Registrar & clinical Cancer PathCHART coding discrepancy review worklist."""
    status_filter = request.GET.get('status', 'flagged')
    review_filter = request.GET.get('review_status', '').strip()
    year_filter = request.GET.get('year', '').strip()
    override_only = request.GET.get('override_only') == '1'

    qs = (
        PatientDiagnosis.objects.filter(is_active=True)
        .exclude(diagnosis_category=PatientDiagnosis.CATEGORY_OTHER)
        .select_related(
            'patient',
            'diagnostic_certainty',
            'clinical_status',
            'oncology_details__icdo_topography',
            'oncology_details__histology_code',
            'oncology_details__pathchart_release',
            'oncology_details__pathchart_overridden_by',
            'oncology_details__pathchart_reviewed_by',
        )
        .order_by('-oncology_details__pathchart_validated_at', '-date_of_diagnosis')
    )
    if status_filter == 'flagged':
        qs = qs.filter(
            oncology_details__pathchart_interpreted_status__in=(
                'impossible', 'unlikely', 'not_yet_reviewed', 'missing_combination', 'release_unavailable'
            )
        )
    elif status_filter and status_filter != 'all':
        qs = qs.filter(oncology_details__pathchart_interpreted_status=status_filter)

    if review_filter:
        qs = qs.filter(oncology_details__pathchart_review_status=review_filter)
    if year_filter and year_filter.isdigit():
        qs = qs.filter(oncology_details__pathchart_diagnosis_year=int(year_filter))
    if override_only:
        qs = qs.filter(oncology_details__pathchart_is_overridden=True)

    counts = {
        'impossible': PatientDiagnosis.objects.filter(
            is_active=True, oncology_details__pathchart_interpreted_status='impossible'
        ).count(),
        'unlikely': PatientDiagnosis.objects.filter(
            is_active=True, oncology_details__pathchart_interpreted_status='unlikely'
        ).count(),
        'pending_review': PatientDiagnosis.objects.filter(
            is_active=True, oncology_details__pathchart_review_status='pending_review'
        ).count(),
        'overridden': PatientDiagnosis.objects.filter(
            is_active=True, oncology_details__pathchart_is_overridden=True
        ).count(),
    }

    return render(request, 'diagnosis/coding_review_dashboard.html', {
        'diagnoses': qs[:200],
        'counts': counts,
        'status_filter': status_filter,
        'review_filter': review_filter,
        'year_filter': year_filter,
        'override_only': override_only,
        'review_choices': OncologyDiagnosisDetails.PATHCHART_REVIEW_CHOICES,
    })


@capability_required(can_review_coding_discrepancies)
def diagnosis_coding_review_action_view(request, diagnosis_id):
    dx = get_object_or_404(
        PatientDiagnosis.objects.select_related(
            'patient',
            'oncology_details__pathchart_release',
            'oncology_details__icdo_topography',
            'oncology_details__histology_code',
        ),
        pk=diagnosis_id,
    )
    details = getattr(dx, 'oncology_details', None)
    if not details:
        messages.error(request, 'Oncology details required for PathCHART coding review.')
        return redirect('diagnosis_detail', diagnosis_id=dx.diagnosis_id)

    if request.method == 'POST':
        form = PathchartCodingReviewForm(request.POST)
        if form.is_valid():
            before = snapshot_diagnosis_state(dx)
            new_rev = form.cleaned_data['review_status']
            notes = form.cleaned_data['review_notes'].strip()
            with transaction.atomic():
                details.pathchart_review_status = new_rev
                details.pathchart_review_notes = notes
                details.pathchart_reviewed_by = request.user
                details.pathchart_reviewed_at = timezone.now()
                details.save(update_fields=[
                    'pathchart_review_status',
                    'pathchart_review_notes',
                    'pathchart_reviewed_by',
                    'pathchart_reviewed_at',
                ])
                DiagnosisPathchartSnapshot.objects.create(
                    diagnosis=dx,
                    topography_code=details.selected_topography_code or '',
                    morphology_code=details.selected_morphology_code or '',
                    behaviour_code=details.selected_behaviour_code or '',
                    diagnosis_year=details.pathchart_diagnosis_year,
                    pathchart_release=details.pathchart_release,
                    release_version_snapshot=(
                        details.pathchart_release.release_version if details.pathchart_release_id else ''
                    ),
                    full_key=details.pathchart_full_key or '',
                    raw_status_code=details.pathchart_raw_status or '',
                    interpreted_status=details.pathchart_interpreted_status,
                    registry_discrepancy_status=details.registry_discrepancy_status,
                    validation_trigger='coding_review',
                    is_overridden=details.pathchart_is_overridden,
                    override_reason=details.pathchart_override_reason,
                    override_justification=details.pathchart_override_justification,
                    overridden_by_name=(
                        details.pathchart_overridden_by.username
                        if details.pathchart_overridden_by_id else ''
                    ),
                    review_status=details.pathchart_review_status,
                    review_notes=notes,
                    reviewed_by_name=request.user.username,
                    validated_by=request.user,
                    validated_by_name=request.user.username,
                )
                dx.refresh_from_db()
                record_audit_diff(
                    dx,
                    before,
                    snapshot_diagnosis_state(dx),
                    user=request.user,
                    reason=f"PathCHART Coding Review ({new_rev}): {notes[:180]}",
                )
            messages.success(request, f"Recorded Cancer PathCHART coding review status: {details.get_pathchart_review_status_display()}.")
            return redirect('diagnosis_detail', diagnosis_id=dx.diagnosis_id)
    else:
        form = PathchartCodingReviewForm(initial={
            'review_status': details.pathchart_review_status if details.pathchart_review_status != 'not_required' else 'verified_override',
            'review_notes': details.pathchart_review_notes,
        })

    return render(request, 'diagnosis/diagnosis_coding_review.html', {
        'dx': dx,
        'patient': dx.patient,
        'details': details,
        'form': form,
    })


def _serialize_export_row(d: PatientDiagnosis, deidentified: bool) -> dict:
    det = getattr(d, 'oncology_details', None)
    rel = next((r for r in d.outgoing_relationships.all() if r.is_active), None)
    topo = det.icdo_topography if det else None
    topo_release = topo.release if topo else None
    patient_id = _pseudonymize_patient_id(str(d.patient_id)) if deidentified else str(d.patient_id)
    return {
        'diagnosis_identifier': str(d.diagnosis_uid),
        'diagnosis_id': d.diagnosis_id,
        'patient_identifier': patient_id,
        'export_mode': 'deidentified' if deidentified else 'identifiable',
        'diagnosis_category': d.get_diagnosis_category_display(),
        'icd11_code': d.selected_icd11_code,
        'icd11_diagnosis_title': d.selected_diagnosis_term,
        'icd11_release': d.selected_icd11_version,
        'primary_anatomical_site': det.primary_site.site_name if (det and det.primary_site_id) else '',
        'anatomical_subsite': det.anatomical_subsite.subsite_name if (det and det.anatomical_subsite_id) else '',
        'icdo_topography_code': det.selected_topography_code if det else '',
        'icdo_topography_dotless_code': (
            topo.dotless_code if topo else (det.selected_topography_code.replace('.', '') if (det and det.selected_topography_code) else '')
        ),
        'icdo_topography_term': det.selected_topography_term if det else '',
        'topography_classification_edition': (
            f"ICD-O-{topo_release.edition} Rev.{topo_release.revision}".strip()
            if topo_release and topo_release.edition else ''
        ),
        'topography_release_version': det.selected_topography_version if det else '',
        'topography_coding_status': det.get_topography_coding_status_display() if det else '',
        'laterality': det.get_laterality_display() if det else '',
        'selected_histology_term': det.selected_histology_term_text if det else '',
        'morphology_code': det.selected_morphology_code if det else '',
        'behaviour_code': det.selected_behaviour_code if det else '',
        'combined_morphology_behaviour': det.selected_combined_code if det else '',
        'histology_release_version': det.selected_histology_version if det else '',
        'histological_grade': det.histological_grade.name if (det and det.histological_grade_id) else '',
        'histopathology_availability': (
            det.histopathology_availability.name if (det and det.histopathology_availability_id) else ''
        ),
        'date_of_diagnosis': d.date_of_diagnosis.isoformat() if d.date_of_diagnosis else '',
        'diagnosis_year': d.date_of_diagnosis.year if d.date_of_diagnosis else (det.pathchart_diagnosis_year if det else ''),
        'diagnostic_certainty': d.diagnostic_certainty.name,
        'clinical_status': d.clinical_status.name,
        'is_independent_primary_malignancy': d.is_independent_primary_malignancy,
        'related_diagnosis_identifier': str(rel.target_diagnosis.diagnosis_uid) if rel else '',
        'relationship_type': rel.get_relationship_type_display() if rel else '',
        'pathchart_release_version': (
            det.pathchart_release.release_version if (det and det.pathchart_release_id) else (det.pathchart_validation_source if det else '')
        ),
        'pathchart_classification_edition': (
            f"ICD-O-{det.pathchart_target_edition}"
            if (det and det.pathchart_target_edition)
            else (f"ICD-O-{det.pathchart_release.target_icdo_edition}" if (det and det.pathchart_release_id and det.pathchart_release.target_icdo_edition) else '')
        ),
        'pathchart_interpretation_version': det.pathchart_interpretation_version if det else '',
        'pathchart_full_key': det.pathchart_full_key if det else '',
        'pathchart_raw_status': det.pathchart_raw_status if det else '',
        'pathchart_interpreted_status': det.pathchart_interpreted_status if det else '',
        'pathchart_override_flag': bool(det.pathchart_is_overridden) if det else False,
        'pathchart_override_reason': det.get_pathchart_override_reason_display() if (det and det.pathchart_override_reason) else '',
        'pathchart_override_justification': (
            '[REDACTED IN DE-IDENTIFIED EXPORT]'
            if (deidentified and det and det.pathchart_override_justification)
            else (det.pathchart_override_justification if det else '')
        ),
        'pathchart_review_status': det.get_pathchart_review_status_display() if det else '',
        'registry_discrepancy_status': det.registry_discrepancy_status if det else '',
    }


EXPORT_FIELDNAMES = [
    'diagnosis_identifier', 'diagnosis_id', 'patient_identifier', 'export_mode',
    'diagnosis_category', 'icd11_code', 'icd11_diagnosis_title', 'icd11_release',
    'primary_anatomical_site', 'anatomical_subsite', 'icdo_topography_code',
    'icdo_topography_dotless_code', 'icdo_topography_term',
    'topography_classification_edition', 'topography_release_version',
    'topography_coding_status', 'laterality', 'selected_histology_term',
    'morphology_code', 'behaviour_code', 'combined_morphology_behaviour',
    'histology_release_version', 'histological_grade', 'histopathology_availability',
    'date_of_diagnosis', 'diagnosis_year', 'diagnostic_certainty', 'clinical_status',
    'is_independent_primary_malignancy', 'related_diagnosis_identifier',
    'relationship_type', 'pathchart_release_version', 'pathchart_classification_edition',
    'pathchart_interpretation_version', 'pathchart_full_key',
    'pathchart_raw_status', 'pathchart_interpreted_status',
    'pathchart_override_flag', 'pathchart_override_reason',
    'pathchart_override_justification', 'pathchart_review_status',
    'registry_discrepancy_status',
]


@capability_required(can_export_research)
def research_export_view(request):
    """Structured clinical & cancer registry export with streaming CSV, de-identification, and audit logging."""
    qs = (
        PatientDiagnosis.objects.filter(is_active=True)
        .select_related(
            'patient',
            'icd11_entity',
            'diagnostic_certainty',
            'clinical_status',
            'oncology_details__primary_site',
            'oncology_details__anatomical_subsite',
            'oncology_details__icdo_topography__release',
            'oncology_details__histopathology_availability',
            'oncology_details__histology_term',
            'oncology_details__histology_code',
            'oncology_details__histological_grade',
            'oncology_details__pathchart_release',
        )
        .prefetch_related('outgoing_relationships__target_diagnosis')
        .order_by('-date_of_diagnosis', 'diagnosis_id')
    )

    category = request.GET.get('category', '').strip()
    icd_code = request.GET.get('icd_code', '').strip()
    topo_code = request.GET.get('topo_code', '').strip()
    site_id = request.GET.get('site_id', '').strip()
    status_id = request.GET.get('status_id', '').strip()
    certainty_id = request.GET.get('certainty_id', '').strip()
    primary_only = request.GET.get('primary_only') == '1'
    pathchart_status = request.GET.get('pathchart_status', '').strip()
    mode = request.GET.get('mode', 'identifiable').strip().lower()
    if mode not in ('identifiable', 'deidentified'):
        mode = 'identifiable'
    deidentified = (mode == 'deidentified')
    if not deidentified and not can_export_identifiable(request.user):
        raise PermissionDenied('You do not have permission to export patient-identifiable data; use deidentified mode.')

    fmt = request.GET.get('format', '').strip().lower()

    if category:
        qs = qs.filter(diagnosis_category=category)
    if icd_code:
        qs = qs.filter(selected_icd11_code__istartswith=icd_code)
    if topo_code:
        qs = qs.filter(oncology_details__selected_topography_code__istartswith=topo_code)
    if site_id and site_id.isdigit():
        qs = qs.filter(oncology_details__primary_site_id=int(site_id))
    if status_id and status_id.isdigit():
        qs = qs.filter(clinical_status_id=int(status_id))
    if certainty_id and certainty_id.isdigit():
        qs = qs.filter(diagnostic_certainty_id=int(certainty_id))
    if pathchart_status:
        qs = qs.filter(oncology_details__pathchart_interpreted_status=pathchart_status)

    def iter_filtered():
        for d in qs.iterator(chunk_size=500):
            if primary_only and not d.is_independent_primary_malignancy:
                continue
            yield _serialize_export_row(d, deidentified=deidentified)

    if fmt == 'csv':
        exported_count = 0

        def csv_stream():
            nonlocal exported_count
            buf = io.StringIO()
            writer = csv.DictWriter(buf, fieldnames=EXPORT_FIELDNAMES)
            writer.writeheader()
            yield buf.getvalue()
            buf.seek(0)
            buf.truncate(0)
            for row in iter_filtered():
                exported_count += 1
                writer.writerow(row)
                yield buf.getvalue()
                buf.seek(0)
                buf.truncate(0)
            AuditLog.objects.create(
                username=request.user.username,
                full_name=request.user.get_full_name(),
                action='EXPORT',
                table_affected='dx_patient_diagnosis',
                record_ref=f"csv:{mode}",
                notes=f"Exported {exported_count} diagnosis record(s) [filters: cat={category}, icd={icd_code}, topo={topo_code}, primary_only={primary_only}]",
            )

        response = StreamingHttpResponse(csv_stream(), content_type='text/csv')
        fname = f"oncology_diagnoses_{mode}.csv"
        response['Content-Disposition'] = f'attachment; filename="{fname}"'
        return response

    if fmt == 'json':
        results = list(iter_filtered())
        AuditLog.objects.create(
            username=request.user.username,
            full_name=request.user.get_full_name(),
            action='EXPORT',
            table_affected='dx_patient_diagnosis',
            record_ref=f"json:{mode}",
            notes=f"Exported {len(results)} diagnosis record(s) [filters: cat={category}, icd={icd_code}, topo={topo_code}, primary_only={primary_only}]",
        )
        return JsonResponse({'count': len(results), 'mode': mode, 'results': results})

    # Preview page: compute exact total count without truncating export, preview first 200 rows
    total_count = 0
    preview_rows = []
    for row in iter_filtered():
        total_count += 1
        if len(preview_rows) < 200:
            preview_rows.append(row)

    return render(request, 'diagnosis/research_export.html', {
        'rows': preview_rows,
        'total_count': total_count,
        'mode': mode,
        'can_identifiable': can_export_identifiable(request.user),
        'categories': PatientDiagnosis.CATEGORY_CHOICES,
        'sites': AnatomicalSite.objects.filter(is_active=True),
        'statuses': ClinicalStatus.objects.filter(is_active=True),
        'certainties': DiagnosticCertainty.objects.filter(is_active=True),
        'filters': {
            'category': category,
            'icd_code': icd_code,
            'topo_code': topo_code,
            'site_id': site_id,
            'status_id': status_id,
            'certainty_id': certainty_id,
            'pathchart_status': pathchart_status,
            'primary_only': primary_only,
            'mode': mode,
        },
        'pathchart_statuses': OncologyDiagnosisDetails.PATHCHART_STATUS_CHOICES,
    })
