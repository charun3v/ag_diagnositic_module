# Verified Cancer PathCHART Status Interpretation Report

Verified verbatim against NCI SEER `CPC_SMVL_2024C_2025C_2026B_2027_Release_Notes.docx` (published September 11, 2026) and `V2024B_V2025B_V2026A_CPC_SMVL_Release_Notes.docx`:

## 1. Raw Status Codes (`Table 1`, `Table 3`, Section F/H)

| Raw Code | Official SEER Definition | System Interpreted Status | Clinical UI Action | Registry Discrepancy Status (Without Override / With Override) |
|---|---|---|---|---|
| `1` | Biologically valid (`1=Valid`). Will not generate N7040 edit errors; can be coded. | `valid` | Allowed without override | `concordant` / `concordant` |
| `2` | Biologically unlikely (`2=Unlikely`). Triggers N7040 edit; requires manual override or site/morphology correction. | `unlikely` | Warning; requires override confirmation, structured reason & &ge;5 char justification | `unlikely_awaiting_review` / `unlikely_overridden` |
| `3` | Biologically impossible (`3=Impossible`). Triggers N7040 edit; cannot be coded as written. | `impossible` | Hard alert; requires explicit exception override, &ge;10 char justification & mandatory coding review | `impossible_unresolved` / `impossible_exceptionally_documented` |
| `9` | Not reviewed for Cancer PathCHART for that diagnosis year (sites pending stepwise CPC review, e.g., Eye/Endocrine before 2027/2028; drops to `0` by `CPC2027`). Per Section H line 72, treated as non-reviewed/unlikely status. | `not_yet_reviewed` | Permitted with transparent status `9` notice & queued for coding review | `not_yet_reviewed` |
| *(Omitted from CPC SMVL)* | Per Table 3 & Section H (line 73): rows that were Unlikely (`2`) or Not Reviewed (`9`) across all four years (2024–2027) were omitted from the workbook to reduce file size. **Any omitted ICD-O-3 combination MUST be treated as `Unlikely (2)`**. | `unlikely` (`raw='omitted'`, `is_omitted_default=True`) | Warning; requires review & override justification (notes that `/0` & `/1` are excluded outside CNS) | `unlikely_awaiting_review` / `unlikely_overridden` |

## 2. Explicit Scope Boundaries Verified in Documentation
- **ICD-O-3.2 Only**: Cancer PathCHART 2024–2027 standards apply strictly to ICD-O-3 / ICD-O-3.2 (`edition='3'`). Cross-edition validation against ICD-O-4 is blocked with `validation_unavailable` (`edition_mismatch`).
- **Reportability Exclusion**: Validity status in CPC SMVL/CPC*Search must never be used to determine cancer reportability.
- **UI Display Rule (Table 3)**: The internal integer `Key` column is never displayed in clinical UI (`FullKey` + dotted ICD-O code are used instead).
- **Non-Retroactive Year Routing**: Validations match diagnosis calendar year (`2024 -> CPC2024C`, `2025 -> CPC2025C`, `2026 -> CPC2026B`, `2027 -> CPC2027`). Pre-2024, post-2027, and unknown years return `release_unavailable` / `validation_unavailable`. Explicit release parameters must match `diagnosis_year`.
