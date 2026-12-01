# Cancer PathCHART Terminology Reconciliation Report

## 1. ICD-O Topography Matching
- **Distinct PathCHART `Site` Codes**: `330`
- **Matched to `ICDOTopography` (assignable 4-character codes)**: `330 / 330` (`100.0%`)
- **Unmatched Sites**: `0`
- Note: 70 non-assignable 3-character category headings in `ICDOTopography` (`C00`–`C80`) remain non-selectable in clinical entry; PathCHART applies strictly to assignable 4-character codes.

## 2. ICD-O-3 Morphology & Behaviour Matching
- **Distinct PathCHART `(Hist, Beh)` Pairs**: `1,498`
- **Matched to `HistologyCode` (`Histology3_v27.xlsx`)**: `1,150`
- **PathCHART Pairs Not in `Histology3_v27.xlsx`**: `348` (primarily `/2` in-situ morphology variants such as `8500/2`, `8070/2`)
- **Local `HistologyCode` Pairs Not in Cancer PathCHART**: `73`

## 3. Non-Destructive Handling of Unmatched Codes
Both matched and unmatched combinations are preserved in `CancerPathchartCombination`:
- `is_site_matched` / `topography` FK (nullable)
- `is_histology_matched` / `histology_code` FK (nullable)
- `CancerPathchartCombination` records for the 348 non-v27 `(Hist, Beh)` tuples remain queryable via APIs and the Terminology Admin PathCHART Explorer without altering `HistologyCode` or `ICDOTopography`.
