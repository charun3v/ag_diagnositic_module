# Cancer PathCHART Source Provenance & Official Documentation

- **Workbook**: `reference_data/Cancer_PathCHART_2024C_2025C_2026B_2027.xlsx` (`9,349,437` bytes, SHA-256 `11ac63072c5522f2028815d438ae49fc7486c3ced6dab6a7743525dbae97fa22`, worksheet `SMVL_RC7`, `199,129` data rows).
- **Source Authority**: National Cancer Institute (NCI) SEER Cancer PathCHART ICD-O-3.2 Site Morphology Validation List (`V2024C_V2025C_V2026B_V2027`).
- **Official Release Publication Date**: **September 11, 2026** (replacing `V2024B_V2025B_V2026A` released `5/1/2026`).
- **Preserved Authoritative SEER Documents (`reference_data/official_seer_docs/`)**:
  - `products.html` (captured from `https://seer.cancer.gov/cancerpathchart/products.html`)
  - `CPC_SMVL_2024C_2025C_2026B_2027_Release_Notes.docx` (+ `.extracted.txt`)
  - `CPC_SMVL_2024C_2025C_2026B_2027_ChangeList_Release_Notes.docx` (+ `.extracted.txt`)
  - `CPC_SMVL_2024C_2025C_2026B_2027_ChangeList.xlsx` (`26,714,427` bytes — contains verbatim ICD-O-3.2 `Term` and `HistBeh` across `169,052` rows / `1,499` unique morphology-behaviour pairs)
  - `V2024B_V2025B_V2026A_CPC_SMVL_Release_Notes.docx` (+ `.extracted.txt`)
  - `V2024A_V2025A_V2026_CPC_SMVL_Release_Notes.docx` (+ `.extracted.txt`)
  - `sitetype.icdo3.d20220429.xlsx` (legacy 2022 SEER ICD-O-3 Site/Histology Validation List referenced in Table 2)

## Versioned Releases in `TerminologyRelease`
| Release Version | Applicable Year | ICD-O Edition | Source Column | Validated | Interpretation Verified | Active | Default (Year+Edition) |
|---|---:|---|---|---|---|---|---|
| `CPC2024C` | 2024 | ICD-O-3 (`3`) | `CPC2024C` | Yes | Yes | Yes | Yes |
| `CPC2025C` | 2025 | ICD-O-3 (`3`) | `CPC2025C` | Yes | Yes | Yes | Yes |
| `CPC2026B` | 2026 | ICD-O-3 (`3`) | `CPC2026B` | Yes | Yes | Yes | Yes |
| `CPC2027` | 2027 | ICD-O-3 (`3`) | `CPC2027` | Yes | Yes | Yes | Yes |

*Note*: Technical validation (`validation_status`) and official terminology rule verification (`clinical_interpretation_verified`) are stored independently; releases with unverified interpretation rules cannot be activated clinically (`TerminologyRelease.clean()` and `select_pathchart_release_for_year()`).
