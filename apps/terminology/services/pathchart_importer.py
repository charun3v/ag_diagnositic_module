"""
Cancer PathCHART SMVL importer & terminology reconciliation service.

Supports multi-release workbooks (e.g., Cancer_PathCHART_2024C_2025C_2026B_2027.xlsx)
and CSV exports with streaming row iteration, dry-run validation, strict separation
between raw workbook status codes and interpreted statuses, batched idempotent
database persistence, and reconciliation against ICDOTopography and HistologyCode.
"""
from __future__ import annotations

import csv
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from django.db import transaction
from django.utils import timezone

from terminology.models import (
    CancerPathchartCombination,
    CancerPathchartValidity,
    HistologyCode,
    ICDOTopography,
    TerminologyImportHistory,
    TerminologyImportIssue,
    TerminologyRelease,
)
from terminology.services.xlsx_reader import compute_file_sha256, iter_xlsx_rows


STATUS_INTERPRETATION_VERSION = 'CPC-SMVL-v1.1-SEER-Sept2026'

# Official Cancer PathCHART SMVL status mapping (Sept 11, 2026 NCI SEER Release Notes):
# Raw workbook numeric codes are always stored verbatim alongside interpreted_status.
RAW_STATUS_INTERPRETATION = {
    '1': 'valid',
    '2': 'unlikely',
    '3': 'impossible',
    '9': 'not_yet_reviewed',
}

RAW_STATUS_LABELS = {
    '1': 'Valid (Biologically valid ICD-O-3.2 combination)',
    '2': 'Unlikely (Triggers N7040 edit; requires override/correction)',
    '3': 'Impossible (Biologically impossible; cannot be coded as written)',
    '9': 'Not Reviewed by Cancer PathCHART for Target Year (Treated as Unlikely)',
    'omitted': 'Omitted from CPC SMVL (Treated as Unlikely per SEER Sept 2026 Release Notes)',
}

CPC_COL_RE = re.compile(r'^CPC(\d{4})([A-Za-z0-9_]*)$')


@dataclass(frozen=True)
class PathchartColumnSpec:
    column_name: str
    release_version: str
    applicable_year: int
    revision: str


def normalize_dotless_to_dotted_site(dotless_code: str) -> str:
    s = (dotless_code or '').strip().upper().replace('.', '')
    if len(s) == 4 and s.startswith('C'):
        return f"{s[:3]}.{s[3]}"
    return s


def expected_legacy_key(site_dotless: str, hist: str, beh: str) -> str:
    digits = site_dotless[1:] if site_dotless.upper().startswith('C') else site_dotless
    if digits.isdigit():
        num = int(digits)
        prefix = '' if num == 0 else str(num)
        return f"{prefix}{hist}{beh}"
    return f"{hist}{beh}"


def interpret_raw_status(raw_code: str) -> tuple[str, bool]:
    """Return (interpreted_status, is_known_code)."""
    code = (raw_code or '').strip()
    if code in RAW_STATUS_INTERPRETATION:
        return RAW_STATUS_INTERPRETATION[code], True
    return 'unverified_code', False


def _iter_spreadsheet_rows(file_path: Path, sheet_name: str | None = None):
    if file_path.suffix.lower() == '.csv':
        with open(file_path, 'r', encoding='utf-8-sig', newline='') as f:
            reader = csv.reader(f)
            for row in reader:
                yield row
    else:
        yield from iter_xlsx_rows(file_path, sheet_name=sheet_name)


def _detect_release_columns(headers: list[str]) -> list[PathchartColumnSpec]:
    specs = []
    for h in headers:
        col = str(h or '').strip()
        m = CPC_COL_RE.match(col)
        if m:
            year = int(m.group(1))
            rev = m.group(2) or ''
            specs.append(
                PathchartColumnSpec(
                    column_name=col,
                    release_version=col,
                    applicable_year=year,
                    revision=rev,
                )
            )
    return specs


def _normalize_cell(val) -> str:
    if val is None:
        return ''
    if isinstance(val, float) and val.is_integer():
        return str(int(val))
    return str(val).strip()


def import_cancer_pathchart_file(
    file_path: str | Path,
    *,
    sheet_name: str | None = None,
    user=None,
    dry_run: bool = False,
    batch_size: int = 5000,
    activate_releases: bool = True,
    verify_clinical_interpretation: bool = True,
    target_icdo_edition: str = '3',
) -> dict:
    """
    Import or dry-run validate a Cancer PathCHART workbook/CSV into normalized
    TerminologyRelease, CancerPathchartCombination, and CancerPathchartValidity records.
    """
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"Cancer PathCHART file not found: {path}")

    checksum = compute_file_sha256(path)
    row_iter = _iter_spreadsheet_rows(path, sheet_name=sheet_name)

    try:
        raw_headers = next(row_iter)
    except StopIteration:
        raise ValueError(f"File {path.name} is empty.")

    headers = [_normalize_cell(h) for h in raw_headers]
    header_idx = {h: idx for idx, h in enumerate(headers) if h}
    required_base = ['Key', 'FullKey', 'Site', 'Hist', 'Beh']
    missing_base = [c for c in required_base if c not in header_idx]
    if missing_base:
        raise ValueError(f"Missing required Cancer PathCHART columns: {missing_base}")

    release_specs = _detect_release_columns(headers)
    if not release_specs:
        raise ValueError("No CPCYYYY* status columns (e.g. CPC2024C, CPC2027) found in header.")

    key_i = header_idx['Key']
    full_key_i = header_idx['FullKey']
    site_i = header_idx['Site']
    hist_i = header_idx['Hist']
    beh_i = header_idx['Beh']
    rel_indices = [(spec, header_idx[spec.column_name]) for spec in release_specs]

    # Preload ICDOTopography and HistologyCode matching tables
    topo_by_dotless = {
        t.dotless_code.upper(): t.id
        for t in ICDOTopography.objects.only('id', 'dotless_code')
        if t.dotless_code
    }
    hist_by_pair = {
        (h.morphology_code.strip(), h.behaviour_code.strip()): h.id
        for h in HistologyCode.objects.only('id', 'morphology_code', 'behaviour_code')
    }

    seen_full_keys: set[str] = set()
    unique_sites: set[str] = set()
    matched_sites: set[str] = set()
    unmatched_sites: set[str] = set()
    unique_morphs: set[tuple[str, str]] = set()
    matched_morphs: set[tuple[str, str]] = set()
    unmatched_morphs: set[tuple[str, str]] = set()

    status_counts: dict[str, Counter] = {spec.release_version: Counter() for spec in release_specs}
    behaviour_counts: Counter = Counter()
    issues: list[dict] = []
    source_rows = 0
    invalid_rows = 0
    legacy_key_mismatch_count = 0

    parsed_rows: list[tuple] = []

    for row_num, raw_row in enumerate(row_iter, start=2):
        if not raw_row or all(v is None or str(v).strip() == '' for v in raw_row):
            continue
        source_rows += 1
        max_needed = max(full_key_i, site_i, hist_i, beh_i, key_i, *(idx for _, idx in rel_indices))
        if len(raw_row) <= max_needed:
            raw_row = list(raw_row) + [None] * (max_needed - len(raw_row) + 1)

        legacy_key = _normalize_cell(raw_row[key_i])
        full_key = _normalize_cell(raw_row[full_key_i]).upper()
        site = _normalize_cell(raw_row[site_i]).upper().replace('.', '')
        hist = _normalize_cell(raw_row[hist_i]).zfill(4)
        beh = _normalize_cell(raw_row[beh_i])

        if not full_key or not site or not hist or not beh:
            invalid_rows += 1
            if len(issues) < 2000:
                issues.append({
                    'row_number': row_num,
                    'severity': 'error',
                    'code_or_key': full_key or legacy_key,
                    'message': 'Missing required FullKey, Site, Hist, or Beh value.',
                    'raw_row': {'Site': site, 'Hist': hist, 'Beh': beh},
                })
            continue

        expected_fk = f"{site}{hist}{beh}"
        if full_key != expected_fk:
            invalid_rows += 1
            if len(issues) < 2000:
                issues.append({
                    'row_number': row_num,
                    'severity': 'error',
                    'code_or_key': full_key,
                    'message': f"FullKey '{full_key}' does not equal Site+Hist+Beh '{expected_fk}'.",
                    'raw_row': {'FullKey': full_key, 'Expected': expected_fk},
                })
            continue

        if full_key in seen_full_keys:
            invalid_rows += 1
            if len(issues) < 2000:
                issues.append({
                    'row_number': row_num,
                    'severity': 'error',
                    'code_or_key': full_key,
                    'message': f"Duplicate FullKey '{full_key}' in workbook.",
                    'raw_row': {'FullKey': full_key},
                })
            continue
        seen_full_keys.add(full_key)

        if legacy_key and legacy_key != expected_legacy_key(site, hist, beh):
            legacy_key_mismatch_count += 1
            if len(issues) < 2000:
                issues.append({
                    'row_number': row_num,
                    'severity': 'warning',
                    'code_or_key': full_key,
                    'message': f"Key '{legacy_key}' differs from expected integer site+hist+beh key.",
                    'raw_row': {'Key': legacy_key, 'FullKey': full_key},
                })

        dotted_site = normalize_dotless_to_dotted_site(site)
        topo_id = topo_by_dotless.get(site)
        hist_id = hist_by_pair.get((hist, beh))

        unique_sites.add(site)
        if topo_id:
            matched_sites.add(site)
        else:
            unmatched_sites.add(site)

        unique_morphs.add((hist, beh))
        if hist_id:
            matched_morphs.add((hist, beh))
        else:
            unmatched_morphs.add((hist, beh))

        behaviour_counts[beh] += 1

        rel_statuses = []
        for spec, idx in rel_indices:
            raw_val = _normalize_cell(raw_row[idx])
            interp, known = interpret_raw_status(raw_val)
            status_counts[spec.release_version][raw_val] += 1
            if not known and len(issues) < 2000:
                issues.append({
                    'row_number': row_num,
                    'severity': 'warning',
                    'code_or_key': full_key,
                    'message': f"Unverified numeric status '{raw_val}' in column {spec.column_name}.",
                    'raw_row': {spec.column_name: raw_val},
                })
            rel_statuses.append((spec.release_version, spec.column_name, raw_val, interp))

        if not dry_run:
            parsed_rows.append(
                (
                    row_num,
                    legacy_key,
                    full_key,
                    site,
                    dotted_site,
                    hist,
                    beh,
                    f"{hist}/{beh}",
                    topo_id,
                    hist_id,
                    rel_statuses,
                )
            )

    comb_created = 0
    comb_updated = 0
    comb_unchanged = 0
    val_created = 0
    val_updated = 0
    val_unchanged = 0
    releases_by_version: dict[str, TerminologyRelease] = {}

    if not dry_run and not any(i['severity'] == 'error' for i in issues):
        has_unverified_status = any(
            k not in RAW_STATUS_INTERPRETATION
            for rel_counts in status_counts.values()
            for k in rel_counts.keys()
        )
        effective_verified = bool(verify_clinical_interpretation and not has_unverified_status)
        effective_active = bool(activate_releases and effective_verified)

        with transaction.atomic():
            for spec in release_specs:
                if effective_active:
                    TerminologyRelease.objects.filter(
                        classification_system='PathCHART',
                        applicable_year=spec.applicable_year,
                        edition='SMVL',
                        is_default=True,
                    ).exclude(release_version=spec.release_version).update(is_default=False)

                rel, _ = TerminologyRelease.objects.get_or_create(
                    classification_system='PathCHART',
                    release_version=spec.release_version,
                    defaults={
                        'edition': 'SMVL',
                        'revision': spec.revision or 'final',
                        'release_year': str(spec.applicable_year),
                        'applicable_year': spec.applicable_year,
                        'source_organisation': 'NCI SEER Cancer PathCHART',
                        'source_filename': path.name,
                        'source_type': path.suffix.lstrip('.').upper(),
                        'source_checksum': checksum,
                        'source_worksheet': sheet_name or 'SMVL_RC7',
                        'source_column': spec.column_name,
                        'status_interpretation_version': STATUS_INTERPRETATION_VERSION if effective_verified else 'UNVERIFIED',
                        'clinical_interpretation_verified': effective_verified,
                        'target_icdo_edition': target_icdo_edition,
                        'validation_status': 'validated',
                        'is_active': effective_active,
                        'is_default': effective_active,
                        'notes': f"Imported from {path.name} ({spec.column_name}) covering {spec.applicable_year}.",
                    },
                )
                rel.edition = 'SMVL'
                rel.revision = spec.revision or rel.revision or 'final'
                rel.release_year = str(spec.applicable_year)
                rel.applicable_year = spec.applicable_year
                rel.source_filename = path.name
                rel.source_checksum = checksum
                rel.source_worksheet = sheet_name or rel.source_worksheet or 'SMVL_RC7'
                rel.source_column = spec.column_name
                rel.status_interpretation_version = (
                    STATUS_INTERPRETATION_VERSION if effective_verified else 'UNVERIFIED'
                )
                rel.clinical_interpretation_verified = effective_verified
                rel.target_icdo_edition = target_icdo_edition
                rel.validation_status = 'validated'
                rel.combination_count = len(parsed_rows)
                rel.is_active = effective_active
                rel.is_default = effective_active
                rel.imported_at = timezone.now()
                rel.save()
                releases_by_version[spec.release_version] = rel

            existing_combs = {
                row[1]: row
                for row in CancerPathchartCombination.objects.values_list(
                    'id',
                    'full_key',
                    'topography_id',
                    'histology_code_id',
                    'legacy_key',
                )
            }

            to_create_combs: list[CancerPathchartCombination] = []
            to_update_combs: list[CancerPathchartCombination] = []
            for (
                _row_num,
                legacy_key,
                full_key,
                site,
                dotted_site,
                hist,
                beh,
                combined_morph,
                topo_id,
                hist_id,
                _rel_statuses,
            ) in parsed_rows:
                ex = existing_combs.get(full_key)
                if ex is None:
                    to_create_combs.append(
                        CancerPathchartCombination(
                            legacy_key=legacy_key,
                            full_key=full_key,
                            dotless_topography_code=site,
                            topography_code=dotted_site,
                            morphology_code=hist,
                            behaviour_code=beh,
                            combined_morphology_code=combined_morph,
                            topography_id=topo_id,
                            histology_code_id=hist_id,
                            is_site_matched=bool(topo_id),
                            is_histology_matched=bool(hist_id),
                        )
                    )
                else:
                    ex_id, _fk, ex_topo_id, ex_hist_id, ex_leg = ex
                    if ex_topo_id != topo_id or ex_hist_id != hist_id or ex_leg != legacy_key:
                        to_update_combs.append(
                            CancerPathchartCombination(
                                id=ex_id,
                                legacy_key=legacy_key,
                                topography_id=topo_id,
                                histology_code_id=hist_id,
                                is_site_matched=bool(topo_id),
                                is_histology_matched=bool(hist_id),
                            )
                        )
                    else:
                        comb_unchanged += 1

            if to_create_combs:
                CancerPathchartCombination.objects.bulk_create(to_create_combs, batch_size=batch_size)
                comb_created = len(to_create_combs)
            if to_update_combs:
                CancerPathchartCombination.objects.bulk_update(
                    to_update_combs,
                    ['legacy_key', 'topography_id', 'histology_code_id', 'is_site_matched', 'is_histology_matched'],
                    batch_size=batch_size,
                )
                comb_updated = len(to_update_combs)

            comb_id_by_fk = dict(
                CancerPathchartCombination.objects.values_list('full_key', 'id')
            )

            rel_ids = [rel.id for rel in releases_by_version.values()]
            existing_validities = {
                (comb_id, rel_id): (val_id, raw_code, interp)
                for val_id, comb_id, rel_id, raw_code, interp in CancerPathchartValidity.objects.filter(
                    release_id__in=rel_ids
                ).values_list(
                    'id',
                    'combination_id',
                    'release_id',
                    'raw_status_code',
                    'interpreted_status',
                )
            }

            to_create_vals: list[CancerPathchartValidity] = []
            to_update_vals: list[CancerPathchartValidity] = []
            for row in parsed_rows:
                row_num = row[0]
                full_key = row[2]
                comb_id = comb_id_by_fk[full_key]
                for rel_ver, col_name, raw_val, interp in row[10]:
                    rel_id = releases_by_version[rel_ver].id
                    ex_v = existing_validities.get((comb_id, rel_id))
                    if ex_v is None:
                        to_create_vals.append(
                            CancerPathchartValidity(
                                combination_id=comb_id,
                                release_id=rel_id,
                                raw_status_code=raw_val,
                                interpreted_status=interp,
                                source_column=col_name,
                                source_row_number=row_num,
                            )
                        )
                    else:
                        v_id, ex_raw, ex_interp = ex_v
                        if ex_raw != raw_val or ex_interp != interp:
                            to_update_vals.append(
                                CancerPathchartValidity(
                                    id=v_id,
                                    raw_status_code=raw_val,
                                    interpreted_status=interp,
                                    source_column=col_name,
                                    source_row_number=row_num,
                                )
                            )
                        else:
                            val_unchanged += 1

            if to_create_vals:
                CancerPathchartValidity.objects.bulk_create(to_create_vals, batch_size=batch_size * 2)
                val_created = len(to_create_vals)
            if to_update_vals:
                CancerPathchartValidity.objects.bulk_update(
                    to_update_vals,
                    ['raw_status_code', 'interpreted_status', 'source_column', 'source_row_number'],
                    batch_size=batch_size * 2,
                )
                val_updated = len(to_update_vals)

    # Record TerminologyImportHistory
    error_count = sum(1 for i in issues if i['severity'] == 'error')
    warning_count = sum(1 for i in issues if i['severity'] == 'warning')
    if error_count > 0:
        hist_status = 'failed'
    elif dry_run:
        hist_status = 'dry_run'
    elif warning_count > 0:
        hist_status = 'completed_with_warnings'
    else:
        hist_status = 'completed'

    primary_release = None
    if releases_by_version:
        max_ver = max(release_specs, key=lambda s: s.applicable_year).release_version
        primary_release = releases_by_version.get(max_ver)

    summary_lines = [
        f"Terminology: Cancer PathCHART SMVL",
        f"File: {path.name}",
        f"SHA-256: {checksum}",
        f"Releases: {', '.join(s.release_version for s in release_specs)}",
        f"Dry Run: {dry_run}",
        f"Source Rows: {source_rows}",
        f"Unique FullKeys: {len(seen_full_keys)}",
        f"Topography Sites: {len(unique_sites)} (Matched: {len(matched_sites)}, Unmatched: {len(unmatched_sites)})",
        f"Histology+Behaviour Pairs: {len(unique_morphs)} (Matched: {len(matched_morphs)}, Unmatched: {len(unmatched_morphs)})",
        f"Combinations Created/Updated/Unchanged: {comb_created}/{comb_updated}/{comb_unchanged}",
        f"Validity Records Created/Updated/Unchanged: {val_created}/{val_updated}/{val_unchanged}",
        f"Legacy Key Mismatches: {legacy_key_mismatch_count}",
    ]
    for spec in release_specs:
        summary_lines.append(f"  {spec.release_version}: {dict(sorted(status_counts[spec.release_version].items()))}")

    history = TerminologyImportHistory.objects.create(
        terminology_type='cancer_pathchart',
        release=primary_release,
        source_filename=path.name,
        file_checksum=checksum,
        source_version=', '.join(s.release_version for s in release_specs),
        imported_at=timezone.now(),
        imported_by=user if (user and getattr(user, 'is_authenticated', False)) else None,
        imported_by_name=(user.username if (user and getattr(user, 'is_authenticated', False)) else 'CLI'),
        is_dry_run=dry_run,
        source_record_count=source_rows,
        imported_count=comb_created + val_created,
        updated_count=comb_updated + val_updated,
        skipped_count=comb_unchanged + val_unchanged + invalid_rows,
        warning_count=warning_count,
        error_count=error_count,
        status=hist_status,
        summary_report='\n'.join(summary_lines),
    )

    if issues:
        TerminologyImportIssue.objects.bulk_create(
            [
                TerminologyImportIssue(
                    import_history=history,
                    row_number=item.get('row_number'),
                    severity=item['severity'],
                    code_or_key=str(item.get('code_or_key', ''))[:255],
                    message=item['message'],
                    raw_row=item.get('raw_row') or {},
                )
                for item in issues[:2000]
            ],
            batch_size=500,
        )

    return {
        'history': history,
        'status': hist_status,
        'checksum': checksum,
        'source_rows': source_rows,
        'unique_full_keys': len(seen_full_keys),
        'invalid_rows': invalid_rows,
        'legacy_key_mismatch_count': legacy_key_mismatch_count,
        'releases': [s.release_version for s in release_specs],
        'status_counts': {k: dict(sorted(v.items())) for k, v in status_counts.items()},
        'behaviour_counts': dict(sorted(behaviour_counts.items())),
        'sites_total': len(unique_sites),
        'sites_matched': len(matched_sites),
        'sites_unmatched': sorted(unmatched_sites),
        'morphs_total': len(unique_morphs),
        'morphs_matched': len(matched_morphs),
        'morphs_unmatched': sorted(f"{h}/{b}" for h, b in unmatched_morphs),
        'combinations_created': comb_created,
        'combinations_updated': comb_updated,
        'combinations_unchanged': comb_unchanged,
        'validities_created': val_created,
        'validities_updated': val_updated,
        'validities_unchanged': val_unchanged,
        'warnings': warning_count,
        'errors': error_count,
    }
