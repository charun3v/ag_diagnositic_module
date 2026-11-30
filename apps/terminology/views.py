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
    AnatomicalSubsite,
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
    TerminologyImportHistory,
    TumourBehaviour,
)
from terminology.services.importers import import_histology_workbook, import_icd11_workbook
from terminology.services.search import (
    get_icd11_tree_nodes,
    get_subsites_for_site,
    search_histology,
    search_icd11,
)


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
            messages.error(request, 'Please choose an .xlsx workbook file to validate/import.')
            return redirect('terminology_admin_dashboard')
        if not uploaded.name.lower().endswith('.xlsx'):
            messages.error(request, 'Only .xlsx Excel workbooks are supported.')
            return redirect('terminology_admin_dashboard')

        with tempfile.NamedTemporaryFile(suffix='.xlsx', delete=False) as tmp:
            for chunk in uploaded.chunks():
                tmp.write(chunk)
            tmp_path = Path(tmp.name)

        try:
            if term_type == 'icd11':
                history = import_icd11_workbook(
                    tmp_path, dry_run=dry_run, source_version=source_version, user=request.user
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
    scope = request.GET.get('scope', 'icd11')
    icd11_results = search_icd11(q, limit=40)['results'] if (q and scope in ('icd11', 'all')) else []
    hist_results = search_histology(q, limit=40)['results'] if (q and scope in ('histology', 'all')) else []
    return render(request, 'terminology/terminology_search.html', {
        'query': q,
        'scope': scope,
        'icd11_results': icd11_results,
        'hist_results': hist_results,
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
        return redirect('terminology_synonyms_manage')

    return render(request, 'terminology/synonyms_manage.html', {
        'icd11_synonyms': ICD11Synonym.objects.select_related('icd11_entity').all()[:200],
        'hist_aliases': HistologyAlias.objects.select_related('histology_term__histology_code').all()[:200],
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
