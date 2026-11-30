# ICD-O-3 Topography Independent Discrepancy & Verification Report

## 1. Scope & Reference Source
- **Database Inspected**: `ICDOTopography` & `ICDOTopographyTerm` under release `ICD-O-3 Rev.1 (2013)` (`Edition 3`, `Revision 1`, `WHO`, `PDF-derived terminology`).
- **Authoritative PDF Source**: *International Classification of Diseases for Oncology, Third Edition, First Revision* (`ICD 0_eng.pdf`, WHO, 2013), printed pages 33–51 (Numerical list).

## 2. Quantitative Verification Results (Automated Cross-Check)
- **Anatomical Category Headings**: **70** (`C00`–`C80`, `parent_category=None`, `is_selectable=False`).
- **Assignable Topography Codes**: **330** (`C00.0`–`C80.9`, `is_selectable=True`).
- **Parent–Child Integrity Errors**: **0** (every 4-character subcategory links to its exact 3-character parent category).
- **Source Page Verification Mismatches**: **0** (every code's recorded `source_page` matches its exact printed page 33–51 in `ICD 0_eng.pdf`).
- **NOS & Overlapping Lesion Indicators**: **0** anomalies (`is_nos` and `is_overlapping` match `.9`/`NOS` and `.8`/`Overlapping lesion` definitions).
- **Restored Code Verified**: `C57.4` (`Uterine adnexa`, printed p.46) was verified present in `ICD 0_eng.pdf` and restored from its prior tab-concatenation merge inside `C57.3` (`Parametrium`).

## 3. Search Term Distinction & Governance
Total `ICDOTopographyTerm` records: **1,283**
- `preferred`: **330** (official preferred terms)
- `official_related`: **939** (synonyms, equivalent & related anatomical terms extracted directly from the WHO numerical list)
- `spelling_variant`: **11** (UK/US variants: `oesophagus`, `oesophageal`, `brainstem`, `caecum`)
- `abbreviation`: **3** (`UOQ` → `C50.4`, `BOT` → `C01.9`, `RMT` → `C06.2`)

## 4. Discrepancies & Review Flags Identified
1. **`C09.9` (`Tonsil, NOS`, printed p.35) `original_source_term` column-break truncation**:
   - In `ICD 0_eng.pdf` p.35, the parenthetical note `(excludes lingual tonsil C02.4 and pharyngeal tonsil C11.1)` spans a column/line break, causing `original_source_term` to preserve `'Tonsil, NOS (excludes lingual tonsil'` (missing the closing `C02.4 and pharyngeal tonsil C11.1)`).
   - Impact: `preferred_term` and `clean_display_term` are cleanly `'Tonsil, NOS'`, and `C02.4` / `C11.1` remain intact as separate codes. Flagged for optional manual cleanup of `original_source_term`.
2. **PDF Kerning Artifacts Handled**:
   - Printed PDF text streams contained spacing splits (`C 77. 0`–`C 77. 8` on p.50, `C07. 9` on p.34, `ner ve` on p.49) and an omitted `C76` prefix on p.49 (`OTHER AND ILL-DEFINED SITES`). All were normalized cleanly without inventing codes.
3. **Abbreviation Ambiguity Policy**:
   - Unambiguous abbreviations (`UOQ`, `BOT`, `RMT`) are active and validated.
   - Ambiguous clinical abbreviations (e.g. `GEJ`, `SCC`, `CNS`, `LUL` where site vs subsite vs laterality differs) are intentionally **not** auto-assigned to a single ICD-O code.

## 5. Clinical Sign-Off Requirement
- Technical extraction and structural verification against `ICD 0_eng.pdf` are complete.
- Formal **clinical terminology lead sign-off** and **anatomical mapping review** (`203` mappings currently `0` approved) remain required before declaring the dataset clinically production-validated.
