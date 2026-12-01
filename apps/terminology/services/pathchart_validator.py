"""
Cancer PathCHART year-specific validation, site-aware histopathology search,
and histology-first reverse anatomical recommendation services.
"""
from __future__ import annotations

from typing import Any

from django.db.models import Case, IntegerField, Q, Value, When

from terminology.models import (
    AnatomicalSiteMapping,
    AnatomicalSubsiteMapping,
    CancerPathchartCombination,
    CancerPathchartValidity,
    HistologyCode,
    HistologyTerm,
    ICDOTopography,
    TerminologyRelease,
)
from terminology.services.pathchart_importer import (
    RAW_STATUS_LABELS,
    STATUS_INTERPRETATION_VERSION,
)


STATUS_BADGE_META = {
    'valid': {'label': 'Valid in PathCHART', 'short': 'Valid', 'tone': 'success'},
    'unlikely': {'label': 'Unlikely / Rare Combination', 'short': 'Unlikely', 'tone': 'warning'},
    'impossible': {'label': 'Impossible Combination', 'short': 'Impossible', 'tone': 'danger'},
    'not_yet_reviewed': {'label': 'Not Yet Reviewed by PathCHART (Status 9)', 'short': 'Not Reviewed (9)', 'tone': 'info'},
    'unverified_code': {'label': 'Unverified Status Code', 'short': 'Unverified', 'tone': 'warning'},
    'missing_combination': {'label': 'Omitted from CPC SMVL (Treated as Unlikely)', 'short': 'Omitted -> Unlikely', 'tone': 'warning'},
    'release_unavailable': {'label': 'PathCHART Validation Unavailable', 'short': 'Unavailable', 'tone': 'secondary'},
    'category_heading': {'label': 'Category Heading — Select Assignable Subsite', 'short': 'Subsite Needed', 'tone': 'warning'},
    'insufficient_data': {'label': 'Awaiting Site, Histology & Year', 'short': 'Incomplete', 'tone': 'secondary'},
    'not_applicable': {'label': 'Not Applicable (Non-Tumour)', 'short': 'N/A', 'tone': 'secondary'},
}


def normalize_icdo_edition(raw_edition: str | None) -> str:
    """Normalize ICD-O edition labels ('3', 'ICD-O-3', '3.2', '4', 'ICD-O-4') for comparison."""
    s = (raw_edition or '').strip().upper()
    if not s:
        return '3'
    if '4' in s:
        return '4'
    if '3' in s:
        return '3'
    return s


def detect_morphology_edition(histology_code: HistologyCode | None) -> str:
    if histology_code is None:
        return '3'
    src = (histology_code.source_version or '').strip()
    rel = (
        TerminologyRelease.objects.filter(
            classification_system='ICD-O-Morphology',
            release_version=src,
        )
        .only('edition')
        .first()
    )
    if rel and rel.edition:
        return normalize_icdo_edition(rel.edition)
    up = src.upper()
    if 'ICD-O-4' in up or up == '4' or 'ED.4' in up or 'ED4' in up:
        return '4'
    return '3'


def normalize_topography_codes(raw_code: str | None) -> tuple[str, str]:
    """Return (dotted_code, dotless_code) for a topography string like C50.9 or C509."""
    s = (raw_code or '').strip().upper()
    if not s:
        return '', ''
    dotless = s.replace('.', '')
    if len(dotless) == 4 and dotless.startswith('C'):
        return f"{dotless[:3]}.{dotless[3]}", dotless
    if len(dotless) == 3 and dotless.startswith('C'):
        return dotless, dotless
    return s, dotless


def extract_diagnosis_year(date_of_diagnosis=None, diagnosis_year: int | str | None = None) -> int | None:
    if diagnosis_year not in (None, ''):
        try:
            y = int(diagnosis_year)
            if 1900 <= y <= 2100:
                return y
        except (TypeError, ValueError):
            return None
    if date_of_diagnosis:
        return getattr(date_of_diagnosis, 'year', None)
    return None


def get_active_pathchart_releases(*, target_edition: str | None = None) -> list[TerminologyRelease]:
    qs = TerminologyRelease.objects.filter(
        classification_system='PathCHART',
        is_active=True,
        validation_status='validated',
        clinical_interpretation_verified=True,
    )
    if target_edition:
        qs = qs.filter(target_icdo_edition=normalize_icdo_edition(target_edition))
    return list(qs.order_by('applicable_year', '-is_default', '-imported_at', '-id'))


def select_pathchart_release_for_year(
    diagnosis_year: int | None,
    *,
    preferred_release_id: int | None = None,
    target_edition: str = '3',
) -> tuple[TerminologyRelease | None, str, str]:
    """
    Resolve the single authoritative Cancer PathCHART release for a diagnosis year & ICD-O edition.
    - Never permits an unknown diagnosis year to receive definitive year-specific validation.
    - Never allows an explicit release from a different year to validate the wrong diagnosis year.
    - Never activates inactive, unvalidated, clinically unverified, or edition-mismatched releases.
    - Uses deterministic selection (-is_default, -imported_at, -id) when multiple releases cover the same year.
    """
    norm_edition = normalize_icdo_edition(target_edition)

    if diagnosis_year is None:
        return (
            None,
            'year_unknown',
            'Diagnosis year is missing or unknown; definitive year-specific Cancer PathCHART validation cannot be performed.',
        )

    if preferred_release_id is not None:
        explicit_rel = TerminologyRelease.objects.filter(
            pk=int(preferred_release_id),
            classification_system='PathCHART',
        ).first()
        if not explicit_rel:
            return (None, 'explicit_release_not_found', 'Requested Cancer PathCHART release was not found.')
        if explicit_rel.validation_status != 'validated' or not explicit_rel.clinical_interpretation_verified:
            return (
                None,
                'release_unverified',
                f"Cancer PathCHART release '{explicit_rel.release_version}' has not passed both technical validation and official interpretation verification.",
            )
        if not explicit_rel.is_active:
            return (
                None,
                'release_inactive',
                f"Cancer PathCHART release '{explicit_rel.release_version}' is inactive and cannot be used for clinical validation.",
            )
        if normalize_icdo_edition(explicit_rel.target_icdo_edition) != norm_edition:
            return (
                None,
                'edition_mismatch',
                f"PathCHART release '{explicit_rel.release_version}' targets ICD-O-{explicit_rel.target_icdo_edition}, incompatible with ICD-O-{norm_edition} codes.",
            )
        if explicit_rel.applicable_year != diagnosis_year:
            return (
                None,
                'explicit_release_year_mismatch',
                f"Explicit release '{explicit_rel.release_version}' covers diagnosis year {explicit_rel.applicable_year} "
                f"and cannot clinically validate a {diagnosis_year} diagnosis.",
            )
        return explicit_rel, 'explicit_release', f"Matched explicit release {explicit_rel.release_version} for {diagnosis_year}."

    verified_all_editions = get_active_pathchart_releases(target_edition=None)
    if not verified_all_editions:
        return (
            None,
            'no_active_releases',
            'No active, technically validated, and clinically verified Cancer PathCHART releases are available.',
        )

    edition_releases = [
        r for r in verified_all_editions
        if normalize_icdo_edition(r.target_icdo_edition) == norm_edition
    ]
    if not edition_releases:
        return (
            None,
            'edition_mismatch',
            f"No active Cancer PathCHART release supports ICD-O Edition {norm_edition}.",
        )

    # Deterministic selection per applicable_year: never let an older release overwrite a newer/default one
    by_year: dict[int, list[TerminologyRelease]] = {}
    for r in edition_releases:
        if r.applicable_year:
            by_year.setdefault(r.applicable_year, []).append(r)

    if diagnosis_year in by_year:
        candidates = sorted(
            by_year[diagnosis_year],
            key=lambda rel: (
                1 if rel.is_default else 0,
                rel.imported_at.timestamp() if rel.imported_at else 0.0,
                rel.id,
            ),
            reverse=True,
        )
        chosen = candidates[0]
        return chosen, 'exact_year_match', f"Matched {chosen.release_version} for diagnosis year {diagnosis_year}."

    supported_years = sorted(by_year.keys())
    if supported_years:
        min_y, max_y = supported_years[0], supported_years[-1]
        if diagnosis_year < min_y:
            return (
                None,
                'year_before_supported',
                f"Diagnosis year {diagnosis_year} predates active Cancer PathCHART coverage ({min_y}–{max_y}).",
            )
        if diagnosis_year > max_y:
            return (
                None,
                'year_after_supported',
                f"Diagnosis year {diagnosis_year} exceeds available Cancer PathCHART releases ({min_y}–{max_y}); validation does not extrapolate {max_y} into future years.",
            )
    return (
        None,
        'year_gap',
        f"No active verified Cancer PathCHART release covers year {diagnosis_year}.",
    )


def _derive_registry_status(interpreted_status: str, *, is_overridden: bool = False) -> str:
    """
    Strictly distinguish clinical override completion from unreviewed discrepancies
    and from registry-valid concordant combinations.
    """
    if interpreted_status == 'valid':
        return 'concordant'
    if interpreted_status == 'unlikely':
        return 'unlikely_overridden' if is_overridden else 'unlikely_awaiting_review'
    if interpreted_status == 'impossible':
        return 'impossible_exceptionally_documented' if is_overridden else 'impossible_unresolved'
    if interpreted_status == 'not_yet_reviewed':
        return 'not_yet_reviewed'
    if interpreted_status in ('release_unavailable', 'unverified_code'):
        return 'validation_unavailable'
    if interpreted_status in ('insufficient_data', 'category_heading'):
        return 'coding_incomplete'
    if interpreted_status == 'not_applicable':
        return 'not_applicable'
    return 'not_evaluated'


def compare_combination_across_releases(
    *,
    topography_code: str,
    morphology_code: str,
    behaviour_code: str,
) -> dict[str, Any]:
    """
    Explicitly non-authoritative cross-year comparison across verified releases for reference/QA only.
    Never substitutes for authoritative year-matched clinical validation.
    """
    dotted, dotless = normalize_topography_codes(topography_code)
    morph = (morphology_code or '').strip().zfill(4)
    beh = (behaviour_code or '').strip()
    full_key = f"{dotless}{morph}{beh}" if (dotless and morph and beh != '') else ''
    comb = CancerPathchartCombination.objects.filter(full_key=full_key).first() if full_key else None
    releases = get_active_pathchart_releases()
    val_map = (
        {
            v.release_id: v
            for v in CancerPathchartValidity.objects.filter(combination=comb, release__in=releases)
        }
        if comb else {}
    )
    entries = []
    for rel in releases:
        v = val_map.get(rel.id)
        if v:
            entries.append({
                'release_id': rel.id,
                'release_version': rel.release_version,
                'applicable_year': rel.applicable_year,
                'raw_status_code': v.raw_status_code,
                'interpreted_status': v.interpreted_status,
                'badge': STATUS_BADGE_META.get(v.interpreted_status, STATUS_BADGE_META['unlikely']),
            })
        else:
            entries.append({
                'release_id': rel.id,
                'release_version': rel.release_version,
                'applicable_year': rel.applicable_year,
                'raw_status_code': 'omitted',
                'interpreted_status': 'unlikely',
                'badge': STATUS_BADGE_META['missing_combination'],
            })
    return {
        'is_authoritative_clinical_validation': False,
        'comparison_label': 'Cross-Year Reference Comparison (Non-Authoritative)',
        'full_key': full_key,
        'topography_code': dotted,
        'combined_code': f"{morph}/{beh}" if morph and beh != '' else '',
        'releases': entries,
    }


def validate_site_morphology_behaviour(
    *,
    topography_code: str | None = None,
    topography: ICDOTopography | None = None,
    morphology_code: str | None = None,
    behaviour_code: str | None = None,
    histology_code: HistologyCode | None = None,
    diagnosis_year: int | None = None,
    date_of_diagnosis=None,
    diagnosis_category: str | None = None,
    preferred_release_id: int | None = None,
    include_timeline: bool = True,
) -> dict[str, Any]:
    """
    Validate a (topography, morphology, behaviour, diagnosis_year) tuple against Cancer PathCHART.
    Returns structured evaluation details without modifying clinical records.
    """
    resolved_year = extract_diagnosis_year(date_of_diagnosis, diagnosis_year)

    if diagnosis_category == 'other_medical':
        return {
            'evaluated': False,
            'interpreted_status': 'not_applicable',
            'raw_status_code': '',
            'raw_status_label': '',
            'badge': STATUS_BADGE_META['not_applicable'],
            'registry_discrepancy_status': 'not_applicable',
            'diagnosis_year': resolved_year,
            'release': None,
            'release_version': '',
            'release_selection_reason': 'non_tumour_category',
            'full_key': '',
            'combination_id': None,
            'requires_override': False,
            'requires_review': False,
            'is_warning': False,
            'is_hard_alert': False,
            'message': 'Cancer PathCHART validation applies only to neoplastic diagnoses.',
            'timeline': [],
        }

    # Resolve topography object & codes
    if topography is not None:
        topo_obj = topography
        dotted_site, dotless_site = topo_obj.code, topo_obj.dotless_code or normalize_topography_codes(topo_obj.code)[1]
    else:
        dotted_site, dotless_site = normalize_topography_codes(topography_code)
        topo_obj = None
        if dotless_site:
            topo_obj = ICDOTopography.objects.filter(
                Q(dotless_code=dotless_site) | Q(code=dotted_site)
            ).first()
            if topo_obj:
                dotted_site = topo_obj.code
                dotless_site = topo_obj.dotless_code or dotless_site

    # Resolve morphology & behaviour
    if histology_code is not None:
        morph = (morphology_code or histology_code.morphology_code or '').strip()
        beh = (behaviour_code if behaviour_code not in (None, '') else histology_code.behaviour_code or '').strip()
    else:
        morph = (morphology_code or '').strip()
        beh = (behaviour_code or '').strip()

    if '/' in morph and not beh:
        parts = morph.split('/', 1)
        morph, beh = parts[0].strip(), parts[1].strip()

    # Explicit classification edition compatibility check (ICD-O-3 vs ICD-O-4 separation)
    topo_edition = (
        normalize_icdo_edition(topo_obj.release.edition)
        if (topo_obj and getattr(topo_obj, 'release_id', None) and topo_obj.release)
        else '3'
    )
    morph_edition = detect_morphology_edition(histology_code)

    if dotless_site and morph and beh != '' and topo_edition != morph_edition:
        return {
            'evaluated': True,
            'interpreted_status': 'release_unavailable',
            'raw_status_code': '',
            'raw_status_label': '',
            'badge': STATUS_BADGE_META['release_unavailable'],
            'registry_discrepancy_status': 'validation_unavailable',
            'diagnosis_year': resolved_year,
            'release': None,
            'release_version': '',
            'release_selection_reason': 'edition_mismatch',
            'target_icdo_edition': topo_edition,
            'full_key': '',
            'combination_id': None,
            'requires_override': False,
            'requires_review': False,
            'is_warning': True,
            'is_hard_alert': False,
            'message': (
                f"Incompatible classification editions: ICD-O Topography uses Edition {topo_edition} "
                f"while Histology uses Edition {morph_edition}. Cross-edition PathCHART validation is blocked."
            ),
            'timeline': [],
        }

    release, rel_reason, rel_msg = select_pathchart_release_for_year(
        resolved_year,
        preferred_release_id=preferred_release_id,
        target_edition=topo_edition,
    )

    # Insufficient data checks
    if not dotless_site or not morph or beh == '':
        return {
            'evaluated': False,
            'interpreted_status': 'insufficient_data',
            'raw_status_code': '',
            'raw_status_label': '',
            'badge': STATUS_BADGE_META['insufficient_data'],
            'registry_discrepancy_status': 'coding_incomplete',
            'diagnosis_year': resolved_year,
            'release': release,
            'release_version': release.release_version if release else '',
            'release_selection_reason': rel_reason,
            'target_icdo_edition': topo_edition,
            'full_key': '',
            'combination_id': None,
            'requires_override': False,
            'requires_review': False,
            'is_warning': False,
            'is_hard_alert': False,
            'message': 'Select an assignable ICD-O topography and histology/behaviour code to run Cancer PathCHART validation.',
            'timeline': [],
        }

    # Check category-level non-assignable topography (e.g., C50 instead of C50.9)
    if topo_obj and not topo_obj.is_selectable:
        return {
            'evaluated': False,
            'interpreted_status': 'category_heading',
            'raw_status_code': '',
            'raw_status_label': '',
            'badge': STATUS_BADGE_META['category_heading'],
            'registry_discrepancy_status': 'coding_incomplete',
            'diagnosis_year': resolved_year,
            'release': release,
            'release_version': release.release_version if release else '',
            'release_selection_reason': rel_reason,
            'target_icdo_edition': topo_edition,
            'full_key': '',
            'combination_id': None,
            'requires_override': False,
            'requires_review': False,
            'is_warning': True,
            'is_hard_alert': False,
            'message': (
                f"{topo_obj.code} ({topo_obj.preferred_term}) is a category heading. "
                "Select an assignable subsite code (e.g. Cxx.0–Cxx.9) for Cancer PathCHART combination validation."
            ),
            'timeline': [],
        }

    full_key = f"{dotless_site}{morph.zfill(4)}{beh}"
    comb = CancerPathchartCombination.objects.filter(full_key=full_key).first()

    # Non-authoritative cross-year reference timeline (reference/QA only)
    timeline = []
    if include_timeline and comb:
        vals = (
            CancerPathchartValidity.objects.filter(
                combination=comb,
                release__is_active=True,
                release__validation_status='validated',
                release__clinical_interpretation_verified=True,
            )
            .select_related('release')
            .order_by('release__applicable_year', '-release__is_default')
        )
        for v in vals:
            timeline.append({
                'release_id': v.release_id,
                'release_version': v.release.release_version,
                'applicable_year': v.release.applicable_year,
                'raw_status_code': v.raw_status_code,
                'interpreted_status': v.interpreted_status,
                'is_authoritative_for_diagnosis_year': (v.release.applicable_year == resolved_year),
                'badge': STATUS_BADGE_META.get(v.interpreted_status, STATUS_BADGE_META['missing_combination']),
            })

    if release is None:
        return {
            'evaluated': True,
            'interpreted_status': 'release_unavailable',
            'raw_status_code': '',
            'raw_status_label': '',
            'badge': STATUS_BADGE_META['release_unavailable'],
            'registry_discrepancy_status': 'validation_unavailable',
            'diagnosis_year': resolved_year,
            'release': None,
            'release_version': '',
            'release_selection_reason': rel_reason,
            'target_icdo_edition': topo_edition,
            'full_key': full_key,
            'combination_id': comb.id if comb else None,
            'requires_override': False,
            'requires_review': False,
            'is_warning': True,
            'is_hard_alert': False,
            'message': rel_msg,
            'timeline': timeline,
        }

    if comb is None:
        return {
            'evaluated': True,
            'interpreted_status': 'unlikely',
            'raw_status_code': 'omitted',
            'raw_status_label': RAW_STATUS_LABELS['omitted'],
            'status_interpretation_version': release.status_interpretation_version or STATUS_INTERPRETATION_VERSION,
            'badge': STATUS_BADGE_META['missing_combination'],
            'registry_discrepancy_status': _derive_registry_status('unlikely', is_overridden=False),
            'diagnosis_year': resolved_year,
            'release': release,
            'release_version': release.release_version,
            'release_selection_reason': rel_reason,
            'target_icdo_edition': release.target_icdo_edition or topo_edition,
            'full_key': full_key,
            'combination_id': None,
            'is_omitted_default': True,
            'requires_override': True,
            'requires_review': True,
            'is_warning': True,
            'is_hard_alert': False,
            'message': (
                f"Combination {dotted_site} + {morph}/{beh} ({full_key}) is omitted from "
                f"Cancer PathCHART ({release.release_version}). Per SEER Sept 2026 release notes, "
                "omitted ICD-O-3 combinations are treated as Unlikely (2) and require clinical review/override "
                "(note: /0 and /1 behaviors outside CNS are excluded from non-CNS SMVL)."
            ),
            'timeline': timeline,
        }

    val = CancerPathchartValidity.objects.filter(combination=comb, release=release).first()
    if val is None:
        return {
            'evaluated': True,
            'interpreted_status': 'unlikely',
            'raw_status_code': 'omitted',
            'raw_status_label': RAW_STATUS_LABELS['omitted'],
            'status_interpretation_version': release.status_interpretation_version or STATUS_INTERPRETATION_VERSION,
            'badge': STATUS_BADGE_META['missing_combination'],
            'registry_discrepancy_status': _derive_registry_status('unlikely', is_overridden=False),
            'diagnosis_year': resolved_year,
            'release': release,
            'release_version': release.release_version,
            'release_selection_reason': rel_reason,
            'target_icdo_edition': release.target_icdo_edition or topo_edition,
            'full_key': full_key,
            'combination_id': comb.id,
            'is_omitted_default': True,
            'requires_override': True,
            'requires_review': True,
            'is_warning': True,
            'is_hard_alert': False,
            'message': f"{full_key} is omitted from release {release.release_version} (treated as Unlikely per SEER SMVL specification).",
            'timeline': timeline,
        }

    interp = val.interpreted_status
    raw = val.raw_status_code
    raw_label = RAW_STATUS_LABELS.get(raw, f"Raw code {raw}")
    requires_override = interp in ('unlikely', 'impossible')
    requires_review = interp in ('unlikely', 'impossible', 'not_yet_reviewed', 'unverified_code')

    if interp == 'valid':
        msg = f"Valid site–morphology–behaviour combination in {release.release_version} ({resolved_year})."
    elif interp == 'unlikely':
        msg = (
            f"Unlikely combination in {release.release_version} ({resolved_year}) [raw status {raw}]: "
            f"{dotted_site} + {morph}/{beh}. Document clinical justification to proceed with an override."
        )
    elif interp == 'impossible':
        msg = (
            f"IMPOSSIBLE combination per {release.release_version} ({resolved_year}) [raw status {raw}]: "
            f"{dotted_site} + {morph}/{beh}. Verify primary site vs metastasis or histology/behaviour; "
            "saving requires explicit clinical override + mandatory coding review."
        )
    elif interp == 'not_yet_reviewed':
        msg = (
            f"Site {dotted_site} is not yet reviewed in {release.release_version} [raw status {raw}]. "
            "No Cancer PathCHART rejection applied; verify pathology carefully."
        )
    else:
        msg = f"Unverified PathCHART status code '{raw}' for {full_key} in {release.release_version}."

    return {
        'evaluated': True,
        'interpreted_status': interp,
        'raw_status_code': raw,
        'raw_status_label': raw_label,
        'status_interpretation_version': release.status_interpretation_version or STATUS_INTERPRETATION_VERSION,
        'target_icdo_edition': release.target_icdo_edition or topo_edition,
        'badge': STATUS_BADGE_META.get(interp, STATUS_BADGE_META['missing_combination']),
        'registry_discrepancy_status': _derive_registry_status(interp, is_overridden=False),
        'diagnosis_year': resolved_year,
        'release': release,
        'release_version': release.release_version,
        'release_selection_reason': rel_reason,
        'full_key': full_key,
        'combination_id': comb.id,
        'is_omitted_default': False,
        'requires_override': requires_override,
        'requires_review': requires_review,
        'is_warning': interp in ('unlikely', 'not_yet_reviewed', 'unverified_code'),
        'is_hard_alert': interp == 'impossible',
        'message': msg,
        'timeline': timeline,
    }


def search_pathchart_histologies(
    *,
    query: str = '',
    topography_code: str | None = None,
    diagnosis_year: int | None = None,
    date_of_diagnosis=None,
    release_id: int | None = None,
    mode: str = 'site_specific',
    include_unlikely: bool = True,
    behaviour_filter: str = '',
    limit: int = 35,
) -> dict[str, Any]:
    """
    Search histopathology terms with Mode A (site-specific validated candidates)
    or Mode B (all local ICD-O histology terms annotated with live PathCHART status).
    """
    q = (query or '').strip()
    resolved_year = extract_diagnosis_year(date_of_diagnosis, diagnosis_year)
    dotted_site, dotless_site = normalize_topography_codes(topography_code)
    release, rel_reason, rel_msg = select_pathchart_release_for_year(
        resolved_year,
        preferred_release_id=release_id,
    )

    topo_obj = None
    if dotless_site:
        topo_obj = ICDOTopography.objects.filter(
            Q(dotless_code=dotless_site) | Q(code=dotted_site)
        ).first()

    # Determine if site-specific mode can operate strictly
    effective_mode = mode
    fallback_note = ''
    if mode == 'site_specific':
        if not dotless_site or (topo_obj and not topo_obj.is_selectable):
            effective_mode = 'all'
            fallback_note = 'Select an assignable ICD-O topography to filter by PathCHART site rules.'
        elif release is None:
            effective_mode = 'all'
            fallback_note = rel_msg

    # Lookup map of PathCHART statuses for this site + release
    cpc_status_by_pair: dict[tuple[str, str], tuple[str, str]] = {}
    if release and dotless_site and (not topo_obj or topo_obj.is_selectable):
        allowed_filter = ['valid', 'unlikely'] if (effective_mode == 'site_specific' and include_unlikely) else ['valid']
        val_qs = CancerPathchartValidity.objects.filter(
            release=release,
            combination__dotless_topography_code=dotless_site,
        )
        if effective_mode == 'site_specific':
            val_qs = val_qs.filter(interpreted_status__in=allowed_filter)
        for morph, beh, raw_c, interp in val_qs.values_list(
            'combination__morphology_code',
            'combination__behaviour_code',
            'raw_status_code',
            'interpreted_status',
        ):
            cpc_status_by_pair[(morph, beh)] = (raw_c, interp)

        # If a site has 0 valid/unlikely rows because it is entirely status '9' (not_yet_reviewed),
        # keep usability high by surfacing that info and falling back cleanly to all histologies.
        if effective_mode == 'site_specific' and not cpc_status_by_pair:
            has_unreviewed = CancerPathchartValidity.objects.filter(
                release=release,
                combination__dotless_topography_code=dotless_site,
                interpreted_status='not_yet_reviewed',
            ).exists()
            if has_unreviewed:
                effective_mode = 'all'
                fallback_note = (
                    f"Site {dotted_site} is marked 'Not Yet Reviewed (9)' in {release.release_version}; "
                    "showing all histologies with status annotation."
                )
                for morph, beh, raw_c, interp in CancerPathchartValidity.objects.filter(
                    release=release,
                    combination__dotless_topography_code=dotless_site,
                ).values_list(
                    'combination__morphology_code',
                    'combination__behaviour_code',
                    'raw_status_code',
                    'interpreted_status',
                ):
                    cpc_status_by_pair[(morph, beh)] = (raw_c, interp)

    term_qs = HistologyTerm.objects.filter(is_active=True).select_related('histology_code', 'histology_code__behaviour')
    if q:
        q_norm = q.replace('M', '').replace('m', '').strip()
        q_low = q.lower()
        term_qs = term_qs.filter(
            Q(histology_code__combined_code__icontains=q_norm)
            | Q(histology_code__morphology_code__icontains=q_norm)
            | Q(histology_term__icontains=q)
            | Q(histology_term_lower__contains=q_low)
            | Q(aliases__is_active=True, aliases__is_validated=True, aliases__alias_lower__contains=q_low)
        ).distinct()
    if behaviour_filter:
        term_qs = term_qs.filter(histology_code__behaviour_code=behaviour_filter)

    if effective_mode == 'site_specific' and cpc_status_by_pair:
        valid_pairs = [k for k, (_r, i) in cpc_status_by_pair.items() if i == 'valid']
        unlikely_pairs = [k for k, (_r, i) in cpc_status_by_pair.items() if i == 'unlikely']
        eligible_morphs = {m for m, _b in cpc_status_by_pair.keys()}
        term_qs = term_qs.filter(histology_code__morphology_code__in=eligible_morphs)

        # Prioritize Preferred terms & exact/prefix matches before filtering exact (morph, beh) tuples
        if q:
            term_qs = term_qs.annotate(
                relevance=Case(
                    When(histology_code__combined_code__iexact=q, then=Value(0)),
                    When(histology_code__morphology_code__istartswith=q, then=Value(1)),
                    When(is_preferred=True, histology_term__istartswith=q, then=Value(2)),
                    When(is_preferred=True, then=Value(3)),
                    default=Value(4),
                    output_field=IntegerField(),
                )
            ).order_by('relevance', '-is_preferred', 'histology_code__combined_code', 'histology_term')
        else:
            term_qs = term_qs.order_by('-is_preferred', 'histology_code__combined_code', 'histology_term')

        # Prefer showing distinct HistologyCode preferred terms first when no specific synonym search
        results = []
        seen_ids = set()
        valid_set = set(valid_pairs)
        unlikely_set = set(unlikely_pairs)
        # Fetch bounded candidates and preserve ranking (Valid before Unlikely)
        valid_rows = []
        unlikely_rows = []
        for t in term_qs[: limit * 6]:
            pair = (t.histology_code.morphology_code, t.histology_code.behaviour_code)
            if pair not in valid_set and pair not in unlikely_set:
                continue
            if not q and not t.is_preferred:
                continue
            if t.id in seen_ids:
                continue
            seen_ids.add(t.id)
            raw_c, interp = cpc_status_by_pair[pair]
            row = _serialize_histology_search_item(t, raw_c, interp)
            if interp == 'valid':
                valid_rows.append(row)
            else:
                unlikely_rows.append(row)
            if len(valid_rows) + len(unlikely_rows) >= limit and not q:
                # collect a few more in case valid rows come slightly later
                if len(valid_rows) >= limit:
                    break
        results = (valid_rows + unlikely_rows)[:limit]
    else:
        if q:
            term_qs = term_qs.annotate(
                relevance=Case(
                    When(histology_code__combined_code__iexact=q, then=Value(0)),
                    When(histology_code__morphology_code__istartswith=q, then=Value(1)),
                    When(is_preferred=True, histology_term__istartswith=q, then=Value(2)),
                    When(is_preferred=True, then=Value(3)),
                    default=Value(4),
                    output_field=IntegerField(),
                )
            ).order_by('relevance', '-is_preferred', 'histology_code__combined_code', 'histology_term')
        else:
            term_qs = term_qs.filter(is_preferred=True).order_by('histology_code__combined_code', 'histology_term')

        results = []
        for t in term_qs[:limit]:
            pair = (t.histology_code.morphology_code, t.histology_code.behaviour_code)
            if pair in cpc_status_by_pair:
                raw_c, interp = cpc_status_by_pair[pair]
            elif release is None:
                raw_c, interp = '', 'release_unavailable'
            elif dotless_site and (not topo_obj or topo_obj.is_selectable):
                raw_c, interp = 'omitted', 'missing_combination'
            else:
                raw_c, interp = '', 'insufficient_data'
            results.append(_serialize_histology_search_item(t, raw_c, interp))

    return {
        'mode_requested': mode,
        'mode_effective': effective_mode,
        'fallback_note': fallback_note,
        'is_exhaustive_notice': 'Local histology picklist reflects curated ICD-O-3 master terms only; record verbatim pathology text if an exact morphology is absent.',
        'topography_code': dotted_site,
        'diagnosis_year': resolved_year,
        'release_version': release.release_version if release else '',
        'release_selection_reason': rel_reason,
        'count': len(results),
        'results': results,
    }


def _serialize_histology_search_item(t: HistologyTerm, raw_code: str, interp: str) -> dict[str, Any]:
    hc = t.histology_code
    return {
        'id': t.id,
        'histology_term_id': t.id,
        'histology_code_id': hc.id,
        'term': t.histology_term,
        'histology_term': t.histology_term,
        'preferred_term': t.histology_term,
        'morphology_code': hc.morphology_code,
        'behaviour_code': hc.behaviour_code,
        'combined_code': hc.combined_code,
        'behaviour_description': hc.behaviour.description if hc.behaviour_id else '',
        'is_preferred': t.is_preferred,
        'pathchart_raw_status': raw_code,
        'pathchart_interpreted_status': interp,
        'pathchart_badge': STATUS_BADGE_META.get(interp, STATUS_BADGE_META['missing_combination']),
    }


def get_recommended_sites_for_histology(
    *,
    morphology_code: str,
    behaviour_code: str,
    diagnosis_year: int | None = None,
    date_of_diagnosis=None,
    release_id: int | None = None,
    query: str = '',
    limit: int = 40,
) -> dict[str, Any]:
    """
    Histology-first reverse anatomical recommendation using Cancer PathCHART.
    Advisory only: never auto-assigns an anatomical primary site.
    """
    morph = (morphology_code or '').strip().zfill(4)
    beh = (behaviour_code or '').strip()
    if '/' in morph and not beh:
        parts = morph.split('/', 1)
        morph, beh = parts[0].strip().zfill(4), parts[1].strip()

    resolved_year = extract_diagnosis_year(date_of_diagnosis, diagnosis_year)
    release, rel_reason, rel_msg = select_pathchart_release_for_year(
        resolved_year,
        preferred_release_id=release_id,
    )

    if not morph or beh == '':
        return {
            'release_version': release.release_version if release else '',
            'release_selection_reason': rel_reason,
            'diagnosis_year': resolved_year,
            'valid_sites': [],
            'unlikely_sites': [],
            'summary': {},
            'message': 'Select a histopathology term with morphology and behaviour codes to view recommended sites.',
        }

    if release is None:
        return {
            'release_version': '',
            'release_selection_reason': rel_reason,
            'diagnosis_year': resolved_year,
            'valid_sites': [],
            'unlikely_sites': [],
            'summary': {},
            'message': rel_msg,
        }

    base_qs = CancerPathchartValidity.objects.filter(
        release=release,
        combination__morphology_code=morph,
        combination__behaviour_code=beh,
    ).select_related('combination__topography', 'combination__topography__parent_category')

    if query:
        q = query.strip()
        base_qs = base_qs.filter(
            Q(combination__topography_code__icontains=q)
            | Q(combination__dotless_topography_code__icontains=q)
            | Q(combination__topography__preferred_term__icontains=q)
        )

    # Compute breakdown counts cleanly
    summary_counts = {'valid': 0, 'unlikely': 0, 'impossible': 0, 'not_yet_reviewed': 0}
    for st in base_qs.values_list('interpreted_status', flat=True):
        if st in summary_counts:
            summary_counts[st] += 1

    valid_vals = list(
        base_qs.filter(interpreted_status='valid')
        .order_by('combination__topography_code')[:limit]
    )
    unlikely_vals = list(
        base_qs.filter(interpreted_status='unlikely')
        .order_by('combination__topography_code')[: min(limit, 25)]
    )

    # Enrich with approved local site/subsite mappings if any (strictly approved-only)
    topo_ids = [
        v.combination.topography_id
        for v in (valid_vals + unlikely_vals)
        if v.combination.topography_id
    ]
    approved_site_map = {}
    approved_subsite_map = {}
    if topo_ids:
        for m in AnatomicalSiteMapping.objects.filter(
            topography_id__in=topo_ids,
            mapping_status='approved',
        ).select_related('local_site'):
            approved_site_map.setdefault(m.topography_id, []).append(
                {'id': m.local_site_id, 'name': m.local_site.site_name}
            )
        for m in AnatomicalSubsiteMapping.objects.filter(
            topography_id__in=topo_ids,
            mapping_status='approved',
        ).select_related('local_subsite', 'local_subsite__anatomical_site'):
            approved_subsite_map.setdefault(m.topography_id, []).append({
                'id': m.local_subsite_id,
                'name': m.local_subsite.subsite_name,
                'site_id': m.local_subsite.anatomical_site_id,
                'site_name': m.local_subsite.anatomical_site.site_name,
            })

    def _serialize_site(val: CancerPathchartValidity) -> dict[str, Any]:
        c = val.combination
        topo = c.topography
        parent = topo.parent_category if (topo and topo.parent_category_id) else None
        return {
            'topography_id': topo.id if topo else None,
            'topography_code': topo.code if topo else c.topography_code,
            'dotless_code': c.dotless_topography_code,
            'preferred_term': topo.preferred_term if topo else f"Unlinked Site {c.topography_code}",
            'parent_category_code': parent.code if parent else '',
            'parent_category_term': parent.preferred_term if parent else '',
            'is_selectable': topo.is_selectable if topo else False,
            'raw_status_code': val.raw_status_code,
            'interpreted_status': val.interpreted_status,
            'badge': STATUS_BADGE_META.get(val.interpreted_status, STATUS_BADGE_META['valid']),
            'approved_local_sites': approved_site_map.get(topo.id, []) if topo else [],
            'approved_local_subsites': approved_subsite_map.get(topo.id, []) if topo else [],
        }

    return {
        'release_version': release.release_version,
        'release_selection_reason': rel_reason,
        'diagnosis_year': resolved_year,
        'morphology_code': morph,
        'behaviour_code': beh,
        'combined_code': f"{morph}/{beh}",
        'valid_sites': [_serialize_site(v) for v in valid_vals],
        'unlikely_sites': [_serialize_site(v) for v in unlikely_vals],
        'summary': summary_counts,
        'message': (
            f"Showing Cancer PathCHART ({release.release_version}) anatomical recommendations for {morph}/{beh} "
            "— advisory only; clinician selects primary site."
        ),
    }
