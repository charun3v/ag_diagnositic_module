# Excel Workbook Inspection Report

Both original source files in `Base Files/` were inspected programmatically and preserved unmodified.

## 1. `SimpleTabulation-ICD-11-MMS-en.xlsx`

- **Worksheet**: `SimpleTabulation-ICD-11-MMS-en` (single sheet)
- **Total rows**: 36,783 (1 header row + 36,782 data rows)
- **Detected release version** (from header column 18): `2025 Jan 24 - 22:30 UTC`
- **Columns (19)**:
  - `Foundation URI` (31,427 non-empty; 5,355 empty corresponding to `IsResidual == True` `.Y`/`.Z` categories)
  - `Linearization URI` (36,782 non-empty, 0 duplicates — unique key within release)
  - `Code` (35,339 non-empty; present on all `category` rows, absent on `chapter`/`block`, 0 duplicates)
  - `BlockId` (788 non-empty; 627 blocks e.g. WHODAS in Chapter V have empty `BlockId`)
  - `Title` (36,782 non-empty; up to 220 chars; leading `"- "` sequences encode exact tree depth with 0 depth-jump anomalies)
  - `ClassKind`: `chapter` (28), `block` (1,415), `category` (35,339)
  - `DepthInKind`: 1 for chapters, 1–6 for blocks, 1–8 for categories
  - `IsResidual`: `False` (31,427), `True` (5,355)
  - `ChapterNo`: `01`–`26`, `V`, `X` (Chapter `X` Extension Codes = 17,458 rows, including 16,858 categories)
  - `BrowserLink`: Excel `=HYPERLINK("https://icd.who.int/browse/latestrelease/mms/en#...","browser")` formula on all 36,782 rows
  - `isLeaf`: `True` (30,981), `False` (5,801 — includes 4,373 non-leaf `category` rows such as `2A00 Primary neoplasms of brain`)
  - `Primary tabulation`: `True` (16,560), `False` (18,779), empty (1,443)
  - `Grouping1`–`Grouping5`, `Version:2025 Jan 24 - 22:30 UTC`, trailing blank column
- **Selectability Validation Rule Implemented**:
  - `is_extension_code = (ChapterNo == 'X')`
  - `is_selectable = (ClassKind == 'category' and not is_extension_code and bool(Code))`
  - Result: **18,481** selectable diagnosis categories; **17,458** extension codes + **28** chapters + **1,415** blocks preserved in hierarchy and excluded from standalone diagnosis selection.

## 2. `Histology3_v27_20260821.xlsx`

- **Worksheet**: `Histology3` (single sheet)
- **Total rows**: 7,824 (1 header row + 7,823 data rows)
- **Source version**: `ICD-O-3 v27_20260821` (extracted from filename)
- **Columns (4)**: `Value`, `strHistologyBehaviour`, `Preferred`, `label`
- **Data Quality Findings**:
  - Missing values: 0
  - Morphology (`Value`): all 7,823 rows are 4-digit numeric strings
  - Behaviour (`strHistologyBehaviour`): `'0'` (1,194), `'1'` (939), `'2'` (498), `'3'` (5,156), `'6'` (30), `'9'` (6)
  - Unique `(morphology, behaviour)` pairs: **1,223**
  - `Preferred=True` count: **1,223** (exactly 1 preferred term per `(morphology, behaviour)` pair; 0 missing, 0 conflicting)
  - `Preferred=False` synonyms: **6,600**
  - Exact duplicate rows: 0
  - Max label length: 234 characters (includes coding annotations such as `[BREAST ONLY]` or `(C71._)` preserved verbatim in `original_label`)
