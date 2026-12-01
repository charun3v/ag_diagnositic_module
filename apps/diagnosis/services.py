from django.db import transaction
from django.utils import timezone
from diagnosis.models import (
    PatientDiagnosis,
    OncologyDiagnosisDetails,
    DiagnosisAuditHistory,
    DiagnosisPathchartSnapshot,
    DiagnosisStatusHistory,
)
from terminology.models import CancerPathchartCombination
from terminology.services.pathchart_validator import (
    _derive_registry_status,
    validate_site_morphology_behaviour,
)


def get_patient_diagnoses_context(patient, status_filter: str = 'all') -> dict:
    """
    Build categorized diagnosis groups and counts for the Patient Details -> Diagnoses tab.
    """
    base_qs = (
        PatientDiagnosis.objects.filter(patient=patient)
        .select_related(
            'icd11_entity',
            'diagnostic_certainty',
            'clinical_status',
            'oncology_details__primary_site',
            'oncology_details__anatomical_subsite',
            'oncology_details__icdo_topography__parent_category',
            'oncology_details__histology_term',
            'oncology_details__histology_code__behaviour',
            'oncology_details__histopathology_availability',
            'oncology_details__histological_grade',
        )
        .prefetch_related('bases_of_diagnosis', 'outgoing_relationships__target_diagnosis')
    )

    all_list = list(base_qs)
    counts = {
        'all': len(all_list),
        'active': 0,
        'provisional': 0,
        'confirmed': 0,
        'inactive': 0,
        'remission': 0,
        'resolved': 0,
    }
    for d in all_list:
        if not d.is_active:
            counts['inactive'] += 1
        else:
            st = d.clinical_status.code
            if st == 'active':
                counts['active'] += 1
            elif st == 'inactive':
                counts['inactive'] += 1
            elif st == 'remission':
                counts['remission'] += 1
            elif st == 'resolved':
                counts['resolved'] += 1

        if d.is_active:
            cert = d.diagnostic_certainty.code
            if cert == 'provisional':
                counts['provisional'] += 1
            elif cert == 'confirmed':
                counts['confirmed'] += 1

    filtered = []
    for d in all_list:
        if status_filter == 'all':
            filtered.append(d)
        elif status_filter == 'inactive':
            if not d.is_active or d.clinical_status.code == 'inactive':
                filtered.append(d)
        elif status_filter == 'provisional':
            if d.is_active and d.diagnostic_certainty.code == 'provisional':
                filtered.append(d)
        elif status_filter == 'confirmed':
            if d.is_active and d.diagnostic_certainty.code == 'confirmed':
                filtered.append(d)
        elif status_filter in ('active', 'remission', 'resolved'):
            if d.is_active and d.clinical_status.code == status_filter:
                filtered.append(d)
        else:
            filtered.append(d)

    oncology_diagnoses = [d for d in filtered if d.is_oncological]
    other_diagnoses = [d for d in filtered if not d.is_oncological]
    primary_malignancy_count = sum(1 for d in all_list if d.is_independent_primary_malignancy)

    return {
        'oncology_diagnoses': oncology_diagnoses,
        'other_diagnoses': other_diagnoses,
        'status_filter': status_filter,
        'status_counts': counts,
        'primary_malignancy_count': primary_malignancy_count,
    }


def validate_basis_vs_histopathology(bases_qs, histo_availability, histology_term) -> list[str]:
    """
    Validate clinical consistency between Basis of Diagnosis selections
    and Histopathology Availability without blocking valid clinical workflows.
    """
    errors = []
    codes = {b.code for b in bases_qs} if bases_qs is not None else set()
    if 'not_established' in codes and len(codes) > 1:
        errors.append("Basis of diagnosis 'Not established' cannot be combined with other diagnostic bases.")
    if histo_availability and histo_availability.code == 'not_performed' and 'histopathological' in codes:
        errors.append("Basis of diagnosis cannot include 'Histopathological' when histopathology was Not performed.")
    if histo_availability and not histo_availability.allows_histology_selection and histology_term is not None:
        errors.append(
            f"A definitive histology term cannot be saved when histopathology availability is '{histo_availability.name}'."
        )
    return errors


def build_diagnosis_preview(
    *,
    category: str,
    icd11_title: str = '',
    site_name: str = '',
    subsite_name: str = '',
    topography_term: str = '',
    laterality: str = '',
    histology_term: str = '',
    integrated_diagnosis: str = '',
) -> str:
    """
    Generate a clean human-readable clinical preview string solely from clinician-selected fields.
    Does not fabricate anatomical site, laterality, or malignancy.
    """
    if category == PatientDiagnosis.CATEGORY_OTHER:
        return icd11_title.strip()

    lat_display = ''
    if laterality and laterality not in ('not_applicable', 'unknown'):
        lat_display = laterality.lower()

    effective_site = site_name or topography_term
    location_parts = []
    if lat_display and effective_site:
        location_parts.append(f"{lat_display} {effective_site}".strip())
    elif effective_site:
        location_parts.append(effective_site)
    if site_name and subsite_name and subsite_name.lower() != 'unspecified subsite':
        location_parts.append(subsite_name.lower())

    location_str = ", ".join(location_parts)
    base_name = icd11_title.strip() or integrated_diagnosis.strip()

    if integrated_diagnosis and integrated_diagnosis.strip() != base_name:
        hist_str = integrated_diagnosis.strip()
    elif histology_term:
        hist_str = histology_term.strip()
    else:
        hist_str = ''

    if base_name and location_str and hist_str:
        return f"{base_name} ({location_str}) — {hist_str}"
    if location_str and hist_str:
        return f"{location_str} — {hist_str}"
    if base_name and hist_str:
        return f"{base_name} — {hist_str}"
    if base_name and location_str:
        return f"{base_name} ({location_str})"
    return base_name or hist_str or location_str


def snapshot_diagnosis_state(dx: PatientDiagnosis) -> dict:
    """Capture auditable fields for diff comparison."""
    details = getattr(dx, 'oncology_details', None)
    return {
        'diagnosis_category': dx.get_diagnosis_category_display(),
        'icd11_diagnosis': f"{dx.selected_icd11_code} — {dx.selected_diagnosis_term}".strip(' —'),
        'date_of_diagnosis': str(dx.date_of_diagnosis or ''),
        'diagnostic_certainty': dx.diagnostic_certainty.name if dx.diagnostic_certainty_id else '',
        'clinical_status': dx.clinical_status.name if dx.clinical_status_id else '',
        'is_active': 'Active record' if dx.is_active else 'Inactive/Corrected',
        'primary_site': details.primary_site.site_name if (details and details.primary_site_id) else '',
        'anatomical_subsite': details.anatomical_subsite.subsite_name if (details and details.anatomical_subsite_id) else '',
        'icdo_topography': (
            f"{details.selected_topography_code} — {details.selected_topography_term}".strip(' —')
            if (details and details.selected_topography_code) else ''
        ),
        'topography_coding_status': details.get_topography_coding_status_display() if details else '',
        'laterality': details.get_laterality_display() if details else '',
        'histopathology_availability': (
            details.histopathology_availability.name
            if (details and details.histopathology_availability_id) else ''
        ),
        'histopathology': (
            f"{details.selected_histology_term_text} ({details.selected_combined_code})".strip()
            if (details and details.selected_histology_term_text) else ''
        ),
        'histological_grade': details.histological_grade.name if (details and details.histological_grade_id) else '',
        'integrated_diagnosis': details.integrated_diagnosis if details else '',
        'pathchart_status': (
            f"{details.pathchart_release.release_version if details.pathchart_release_id else 'N/A'}: "
            f"{details.pathchart_interpreted_status} (raw={details.pathchart_raw_status or 'N/A'})"
            if details else ''
        ),
        'registry_discrepancy_status': details.registry_discrepancy_status if details else '',
        'pathchart_override': (
            f"Overridden ({details.pathchart_override_reason})"
            if (details and details.pathchart_is_overridden) else ''
        ),
    }


@transaction.atomic
def apply_pathchart_validation_to_details(
    dx: PatientDiagnosis,
    *,
    details: OncologyDiagnosisDetails,
    user=None,
    trigger: str = 'live_entry',
    explicit_override: bool = False,
    override_reason: str = '',
    override_justification: str = '',
    preferred_release_id: int | None = None,
    coding_changed: bool | None = None,
    create_snapshot: bool = True,
) -> dict:
    """
    Evaluate Cancer PathCHART site-morphology-behaviour validity for OncologyDiagnosisDetails,
    enforce full stale-override/review invalidation across release/edition/interpretation/status changes,
    and record an immutable snapshot.
    - Never automatically revalidates historical diagnoses on unrelated clinical edits.
    - Never resets an already completed clinical review on unrelated clinical edits.
    - Never modifies pathology text, selected histology, or original diagnosis date.
    """
    user_obj = user if (user and getattr(user, 'is_authenticated', False)) else None
    user_name = user_obj.username if user_obj else 'system'

    prev_key = details.pathchart_full_key or ''
    prev_year = details.pathchart_diagnosis_year
    prev_rel_id = details.pathchart_release_id
    prev_edition = details.pathchart_target_edition or ''
    prev_interp_ver = details.pathchart_interpretation_version or ''
    prev_raw = details.pathchart_raw_status or ''
    prev_interp = details.pathchart_interpreted_status
    prev_override = details.pathchart_is_overridden

    # Determine whether underlying coded combination changed if caller didn't precompute
    if coding_changed is None:
        curr_dotless = (
            details.icdo_topography.dotless_code
            if details.icdo_topography_id else (details.selected_topography_code or '').replace('.', '')
        )
        curr_morph = (
            details.histology_code.morphology_code
            if details.histology_code_id else (details.selected_morphology_code or '')
        )
        curr_beh = (
            details.histology_code.behaviour_code
            if details.histology_code_id else (details.selected_behaviour_code or '')
        )
        curr_key = f"{curr_dotless}{curr_morph.zfill(4)}{curr_beh}" if (curr_dotless and curr_morph and curr_beh != '') else ''
        curr_year = dx.date_of_diagnosis.year if dx.date_of_diagnosis else None
        coding_changed = (curr_key != prev_key) or (curr_year != prev_year)

    # Preserve existing historical validation & completed clinical reviews during unrelated clinical edits
    if (
        trigger == 'edit'
        and not coding_changed
        and preferred_release_id is None
        and not explicit_override
        and details.pathchart_validated_at is not None
    ):
        return {
            'evaluated': False,
            'skipped_unrelated_edit': True,
            'interpreted_status': details.pathchart_interpreted_status,
            'raw_status_code': details.pathchart_raw_status,
            'release': details.pathchart_release,
            'release_version': details.pathchart_release.release_version if details.pathchart_release_id else '',
            'registry_discrepancy_status': details.registry_discrepancy_status,
            'full_key': details.pathchart_full_key,
        }

    eval_res = validate_site_morphology_behaviour(
        topography=details.icdo_topography,
        histology_code=details.histology_code,
        morphology_code=details.selected_morphology_code,
        behaviour_code=details.selected_behaviour_code,
        date_of_diagnosis=dx.date_of_diagnosis,
        diagnosis_category=dx.diagnosis_category,
        preferred_release_id=preferred_release_id,
        include_timeline=False,
    )

    new_key = eval_res.get('full_key', '')
    new_year = eval_res.get('diagnosis_year')
    new_interp = (
        'insufficient_data' if eval_res['interpreted_status'] == 'category_heading'
        else eval_res['interpreted_status']
    )
    new_raw = eval_res.get('raw_status_code', '')
    new_rel = eval_res.get('release')
    new_rel_id = new_rel.id if new_rel else None
    new_edition = (eval_res.get('target_icdo_edition') or (new_rel.target_icdo_edition if new_rel else '') or '')
    new_interp_ver = (
        eval_res.get('status_interpretation_version')
        or (new_rel.status_interpretation_version if new_rel else '')
        or ''
    )

    context_changed = (
        (prev_key != new_key)
        or (prev_year != new_year)
        or (prev_rel_id != new_rel_id)
        or (prev_edition != new_edition)
        or (prev_interp_ver != new_interp_ver)
        or (prev_raw != new_raw)
        or (prev_interp != new_interp)
    )

    details.pathchart_release = new_rel
    details.pathchart_diagnosis_year = new_year
    details.pathchart_full_key = new_key
    details.pathchart_raw_status = new_raw
    details.pathchart_interpreted_status = new_interp
    details.pathchart_validation_source = (
        new_rel.release_version if new_rel else eval_res.get('release_selection_reason', '')
    )
    details.pathchart_target_edition = new_edition
    details.pathchart_interpretation_version = new_interp_ver
    details.pathchart_validated_at = timezone.now()

    if new_interp in ('unlikely', 'impossible') and explicit_override and override_reason and override_justification:
        details.pathchart_is_overridden = True
        details.pathchart_override_reason = override_reason
        details.pathchart_override_justification = override_justification
        details.pathchart_overridden_by = user_obj
        details.pathchart_overridden_at = timezone.now()
    elif new_interp in ('unlikely', 'impossible') and prev_override and not context_changed:
        # Context (combination, year, release, edition, interp version, raw & interpreted status) unchanged -> preserve override
        pass
    else:
        # Context changed (e.g. new release, interpretation version, status, site/morph/year) -> invalidate stale override
        details.pathchart_is_overridden = False
        details.pathchart_override_reason = ''
        details.pathchart_override_justification = ''
        details.pathchart_overridden_by = None
        details.pathchart_overridden_at = None

    # Invalidate stale review metadata ONLY when context changed
    completed_reviews = {'verified_override', 'corrected', 'escalated_registry'}
    if context_changed and details.pathchart_review_status in completed_reviews:
        details.pathchart_reviewed_by = None
        details.pathchart_reviewed_at = None
        details.pathchart_review_notes = ''
        details.pathchart_review_status = 'pending_review' if new_interp in ('unlikely', 'impossible', 'not_yet_reviewed') else 'not_required'
    elif new_interp in ('unlikely', 'impossible'):
        if details.pathchart_review_status not in completed_reviews:
            details.pathchart_review_status = 'pending_review'
    elif new_interp == 'not_yet_reviewed':
        if details.pathchart_review_status == 'not_required':
            details.pathchart_review_status = 'pending_review'
    else:
        details.pathchart_review_status = 'not_required'

    # Strictly derive registry discrepancy status (overridden vs unreviewed vs concordant vs unavailable)
    details.registry_discrepancy_status = _derive_registry_status(
        new_interp,
        is_overridden=details.pathchart_is_overridden,
    )

    details.save()

    if create_snapshot and (
        context_changed
        or prev_override != details.pathchart_is_overridden
        or trigger in ('live_entry', 'override_action', 'coding_review', 'retrospective_batch', 'explicit_revalidation')
    ):
        comb_obj = None
        if eval_res.get('combination_id'):
            comb_obj = CancerPathchartCombination.objects.filter(pk=eval_res['combination_id']).first()
        DiagnosisPathchartSnapshot.objects.create(
            diagnosis=dx,
            topography_code=details.selected_topography_code or '',
            morphology_code=details.selected_morphology_code or '',
            behaviour_code=details.selected_behaviour_code or '',
            diagnosis_year=new_year,
            pathchart_release=new_rel,
            release_version_snapshot=new_rel.release_version if new_rel else '',
            target_icdo_edition=new_edition,
            interpretation_version=new_interp_ver,
            combination=comb_obj,
            full_key=new_key,
            raw_status_code=new_raw,
            interpreted_status=details.pathchart_interpreted_status,
            registry_discrepancy_status=details.registry_discrepancy_status,
            validation_trigger=trigger,
            is_overridden=details.pathchart_is_overridden,
            override_reason=details.pathchart_override_reason,
            override_justification=details.pathchart_override_justification,
            overridden_by_name=(
                details.pathchart_overridden_by.username
                if details.pathchart_overridden_by_id else ''
            ),
            review_status=details.pathchart_review_status,
            review_notes=details.pathchart_review_notes,
            reviewed_by_name=(
                details.pathchart_reviewed_by.username
                if details.pathchart_reviewed_by_id else ''
            ),
            validated_by=user_obj,
            validated_by_name=user_name,
            snapshot_payload={
                'message': eval_res.get('message', ''),
                'release_selection_reason': eval_res.get('release_selection_reason', ''),
                'histology_term': details.selected_histology_term_text,
                'topography_term': details.selected_topography_term,
                'context_changed': context_changed,
            },
        )
    return eval_res


def record_audit_diff(
    dx: PatientDiagnosis,
    before: dict,
    after: dict,
    *,
    user=None,
    reason: str = '',
):
    """Write DiagnosisAuditHistory entries for every changed clinical field."""
    user_obj = user if (user and getattr(user, 'is_authenticated', False)) else None
    user_name = user_obj.username if user_obj else 'system'
    entries = []
    for field, old_val in before.items():
        new_val = after.get(field, '')
        if str(old_val) != str(new_val):
            entries.append(
                DiagnosisAuditHistory(
                    diagnosis=dx,
                    modified_field=field,
                    previous_value=str(old_val),
                    new_value=str(new_val),
                    modified_by=user_obj,
                    modified_by_name=user_name,
                    reason=reason[:255],
                )
            )
    if entries:
        DiagnosisAuditHistory.objects.bulk_create(entries)


@transaction.atomic
def update_clinical_status(
    dx: PatientDiagnosis,
    *,
    new_status,
    effective_date=None,
    reason: str = '',
    user=None,
):
    """Update clinical status cleanly while preserving original date_of_diagnosis and full history."""
    prev_status = dx.clinical_status
    user_obj = user if (user and getattr(user, 'is_authenticated', False)) else None
    user_name = user_obj.username if user_obj else 'system'

    if prev_status.pk == new_status.pk and not reason:
        return False

    before = snapshot_diagnosis_state(dx)
    dx.clinical_status = new_status
    dx.last_modified_by = user_obj
    dx.last_modified_by_name = user_name
    dx.save(update_fields=['clinical_status', 'last_modified_by', 'last_modified_by_name', 'last_modified_at'])

    DiagnosisStatusHistory.objects.create(
        diagnosis=dx,
        previous_status=prev_status,
        new_status=new_status,
        effective_date=effective_date or timezone.localdate(),
        changed_by=user_obj,
        changed_by_name=user_name,
        reason=reason[:255],
    )
    after = snapshot_diagnosis_state(dx)
    record_audit_diff(dx, before, after, user=user, reason=reason or 'Clinical status update')
    return True
