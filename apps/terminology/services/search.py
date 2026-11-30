from django.db.models import Exists, OuterRef, Q
from terminology.models import (
    ICD11Entity,
    ICD11Synonym,
    ICDOTopography,
    ICDOTopographyTerm,
    HistologyTerm,
    HistologyAlias,
    AnatomicalSite,
    AnatomicalSubsite,
)
from terminology.services.mapping_service import (
    get_approved_topography_candidates,
    get_approved_topography_for_location,
    has_unapproved_mapping_for_location,
)


def search_icd11(query: str, *, chapter: str | None = None, limit: int = 25, offset: int = 0) -> dict:
    """
    Server-side ranked ICD-11 autocomplete search.
    Strictly excludes chapters, blocks, and Chapter X extension codes.
    """
    q = (query or '').strip()
    limit = max(1, min(limit, 50))
    offset = max(0, offset)

    base_qs = ICD11Entity.objects.filter(
        is_selectable=True,
        is_active=True,
        is_extension_code=False,
    ).select_related('parent')

    if chapter:
        base_qs = base_qs.filter(chapter_no=chapter)

    if not q:
        # Return concise Chapter 02 neoplasms preview when opened empty
        qs = base_qs.filter(chapter_no='02').order_by('sort_order')
        items = list(qs[offset:offset + limit + 1])
        has_more = len(items) > limit
        return {
            'results': [_serialize_icd11(e) for e in items[:limit]],
            'has_more': has_more,
        }

    q_lower = q.lower()
    tokens = [t for t in q_lower.split() if len(t) >= 2] or [q_lower]

    token_q = Q()
    for tok in tokens:
        token_q &= Q(clean_title_lower__contains=tok)

    syn_qs = ICD11Synonym.objects.filter(
        icd11_entity_id=OuterRef('pk'),
        is_validated=True,
        is_active=True,
        synonym_term_lower__contains=q_lower,
    )
    matched_qs = (
        base_qs.annotate(has_syn_match=Exists(syn_qs))
        .filter(
            Q(code__iexact=q)
            | Q(code__istartswith=q)
            | token_q
            | Q(has_syn_match=True)
        )
        .distinct()
    )

    # Fetch bounded candidate window and rank deterministically in Python across tiers
    candidates = list(matched_qs[:400])

    # Preload matching validated synonyms for displayed labels
    cand_ids = [c.id for c in candidates]
    syn_map = {}
    if cand_ids:
        for syn in ICD11Synonym.objects.filter(
            icd11_entity_id__in=cand_ids,
            is_validated=True,
            is_active=True,
            synonym_term_lower__contains=q_lower,
        ):
            syn_map.setdefault(syn.icd11_entity_id, syn.synonym_term)

    def rank_key(ent: ICD11Entity):
        code_l = (ent.code or '').lower()
        title_l = ent.clean_title_lower
        if code_l == q_lower:
            tier = 0
        elif title_l == q_lower:
            tier = 1
        elif code_l.startswith(q_lower) or title_l.startswith(q_lower):
            tier = 2
        elif q_lower in title_l:
            tier = 3
        elif all(tok in title_l for tok in tokens):
            tier = 4
        else:
            tier = 5  # Synonym match
        ptab_rank = 0 if ent.is_primary_tabulation else 1
        return (tier, ptab_rank, ent.hierarchy_depth, ent.sort_order)

    candidates.sort(key=rank_key)
    page = candidates[offset:offset + limit]
    has_more = len(candidates) > (offset + limit)

    return {
        'results': [
            _serialize_icd11(e, matched_synonym=syn_map.get(e.id))
            for e in page
        ],
        'has_more': has_more,
    }


def _serialize_icd11(ent: ICD11Entity, matched_synonym: str | None = None) -> dict:
    group_label = ent.parent.clean_title if ent.parent_id and ent.parent.class_kind != 'chapter' else ''
    return {
        'id': ent.id,
        'code': ent.code,
        'clean_title': ent.clean_title,
        'chapter_no': ent.chapter_no,
        'chapter_title': ent.chapter_title,
        'group_label': group_label,
        'is_residual': ent.is_residual,
        'is_leaf': ent.is_leaf,
        'source_version': ent.source_version,
        'browser_link': ent.browser_link,
        'matched_synonym': matched_synonym or '',
        'display_label': f"{ent.code} — {ent.clean_title}" if ent.code else ent.clean_title,
    }


def get_icd11_tree_nodes(parent_id: int | None = None, *, include_extension: bool = False) -> list[dict]:
    """Return hierarchical ICD-11 nodes for optional tree browsing."""
    child_exists = ICD11Entity.objects.filter(parent_id=OuterRef('pk'), is_active=True)
    qs = ICD11Entity.objects.filter(is_active=True).annotate(has_children=Exists(child_exists))
    if not include_extension:
        qs = qs.filter(is_extension_code=False)

    if parent_id is None:
        qs = qs.filter(parent__isnull=True, class_kind='chapter')
    else:
        qs = qs.filter(parent_id=parent_id)

    qs = qs.order_by('sort_order', 'id')
    return [
        {
            'id': e.id,
            'code': e.code,
            'clean_title': e.clean_title,
            'class_kind': e.class_kind,
            'hierarchy_depth': e.hierarchy_depth,
            'chapter_no': e.chapter_no,
            'is_selectable': e.is_selectable,
            'is_extension_code': e.is_extension_code,
            'is_residual': e.is_residual,
            'has_children': e.has_children,
            'source_version': e.source_version,
        }
        for e in qs
    ]


def search_histology(query: str, *, limit: int = 25, offset: int = 0) -> dict:
    """
    Server-side ranked histopathology search supporting morphology code, combined code,
    preferred/non-preferred terminology, and clinically validated aliases.
    """
    q = (query or '').strip()
    limit = max(1, min(limit, 50))
    offset = max(0, offset)

    base_qs = HistologyTerm.objects.filter(
        is_active=True,
        histology_code__is_active=True,
    ).select_related('histology_code', 'histology_code__behaviour')

    if not q:
        qs = base_qs.filter(is_preferred=True).order_by('histology_code__combined_code', 'histology_term')
        items = list(qs[offset:offset + limit + 1])
        has_more = len(items) > limit
        return {
            'results': [_serialize_histology(t) for t in items[:limit]],
            'has_more': has_more,
        }

    q_lower = q.lower()
    tokens = [t for t in q_lower.split() if len(t) >= 2] or [q_lower]
    token_q = Q()
    for tok in tokens:
        token_q &= Q(histology_term_lower__contains=tok)

    alias_qs = HistologyAlias.objects.filter(
        histology_term_id=OuterRef('pk'),
        is_validated=True,
        is_active=True,
        alias_lower__contains=q_lower,
    )

    matched_qs = (
        base_qs.annotate(has_alias=Exists(alias_qs))
        .filter(
            Q(histology_code__combined_code__iexact=q)
            | Q(histology_code__combined_code__istartswith=q)
            | Q(histology_code__morphology_code__istartswith=q)
            | token_q
            | Q(has_alias=True)
        )
        .distinct()
    )

    candidates = list(matched_qs[:400])
    cand_ids = [c.id for c in candidates]
    alias_map = {}
    if cand_ids:
        for al in HistologyAlias.objects.filter(
            histology_term_id__in=cand_ids,
            is_validated=True,
            is_active=True,
            alias_lower__contains=q_lower,
        ):
            alias_map.setdefault(al.histology_term_id, al.alias)

    def rank_key(term: HistologyTerm):
        comb = term.histology_code.combined_code.lower()
        morph = term.histology_code.morphology_code.lower()
        t_low = term.histology_term_lower
        al_low = (alias_map.get(term.id) or '').lower()
        if comb == q_lower or morph == q_lower:
            tier = 0
        elif al_low == q_lower:
            tier = 1
        elif t_low == q_lower:
            tier = 2
        elif comb.startswith(q_lower) or morph.startswith(q_lower) or t_low.startswith(q_lower) or al_low.startswith(q_lower):
            tier = 3
        elif q_lower in t_low:
            tier = 4
        else:
            tier = 5
        pref_rank = 0 if term.is_preferred else 1
        return (tier, pref_rank, t_low, comb)

    candidates.sort(key=rank_key)

    # Deduplicate exact (histology_code_id, term_lower) while preserving clinically distinct terms
    deduped = []
    seen = set()
    for term in candidates:
        key = (term.histology_code_id, term.histology_term_lower)
        if key in seen:
            continue
        seen.add(key)
        deduped.append(term)

    page = deduped[offset:offset + limit]
    has_more = len(deduped) > (offset + limit)
    return {
        'results': [
            _serialize_histology(t, matched_alias=alias_map.get(t.id))
            for t in page
        ],
        'has_more': has_more,
    }


def _serialize_histology(term: HistologyTerm, matched_alias: str | None = None) -> dict:
    hc = term.histology_code
    return {
        'id': term.id,
        'histology_term': term.histology_term,
        'is_preferred': term.is_preferred,
        'morphology_code': hc.morphology_code,
        'behaviour_code': hc.behaviour_code,
        'combined_code': hc.combined_code,
        'behaviour_description': hc.behaviour.description,
        'source_version': term.source_version,
        'matched_alias': matched_alias or '',
        'display_label': f"{term.histology_term} — {hc.combined_code}",
    }


def get_subsites_for_site(site_id: int | None) -> dict:
    if not site_id:
        return {'laterality_applicable': True, 'subsites': [], 'approved_topography': None}
    try:
        site = AnatomicalSite.objects.get(pk=site_id, is_active=True)
    except AnatomicalSite.DoesNotExist:
        return {'laterality_applicable': True, 'subsites': [], 'approved_topography': None}
    subsites = list(
        AnatomicalSubsite.objects.filter(anatomical_site=site, is_active=True)
        .order_by('display_order', 'subsite_name')
        .values('id', 'subsite_name')
    )
    approved_topo = get_approved_topography_for_location(site.id, None)
    return {
        'laterality_applicable': site.laterality_applicable,
        'site_name': site.site_name,
        'subsites': subsites,
        'approved_topography': _serialize_topography(approved_topo) if approved_topo else None,
    }


def search_topography(query: str, *, category_code: str | None = None, limit: int = 25, offset: int = 0) -> dict:
    """
    Server-side ranked ICD-O topography autocomplete search.
    Searches assignable codes (dotted & dotless), preferred terms, official related terms,
    and validated aliases/spelling variants. Excludes 3-char category headings.
    """
    q = (query or '').strip()
    limit = max(1, min(limit, 50))
    offset = max(0, offset)

    base_qs = ICDOTopography.objects.filter(
        is_selectable=True,
        is_active=True,
        release__is_active=True,
        release__validation_status='validated',
    ).select_related('parent_category', 'release')

    if category_code:
        base_qs = base_qs.filter(parent_category__code__iexact=category_code)

    if not q:
        qs = base_qs.filter(release__is_default=True).order_by('code')
        if not qs.exists():
            qs = base_qs.order_by('code')
        items = list(qs[offset:offset + limit + 1])
        return {
            'results': [_serialize_topography(t) for t in items[:limit]],
            'has_more': len(items) > limit,
        }

    q_lower = q.lower()
    q_dotless = q.replace('.', '').upper()
    tokens = [t for t in q_lower.split() if len(t) >= 2] or [q_lower]
    token_q = Q()
    for tok in tokens:
        token_q &= Q(clean_display_term_lower__contains=tok)

    term_qs = ICDOTopographyTerm.objects.filter(
        topography_id=OuterRef('pk'),
        is_active=True,
        validation_status='validated',
        normalized_term__contains=q_lower,
    )
    matched_qs = (
        base_qs.annotate(has_term_match=Exists(term_qs))
        .filter(
            Q(code__iexact=q)
            | Q(dotless_code__iexact=q_dotless)
            | Q(code__istartswith=q)
            | Q(dotless_code__istartswith=q_dotless)
            | token_q
            | Q(has_term_match=True)
        )
        .distinct()
    )

    candidates = list(matched_qs[:400])
    cand_ids = [c.id for c in candidates]
    matched_term_map = {}
    if cand_ids:
        for t_obj in ICDOTopographyTerm.objects.filter(
            topography_id__in=cand_ids,
            is_active=True,
            validation_status='validated',
            normalized_term__contains=q_lower,
        ).order_by('term_type'):
            if t_obj.term_type != 'preferred':
                matched_term_map.setdefault(t_obj.topography_id, t_obj.term)

    def rank_key(topo: ICDOTopography):
        c_low = topo.code.lower()
        d_low = topo.dotless_code.lower()
        t_low = topo.clean_display_term_lower
        alias_low = (matched_term_map.get(topo.id) or '').lower()
        if c_low == q_lower or d_low == q_dotless.lower():
            tier = 0
        elif t_low == q_lower:
            tier = 1
        elif alias_low == q_lower:
            tier = 2
        elif c_low.startswith(q_lower) or d_low.startswith(q_dotless.lower()) or t_low.startswith(q_lower):
            tier = 3
        elif all(tok in t_low for tok in tokens):
            tier = 4
        else:
            tier = 5
        default_rank = 0 if topo.release.is_default else 1
        return (tier, default_rank, topo.code)

    candidates.sort(key=rank_key)
    page = candidates[offset:offset + limit]
    return {
        'results': [
            _serialize_topography(t, matched_term=matched_term_map.get(t.id))
            for t in page
        ],
        'has_more': len(candidates) > (offset + limit),
    }


def _serialize_topography(topo: ICDOTopography, matched_term: str | None = None) -> dict:
    return {
        'id': topo.id,
        'code': topo.code,
        'dotless_code': topo.dotless_code,
        'clean_display_term': topo.clean_display_term,
        'parent_code': topo.parent_category.code if topo.parent_category_id else '',
        'parent_term': topo.parent_category.clean_display_term if topo.parent_category_id else '',
        'is_nos': topo.is_nos,
        'is_overlapping': topo.is_overlapping,
        'source_page': topo.source_page,
        'release_version': topo.release.release_version,
        'matched_term': matched_term or '',
        'display_label': f"{topo.code} — {topo.clean_display_term}",
    }


def get_topography_tree_nodes(parent_id: int | None = None) -> list[dict]:
    """Return hierarchical ICD-O topography categories and assignable subcategories."""
    child_exists = ICDOTopography.objects.filter(parent_category_id=OuterRef('pk'), is_active=True)
    qs = ICDOTopography.objects.filter(
        is_active=True,
        release__is_active=True,
    ).select_related('release').annotate(has_children=Exists(child_exists))

    if parent_id is None:
        default_rel = qs.filter(release__is_default=True, parent_category__isnull=True)
        qs = default_rel if default_rel.exists() else qs.filter(parent_category__isnull=True)
    else:
        qs = qs.filter(parent_category_id=parent_id)

    return [
        {
            'id': t.id,
            'code': t.code,
            'clean_display_term': t.clean_display_term,
            'classification_level': t.classification_level,
            'is_selectable': t.is_selectable,
            'is_nos': t.is_nos,
            'is_overlapping': t.is_overlapping,
            'source_page': t.source_page,
            'has_children': t.has_children,
            'release_version': t.release.release_version,
        }
        for t in qs.order_by('code')
    ]
