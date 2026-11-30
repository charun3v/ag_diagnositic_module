import csv
import re
from pathlib import Path
from django.db import transaction
from django.utils import timezone

from terminology.models import (
    ICD11Entity,
    HistologyTerm,
    ICDOTopography,
    ICDOTopographyTerm,
    TerminologyImportHistory,
    TerminologyRelease,
)
from terminology.services.importers import _parse_bool, _record_import_result
from terminology.services.xlsx_reader import compute_file_sha256, iter_xlsx_rows

REQUIRED_TOPO_COLUMNS = ['code', 'parent_code', 'preferred_term', 'printed_page']
TOPO_SUBCAT_RE = re.compile(r'^C\d{2}\.\d$')
TOPO_CAT_RE = re.compile(r'^C\d{2}$')


def sync_phase1_releases():
    """Ensure TerminologyRelease rows exist for imported Phase 1 ICD-11 and Histology datasets."""
    for ver in ICD11Entity.objects.values_list('source_version', flat=True).distinct():
        if ver:
            is_act = ICD11Entity.objects.filter(source_version=ver, is_active=True).exists()
            TerminologyRelease.objects.get_or_create(
                classification_system='ICD-11',
                release_version=ver,
                defaults={
                    'edition': '11',
                    'revision': 'MMS',
                    'release_year': ver[:4] if ver[:4].isdigit() else '',
                    'source_organisation': 'WHO',
                    'source_filename': 'SimpleTabulation-ICD-11-MMS-en.xlsx',
                    'source_type': 'Official electronic release',
                    'validation_status': 'validated',
                    'is_active': is_act,
                    'is_default': is_act,
                },
            )
    for ver in HistologyTerm.objects.values_list('source_version', flat=True).distinct():
        if ver:
            is_act = HistologyTerm.objects.filter(source_version=ver, is_active=True).exists()
            TerminologyRelease.objects.get_or_create(
                classification_system='ICD-O-Morphology',
                release_version=ver,
                defaults={
                    'edition': '3',
                    'revision': ver,
                    'source_organisation': 'WHO / IACR',
                    'source_filename': 'Histology3_v27_20260821.xlsx',
                    'source_type': 'Structured histology release',
                    'validation_status': 'validated',
                    'is_active': is_act,
                    'is_default': is_act,
                },
            )


def _read_table_from_csv(path: Path) -> list[dict]:
    with open(path, 'r', encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames:
            return []
        return [dict(r) for r in reader]


def _read_sheet_dicts(path: Path, sheet_name: str | None = None) -> tuple[list[str], list[dict]]:
    rows_iter = iter_xlsx_rows(path, sheet_name=sheet_name)
    try:
        headers = [str(h).strip() if h is not None else '' for h in next(rows_iter)]
    except StopIteration:
        return [], []
    out = []
    for row in rows_iter:
        if not any(v not in (None, '') for v in row):
            continue
        item = {}
        for idx, h in enumerate(headers):
            if h:
                item[h] = row[idx] if idx < len(row) else None
        out.append(item)
    return headers, out


def import_icdo_topography_file(
    file_path: str | Path,
    *,
    dry_run: bool = False,
    release_version: str = 'ICD-O-3 Rev.1 (2013)',
    edition: str = '3',
    revision: str = '1',
    release_year: str = '2013',
    source_organisation: str = 'WHO',
    source_type: str = 'PDF-derived terminology',
    activate_default: bool = True,
    user=None,
) -> TerminologyImportHistory:
    """
    Validate and import ICD-O topography terminology from a validated .xlsx or .csv file.
    Supports dry-run, idempotent re-imports, version isolation, and non-destructive history.
    """
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"ICD-O topography file not found: {path}")

    checksum = compute_file_sha256(path)
    ext = path.suffix.lower()

    topo_rows = []
    cat_rows = []
    term_rows = []
    headers = []

    if ext == '.csv':
        with open(path, 'r', encoding='utf-8-sig', newline='') as f:
            reader = csv.DictReader(f)
            headers = [h.strip() for h in (reader.fieldnames or [])]
            topo_rows = [dict(r) for r in reader if any(v not in (None, '') for v in r.values())]
    elif ext == '.xlsx':
        try:
            headers, topo_rows = _read_sheet_dicts(path, sheet_name='Topography')
        except ValueError:
            headers, topo_rows = _read_sheet_dicts(path, sheet_name=None)
        for optional_sheet, target in [('Categories', cat_rows), ('Terms', term_rows)]:
            try:
                _, data = _read_sheet_dicts(path, sheet_name=optional_sheet)
                target.extend(data)
            except ValueError:
                pass
    else:
        return _record_import_result(
            terminology_type='icdo_topography',
            file_path=path,
            checksum=checksum,
            source_version=release_version,
            user=user,
            dry_run=dry_run,
            source_count=0,
            imported_count=0,
            updated_count=0,
            skipped_count=0,
            issues=[{
                'row_number': 1,
                'severity': 'error',
                'code_or_key': '',
                'message': f"Unsupported file extension '{ext}'. Expected .xlsx or .csv.",
            }],
            failed=True,
        )

    missing_cols = [c for c in REQUIRED_TOPO_COLUMNS if c not in headers]
    if missing_cols:
        return _record_import_result(
            terminology_type='icdo_topography',
            file_path=path,
            checksum=checksum,
            source_version=release_version,
            user=user,
            dry_run=dry_run,
            source_count=0,
            imported_count=0,
            updated_count=0,
            skipped_count=0,
            issues=[{
                'row_number': 1,
                'severity': 'error',
                'code_or_key': '',
                'message': f"Missing required ICD-O topography columns: {', '.join(missing_cols)}",
            }],
            failed=True,
        )

    issues = []
    parsed_cats = {}
    for c_row in cat_rows:
        c_code = str(c_row.get('category_code') or c_row.get('code') or '').strip().upper()
        if not c_code:
            continue
        c_term = str(c_row.get('preferred_category_term') or c_row.get('preferred_term') or '').strip()
        c_orig = str(c_row.get('original_category_title') or c_term).strip()
        c_page = str(c_row.get('printed_page') or '').strip()
        parsed_cats[c_code] = {
            'code': c_code,
            'preferred_term': c_term[:300],
            'original_source_term': c_orig[:500],
            'clean_display_term': c_term[:300],
            'source_page': c_page[:16],
        }

    parsed_subs = []
    seen_codes = set()
    source_count = 0
    skipped_invalid = 0

    for row_num, row in enumerate(topo_rows, start=2):
        source_count += 1
        code = str(row.get('code') or '').strip().upper()
        parent_code = str(row.get('parent_code') or '').strip().upper()
        pref_term = str(row.get('preferred_term') or '').strip()
        orig_term = str(row.get('original_source_term') or pref_term).strip()
        clean_term = str(row.get('clean_display_term') or pref_term).strip()
        page = str(row.get('printed_page') or '').strip()

        if not code or not parent_code or not pref_term:
            skipped_invalid += 1
            issues.append({
                'row_number': row_num,
                'severity': 'error',
                'code_or_key': code or f'row-{row_num}',
                'message': 'Missing required code, parent_code, or preferred_term.',
                'raw_row': row,
            })
            continue

        if not TOPO_SUBCAT_RE.match(code):
            skipped_invalid += 1
            issues.append({
                'row_number': row_num,
                'severity': 'error',
                'code_or_key': code,
                'message': f"Invalid ICD-O topography subcategory code format '{code}'; expected Cxx.x.",
            })
            continue

        if not TOPO_CAT_RE.match(parent_code) or not code.startswith(parent_code + '.'):
            skipped_invalid += 1
            issues.append({
                'row_number': row_num,
                'severity': 'error',
                'code_or_key': code,
                'message': f"Parent hierarchy mismatch: code '{code}' does not belong to parent '{parent_code}'.",
            })
            continue

        if code in seen_codes:
            skipped_invalid += 1
            issues.append({
                'row_number': row_num,
                'severity': 'warning',
                'code_or_key': code,
                'message': f"Duplicate topography code '{code}' in source skipped.",
            })
            continue
        seen_codes.add(code)

        # Ensure parent category record exists even when importing CSV without Categories sheet
        if parent_code not in parsed_cats:
            parsed_cats[parent_code] = {
                'code': parent_code,
                'preferred_term': f"Category {parent_code}",
                'original_source_term': f"Category {parent_code}",
                'clean_display_term': f"Category {parent_code}",
                'source_page': page[:16],
            }

        is_nos = _parse_bool(row.get('is_nos'), default=('NOS' in clean_term or code.endswith('.9')))
        is_overlapping = _parse_bool(row.get('is_overlapping'), default=(code.endswith('.8') or 'overlapping lesion' in clean_term.lower()))

        parsed_subs.append({
            'code': code,
            'parent_code': parent_code,
            'preferred_term': pref_term[:300],
            'original_source_term': orig_term[:500],
            'clean_display_term': clean_term[:300],
            'is_nos': is_nos,
            'is_overlapping': is_overlapping,
            'source_page': page[:16],
        })

    has_errors = any(i['severity'] == 'error' for i in issues)

    existing_release = TerminologyRelease.objects.filter(
        classification_system='ICD-O-Topography',
        release_version=release_version,
    ).first()

    existing_topo = {}
    if existing_release:
        existing_topo = {
            t.code: t for t in ICDOTopography.objects.filter(release=existing_release)
        }

    # Count creates/updates/skips across categories + subcategories
    imported_count = 0
    updated_count = 0
    skipped_unchanged = skipped_invalid

    all_expected = [
        (c_code, 'category', c_data)
        for c_code, c_data in sorted(parsed_cats.items())
    ] + [
        (s['code'], 'subcategory', s)
        for s in parsed_subs
    ]

    for code_key, level, data in all_expected:
        ex = existing_topo.get(code_key)
        if ex is None:
            imported_count += 1
        else:
            changed = (
                ex.preferred_term != data['preferred_term']
                or ex.clean_display_term != data['clean_display_term']
                or ex.original_source_term != data['original_source_term']
                or ex.source_page != data['source_page']
                or not ex.is_active
            )
            if changed:
                updated_count += 1
            else:
                skipped_unchanged += 1

    release_obj = existing_release
    if not dry_run and not has_errors:
        with transaction.atomic():
            if activate_default:
                TerminologyRelease.objects.filter(
                    classification_system='ICD-O-Topography',
                    is_default=True,
                ).exclude(release_version=release_version).update(is_default=False)

            release_obj, _ = TerminologyRelease.objects.update_or_create(
                classification_system='ICD-O-Topography',
                release_version=release_version,
                defaults={
                    'edition': edition,
                    'revision': revision,
                    'release_year': release_year,
                    'source_organisation': source_organisation,
                    'source_filename': path.name,
                    'source_type': source_type,
                    'source_checksum': checksum,
                    'imported_at': timezone.now(),
                    'validation_status': 'validated',
                    'is_active': True,
                    'is_default': activate_default,
                },
            )

            # Upsert categories first
            cat_objs = {}
            for c_code, c_data in sorted(parsed_cats.items()):
                obj, _ = ICDOTopography.objects.update_or_create(
                    release=release_obj,
                    code=c_code,
                    defaults={
                        'original_source_code': c_code,
                        'preferred_term': c_data['preferred_term'],
                        'original_source_term': c_data['original_source_term'],
                        'clean_display_term': c_data['clean_display_term'],
                        'parent_category': None,
                        'classification_level': ICDOTopography.LEVEL_CATEGORY,
                        'is_selectable': False,
                        'is_nos': False,
                        'is_overlapping': False,
                        'source_page': c_data['source_page'],
                        'source_reference': f"{source_organisation} ICD-O-{edition} Rev.{revision} ({release_year})",
                        'is_active': True,
                    },
                )
                cat_objs[c_code] = obj

            # Upsert assignable subcategories
            sub_objs = {}
            for s in parsed_subs:
                obj, _ = ICDOTopography.objects.update_or_create(
                    release=release_obj,
                    code=s['code'],
                    defaults={
                        'original_source_code': s['code'],
                        'preferred_term': s['preferred_term'],
                        'original_source_term': s['original_source_term'],
                        'clean_display_term': s['clean_display_term'],
                        'parent_category': cat_objs[s['parent_code']],
                        'classification_level': ICDOTopography.LEVEL_SUBCATEGORY,
                        'is_selectable': True,
                        'is_nos': s['is_nos'],
                        'is_overlapping': s['is_overlapping'],
                        'source_page': s['source_page'],
                        'source_reference': f"{source_organisation} ICD-O-{edition} Rev.{revision} ({release_year}) p.{s['source_page']}",
                        'is_active': True,
                    },
                )
                sub_objs[s['code']] = obj

                # Ensure preferred term exists in ICDOTopographyTerm
                ICDOTopographyTerm.objects.update_or_create(
                    topography=obj,
                    normalized_term=' '.join(s['clean_display_term'].lower().split()),
                    term_type='preferred',
                    defaults={
                        'term': s['clean_display_term'][:400],
                        'source': f"{source_organisation} ICD-O-{edition} Rev.{revision} ({release_year})",
                        'source_page': s['source_page'],
                        'validation_status': 'validated',
                        'is_active': True,
                    },
                )

            # Import additional terms from Terms sheet if present
            for t_row in term_rows:
                t_code = str(t_row.get('code') or '').strip().upper()
                t_text = str(t_row.get('term') or '').strip()
                t_type = str(t_row.get('term_type') or 'official_related').strip()
                t_page = str(t_row.get('printed_page') or '').strip()
                t_source = str(t_row.get('source') or '').strip()
                t_val = str(t_row.get('validation_status') or 'validated').strip()
                topo_obj = sub_objs.get(t_code)
                if topo_obj and t_text:
                    ICDOTopographyTerm.objects.get_or_create(
                        topography=topo_obj,
                        normalized_term=' '.join(t_text.lower().split()),
                        term_type=t_type,
                        defaults={
                            'term': t_text[:400],
                            'source': t_source[:200],
                            'source_page': t_page[:16],
                            'validation_status': t_val,
                            'is_active': True,
                        },
                    )

    history = _record_import_result(
        terminology_type='icdo_topography',
        file_path=path,
        checksum=checksum,
        source_version=release_version,
        user=user,
        dry_run=dry_run,
        source_count=source_count,
        imported_count=imported_count,
        updated_count=updated_count,
        skipped_count=skipped_unchanged,
        issues=issues,
        failed=has_errors,
    )
    if release_obj:
        history.release = release_obj
        history.save(update_fields=['release'])
    return history
