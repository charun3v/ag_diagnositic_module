import csv
from collections import defaultdict
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction

from terminology.models import (
    CancerPathchartCombination,
    CancerPathchartValidity,
    HistologyCode,
    HistologyTerm,
    MissingHistologyReconciliation,
)
from terminology.services.xlsx_reader import iter_xlsx_rows


class Command(BaseCommand):
    help = (
        'Reconcile Cancer PathCHART morphology-behaviour pairs missing from HistologyCode, '
        'optionally attaching verbatim ICD-O-3.2 labels from official SEER ChangeList XLSX without modifying HistologyCode.'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--changelist',
            type=str,
            default=str(
                Path(settings.BASE_DIR)
                / 'reference_data'
                / 'official_seer_docs'
                / 'CPC_SMVL_2024C_2025C_2026B_2027_ChangeList.xlsx'
            ),
            help='Path to SEER ChangeList XLSX containing verbatim ICD-O-3.2 Term + HistBeh.',
        )
        parser.add_argument(
            '--export-dir',
            type=str,
            default=str(Path(settings.BASE_DIR) / 'docs'),
            help='Directory for CSV and Markdown reconciliation outputs.',
        )

    def handle(self, *args, **options):
        cl_path = Path(options['changelist'])
        export_dir = Path(options['export_dir'])
        export_dir.mkdir(parents=True, exist_ok=True)

        official_terms = {}
        if cl_path.exists():
            rows = iter_xlsx_rows(cl_path, sheet_name='v24_v27_Changes_NoRetiredRows')
            next(rows, None)
            for r in rows:
                if len(r) >= 5 and r[4] and r[3]:
                    hb = str(r[4]).strip()
                    term = str(r[3]).strip()
                    if hb and term and hb not in official_terms:
                        official_terms[hb] = term

        # Build partial morphology match lookup from existing HistologyCode/HistologyTerm
        local_morph_map = defaultdict(list)
        for hc in HistologyCode.objects.filter(is_active=True).prefetch_related('terms'):
            pref = hc.terms.filter(is_preferred=True).values_list('histology_term', flat=True).first()
            lbl = pref or hc.terms.values_list('histology_term', flat=True).first() or hc.combined_code
            local_morph_map[hc.morphology_code].append(f"{hc.combined_code}: {lbl}")

        unmatched_combs = list(
            CancerPathchartCombination.objects.filter(is_histology_matched=False)
            .values_list('id', 'morphology_code', 'behaviour_code', 'combined_morphology_code', 'topography_code')
        )
        comb_ids = [c[0] for c in unmatched_combs]
        comb_info = {c[0]: c for c in unmatched_combs}

        pair_stats = defaultdict(lambda: {
            'morph': '',
            'beh': '',
            'years_valid': set(),
            'all_years': set(),
            'valid': 0,
            'unlikely': 0,
            'impossible': 0,
            'not_yet_reviewed': 0,
            'valid_sites': [],
            'all_sites': [],
        })

        for c_id, morph, beh, comb_code, topo_code in unmatched_combs:
            st = pair_stats[comb_code]
            st['morph'] = morph
            st['beh'] = beh
            if len(st['all_sites']) < 12 and topo_code not in st['all_sites']:
                st['all_sites'].append(topo_code)

        for v_cid, yr, raw_c, interp in CancerPathchartValidity.objects.filter(
            combination_id__in=comb_ids
        ).values_list('combination_id', 'release__applicable_year', 'raw_status_code', 'interpreted_status'):
            _cid, morph, beh, comb_code, topo_code = comb_info[v_cid]
            st = pair_stats[comb_code]
            if yr:
                st['all_years'].add(yr)
            if raw_c == '1':
                st['valid'] += 1
                if yr:
                    st['years_valid'].add(yr)
                if len(st['valid_sites']) < 15 and topo_code not in st['valid_sites']:
                    st['valid_sites'].append(topo_code)
            elif raw_c == '2':
                st['unlikely'] += 1
            elif raw_c == '3':
                st['impossible'] += 1
            elif raw_c == '9':
                st['not_yet_reviewed'] += 1

        records = []
        with transaction.atomic():
            for comb_code, st in sorted(pair_stats.items(), key=lambda kv: (-kv[1]['valid'], kv[0])):
                morph = st['morph']
                beh = st['beh']
                if st['valid'] > 0:
                    rec_action = 'priority_verified_import'
                elif beh == '2':
                    rec_action = 'in_situ_variant'
                elif beh in ('0', '1'):
                    rec_action = 'cns_benign_borderline'
                else:
                    rec_action = 'rare_or_secondary'

                site_list = st['valid_sites'] or st['all_sites']
                partial_list = local_morph_map.get(morph, [])
                ver_term = official_terms.get(comb_code, '')
                source_str = (
                    'NCI SEER Cancer PathCHART ChangeList (Sept 2026, ICD-O-3.2)'
                    if ver_term else ''
                )
                years_str = ', '.join(str(y) for y in sorted(st['years_valid'] or st['all_years']))

                obj, _created = MissingHistologyReconciliation.objects.update_or_create(
                    combined_code=comb_code,
                    defaults={
                        'morphology_code': morph,
                        'behaviour_code': beh,
                        'applicable_years': years_str,
                        'valid_count': st['valid'],
                        'unlikely_count': st['unlikely'],
                        'impossible_count': st['impossible'],
                        'not_reviewed_count': st['not_yet_reviewed'],
                        'associated_sites_sample': ', '.join(site_list),
                        'local_partial_matches': ' | '.join(partial_list[:4]) or 'None',
                        'verified_official_term': ver_term,
                        'official_term_source': source_str,
                        'recommended_action': rec_action,
                    },
                )
                records.append(obj)

        # Write CSV report for all 348 unmatched PathCHART pairs
        csv_path = export_dir / 'unmatched_histology_reconciliation.csv'
        with open(csv_path, 'w', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            writer.writerow([
                'morphology_code', 'behaviour_code', 'combined_code',
                'applicable_years', 'valid_combinations', 'unlikely_combinations',
                'impossible_combinations', 'not_yet_reviewed_combinations',
                'associated_sites_sample', 'existing_terminology_availability',
                'verified_official_histology_term', 'official_term_source',
                'recommended_action', 'clinical_review_status',
            ])
            for obj in records:
                writer.writerow([
                    obj.morphology_code,
                    obj.behaviour_code,
                    obj.combined_code,
                    obj.applicable_years,
                    obj.valid_count,
                    obj.unlikely_count,
                    obj.impossible_count,
                    obj.not_reviewed_count,
                    obj.associated_sites_sample,
                    obj.local_partial_matches,
                    obj.verified_official_term,
                    obj.official_term_source,
                    obj.get_recommended_action_display(),
                    obj.get_review_status_display(),
                ])

        # Also export the local HistologyCode pairs absent from PathCHART
        cpc_pairs = set(
            CancerPathchartCombination.objects.values_list('combined_morphology_code', flat=True).distinct()
        )
        local_only = []
        for hc in HistologyCode.objects.filter(is_active=True).prefetch_related('terms').order_by('combined_code'):
            if hc.combined_code not in cpc_pairs:
                pref = hc.terms.filter(is_preferred=True).values_list('histology_term', flat=True).first()
                lbl = pref or hc.terms.values_list('histology_term', flat=True).first() or ''
                local_only.append((hc.morphology_code, hc.behaviour_code, hc.combined_code, lbl, hc.source_version))

        local_csv = export_dir / 'local_only_histology_reconciliation.csv'
        with open(local_csv, 'w', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            writer.writerow(['morphology_code', 'behaviour_code', 'combined_code', 'preferred_term', 'source_version'])
            writer.writerows(local_only)

        # Write Markdown Reconciliation Report
        priority_rows = [r for r in records if r.valid_count > 0]
        md_lines = [
            '# Cancer PathCHART Unmatched Histology Terminology Reconciliation Report',
            '',
            '## Summary Counts',
            f'- **Distinct Cancer PathCHART `(Hist, Beh)` pairs absent from local `HistologyCode`**: **{len(records)}**',
            f'- **Unmatched pairs with >= 1 Valid (`1`) site combination (Priority Review)**: **{len(priority_rows)}**',
            f'- **Verbatim ICD-O-3.2 official terms verified via NCI SEER Sept 2026 ChangeList**: **{sum(1 for r in records if r.verified_official_term)} / {len(records)}**',
            f'- **Local `HistologyCode` pairs absent from Cancer PathCHART**: **{len(local_only)}** (see [local_only_histology_reconciliation.csv](file:///{local_csv.as_posix()}))',
            f'- **Full 348-row CSV**: [unmatched_histology_reconciliation.csv](file:///{csv_path.as_posix()})',
            '',
            '## Governance Note',
            '- Unmatched pairs are **NOT** automatically injected into `HistologyCode` / `HistologyTerm`.',
            '- Terminology administrators review prioritized entries in `/terminology/admin-console/missing-histologies/` and import only verified terms.',
            '- Clinicians can leave structured histology coding pending and record original pathology report text when a verified term is unavailable.',
            '',
            '## Prioritised Unmatched Pairs (>= 1 Valid Combination)',
            '| Combined Code | Valid | Unlikely | Impossible | Not Reviewed | Years | Verified Official ICD-O-3.2 Term | Sample Sites | Local Partial Match |',
            '|---|---:|---:|---:|---:|---|---|---|---|',
        ]
        for r in priority_rows:
            md_lines.append(
                f"| `{r.combined_code}` | {r.valid_count} | {r.unlikely_count} | {r.impossible_count} | {r.not_reviewed_count} "
                f"| {r.applicable_years} | {r.verified_official_term} | {r.associated_sites_sample[:60]} | {r.local_partial_matches[:55]} |"
            )

        md_path = export_dir / 'CANCER_PATHCHART_MISSING_HISTOLOGY_REPORT.md'
        md_path.write_text('\n'.join(md_lines), encoding='utf-8')
        self.stdout.write(
            self.style.SUCCESS(
                f"Reconciled {len(records)} unmatched PathCHART pairs ({len(priority_rows)} priority with valid combinations) "
                f"and {len(local_only)} local-only pairs."
            )
        )
