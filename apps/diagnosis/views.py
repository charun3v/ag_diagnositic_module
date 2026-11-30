import csv
import json
from datetime import date

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from core.permissions import (
    can_enter_clinical,
    can_export_research,
    can_view_patients,
    capability_required,
)
from diagnosis.forms import (
    ClinicalStatusUpdateForm,
    DiagnosisEntryForm,
    DiagnosisInactivateForm,
    DiagnosisRelationshipForm,
)
from diagnosis.models import (
    DiagnosisRelationship,
    DiagnosisStatusHistory,
    OncologyDiagnosisDetails,
    PatientDiagnosis,
)
from diagnosis.services import (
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
        details, _ = OncologyDiagnosisDetails.objects.get_or_create(diagnosis=dx)
        details.primary_site = site
        details.anatomical_subsite = subsite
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
        form = DiagnosisEntryForm(request.POST)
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
    icd_id = form.data.get('icd11_entity_id') if form.is_bound else None
    if icd_id and str(icd_id).isdigit():
        selected_icd11 = ICD11Entity.objects.filter(pk=icd_id).first()
    hist_id = form.data.get('histology_term_id') if form.is_bound else None
    if hist_id and str(hist_id).isdigit():
        selected_histology = HistologyTerm.objects.select_related('histology_code__behaviour').filter(pk=hist_id).first()

    return render(request, 'diagnosis/diagnosis_form.html', {
        'patient': patient,
        'form': form,
        'is_edit': False,
        'category': category,
        'workflow': workflow,
        'selected_icd11': selected_icd11,
        'selected_histology': selected_histology,
    })


@capability_required(can_enter_clinical)
def diagnosis_edit_view(request, diagnosis_id):
    dx = get_object_or_404(
        PatientDiagnosis.objects.select_related(
            'patient', 'icd11_entity', 'diagnostic_certainty', 'clinical_status',
            'oncology_details__primary_site', 'oncology_details__anatomical_subsite',
            'oncology_details__histology_term__histology_code__behaviour',
            'oncology_details__histopathology_availability', 'oncology_details__histological_grade',
        ),
        pk=diagnosis_id,
    )
    patient = dx.patient
    details = getattr(dx, 'oncology_details', None)

    if request.method == 'POST':
        form = DiagnosisEntryForm(request.POST, instance=dx)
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
            })
        form = DiagnosisEntryForm(initial=initial, instance=dx)
        category = dx.diagnosis_category
        workflow = dx.entry_workflow

    selected_icd11 = dx.icd11_entity
    selected_histology = details.histology_term if details else None
    if form.is_bound:
        icd_id = form.data.get('icd11_entity_id')
        if icd_id and str(icd_id).isdigit():
            selected_icd11 = ICD11Entity.objects.filter(pk=icd_id).first()
        hist_id = form.data.get('histology_term_id')
        if hist_id and str(hist_id).isdigit():
            selected_histology = HistologyTerm.objects.select_related('histology_code__behaviour').filter(pk=hist_id).first()

    return render(request, 'diagnosis/diagnosis_form.html', {
        'patient': patient,
        'diagnosis': dx,
        'form': form,
        'is_edit': True,
        'category': category,
        'workflow': workflow,
        'selected_icd11': selected_icd11,
        'selected_histology': selected_histology,
    })


@capability_required(can_view_patients)
def diagnosis_detail_view(request, diagnosis_id):
    dx = get_object_or_404(
        PatientDiagnosis.objects.select_related(
            'patient', 'icd11_entity', 'diagnostic_certainty', 'clinical_status',
            'oncology_details__primary_site', 'oncology_details__anatomical_subsite',
            'oncology_details__histology_term', 'oncology_details__histology_code__behaviour',
            'oncology_details__histopathology_availability', 'oncology_details__histological_grade',
        ).prefetch_related(
            'bases_of_diagnosis',
            'outgoing_relationships__target_diagnosis',
            'incoming_relationships__source_diagnosis',
            'treatment_links',
        ),
        pk=diagnosis_id,
    )
    return render(request, 'diagnosis/diagnosis_detail.html', {
        'dx': dx,
        'patient': dx.patient,
        'details': getattr(dx, 'oncology_details', None),
        'outgoing_rels': dx.outgoing_relationships.filter(is_active=True),
        'incoming_rels': dx.incoming_relationships.filter(is_active=True),
    })


@capability_required(can_view_patients)
def diagnosis_history_view(request, diagnosis_id):
    dx = get_object_or_404(PatientDiagnosis.objects.select_related('patient'), pk=diagnosis_id)
    audit_entries = dx.audit_history.all()
    status_entries = dx.status_history.select_related('previous_status', 'new_status').all()
    return render(request, 'diagnosis/diagnosis_history.html', {
        'dx': dx,
        'patient': dx.patient,
        'audit_entries': audit_entries,
        'status_entries': status_entries,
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

    hist_term = ''
    if hist_id and hist_id.isdigit():
        ht = HistologyTerm.objects.filter(pk=hist_id).first()
        hist_term = ht.histology_term if ht else ''

    preview = build_diagnosis_preview(
        category=category,
        icd11_title=icd11_title,
        site_name=site_name,
        subsite_name=subsite_name,
        laterality=laterality,
        histology_term=hist_term,
        integrated_diagnosis=integrated,
    )
    return JsonResponse({'preview': preview})


@capability_required(can_export_research)
def research_export_view(request):
    """Structured clinical & cancer registry export with attribute filtering."""
    qs = (
        PatientDiagnosis.objects.filter(is_active=True)
        .select_related(
            'patient',
            'icd11_entity',
            'diagnostic_certainty',
            'clinical_status',
            'oncology_details__primary_site',
            'oncology_details__anatomical_subsite',
            'oncology_details__histology_term',
            'oncology_details__histology_code',
            'oncology_details__histological_grade',
        )
        .prefetch_related('outgoing_relationships')
    )

    category = request.GET.get('category', '').strip()
    icd_code = request.GET.get('icd_code', '').strip()
    site_id = request.GET.get('site_id', '').strip()
    status_id = request.GET.get('status_id', '').strip()
    certainty_id = request.GET.get('certainty_id', '').strip()
    primary_only = request.GET.get('primary_only') == '1'
    fmt = request.GET.get('format', '').strip().lower()

    if category:
        qs = qs.filter(diagnosis_category=category)
    if icd_code:
        qs = qs.filter(selected_icd11_code__istartswith=icd_code)
    if site_id and site_id.isdigit():
        qs = qs.filter(oncology_details__primary_site_id=int(site_id))
    if status_id and status_id.isdigit():
        qs = qs.filter(clinical_status_id=int(status_id))
    if certainty_id and certainty_id.isdigit():
        qs = qs.filter(diagnostic_certainty_id=int(certainty_id))

    records = list(qs[:2000])
    if primary_only:
        records = [d for d in records if d.is_independent_primary_malignancy]

    rows = []
    for d in records:
        det = getattr(d, 'oncology_details', None)
        rel = d.outgoing_relationships.filter(is_active=True).first()
        rows.append({
            'patient_identifier': d.patient_id,
            'diagnosis_identifier': str(d.diagnosis_uid),
            'diagnosis_id': d.diagnosis_id,
            'diagnosis_category': d.get_diagnosis_category_display(),
            'icd11_code': d.selected_icd11_code,
            'icd11_diagnosis_title': d.selected_diagnosis_term,
            'primary_anatomical_site': det.primary_site.site_name if (det and det.primary_site_id) else '',
            'anatomical_subsite': det.anatomical_subsite.subsite_name if (det and det.anatomical_subsite_id) else '',
            'laterality': det.get_laterality_display() if det else '',
            'selected_histology_term': det.selected_histology_term_text if det else '',
            'morphology_code': det.selected_morphology_code if det else '',
            'behaviour_code': det.selected_behaviour_code if det else '',
            'histological_grade': det.histological_grade.name if (det and det.histological_grade_id) else '',
            'date_of_diagnosis': d.date_of_diagnosis.isoformat() if d.date_of_diagnosis else '',
            'diagnostic_certainty': d.diagnostic_certainty.name,
            'clinical_status': d.clinical_status.name,
            'is_independent_primary_malignancy': d.is_independent_primary_malignancy,
            'related_diagnosis_identifier': str(rel.target_diagnosis.diagnosis_uid) if rel else '',
            'relationship_type': rel.get_relationship_type_display() if rel else '',
            'terminology_source_version': ' | '.join(filter(None, [d.selected_icd11_version, det.selected_histology_version if det else ''])),
        })

    if fmt == 'csv':
        response = HttpResponse(content_type='text/csv')
        response['Content-Disposition'] = 'attachment; filename="oncology_diagnoses_export.csv"'
        fieldnames = list(rows[0].keys()) if rows else [
            'patient_identifier', 'diagnosis_identifier', 'diagnosis_category',
            'icd11_code', 'icd11_diagnosis_title', 'primary_anatomical_site',
            'anatomical_subsite', 'laterality', 'selected_histology_term',
            'morphology_code', 'behaviour_code', 'histological_grade',
            'date_of_diagnosis', 'diagnostic_certainty', 'clinical_status',
            'is_independent_primary_malignancy', 'related_diagnosis_identifier',
            'relationship_type', 'terminology_source_version',
        ]
        writer = csv.DictWriter(response, fieldnames=fieldnames)
        writer.writeheader()
        for r in rows:
            writer.writerow(r)
        return response

    if fmt == 'json':
        return JsonResponse({'count': len(rows), 'results': rows})

    return render(request, 'diagnosis/research_export.html', {
        'rows': rows[:200],
        'total_count': len(rows),
        'categories': PatientDiagnosis.CATEGORY_CHOICES,
        'sites': AnatomicalSite.objects.filter(is_active=True),
        'statuses': ClinicalStatus.objects.filter(is_active=True),
        'certainties': DiagnosticCertainty.objects.filter(is_active=True),
        'filters': {
            'category': category,
            'icd_code': icd_code,
            'site_id': site_id,
            'status_id': status_id,
            'certainty_id': certainty_id,
            'primary_only': primary_only,
        },
    })
