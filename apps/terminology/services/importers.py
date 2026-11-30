import re
from collections import defaultdict
from pathlib import Path
from django.db import transaction
from django.utils import timezone

from terminology.models import (
    ICD11Entity,
    TumourBehaviour,
    HistologyCode,
    HistologyTerm,
    TerminologyImportHistory,
    TerminologyImportIssue,
)
from terminology.services.xlsx_reader import (
    compute_file_sha256,
    extract_hyperlink_url,
    iter_xlsx_rows,
)
from terminology.services.reference_seeder import ensure_reference_lookups


REQUIRED_ICD11_COLUMNS = [
    'Foundation URI',
    'Linearization URI',
    'Code',
    'BlockId',
    'Title',
    'ClassKind',
    'DepthInKind',
    'IsResidual',
    'ChapterNo',
    'BrowserLink',
    'isLeaf',
    'Primary tabulation',
]

REQUIRED_HISTOLOGY_COLUMNS = [
    'Value',
    'strHistologyBehaviour',
    'Preferred',
    'label',
]

VALID_CLASS_KINDS = {'chapter', 'block', 'category'}


def _parse_bool(val, default=False):
    if val is None or val == '':
        return default
    if isinstance(val, bool):
        return val
    s = str(val).strip().lower()
    if s in ('true', '1', 'yes', 'y'):
        return True
    if s in ('false', '0', 'no', 'n'):
        return False
    return default


def _parse_nullable_bool(val):
    if val is None or str(val).strip() == '':
        return None
    return _parse_bool(val)


def _strip_leading_dashes(title: str) -> tuple[int, str]:
    """Count leading '- ' hierarchy markers while preserving original title elsewhere."""
    depth = 0
    s = title
    while s.startswith('- '):
        depth += 1
        s = s[2:]
    return depth, s.strip()


def _detect_icd11_version(headers: list) -> str:
    for h in headers:
        if h and str(h).strip().lower().startswith('version:'):
            return str(h).split(':', 1)[1].strip()
    return ''


def _detect_histology_version(file_path: Path) -> str:
    m = re.search(r'(v\d+[_-]?\d*)', file_path.stem, re.IGNORECASE)
    if m:
        return f"ICD-O-3 {m.group(1)}"
    return file_path.stem


def _record_import_result(
    *,
    terminology_type: str,
    file_path: Path,
    checksum: str,
    source_version: str,
    user,
    dry_run: bool,
    source_count: int,
    imported_count: int,
    updated_count: int,
    skipped_count: int,
    issues: list[dict],
    failed: bool = False,
) -> TerminologyImportHistory:
    warning_count = sum(1 for i in issues if i['severity'] == 'warning')
    error_count = sum(1 for i in issues if i['severity'] == 'error')
    if failed or error_count > 0:
        status = 'failed'
    elif dry_run:
        status = 'dry_run'
    elif warning_count > 0:
        status = 'completed_with_warnings'
    else:
        status = 'completed'

    summary_lines = [
        f"Terminology: {terminology_type}",
        f"File: {file_path.name}",
        f"SHA-256: {checksum}",
        f"Source Version: {source_version}",
        f"Dry Run: {dry_run}",
        f"Source Records: {source_count}",
        f"Imported (New): {imported_count}",
        f"Updated: {updated_count}",
        f"Skipped (Unchanged/Invalid): {skipped_count}",
        f"Warnings: {warning_count}",
        f"Errors: {error_count}",
        f"Status: {status}",
    ]

    history = TerminologyImportHistory.objects.create(
        terminology_type=terminology_type,
        source_filename=file_path.name,
        file_checksum=checksum,
        source_version=source_version,
        imported_at=timezone.now(),
        imported_by=user if (user and getattr(user, 'is_authenticated', False)) else None,
        imported_by_name=(user.username if (user and getattr(user, 'is_authenticated', False)) else 'CLI'),
        is_dry_run=dry_run,
        source_record_count=source_count,
        imported_count=imported_count,
        updated_count=updated_count,
        skipped_count=skipped_count,
        warning_count=warning_count,
        error_count=error_count,
        status=status,
        summary_report='\n'.join(summary_lines),
    )

    if issues:
        issue_objs = [
            TerminologyImportIssue(
                import_history=history,
                row_number=item.get('row_number'),
                severity=item['severity'],
                code_or_key=str(item.get('code_or_key', ''))[:255],
                message=item['message'],
                raw_row=item.get('raw_row') or {},
            )
            for item in issues[:2000]
        ]
        TerminologyImportIssue.objects.bulk_create(issue_objs, batch_size=500)

    return history


def import_icd11_workbook(
    file_path: str | Path,
    *,
    dry_run: bool = False,
    source_version: str | None = None,
    user=None,
    deactivate_previous: bool = True,
) -> TerminologyImportHistory:
    """
    Validate and import ICD-11 MMS SimpleTabulation Excel workbook.
    Preserves original workbook, handles dry-run, deduplicates safely, and preserves historical links.
    """
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"ICD-11 workbook not found: {path}")

    checksum = compute_file_sha256(path)
    row_iter = iter_xlsx_rows(path)
    try:
        headers = [str(h).strip() if h is not None else '' for h in next(row_iter)]
    except StopIteration:
        return _record_import_result(
            terminology_type='icd11',
            file_path=path,
            checksum=checksum,
            source_version=source_version or 'unknown',
            user=user,
            dry_run=dry_run,
            source_count=0,
            imported_count=0,
            updated_count=0,
            skipped_count=0,
            issues=[{'row_number': 1, 'severity': 'error', 'code_or_key': '', 'message': 'Workbook is empty.'}],
            failed=True,
        )

    col_idx = {h: idx for idx, h in enumerate(headers) if h}
    missing_cols = [c for c in REQUIRED_ICD11_COLUMNS if c not in col_idx]
    detected_version = source_version or _detect_icd11_version(headers) or path.stem

    if missing_cols:
        return _record_import_result(
            terminology_type='icd11',
            file_path=path,
            checksum=checksum,
            source_version=detected_version,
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
                'message': f"Missing required ICD-11 columns: {', '.join(missing_cols)}",
            }],
            failed=True,
        )

    def val(row, col_name):
        idx = col_idx.get(col_name)
        if idx is None or idx >= len(row):
            return None
        return row[idx]

    issues = []
    parsed_rows = []
    seen_lin_uris = set()
    seen_codes = set()
    chapter_titles = {}
    hierarchy_stack = []  # list of (hierarchy_depth, linearization_uri)
    source_count = 0
    skipped_invalid = 0

    for row_num, row in enumerate(row_iter, start=2):
        # Skip completely blank trailing rows
        if not any(v not in (None, '') for v in row):
            continue
        source_count += 1

        lin_uri = str(val(row, 'Linearization URI') or '').strip()
        found_uri = str(val(row, 'Foundation URI') or '').strip()
        code = str(val(row, 'Code') or '').strip()
        block_id = str(val(row, 'BlockId') or '').strip()
        orig_title = str(val(row, 'Title') or '').strip()
        class_kind = str(val(row, 'ClassKind') or '').strip().lower()
        chap_no = str(val(row, 'ChapterNo') or '').strip()

        if not lin_uri or not orig_title or class_kind not in VALID_CLASS_KINDS:
            skipped_invalid += 1
            issues.append({
                'row_number': row_num,
                'severity': 'error',
                'code_or_key': code or lin_uri,
                'message': (
                    f"Invalid row: Linearization URI='{lin_uri}', "
                    f"Title='{orig_title[:60]}', ClassKind='{class_kind}'."
                ),
                'raw_row': {'code': code, 'title': orig_title, 'class_kind': class_kind},
            })
            continue

        if lin_uri in seen_lin_uris:
            skipped_invalid += 1
            issues.append({
                'row_number': row_num,
                'severity': 'warning',
                'code_or_key': lin_uri,
                'message': f"Duplicate Linearization URI in source workbook skipped: {lin_uri}",
            })
            continue
        seen_lin_uris.add(lin_uri)

        if code:
            if code in seen_codes:
                issues.append({
                    'row_number': row_num,
                    'severity': 'warning',
                    'code_or_key': code,
                    'message': f"Duplicate ICD-11 code '{code}' encountered; preserved via unique Linearization URI.",
                })
            seen_codes.add(code)

        if class_kind == 'category' and not code:
            issues.append({
                'row_number': row_num,
                'severity': 'warning',
                'code_or_key': lin_uri,
                'message': f"Category '{orig_title}' has no ICD-11 Code; marked non-selectable.",
            })

        try:
            depth_in_kind = int(str(val(row, 'DepthInKind') or '1').strip())
        except ValueError:
            depth_in_kind = 1
            issues.append({
                'row_number': row_num,
                'severity': 'warning',
                'code_or_key': code or lin_uri,
                'message': f"Non-integer DepthInKind '{val(row, 'DepthInKind')}'; defaulted to 1.",
            })

        h_depth, clean_title = _strip_leading_dashes(orig_title)
        if class_kind == 'chapter':
            chapter_titles[chap_no] = clean_title
        chapter_title = chapter_titles.get(chap_no, '')

        while hierarchy_stack and hierarchy_stack[-1][0] >= h_depth:
            hierarchy_stack.pop()
        parent_lin_uri = hierarchy_stack[-1][1] if hierarchy_stack else None
        hierarchy_stack.append((h_depth, lin_uri))

        is_residual = _parse_bool(val(row, 'IsResidual'), default=False)
        is_leaf = _parse_bool(val(row, 'isLeaf'), default=False)
        is_primary_tab = _parse_nullable_bool(val(row, 'Primary tabulation'))
        is_extension_code = (chap_no.upper() == 'X')
        # Validated selectability rule: never chapters/blocks, never standalone Chapter X extension codes, requires code
        is_selectable = (
            class_kind == 'category'
            and not is_extension_code
            and bool(code)
        )

        browser_link = extract_hyperlink_url(val(row, 'BrowserLink'))

        parsed_rows.append({
            'sort_order': source_count,
            'code': code,
            'original_title': orig_title[:500],
            'clean_title': clean_title[:500],
            'clean_title_lower': clean_title[:500].lower(),
            'foundation_uri': found_uri[:300],
            'linearization_uri': lin_uri[:300],
            'block_id': block_id[:64],
            'class_kind': class_kind,
            'depth_in_kind': depth_in_kind,
            'hierarchy_depth': h_depth,
            'parent_lin_uri': parent_lin_uri,
            'chapter_no': chap_no[:16],
            'chapter_title': chapter_title[:300],
            'is_residual': is_residual,
            'is_leaf': is_leaf,
            'is_primary_tabulation': is_primary_tab,
            'grouping1': str(val(row, 'Grouping1') or '').strip()[:64],
            'grouping2': str(val(row, 'Grouping2') or '').strip()[:64],
            'grouping3': str(val(row, 'Grouping3') or '').strip()[:64],
            'grouping4': str(val(row, 'Grouping4') or '').strip()[:64],
            'grouping5': str(val(row, 'Grouping5') or '').strip()[:64],
            'browser_link': browser_link[:500],
            'source_version': detected_version[:120],
            'is_selectable': is_selectable,
            'is_extension_code': is_extension_code,
        })

    if any(i['severity'] == 'error' for i in issues) and not parsed_rows:
        return _record_import_result(
            terminology_type='icd11',
            file_path=path,
            checksum=checksum,
            source_version=detected_version,
            user=user,
            dry_run=dry_run,
            source_count=source_count,
            imported_count=0,
            updated_count=0,
            skipped_count=skipped_invalid,
            issues=issues,
            failed=True,
        )

    has_errors = any(i['severity'] == 'error' for i in issues)

    existing_map = {
        e.linearization_uri: e
        for e in ICD11Entity.objects.filter(source_version=detected_version[:120])
    }

    to_create = []
    to_update = []
    skipped_unchanged = skipped_invalid

    compare_fields = [
        'code', 'original_title', 'clean_title', 'foundation_uri', 'block_id',
        'class_kind', 'depth_in_kind', 'hierarchy_depth', 'chapter_no',
        'chapter_title', 'is_residual', 'is_leaf', 'is_primary_tabulation',
        'grouping1', 'grouping2', 'grouping3', 'grouping4', 'grouping5',
        'browser_link', 'is_selectable', 'is_extension_code', 'sort_order',
    ]

    for row_data in parsed_rows:
        lin_uri = row_data['linearization_uri']
        existing = existing_map.get(lin_uri)
        if existing is None:
            obj_kwargs = {k: v for k, v in row_data.items() if k != 'parent_lin_uri'}
            obj_kwargs['is_active'] = True
            to_create.append(ICD11Entity(**obj_kwargs))
        else:
            changed = any(getattr(existing, f) != row_data[f] for f in compare_fields) or not existing.is_active
            if changed:
                for f in compare_fields:
                    setattr(existing, f, row_data[f])
                existing.clean_title_lower = row_data['clean_title_lower']
                existing.is_active = True
                to_update.append(existing)
            else:
                skipped_unchanged += 1

    imported_count = len(to_create)
    updated_count = len(to_update)

    if not dry_run and not has_errors:
        with transaction.atomic():
            if deactivate_previous:
                ICD11Entity.objects.exclude(source_version=detected_version[:120]).filter(is_active=True).update(
                    is_active=False
                )
            if to_create:
                ICD11Entity.objects.bulk_create(to_create, batch_size=2000)
            if to_update:
                ICD11Entity.objects.bulk_update(
                    to_update,
                    compare_fields + ['clean_title_lower', 'is_active'],
                    batch_size=2000,
                )

            # Resolve parent_id deterministically in a second fast pass
            uri_to_id = dict(
                ICD11Entity.objects.filter(source_version=detected_version[:120]).values_list(
                    'linearization_uri', 'id'
                )
            )
            parent_updates = []
            current_entities = {
                e.linearization_uri: e
                for e in ICD11Entity.objects.filter(source_version=detected_version[:120]).only('id', 'linearization_uri', 'parent_id')
            }
            for row_data in parsed_rows:
                p_uri = row_data['parent_lin_uri']
                expected_pid = uri_to_id.get(p_uri) if p_uri else None
                ent = current_entities.get(row_data['linearization_uri'])
                if ent and ent.parent_id != expected_pid:
                    ent.parent_id = expected_pid
                    parent_updates.append(ent)
            if parent_updates:
                ICD11Entity.objects.bulk_update(parent_updates, ['parent_id'], batch_size=2000)

    return _record_import_result(
        terminology_type='icd11',
        file_path=path,
        checksum=checksum,
        source_version=detected_version,
        user=user,
        dry_run=dry_run,
        source_count=source_count,
        imported_count=imported_count,
        updated_count=updated_count,
        skipped_count=skipped_unchanged,
        issues=issues,
        failed=has_errors,
    )


def import_histology_workbook(
    file_path: str | Path,
    *,
    dry_run: bool = False,
    source_version: str | None = None,
    user=None,
    deactivate_previous: bool = True,
) -> TerminologyImportHistory:
    """
    Validate and import Histology3 Excel workbook.
    """
    ensure_reference_lookups()
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"Histology workbook not found: {path}")

    checksum = compute_file_sha256(path)
    detected_version = (source_version or _detect_histology_version(path))[:120]

    row_iter = iter_xlsx_rows(path)
    try:
        headers = [str(h).strip() if h is not None else '' for h in next(row_iter)]
    except StopIteration:
        return _record_import_result(
            terminology_type='histology',
            file_path=path,
            checksum=checksum,
            source_version=detected_version,
            user=user,
            dry_run=dry_run,
            source_count=0,
            imported_count=0,
            updated_count=0,
            skipped_count=0,
            issues=[{'row_number': 1, 'severity': 'error', 'code_or_key': '', 'message': 'Workbook is empty.'}],
            failed=True,
        )

    col_idx = {h: idx for idx, h in enumerate(headers) if h}
    missing_cols = [c for c in REQUIRED_HISTOLOGY_COLUMNS if c not in col_idx]
    if missing_cols:
        return _record_import_result(
            terminology_type='histology',
            file_path=path,
            checksum=checksum,
            source_version=detected_version,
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
                'message': f"Missing required Histology columns: {', '.join(missing_cols)}",
            }],
            failed=True,
        )

    def val(row, col_name):
        idx = col_idx.get(col_name)
        if idx is None or idx >= len(row):
            return None
        return row[idx]

    behaviours_by_code = {b.code: b for b in TumourBehaviour.objects.all()}
    issues = []
    source_count = 0
    skipped_invalid = 0
    seen_entries = set()
    valid_rows = []
    group_preferred_counts = defaultdict(int)
    group_rows = defaultdict(list)

    for row_num, row in enumerate(row_iter, start=2):
        if not any(v not in (None, '') for v in row):
            continue
        source_count += 1

        morph = str(val(row, 'Value') or '').strip()
        beh_code = str(val(row, 'strHistologyBehaviour') or '').strip()
        pref_raw = val(row, 'Preferred')
        label_raw = val(row, 'label')
        orig_label = str(label_raw or '').strip()

        if not morph or not beh_code or not orig_label:
            skipped_invalid += 1
            issues.append({
                'row_number': row_num,
                'severity': 'error',
                'code_or_key': f"{morph}/{beh_code}",
                'message': "Missing required Value, strHistologyBehaviour, or label.",
                'raw_row': {'Value': morph, 'Behaviour': beh_code, 'label': orig_label},
            })
            continue

        if not morph.isdigit() or len(morph) != 4:
            skipped_invalid += 1
            issues.append({
                'row_number': row_num,
                'severity': 'error',
                'code_or_key': f"{morph}/{beh_code}",
                'message': f"Invalid morphology code '{morph}'; expected 4-digit string.",
            })
            continue

        if beh_code not in behaviours_by_code:
            skipped_invalid += 1
            issues.append({
                'row_number': row_num,
                'severity': 'error',
                'code_or_key': f"{morph}/{beh_code}",
                'message': f"Unsupported tumour behaviour code '{beh_code}'.",
            })
            continue

        is_preferred = _parse_bool(pref_raw, default=False)
        dedup_key = (morph, beh_code, orig_label)
        if dedup_key in seen_entries:
            skipped_invalid += 1
            issues.append({
                'row_number': row_num,
                'severity': 'warning',
                'code_or_key': f"{morph}/{beh_code}",
                'message': f"Duplicate histology term skipped: '{orig_label}' ({morph}/{beh_code}).",
            })
            continue
        seen_entries.add(dedup_key)

        clean_term = re.sub(r'\s+', ' ', orig_label).strip()
        valid_rows.append({
            'row_number': row_num,
            'morph': morph,
            'beh_code': beh_code,
            'is_preferred': is_preferred,
            'orig_label': orig_label[:500],
            'clean_term': clean_term[:500],
        })
        group_rows[(morph, beh_code)].append(row_num)
        if is_preferred:
            group_preferred_counts[(morph, beh_code)] += 1

    # Validate missing or conflicting preferred terms per (morph, behaviour)
    for pair in group_rows:
        pref_count = group_preferred_counts[pair]
        if pref_count == 0:
            issues.append({
                'row_number': group_rows[pair][0],
                'severity': 'warning',
                'code_or_key': f"{pair[0]}/{pair[1]}",
                'message': f"Missing Preferred=True terminology for {pair[0]}/{pair[1]}.",
            })
        elif pref_count > 1:
            issues.append({
                'row_number': group_rows[pair][0],
                'severity': 'warning',
                'code_or_key': f"{pair[0]}/{pair[1]}",
                'message': f"Conflicting Preferred=True terms ({pref_count}) for {pair[0]}/{pair[1]}.",
            })

    has_errors = any(i['severity'] == 'error' for i in issues)

    existing_codes = {
        (c.morphology_code, c.behaviour_code): c
        for c in HistologyCode.objects.filter(source_version=detected_version)
    }
    existing_terms = {
        (t.histology_code.morphology_code, t.histology_code.behaviour_code, t.original_label): t
        for t in HistologyTerm.objects.filter(source_version=detected_version).select_related('histology_code')
    }

    # Count new/updated/skipped cleanly for both dry-run and real import
    new_code_keys = {
        (r['morph'], r['beh_code'])
        for r in valid_rows
        if (r['morph'], r['beh_code']) not in existing_codes
    }
    new_terms = []
    update_terms = []
    skipped_unchanged = skipped_invalid

    for r in valid_rows:
        key = (r['morph'], r['beh_code'], r['orig_label'])
        existing_t = existing_terms.get(key)
        if existing_t is None:
            new_terms.append(r)
        else:
            if (
                existing_t.histology_term != r['clean_term']
                or existing_t.is_preferred != r['is_preferred']
                or not existing_t.is_active
            ):
                existing_t.histology_term = r['clean_term']
                existing_t.histology_term_lower = r['clean_term'].lower()
                existing_t.is_preferred = r['is_preferred']
                existing_t.is_active = True
                update_terms.append(existing_t)
            else:
                skipped_unchanged += 1

    if not dry_run and not has_errors:
        with transaction.atomic():
            if deactivate_previous:
                HistologyCode.objects.exclude(source_version=detected_version).filter(is_active=True).update(
                    is_active=False
                )
                HistologyTerm.objects.exclude(source_version=detected_version).filter(is_active=True).update(
                    is_active=False
                )

            # Ensure previously inactive codes of same version are re-activated
            inactive_same_ver = [c for c in existing_codes.values() if not c.is_active]
            if inactive_same_ver:
                for c in inactive_same_ver:
                    c.is_active = True
                HistologyCode.objects.bulk_update(inactive_same_ver, ['is_active'], batch_size=500)

            codes_to_create = [
                HistologyCode(
                    morphology_code=morph,
                    behaviour=behaviours_by_code[beh_code],
                    behaviour_code=beh_code,
                    combined_code=f"{morph}/{beh_code}",
                    source_version=detected_version,
                    is_active=True,
                )
                for morph, beh_code in sorted(new_code_keys)
            ]
            if codes_to_create:
                HistologyCode.objects.bulk_create(codes_to_create, batch_size=1000)

            code_map = {
                (c.morphology_code, c.behaviour_code): c
                for c in HistologyCode.objects.filter(source_version=detected_version)
            }

            terms_to_create = [
                HistologyTerm(
                    histology_code=code_map[(r['morph'], r['beh_code'])],
                    histology_term=r['clean_term'],
                    histology_term_lower=r['clean_term'].lower(),
                    original_label=r['orig_label'],
                    is_preferred=r['is_preferred'],
                    source_version=detected_version,
                    is_active=True,
                )
                for r in new_terms
            ]
            if terms_to_create:
                HistologyTerm.objects.bulk_create(terms_to_create, batch_size=1500)
            if update_terms:
                HistologyTerm.objects.bulk_update(
                    update_terms,
                    ['histology_term', 'histology_term_lower', 'is_preferred', 'is_active'],
                    batch_size=1500,
                )

    return _record_import_result(
        terminology_type='histology',
        file_path=path,
        checksum=checksum,
        source_version=detected_version,
        user=user,
        dry_run=dry_run,
        source_count=source_count,
        imported_count=len(new_terms),
        updated_count=len(update_terms),
        skipped_count=skipped_unchanged,
        issues=issues,
        failed=has_errors,
    )
