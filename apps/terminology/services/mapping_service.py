import re
from pathlib import Path
from django.db import transaction

from terminology.models import (
    AnatomicalSite,
    AnatomicalSiteMapping,
    AnatomicalSubsite,
    AnatomicalSubsiteMapping,
    ICDOTopography,
    ICDOTopographyTerm,
    TerminologyRelease,
)


# Spelling variants and unambiguous abbreviations (Section 13)
SPELLING_VARIANTS = [
    ('esophagus', 'oesophagus'),
    ('esophageal', 'oesophageal'),
    ('brain stem', 'brainstem'),
    ('cecum', 'caecum'),
    ('hematopoietic', 'haematopoietic'),
    ('leukemia', 'leukaemia'),
]

UNAMBIGUOUS_ABBREVIATIONS = [
    ('UOQ', 'C50.4', 'Upper outer quadrant of breast'),
    ('BOT', 'C01.9', 'Base of tongue'),
    ('RMT', 'C06.2', 'Retromolar trigone / retromolar area'),
]

# Contextual candidate hints (used ONLY to propose 'suggested' / 'requires_clarification' mappings — never auto-approved)
SITE_CATEGORY_HINTS = {
    'Breast': ['C50'],
    'Lung': ['C34'],
    'Oral cavity': ['C00', 'C02', 'C03', 'C04', 'C05', 'C06'],
    'Oropharynx': ['C10', 'C09', 'C01'],
    'Nasopharynx': ['C11'],
    'Hypopharynx': ['C12', 'C13'],
    'Larynx': ['C32'],
    'Oesophagus': ['C15'],
    'Stomach': ['C16'],
    'Colon': ['C18'],
    'Rectum': ['C20', 'C19'],
    'Anal canal': ['C21'],
    'Liver': ['C22'],
    'Pancreas': ['C25'],
    'Cervix uteri': ['C53'],
    'Endometrium': ['C54'],
    'Ovary': ['C56'],
    'Prostate': ['C61'],
    'Urinary bladder': ['C67'],
    'Kidney': ['C64', 'C65'],
    'Brain': ['C71', 'C70', 'C75'],
    'Spinal cord': ['C72', 'C70'],
    'Bone': ['C40', 'C41'],
    'Soft tissue': ['C49', 'C48'],
    'Skin': ['C44'],
    'Lymph node': ['C77'],
    'Bone marrow': ['C42'],
    'Unknown primary': ['C80'],
}


def _normalize_text(text: str) -> str:
    s = (text or '').lower().strip()
    for us, uk in SPELLING_VARIANTS:
        s = s.replace(uk, us)
    s = re.sub(r'\(.*?\)', '', s)
    s = re.sub(r'[^a-z0-9\s]', ' ', s)
    return ' '.join(s.split())


def seed_topography_aliases_and_variants(release: TerminologyRelease | None = None):
    """Add validated spelling variants (oesophagus, brainstem) and unambiguous clinical abbreviations."""
    if release is None:
        release = TerminologyRelease.objects.filter(
            classification_system='ICD-O-Topography',
            is_active=True,
        ).order_by('-is_default', '-imported_at').first()
    if not release:
        return 0

    added = 0
    for topo in ICDOTopography.objects.filter(release=release, is_selectable=True, is_active=True):
        lower = topo.clean_display_term.lower()
        for us, uk in SPELLING_VARIANTS:
            if us in lower:
                variant = re.sub(us, uk, topo.clean_display_term, flags=re.IGNORECASE)
                _, created = ICDOTopographyTerm.objects.get_or_create(
                    topography=topo,
                    normalized_term=' '.join(variant.lower().split()),
                    term_type='spelling_variant',
                    defaults={
                        'term': variant,
                        'source': 'Phase 2 Approved UK/US Spelling Variant',
                        'source_page': topo.source_page,
                        'validation_status': 'validated',
                        'is_active': True,
                    },
                )
                if created:
                    added += 1

    for abbr, code, note in UNAMBIGUOUS_ABBREVIATIONS:
        topo = ICDOTopography.objects.filter(release=release, code=code, is_selectable=True).first()
        if topo:
            _, created = ICDOTopographyTerm.objects.get_or_create(
                topography=topo,
                normalized_term=abbr.lower(),
                term_type='abbreviation',
                defaults={
                    'term': abbr,
                    'source': 'Phase 2 Clinical Abbreviation',
                    'source_page': topo.source_page,
                    'validation_status': 'validated',
                    'is_active': True,
                    'notes': note,
                },
            )
            if created:
                added += 1
    return added


def _find_candidate_for_site(site: AnatomicalSite, topo_by_code: dict[str, ICDOTopography]):
    hints = SITE_CATEGORY_HINTS.get(site.site_name, [])
    if not hints:
        return None, 'unmapped', 'requires_clarification', 'No automatic ICD-O category hint', 'Requires manual review'
    if len(hints) == 1:
        cat_code = hints[0]
        cat_obj = topo_by_code.get(cat_code)
        if cat_obj:
            # Check if single-subcategory category (e.g. C56.9, C61.9, C80.9)
            subs = [t for t in topo_by_code.values() if t.parent_category_id == cat_obj.id and t.is_selectable]
            if len(subs) == 1:
                return subs[0], 'exact', 'suggested', 'Single assignable subcategory in category', f'Category {cat_code} has single code {subs[0].code}'
            return cat_obj, 'broader', 'suggested', 'Category hint match', f'Maps clinically to category {cat_code}; select subsite for 4-char code'
    # Multiple ICD-O categories correspond to one local site (e.g. Oral cavity -> C00/C02/C03/C04/C05/C06)
    first_cat = topo_by_code.get(hints[0])
    return (
        first_cat,
        'related',
        'requires_clarification',
        'Multi-category local site',
        f"Local site '{site.site_name}' spans multiple ICD-O categories ({', '.join(hints)}); map at subsite level.",
    )


def _find_candidate_for_subsite(subsite: AnatomicalSubsite, topos: list[ICDOTopography], terms_by_topo: dict):
    site_name = subsite.anatomical_site.site_name
    sub_name = subsite.subsite_name
    sub_norm = _normalize_text(sub_name)

    if 'unspecified' in sub_norm or 'overlapping' in sub_norm:
        # Never force NOS or overlapping blindly; propose only within unambiguous single-category sites for review
        hints = SITE_CATEGORY_HINTS.get(site_name, [])
        if len(hints) == 1:
            suffix = '.8' if 'overlapping' in sub_norm else '.9'
            cand = next((t for t in topos if t.code == hints[0] + suffix and t.is_selectable), None)
            if cand:
                return cand, 'related', 'pending_review', 'Category residual/overlapping candidate', 'Verify residual/overlapping usage before approving'
        return None, 'unmapped', 'requires_clarification', 'Multi-category residual/overlapping', 'Ambiguous across multiple ICD-O categories; do not force NOS'

    hints = SITE_CATEGORY_HINTS.get(site_name, [])
    scoped = [
        t for t in topos
        if t.is_selectable and (not hints or (t.parent_category and t.parent_category.code in hints))
    ]

    # Token & exact lexical matching against preferred term + official related terms
    sub_tokens = set(sub_norm.split())
    best = None
    best_score = 0.0
    best_method = 'Unmapped'

    for t in scoped:
        candidate_strings = [t.clean_display_term] + [term.term for term in terms_by_topo.get(t.id, [])]
        for s in candidate_strings:
            s_norm = _normalize_text(s)
            if s_norm == sub_norm:
                return t, 'exact', 'suggested', 'Exact normalized match', f"Exact lexical match to '{s}'"
            s_tokens = set(s_norm.split())
            if not s_tokens:
                continue
            overlap = len(sub_tokens & s_tokens) / max(len(sub_tokens | s_tokens), 1)
            if sub_norm in s_norm or s_norm in sub_norm:
                overlap = max(overlap, 0.78)
            if overlap > best_score:
                best_score = overlap
                best = t
                best_method = f"Lexical similarity ({overlap:.2f}) against '{s}'"

    if best and best_score >= 0.55:
        rel = 'exact' if best_score >= 0.85 else 'related'
        status = 'suggested' if best_score >= 0.70 else 'requires_clarification'
        remark = 'Candidate matched by lexical overlap; requires clinician review'
        if hints and best.parent_category and best.parent_category.code != hints[0]:
            remark += f" (cross-category: {best.parent_category.code})"
        return best, rel, status, best_method, remark

    return None, 'unmapped', 'requires_clarification', 'No confident lexical match', 'Manual mapping review required'


@transaction.atomic
def propose_local_to_icdo_mappings(release: TerminologyRelease | None = None) -> dict:
    """
    Inspect all local AnatomicalSite & AnatomicalSubsite records and propose candidate
    mappings (never auto-approving without explicit administrative/clinical review).
    """
    if release is None:
        release = TerminologyRelease.objects.filter(
            classification_system='ICD-O-Topography',
            is_active=True,
        ).order_by('-is_default', '-imported_at').first()
    if not release:
        return {'sites_processed': 0, 'subsites_processed': 0}

    topos = list(ICDOTopography.objects.filter(release=release, is_active=True).select_related('parent_category'))
    topo_by_code = {t.code: t for t in topos}
    terms_by_topo = {}
    for term in ICDOTopographyTerm.objects.filter(topography__release=release, is_active=True):
        terms_by_topo.setdefault(term.topography_id, []).append(term)

    site_count = 0
    for site in AnatomicalSite.objects.all():
        site_count += 1
        if AnatomicalSiteMapping.objects.filter(local_site=site, release=release, is_active=True).exists():
            continue
        cand, rel, status, method, remark = _find_candidate_for_site(site, topo_by_code)
        AnatomicalSiteMapping.objects.create(
            local_site=site,
            topography=cand,
            release=release,
            mapping_relationship=rel,
            mapping_status=status,
            confidence_method=method,
            suggested_by='mapping_review_engine',
            clinical_remarks=remark,
        )

    subsite_count = 0
    for sub in AnatomicalSubsite.objects.select_related('anatomical_site').all():
        subsite_count += 1
        if AnatomicalSubsiteMapping.objects.filter(local_subsite=sub, release=release, is_active=True).exists():
            continue
        cand, rel, status, method, remark = _find_candidate_for_subsite(sub, topos, terms_by_topo)
        AnatomicalSubsiteMapping.objects.create(
            local_subsite=sub,
            topography=cand,
            release=release,
            mapping_relationship=rel,
            mapping_status=status,
            confidence_method=method,
            suggested_by='mapping_review_engine',
            clinical_remarks=remark,
        )

    return {'sites_processed': site_count, 'subsites_processed': subsite_count}


def generate_mapping_review_report(output_path: str | Path) -> Path:
    path = Path(output_path)
    lines = [
        "# Local Anatomical Site & Subsite to ICD-O-3 Topography Mapping Review Report",
        "",
        "> **Clinical Governance Note**: Candidate mappings below were generated for administrative & clinical review. "
        "None are auto-approved from text similarity alone; ambiguous or multi-category local terms are flagged for clarification.",
        "",
        "## 1. Primary Anatomical Sites",
        "",
        "| Site ID | Local Site Name | Suggested ICD-O Code | Suggested Official Term | Relationship | Method | Status | Review Remarks |",
        "|---:|---|---|---|---|---|---|---|",
    ]
    for m in AnatomicalSiteMapping.objects.select_related('local_site', 'topography').filter(is_active=True):
        code = m.topography.code if m.topography_id else '—'
        term = m.topography.clean_display_term if m.topography_id else 'Unmapped'
        lines.append(
            f"| {m.local_site_id} | {m.local_site.site_name} | {code} | {term} | "
            f"{m.get_mapping_relationship_display()} | {m.confidence_method} | {m.get_mapping_status_display()} | {m.clinical_remarks} |"
        )

    lines.extend([
        "",
        "## 2. Local Anatomical Subsites",
        "",
        "| Site ID | Local Site | Subsite ID | Local Subsite | Suggested ICD-O Code | Suggested Official Term | Relationship | Method | Status | Review Remarks |",
        "|---:|---|---:|---|---|---|---|---|---|---|",
    ])
    for m in AnatomicalSubsiteMapping.objects.select_related(
        'local_subsite__anatomical_site', 'topography'
    ).filter(is_active=True):
        code = m.topography.code if m.topography_id else '—'
        term = m.topography.clean_display_term if m.topography_id else 'Unmapped'
        lines.append(
            f"| {m.local_subsite.anatomical_site_id} | {m.local_subsite.anatomical_site.site_name} | "
            f"{m.local_subsite_id} | {m.local_subsite.subsite_name} | {code} | {term} | "
            f"{m.get_mapping_relationship_display()} | {m.confidence_method} | {m.get_mapping_status_display()} | {m.clinical_remarks} |"
        )

    path.write_text("\n".join(lines), encoding='utf-8')
    return path


def get_approved_topography_candidates(site_id: int | None, subsite_id: int | None) -> list[ICDOTopography]:
    """
    Return all approved, active, assignable ICD-O topography candidates belonging to the
    active default validated terminology release. Prevents outdated release mappings from
    auto-applying after a newer release is activated.
    """
    from django.db.models import F, Q

    rel_filter = (
        Q(topography__isnull=False)
        & Q(topography__is_selectable=True)
        & Q(topography__is_active=True)
        & Q(topography__release__is_active=True)
        & Q(topography__release__is_default=True)
        & Q(topography__release__validation_status='validated')
        & (Q(release__isnull=True) | Q(release_id=F('topography__release_id')))
    )

    if subsite_id:
        sub_maps = list(
            AnatomicalSubsiteMapping.objects.filter(
                local_subsite_id=subsite_id,
                mapping_status='approved',
                is_active=True,
            )
            .filter(rel_filter)
            .select_related('topography', 'topography__release', 'topography__parent_category')
        )
        if sub_maps:
            return [m.topography for m in sub_maps]

    if site_id:
        site_maps = list(
            AnatomicalSiteMapping.objects.filter(
                local_site_id=site_id,
                mapping_status='approved',
                is_active=True,
            )
            .filter(rel_filter)
            .select_related('topography', 'topography__release', 'topography__parent_category')
        )
        if site_maps:
            return [m.topography for m in site_maps]

    return []


def get_approved_topography_for_location(site_id: int | None, subsite_id: int | None) -> ICDOTopography | None:
    """
    Return an approved, unambiguous, assignable ICD-O topography code ONLY when
    exactly one valid approved mapping exists for the active default release.
    """
    candidates = get_approved_topography_candidates(site_id, subsite_id)
    if len(candidates) == 1:
        return candidates[0]
    return None


def has_unapproved_mapping_for_location(site_id: int | None, subsite_id: int | None) -> bool:
    if subsite_id and AnatomicalSubsiteMapping.objects.filter(
        local_subsite_id=subsite_id, is_active=True
    ).exclude(mapping_status='approved').exists():
        return True
    if site_id and AnatomicalSiteMapping.objects.filter(
        local_site_id=site_id, is_active=True
    ).exclude(mapping_status='approved').exists():
        return True
    return False


def get_alternative_topography_candidates(site_name: str, exclude_code: str = '', limit: int = 5) -> list[ICDOTopography]:
    """Return top assignable ICD-O candidates within the hinted categories for review UI."""
    hints = SITE_CATEGORY_HINTS.get(site_name, [])
    if not hints:
        return []
    qs = ICDOTopography.objects.filter(
        is_selectable=True,
        is_active=True,
        release__is_active=True,
        release__is_default=True,
        parent_category__code__in=hints,
    ).select_related('parent_category')
    if exclude_code:
        qs = qs.exclude(code=exclude_code)
    return list(qs.order_by('code')[:limit])
