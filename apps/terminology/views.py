import tempfile
from pathlib import Path

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, ProtectedError
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET

from core.permissions import can_manage_terminology, capability_required
from terminology.models import (
    AnatomicalSite,
    AnatomicalSiteMapping,
    AnatomicalSubsite,
    AnatomicalSubsiteMapping,
    BasisOfDiagnosis,
    ClinicalStatus,
    DiagnosticCertainty,
    HistologicalGrade,
    HistologyAlias,
    HistologyCode,
    HistologyTerm,
    HistopathologyAvailability,
    ICD11Entity,
    ICD11Synonym,
    ICDOTopography,
    ICDOTopographyTerm,
    TerminologyImportHistory,
    TerminologyRelease,
    TumourBehaviour,
)
from terminology.services.importers import import_histology_workbook, import_icd11_workbook
from terminology.services.mapping_service import (
    get_alternative_topography_candidates,
    get_approved_topography_candidates,
    get_approved_topography_for_location,
    has_unapproved_mapping_for_location,
)
from terminology.services.search import (
    _serialize_topography,
    get_icd11_tree_nodes,
    get_subsites_for_site,
    get_topography_tree_nodes,
    search_histology,
    search_icd11,
    search_topography,
)
from terminology.services.topography_importer import import_icdo_topography_file


@login_required
@require_GET
def api_icd11_search(request):
    q = request.GET.get('q', '')
    chapter = request.GET.get('chapter') or None
    try:
        limit = int(request.GET.get('limit', 25))
    except ValueError:
        limit = 25
    try:
        offset = int(request.GET.get('offset', 0))
    except ValueError:
        offset = 0
    return JsonResponse(search_icd11(q, chapter=chapter, limit=limit, offset=offset))


@login_required
@require_GET
def api_icd11_tree(request):
    parent_raw = request.GET.get('parent_id')
    parent_id = int(parent_raw) if (parent_raw and parent_raw.isdigit()) else None
    include_ext = request.GET.get('include_extension', '0') == '1'
    nodes = get_icd11_tree_nodes(parent_id=parent_id, include_extension=include_ext)
    return JsonResponse({'nodes': nodes})


@login_required
@require_GET
def api_histology_search(request):
    q = request.GET.get('q', '')
    try:
        limit = int(request.GET.get('limit', 25))
    except ValueError:
        limit = 25
    try:
        offset = int(request.GET.get('offset', 0))
    except ValueError:
        offset = 0
    return JsonResponse(search_histology(q, limit=limit, offset=offset))


@login_required
@require_GET
def api_anatomical_subsites(request):
    site_raw = request.GET.get('site_id')
    site_id = int(site_raw) if (site_raw and site_raw.isdigit()) else None
    return JsonResponse(get_subsites_for_site(site_id))


@login_required
@require_GET
def api_topography_search(request):
    q = request.GET.get('q', '')
    category_code = request.GET.get('category') or None
    try:
        limit = int(request.GET.get('limit', 25))
    except ValueError:
        limit = 25
    try:
        offset = int(request.GET.get('offset', 0))
    except ValueError:
        offset = 0
    return JsonResponse(search_topography(q, category_code=category_code, limit=limit, offset=offset))


@login_required
@require_GET
def api_topography_tree(request):
    parent_raw = request.GET.get('parent_id')
    parent_id = int(parent_raw) if (parent_raw and parent_raw.isdigit()) else None
    return JsonResponse({'nodes': get_topography_tree_nodes(parent_id=parent_id)})


@login_required
@require_GET
def api_topography_mapping_lookup(request):
    site_raw = request.GET.get('site_id')
    sub_raw = request.GET.get('subsite_id')
    site_id = int(site_raw) if (site_raw and site_raw.isdigit()) else None
    sub_id = int(sub_raw) if (sub_raw and sub_raw.isdigit()) else None
    candidates = get_approved_topography_candidates(site_id, sub_id)
    topo = candidates[0] if len(candidates) == 1 else None
    return JsonResponse({
        'approved_topography': _serialize_topography(topo) if topo else None,
        'approved_candidates': [_serialize_topography(c) for c in candidates],
        'has_unapproved_mapping': has_unapproved_mapping_for_location(site_id, sub_id),
    })


@login_required
def topography_browser_view(request):
    categories = get_topography_tree_nodes(parent_id=None)
    return render(request, 'terminology/topography_browser.html', {'categories': categories})


@login_required
def icd11_browser_view(request):
    chapters = get_icd11_tree_nodes(parent_id=None, include_extension=True)
    return render(request, 'terminology/icd11_browser.html', {'chapters': chapters})


@capability_required(can_manage_terminology)
def terminology_admin_dashboard(request):
    icd11_versions = (
        ICD11Entity.objects.values('source_version', 'is_active')
        .annotate(total=Count('id'))
        .order_by('-is_active', 'source_version')
    )
    hist_versions = (
        HistologyTerm.objects.values('source_version', 'is_active')
        .annotate(total=Count('id'))
        .order_by('-is_active', 'source_version')
    )
    context = {
        'icd11_versions': icd11_versions,
        'hist_versions': hist_versions,
        'icd11_selectable_count': ICD11Entity.objects.filter(is_selectable=True, is_active=True).count(),
        'icd11_extension_count': ICD11Entity.objects.filter(is_extension_code=True, is_active=True).count(),
        'hist_code_count': HistologyCode.objects.filter(is_active=True).count(),
        'hist_term_count': HistologyTerm.objects.filter(is_active=True).count(),
        'site_count': AnatomicalSite.objects.filter(is_active=True).count(),
        'subsite_count': AnatomicalSubsite.objects.filter(is_active=True).count(),
        'topo_cat_count': ICDOTopography.objects.filter(classification_level='category', is_active=True).count(),
        'topo_sel_count': ICDOTopography.objects.filter(is_selectable=True, is_active=True).count(),
        'topo_term_count': ICDOTopographyTerm.objects.filter(is_active=True, validation_status='validated').count(),
        'approved_mapping_count': (
            AnatomicalSiteMapping.objects.filter(mapping_status='approved', is_active=True).count()
            + AnatomicalSubsiteMapping.objects.filter(mapping_status='approved', is_active=True).count()
        ),
        'pending_mapping_count': (
            AnatomicalSiteMapping.objects.filter(is_active=True).exclude(mapping_status='approved').count()
            + AnatomicalSubsiteMapping.objects.filter(is_active=True).exclude(mapping_status='approved').count()
        ),
        'releases': TerminologyRelease.objects.all(),
        'recent_imports': TerminologyImportHistory.objects.all()[:10],
    }
    return render(request, 'terminology/admin_dashboard.html', context)


@capability_required(can_manage_terminology)
def terminology_import_upload(request):
    if request.method == 'POST':
        term_type = request.POST.get('terminology_type', 'icd11')
        dry_run = bool(request.POST.get('dry_run'))
        source_version = request.POST.get('source_version', '').strip() or None
        uploaded = request.FILES.get('workbook_file')
        if not uploaded:
            messages.error(request, 'Please choose a terminology file to validate/import.')
            return redirect('terminology_admin_dashboard')
        lower_name = uploaded.name.lower()
        if term_type == 'icdo_topography':
            if not (lower_name.endswith('.xlsx') or lower_name.endswith('.csv')):
                messages.error(request, 'ICD-O Topography supports .xlsx or .csv files.')
                return redirect('terminology_admin_dashboard')
            suffix = '.csv' if lower_name.endswith('.csv') else '.xlsx'
        else:
            if not lower_name.endswith('.xlsx'):
                messages.error(request, 'Only .xlsx Excel workbooks are supported for ICD-11 and Histology.')
                return redirect('terminology_admin_dashboard')
            suffix = '.xlsx'

        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
            for chunk in uploaded.chunks():
                tmp.write(chunk)
            tmp_path = Path(tmp.name)

        try:
            if term_type == 'icd11':
                history = import_icd11_workbook(
                    tmp_path, dry_run=dry_run, source_version=source_version, user=request.user
                )
            elif term_type == 'icdo_topography':
                history = import_icdo_topography_file(
                    tmp_path,
                    dry_run=dry_run,
                    release_version=source_version or 'ICD-O-3 Rev.1 (2013)',
                    user=request.user,
                )
            else:
                history = import_histology_workbook(
                    tmp_path, dry_run=dry_run, source_version=source_version, user=request.user
                )
            history.source_filename = uploaded.name
            history.save(update_fields=['source_filename'])
            messages.success(
                request,
                f"Import {history.get_status_display()}: {history.imported_count} new, "
                f"{history.updated_count} updated, {history.warning_count} warnings, {history.error_count} errors.",
            )
            return redirect('terminology_import_detail', import_id=history.id)
        finally:
            tmp_path.unlink(missing_ok=True)

    return redirect('terminology_admin_dashboard')


@capability_required(can_manage_terminology)
def terminology_import_history_view(request):
    imports = TerminologyImportHistory.objects.all()
    return render(request, 'terminology/import_history.html', {'imports': imports})


@capability_required(can_manage_terminology)
def terminology_import_detail_view(request, import_id):
    history = get_object_or_404(TerminologyImportHistory, pk=import_id)
    issues = history.issues.all()[:200]
    return render(request, 'terminology/import_detail.html', {
        'history': history,
        'issues': issues,
    })


@capability_required(can_manage_terminology)
def terminology_search_view(request):
    q = request.GET.get('q', '').strip()
    scope = request.GET.get('scope', 'all')
    icd11_results = search_icd11(q, limit=40)['results'] if (q and scope in ('icd11', 'all')) else []
    hist_results = search_histology(q, limit=40)['results'] if (q and scope in ('histology', 'all')) else []
    topo_results = search_topography(q, limit=40)['results'] if (q and scope in ('topography', 'all')) else []
    return render(request, 'terminology/terminology_search.html', {
        'query': q,
        'scope': scope,
        'icd11_results': icd11_results,
        'hist_results': hist_results,
        'topo_results': topo_results,
    })


@capability_required(can_manage_terminology)
def releases_manage_view(request):
    if request.method == 'POST':
        rel = get_object_or_404(TerminologyRelease, pk=request.POST.get('release_id'))
        action = request.POST.get('action')
        if action == 'toggle_active':
            rel.is_active = not rel.is_active
            if not rel.is_active:
                rel.is_default = False
            rel.save(update_fields=['is_active', 'is_default'])
            messages.success(request, f"Updated active status for {rel}.")
        elif action == 'set_default':
            if rel.validation_status != 'validated':
                messages.error(request, 'Only validated terminology releases may be marked as default.')
            else:
                TerminologyRelease.objects.filter(
                    classification_system=rel.classification_system
                ).exclude(pk=rel.pk).update(is_default=False)
                rel.is_active = True
                rel.is_default = True
                rel.save(update_fields=['is_active', 'is_default'])
                messages.success(request, f"Set {rel} as default for {rel.classification_system}.")
        return redirect('terminology_releases_manage')
    return render(request, 'terminology/releases_manage.html', {
        'releases': TerminologyRelease.objects.all(),
    })


@capability_required(can_manage_terminology)
def topography_mappings_manage_view(request):
    def _apply_single_mapping_update(mapping, topo_code, rel_type, new_status, remarks):
        if topo_code:
            topo = ICDOTopography.objects.filter(
                code=topo_code, is_active=True, release__is_active=True, release__validation_status='validated'
            ).order_by('-release__is_default').first()
            if not topo:
                return False, f"Validated active ICD-O topography code '{topo_code}' not found."
            if new_status == 'approved' and not topo.is_selectable:
                return False, (
                    f"Cannot approve mapping to non-selectable category heading '{topo.code}'. "
                    "Approved automatic-population mappings must target an assignable 4-character subcategory."
                )
            mapping.topography = topo
            mapping.release = topo.release
        elif new_status == 'approved':
            return False, 'Cannot approve an unmapped entry without a target ICD-O topography code.'
        else:
            mapping.topography = None

        mapping.mapping_relationship = rel_type
        mapping.mapping_status = new_status
        mapping.clinical_remarks = remarks
        mapping.reviewed_by = request.user.username
        mapping.reviewed_at = timezone.now()
        if new_status == 'approved':
            mapping.approved_by = request.user.username
            mapping.approved_at = timezone.now()
        mapping.save()
        return True, f"Updated mapping: {mapping}"

    if request.method == 'POST':
        action = request.POST.get('action', 'single')

        if action == 'bulk_approve':
            selected_keys = request.POST.getlist('selected_mapping')
            approved_n = 0
            err_n = 0
            for key in selected_keys:
                if ':' not in key:
                    continue
                kind, mid = key.split(':', 1)
                model = AnatomicalSubsiteMapping if kind == 'subsite' else AnatomicalSiteMapping
                mapping = model.objects.filter(pk=mid, is_active=True).select_related('topography', 'topography__release').first()
                if not mapping or not mapping.topography_id:
                    err_n += 1
                    continue
                if not mapping.topography.is_selectable or not mapping.topography.is_active or mapping.topography.release.validation_status != 'validated':
                    err_n += 1
                    continue
                mapping.mapping_status = 'approved'
                mapping.release = mapping.topography.release
                mapping.reviewed_by = request.user.username
                mapping.reviewed_at = timezone.now()
                mapping.approved_by = request.user.username
                mapping.approved_at = timezone.now()
                mapping.save()
                approved_n += 1
            if approved_n:
                messages.success(request, f"Approved {approved_n} explicitly selected mapping(s).")
            if err_n:
                messages.warning(request, f"Skipped {err_n} selection(s) lacking an assignable validated ICD-O code.")
            return redirect(request.get_full_path())

        if action == 'add_mapping':
            kind = request.POST.get('kind', 'subsite')
            target_id = request.POST.get('local_id')
            topo_code = request.POST.get('topography_code', '').strip().upper()
            rel_type = request.POST.get('mapping_relationship', 'related')
            remarks = request.POST.get('clinical_remarks', '').strip()
            topo = ICDOTopography.objects.filter(
                code=topo_code, is_selectable=True, is_active=True, release__is_active=True, release__validation_status='validated'
            ).order_by('-release__is_default').first()
            if not topo:
                messages.error(request, f"Assignable validated ICD-O code '{topo_code}' not found.")
            elif kind == 'site':
                site = get_object_or_404(AnatomicalSite, pk=target_id)
                AnatomicalSiteMapping.objects.get_or_create(
                    local_site=site, topography=topo,
                    defaults={
                        'release': topo.release,
                        'mapping_relationship': rel_type,
                        'mapping_status': 'pending_review',
                        'suggested_by': request.user.username,
                        'clinical_remarks': remarks,
                    },
                )
                messages.success(request, f"Added candidate mapping {site.site_name} -> {topo.code}.")
            else:
                sub = get_object_or_404(AnatomicalSubsite, pk=target_id)
                AnatomicalSubsiteMapping.objects.get_or_create(
                    local_subsite=sub, topography=topo,
                    defaults={
                        'release': topo.release,
                        'mapping_relationship': rel_type,
                        'mapping_status': 'pending_review',
                        'suggested_by': request.user.username,
                        'clinical_remarks': remarks,
                    },
                )
                messages.success(request, f"Added candidate mapping {sub} -> {topo.code}.")
            return redirect(request.get_full_path())

        kind = request.POST.get('kind')
        map_id = request.POST.get('mapping_id')
        model = AnatomicalSubsiteMapping if kind == 'subsite' else AnatomicalSiteMapping
        mapping = get_object_or_404(model, pk=map_id)
        topo_code = request.POST.get('topography_code', '').strip().upper()
        rel_type = request.POST.get('mapping_relationship', mapping.mapping_relationship)
        new_status = request.POST.get('mapping_status', mapping.mapping_status)
        if 'quick_approve' in request.POST:
            new_status = 'approved'
        elif 'quick_reject' in request.POST:
            new_status = 'rejected'
        remarks = request.POST.get('clinical_remarks', '').strip()

        ok, msg = _apply_single_mapping_update(mapping, topo_code, rel_type, new_status, remarks)
        if ok:
            messages.success(request, msg)
        else:
            messages.error(request, msg)

        base_url = request.get_full_path().split('#')[0]
        if 'save_and_next' in request.POST:
            next_anchor = request.POST.get('next_anchor', '').strip()
            if next_anchor:
                return redirect(f"{base_url}#{next_anchor}")
        return redirect(base_url)

    status_filter = request.GET.get('status', 'all')
    system_filter = request.GET.get('system', '').strip()
    site_filter = request.GET.get('site_id', '').strip()
    release_filter = request.GET.get('release_id', '').strip()

    all_site = AnatomicalSiteMapping.objects.filter(is_active=True)
    all_sub = AnatomicalSubsiteMapping.objects.filter(is_active=True)
    total_count = all_site.count() + all_sub.count()
    approved_count = all_site.filter(mapping_status='approved').count() + all_sub.filter(mapping_status='approved').count()
    reviewed_count = (
        all_site.filter(mapping_status__in=('approved', 'rejected')).count()
        + all_sub.filter(mapping_status__in=('approved', 'rejected')).count()
    )
    progress_pct = round((reviewed_count / total_count) * 100) if total_count else 0

    site_qs = all_site.select_related('local_site', 'topography', 'release')
    sub_qs = all_sub.select_related('local_subsite__anatomical_site', 'topography', 'release')
    if status_filter != 'all':
        site_qs = site_qs.filter(mapping_status=status_filter)
        sub_qs = sub_qs.filter(mapping_status=status_filter)
    if system_filter:
        site_qs = site_qs.filter(local_site__anatomical_system=system_filter)
        sub_qs = sub_qs.filter(local_subsite__anatomical_site__anatomical_system=system_filter)
    if site_filter and site_filter.isdigit():
        site_qs = site_qs.filter(local_site_id=int(site_filter))
        sub_qs = sub_qs.filter(local_subsite__anatomical_site_id=int(site_filter))
    if release_filter and release_filter.isdigit():
        site_qs = site_qs.filter(release_id=int(release_filter))
        sub_qs = sub_qs.filter(release_id=int(release_filter))

    # Group by anatomical system cleanly
    site_list = list(site_qs)
    sub_list = list(sub_qs)
    alt_cache = {}
    grouped = {}
    for m in site_list:
        sys_name = m.local_site.anatomical_system or 'Other'
        if sys_name not in alt_cache:
            alt_cache[sys_name] = {}
        if m.local_site.site_name not in alt_cache[sys_name]:
            alt_cache[sys_name][m.local_site.site_name] = get_alternative_topography_candidates(m.local_site.site_name)
        m.alt_candidates = [
            c for c in alt_cache[sys_name][m.local_site.site_name]
            if not m.topography_id or c.code != m.topography.code
        ][:4]
        grouped.setdefault(sys_name, {'sites': [], 'subsites': []})['sites'].append(m)

    for m in sub_list:
        s_obj = m.local_subsite.anatomical_site
        sys_name = s_obj.anatomical_system or 'Other'
        if sys_name not in alt_cache:
            alt_cache[sys_name] = {}
        if s_obj.site_name not in alt_cache[sys_name]:
            alt_cache[sys_name][s_obj.site_name] = get_alternative_topography_candidates(s_obj.site_name)
        m.alt_candidates = [
            c for c in alt_cache[sys_name][s_obj.site_name]
            if not m.topography_id or c.code != m.topography.code
        ][:4]
        grouped.setdefault(sys_name, {'sites': [], 'subsites': []})['subsites'].append(m)

    systems = list(
        AnatomicalSite.objects.filter(is_active=True)
        .exclude(anatomical_system='')
        .values_list('anatomical_system', flat=True)
        .distinct()
        .order_by('anatomical_system')
    )

    return render(request, 'terminology/topography_mappings.html', {
        'grouped_mappings': grouped,
        'site_mappings_count': len(site_list),
        'subsite_mappings_count': len(sub_list),
        'total_count': total_count,
        'approved_count': approved_count,
        'reviewed_count': reviewed_count,
        'progress_pct': progress_pct,
        'status_filter': status_filter,
        'system_filter': system_filter,
        'site_filter': site_filter,
        'release_filter': release_filter,
        'systems': systems,
        'all_sites': AnatomicalSite.objects.filter(is_active=True),
        'all_subsites': AnatomicalSubsite.objects.filter(is_active=True).select_related('anatomical_site'),
        'topo_releases': TerminologyRelease.objects.filter(classification_system='ICD-O-Topography'),
        'status_choices': AnatomicalSiteMapping.STATUS_CHOICES,
        'rel_choices': AnatomicalSiteMapping.REL_CHOICES,
    })


@capability_required(can_manage_terminology)
def synonyms_manage_view(request):
    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'add_icd11_synonym':
            entity_id = request.POST.get('icd11_entity_id')
            term = request.POST.get('synonym_term', '').strip()
            syn_type = request.POST.get('synonym_type', 'synonym')
            notes = request.POST.get('notes', '').strip()
            is_val = bool(request.POST.get('is_validated'))
            if entity_id and term:
                ent = get_object_or_404(ICD11Entity, pk=entity_id)
                if not ent.is_selectable:
                    messages.error(request, 'Synonyms can only be attached to selectable ICD-11 categories.')
                else:
                    ICD11Synonym.objects.get_or_create(
                        icd11_entity=ent,
                        synonym_term_lower=term.lower(),
                        defaults={
                            'synonym_term': term,
                            'synonym_type': syn_type,
                            'is_validated': is_val,
                            'is_active': True,
                            'notes': notes,
                            'created_by': request.user.username,
                        },
                    )
                    messages.success(request, f"Added ICD-11 synonym '{term}'.")
        elif action == 'toggle_icd11_synonym':
            syn = get_object_or_404(ICD11Synonym, pk=request.POST.get('syn_id'))
            syn.is_active = not syn.is_active
            syn.save(update_fields=['is_active'])
        elif action == 'validate_icd11_synonym':
            syn = get_object_or_404(ICD11Synonym, pk=request.POST.get('syn_id'))
            syn.is_validated = not syn.is_validated
            syn.save(update_fields=['is_validated'])
        elif action == 'add_histology_alias':
            term_id = request.POST.get('histology_term_id')
            alias = request.POST.get('alias', '').strip()
            full_name = request.POST.get('full_name', '').strip()
            notes = request.POST.get('clinical_notes', '').strip()
            is_val = bool(request.POST.get('is_validated'))
            if term_id and alias:
                ht = get_object_or_404(HistologyTerm, pk=term_id)
                HistologyAlias.objects.get_or_create(
                    alias_lower=alias.lower(),
                    histology_term=ht,
                    defaults={
                        'alias': alias,
                        'full_name': full_name,
                        'clinical_notes': notes,
                        'is_validated': is_val,
                        'is_active': True,
                        'validated_by': request.user.username if is_val else '',
                        'validated_at': timezone.now() if is_val else None,
                    },
                )
                messages.success(request, f"Added histology alias '{alias}'.")
        elif action == 'toggle_histology_alias':
            al = get_object_or_404(HistologyAlias, pk=request.POST.get('alias_id'))
            al.is_active = not al.is_active
            al.save(update_fields=['is_active'])
        elif action == 'validate_histology_alias':
            al = get_object_or_404(HistologyAlias, pk=request.POST.get('alias_id'))
            al.is_validated = not al.is_validated
            if al.is_validated:
                al.validated_by = request.user.username
                al.validated_at = timezone.now()
            al.save(update_fields=['is_validated', 'validated_by', 'validated_at'])
        elif action == 'add_topography_term':
            topo_code = request.POST.get('topography_code', '').strip().upper()
            term_text = request.POST.get('term', '').strip()
            t_type = request.POST.get('term_type', 'local_alias')
            val_status = 'validated' if request.POST.get('is_validated') else 'pending'
            notes = request.POST.get('notes', '').strip()
            topo = ICDOTopography.objects.filter(code=topo_code, is_selectable=True, is_active=True).first()
            if not topo:
                messages.error(request, f"Assignable ICD-O topography '{topo_code}' not found.")
            elif term_text:
                ICDOTopographyTerm.objects.get_or_create(
                    topography=topo,
                    normalized_term=' '.join(term_text.lower().split()),
                    term_type=t_type,
                    defaults={
                        'term': term_text,
                        'source': f'Admin ({request.user.username})',
                        'validation_status': val_status,
                        'is_active': True,
                        'notes': notes,
                    },
                )
                messages.success(request, f"Added topography term '{term_text}' for {topo.code}.")
        elif action == 'validate_topography_term':
            tt = get_object_or_404(ICDOTopographyTerm, pk=request.POST.get('term_id'))
            tt.validation_status = 'validated' if tt.validation_status != 'validated' else 'pending'
            tt.save(update_fields=['validation_status'])
        return redirect('terminology_synonyms_manage')

    return render(request, 'terminology/synonyms_manage.html', {
        'icd11_synonyms': ICD11Synonym.objects.select_related('icd11_entity').all()[:200],
        'hist_aliases': HistologyAlias.objects.select_related('histology_term__histology_code').all()[:200],
        'topo_terms': ICDOTopographyTerm.objects.select_related('topography').exclude(term_type='preferred')[:200],
    })


@capability_required(can_manage_terminology)
def sites_manage_view(request):
    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'add_site':
            name = request.POST.get('site_name', '').strip()
            system = request.POST.get('anatomical_system', '').strip()
            lat_app = bool(request.POST.get('laterality_applicable'))
            order = int(request.POST.get('display_order') or 100)
            if name:
                AnatomicalSite.objects.get_or_create(
                    site_name=name,
                    defaults={
                        'anatomical_system': system,
                        'laterality_applicable': lat_app,
                        'display_order': order,
                        'terminology_source': 'LOCAL_PHASE1',
                    },
                )
                messages.success(request, f"Local site '{name}' saved.")
        elif action == 'add_subsite':
            site = get_object_or_404(AnatomicalSite, pk=request.POST.get('site_id'))
            sub_name = request.POST.get('subsite_name', '').strip()
            order = int(request.POST.get('display_order') or 100)
            if sub_name:
                AnatomicalSubsite.objects.get_or_create(
                    anatomical_site=site,
                    subsite_name=sub_name,
                    defaults={'display_order': order, 'terminology_source': 'LOCAL_PHASE1'},
                )
                messages.success(request, f"Subsite '{sub_name}' added to {site.site_name}.")
        elif action == 'toggle_site':
            site = get_object_or_404(AnatomicalSite, pk=request.POST.get('site_id'))
            site.is_active = not site.is_active
            site.save(update_fields=['is_active'])
        elif action == 'toggle_subsite':
            sub = get_object_or_404(AnatomicalSubsite, pk=request.POST.get('subsite_id'))
            sub.is_active = not sub.is_active
            sub.save(update_fields=['is_active'])
        elif action == 'delete_site':
            site = get_object_or_404(AnatomicalSite, pk=request.POST.get('site_id'))
            try:
                site.delete()
                messages.success(request, f"Removed unused local site '{site.site_name}'.")
            except ProtectedError:
                messages.error(request, f"Cannot delete '{site.site_name}' because it is referenced by patient diagnoses. Deactivate it instead.")
        return redirect('terminology_sites_manage')

    sites = AnatomicalSite.objects.prefetch_related('subsites').all()
    return render(request, 'terminology/sites_manage.html', {'sites': sites})


@capability_required(can_manage_terminology)
def lookups_manage_view(request):
    if request.method == 'POST':
        table = request.POST.get('table')
        obj_id = request.POST.get('obj_id')
        model_map = {
            'certainty': DiagnosticCertainty,
            'basis': BasisOfDiagnosis,
            'status': ClinicalStatus,
            'availability': HistopathologyAvailability,
            'grade': HistologicalGrade,
        }
        model = model_map.get(table)
        if model and obj_id:
            item = get_object_or_404(model, pk=obj_id)
            item.is_active = not item.is_active
            item.save(update_fields=['is_active'])
            messages.success(request, f"Updated active status for '{item}'.")
        return redirect('terminology_lookups_manage')

    return render(request, 'terminology/lookups_manage.html', {
        'behaviours': TumourBehaviour.objects.all(),
        'certainties': DiagnosticCertainty.objects.all(),
        'bases': BasisOfDiagnosis.objects.all(),
        'statuses': ClinicalStatus.objects.all(),
        'availabilities': HistopathologyAvailability.objects.all(),
        'grades': HistologicalGrade.objects.all(),
    })
