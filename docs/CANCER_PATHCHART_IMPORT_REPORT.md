# Cancer PathCHART Import & Verification Report

Executed via `python manage.py import_cancer_pathchart "reference_data\Cancer_PathCHART_2024C_2025C_2026B_2027.xlsx"`:

- **Status**: `completed` (0 errors, 0 warnings)
- **Source Rows Scanned**: `199,129`
- **Unique `FullKey`s (`Site + Hist + Beh`)**: `199,129` (`0` duplicates)
- **`Key` Legacy Format Verification**: `0` mismatches (`Key == int(Site[1:]) + Hist + Beh`, omitting `'0'` prefix for `C000`)
- **`CancerPathchartCombination` Created**: `199,129`
- **`CancerPathchartValidity` Created**: `796,516` (`199,129` × `4` releases)

## Exact Status Distribution Reconciliation (Each Release Sums to 199,129)

| Release | Valid (`1`) | Unlikely (`2`) | Impossible (`3`) | Not Yet Reviewed (`9`) | Total |
|---|---:|---:|---:|---:|---:|
| `CPC2024C` | 38,149 | 3,447 | 104,796 | 52,737 | 199,129 |
| `CPC2025C` | 35,482 | 5,014 | 124,413 | 34,220 | 199,129 |
| `CPC2026B` | 32,674 | 5,990 | 157,761 | 2,704 | 199,129 |
| `CPC2027` | 29,223 | 8,765 | 161,141 | 0 | 199,129 |

## Re-Import Idempotency & Batching
The importer validates headers, normalizes dotless (`C504`) and dotted (`C50.4`) codes, uses `bulk_create` / `bulk_update` in 5,000–10,000 row chunks inside `transaction.atomic()`, and records full metrics in `TerminologyImportHistory`.
