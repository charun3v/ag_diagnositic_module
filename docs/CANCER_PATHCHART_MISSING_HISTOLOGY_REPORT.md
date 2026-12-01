# Cancer PathCHART Unmatched Histology Terminology Reconciliation Report

## Summary Counts
- **Distinct Cancer PathCHART `(Hist, Beh)` pairs absent from local `HistologyCode`**: **348**
- **Unmatched pairs with >= 1 Valid (`1`) site combination (Priority Review)**: **57**
- **Verbatim ICD-O-3.2 official terms verified via NCI SEER Sept 2026 ChangeList**: **348 / 348**
- **Local `HistologyCode` pairs absent from Cancer PathCHART**: **73** (see [local_only_histology_reconciliation.csv](file:///D:/n3v/My projects/Databases/Diagnostic module/AG-Project Dx Module/docs/local_only_histology_reconciliation.csv))
- **Full 348-row CSV**: [unmatched_histology_reconciliation.csv](file:///D:/n3v/My projects/Databases/Diagnostic module/AG-Project Dx Module/docs/unmatched_histology_reconciliation.csv)

## Governance Note
- Unmatched pairs are **NOT** automatically injected into `HistologyCode` / `HistologyTerm`.
- Terminology administrators review prioritized entries in `/terminology/admin-console/missing-histologies/` and import only verified terms.
- Clinicians can leave structured histology coding pending and record original pathology report text when a verified term is unavailable.

## Prioritised Unmatched Pairs (>= 1 Valid Combination)
| Combined Code | Valid | Unlikely | Impossible | Not Reviewed | Years | Verified Official ICD-O-3.2 Term | Sample Sites | Local Partial Match |
|---|---:|---:|---:|---:|---|---|---|---|
| `8941/2` | 108 | 0 | 228 | 108 | 2026, 2027 | Carcinoma in situ in pleomorphic adenoma | C00.0, C00.1, C00.2, C00.3, C00.4, C00.5, C00.6, C00.8, C00. | 8941/3: Carcinoma in pleomorphic adenoma (C07._, C08._) |
| `8542/2` | 56 | 0 | 347 | 69 | 2024, 2025, 2026, 2027 | Paget disease in situ, extra mammary | C21.0, C21.1, C21.2, C21.8, C51.0, C51.1, C51.2, C51.8, C51. | 8542/3: Paget disease, extramammary (except Paget disea |
| `9363/3` | 56 | 0 | 112 | 164 | 2026, 2027 | Melanotic neuroectodermal tumor, malignant | C02.0, C02.1, C02.2, C02.3, C02.8, C02.9, C03.0, C03.1, C03. | 9363/0: Melanotic neuroectodermal tumor |
| `8220/2` | 52 | 0 | 196 | 0 | 2024, 2025, 2026, 2027 | Adenocarcinoma in situ in adenomatous polyposis coli | C18.0, C18.1, C18.2, C18.3, C18.4, C18.5, C18.6, C18.7, C18. | 8220/0: Adenomatous polyposis coli (C18._) | 8220/3: Ad |
| `8083/2` | 44 | 0 | 441 | 147 | 2024, 2025, 2026, 2027 | Basaloid squamous cell carcinoma in situ | C21.0, C21.1, C21.2, C21.8, C60.0, C60.1, C60.2, C60.8, C60. | 8083/3: Basaloid squamous cell carcinoma |
| `8221/2` | 44 | 0 | 196 | 0 | 2024, 2025, 2026, 2027 | Adenocarcinoma in situ in multiple adenomatous polyps | C18.0, C18.2, C18.3, C18.4, C18.5, C18.6, C18.7, C18.8, C18. | 8221/0: Multiple adenomatous polyps | 8221/3: Adenocarc |
| `8490/2` | 36 | 0 | 196 | 0 | 2024, 2025, 2026, 2027 | Signet ring cell carcinoma in situ | C16.0, C16.1, C16.2, C16.3, C16.4, C16.5, C16.6, C16.8, C16. | 8490/3: Signet ring cell carcinoma | 8490/6: Metastatic |
| `8502/2` | 36 | 0 | 196 | 0 | 2024, 2025, 2026, 2027 | Secretory carcinoma of breast in situ | C50.0, C50.1, C50.2, C50.3, C50.4, C50.5, C50.6, C50.8, C50. | 8502/3: Secretory carcinoma of breast (C50._) |
| `8523/2` | 36 | 0 | 196 | 0 | 2024, 2025, 2026, 2027 | Intraductal with other types of carcinoma in situ | C50.0, C50.1, C50.2, C50.3, C50.4, C50.5, C50.6, C50.8, C50. | 8523/3: Infiltrating duct mixed with other types of car |
| `8540/2` | 36 | 0 | 248 | 0 | 2024, 2025, 2026, 2027 | Paget disease, mammary, in situ | C50.0, C50.1, C50.2, C50.3, C50.4, C50.5, C50.6, C50.8, C50. | 8540/3: Paget disease, mammary (C50._) |
| `8543/2` | 36 | 0 | 292 | 0 | 2024, 2025, 2026, 2027 | Paget disease in situ and intraductal carcinoma | C50.0, C50.1, C50.2, C50.3, C50.4, C50.5, C50.6, C50.8, C50. | 8543/3: Paget disease and intraductal carcinoma of brea |
| `8836/3` | 36 | 0 | 130 | 62 | 2024, 2025, 2026, 2027 | Malignant angiomatoid fibrous histiocytoma | C50.0, C50.1, C50.2, C50.3, C50.4, C50.5, C50.6, C50.8, C50. | 8836/1: Angiomatoid fibrous histiocytoma |
| `8746/2` | 33 | 0 | 245 | 74 | 2024, 2025, 2026, 2027 | Mucosal lentiginous melanoma in situ | C51.0, C51.1, C51.2, C51.8, C51.9, C52.9, C57.8, C57.9, C63. | 8746/3: Mucosal lentiginous melanoma |
| `8072/2` | 32 | 0 | 337 | 135 | 2024, 2025, 2026, 2027 | Squamous cell carcinoma, large cell, nonkeratinizing, in situ | C21.0, C21.1, C21.2, C21.8, C53.0, C53.1, C53.8, C53.9 | 8072/3: Squamous cell carcinoma, large cell, nonkeratin |
| `8260/2` | 32 | 0 | 336 | 40 | 2024, 2025, 2026, 2027 | Papillary adenocarcinoma in situ, NOS | C25.0, C25.1, C25.2, C25.3, C25.4, C25.7, C25.8, C25.9 | 8260/0: Papillary adenoma, NOS | 8260/3: Papillary aden |
| `8086/2` | 30 | 0 | 196 | 30 | 2026, 2027 | Squamous cell carcinoma in situ, HPV-negative | C01.9, C02.4, C05.1, C05.2, C09.0, C09.1, C09.8, C09.9, C10. | 8086/3: Squamous cell carcinoma, HPV-negative (C01.9, C |
| `8723/2` | 28 | 0 | 196 | 0 | 2024, 2025, 2026, 2027 | Melanoma in situ, regressing | C51.0, C51.1, C51.2, C51.8, C51.9, C57.8, C57.9 | 8723/0: Halo nevus (C44._) | 8723/3: Malignant melanoma |
| `8740/2` | 28 | 0 | 196 | 0 | 2024, 2025, 2026, 2027 | Melanoma in situ in junctional nevus | C51.0, C51.1, C51.2, C51.8, C51.9, C57.8, C57.9 | 8740/0: Junctional nevus, NOS (C44._) | 8740/3: Maligna |
| `9382/1` | 27 | 0 | 4 | 9 | 2025, 2026, 2027 | Mixed glioma, borderline | C71.0, C71.1, C71.2, C71.3, C71.4, C71.8, C71.9, C72.8, C72. | 9382/3: Mixed glioma (C71._) |
| `9424/0` | 27 | 0 | 4 | 9 | 2025, 2026, 2027 | Pleomorphic xanthoastrocytoma, benign | C71.0, C71.1, C71.2, C71.3, C71.4, C71.8, C71.9, C72.8, C72. | 9424/3: Pleomorphic xanthoastrocytoma (C71._) |
| `9473/0` | 27 | 0 | 4 | 9 | 2025, 2026, 2027 | CNS embryonal tumor, benign | C71.0, C71.1, C71.2, C71.3, C71.4, C71.8, C71.9, C72.8, C72. | 9473/3: Central primitive neuroectodermal tumor, NOS (C |
| `9492/1` | 27 | 0 | 4 | 9 | 2025, 2026, 2027 | Gangliocytoma, benign | C71.0, C71.1, C71.2, C71.3, C71.4, C71.8, C71.9, C72.8, C72. | 9492/0: Gangliocytoma |
| `8073/2` | 24 | 0 | 218 | 62 | 2024, 2025, 2026, 2027 | Squamous cell carcinoma, small cell, nonkeratinizing, in situ | C21.0, C21.1, C21.2, C21.8, C26.8, C26.9 | 8073/3: Squamous cell carcinoma, small cell, nonkeratin |
| `8591/3` | 24 | 0 | 220 | 8 | 2025, 2026, 2027 | Sex cord-gonadal stromal tumor, malignant | C62.0, C62.1, C62.9, C63.0, C63.1, C63.7, C63.8, C63.9 | 8591/1: Sex cord-gonadal stromal tumor, incompletely di |
| `9393/1` | 21 | 0 | 10 | 9 | 2025, 2026, 2027 | Papillary ependymoma, borderline | C71.0, C71.1, C71.2, C71.3, C71.4, C71.8, C71.9 | 9393/3: Papillary ependymoma (C71._) |
| `8642/3` | 20 | 0 | 196 | 0 | 2024, 2025, 2026, 2027 | Large cell calcifying Sertoli cell tumor, malignant | C62.0, C62.1, C62.9, C63.8, C63.9 | 8642/1: Large cell calcifying Sertoli cell tumor |
| `8841/3` | 20 | 0 | 84 | 0 | 2024, 2025, 2026, 2027 | Angiomyxoma, malignant | C51.0, C51.1, C51.2, C51.8, C51.9 | 8841/0: Angiomyxoma |
| `9383/0` | 18 | 0 | 31 | 15 | 2025, 2026, 2027 | Subependymoma, benign | C71.0, C71.1, C71.2, C71.3, C71.4, C71.7 | 9383/1: Subependymoma (C71._) |
| `9412/3` | 18 | 0 | 7 | 7 | 2025, 2026, 2027 | Desmoplastic infantile astrocytoma, malignant | C71.0, C71.1, C71.2, C71.3, C71.4, C71.8 | 9412/1: Desmoplastic infantile astrocytoma (C71._) |
| `9382/0` | 15 | 0 | 7 | 6 | 2025, 2026, 2027 | Mixed glioma, benign | C71.0, C71.1, C71.2, C71.3, C71.4 | 9382/3: Mixed glioma (C71._) |
| `9383/3` | 15 | 0 | 7 | 6 | 2025, 2026, 2027 | Subependymoma, malignant | C71.0, C71.1, C71.2, C71.3, C71.4 | 9383/1: Subependymoma (C71._) |
| `9384/3` | 15 | 0 | 4 | 5 | 2025, 2026, 2027 | Subependymal giant cell astrocytoma, malignant | C71.0, C71.1, C71.2, C71.3, C71.4 | 9384/1: Subependymal giant cell astrocytoma (C71._) |
| `9413/1` | 15 | 0 | 13 | 8 | 2025, 2026, 2027 | Dysembryoplastic neuroepithelial tumor, borderline | C71.0, C71.1, C71.2, C71.3, C71.4 | 9413/0: Dysembryoplastic neuroepithelial tumor |
| `9413/3` | 15 | 0 | 10 | 7 | 2025, 2026, 2027 | Dysembryoplastic neuroepithelial tumor, malignant | C71.0, C71.1, C71.2, C71.3, C71.4 | 9413/0: Dysembryoplastic neuroepithelial tumor |
| `9444/3` | 15 | 0 | 4 | 5 | 2025, 2026, 2027 | Chordoid glioma, malignant | C71.5, C71.8, C71.9, C72.8, C72.9 | 9444/1: Chordoid glioma (C71._) |
| `9493/3` | 15 | 0 | 4 | 5 | 2025, 2026, 2027 | Dysplastic gangliocytoma of cerebellum, malignant | C71.6, C71.8, C71.9, C72.8, C72.9 | 9493/0: Dysplastic gangliocytoma of cerebellum (Lhermit |
| `8247/2` | 14 | 0 | 0 | 42 | 2027 | Merkel cell carcinoma in situ | C44.0, C44.1, C44.2, C44.3, C44.4, C44.5, C44.6, C44.7, C44. | 8247/3: Merkel cell carcinoma (C44._) |
| `8392/3` | 14 | 0 | 0 | 42 | 2027 | Syringofibroadenocarcinoma | C44.0, C44.1, C44.2, C44.3, C44.4, C44.5, C44.6, C44.7, C44. | 8392/0: Syringofibroadenoma (C44._) |
| `8730/2` | 14 | 0 | 0 | 42 | 2027 | Amelanotic melanoma, in situ | C44.0, C44.1, C44.2, C44.3, C44.4, C44.5, C44.6, C44.7, C44. | 8730/0: Nonpigmented nevus (C44._) | 8730/3: Amelanotic |
| `8760/2` | 14 | 0 | 0 | 42 | 2027 | Melanoma in situ in compound nevus | C44.0, C44.1, C44.2, C44.3, C44.4, C44.5, C44.6, C44.7, C44. | 8760/0: Compound nevus (C44._) |
| `8760/3` | 14 | 0 | 0 | 42 | 2027 | Malignant melanoma in compound nevus | C44.0, C44.1, C44.2, C44.3, C44.4, C44.5, C44.6, C44.7, C44. | 8760/0: Compound nevus (C44._) |
| `8590/3` | 13 | 0 | 215 | 8 | 2024, 2025, 2026, 2027 | Sex cord-gonadal stromal tumor, malignant, NOS | C56.9, C62.0, C62.1, C62.9 | 8590/0: Myoid gonadal stromal tumor [2024+; NOT REPORTA |
| `8621/3` | 12 | 0 | 196 | 0 | 2024, 2025, 2026, 2027 | Granulosa cell-theca cell tumor, malignant | C56.9, C57.8, C57.9 | 8621/1: Granulosa cell-theca cell tumor (C56.9) |
| `8632/3` | 12 | 0 | 196 | 0 | 2024, 2025, 2026, 2027 | Gynandroblastoma, malignant | C56.9, C57.8, C57.9 | 8632/1: Gynandroblastoma (C56.9) |
| `8690/0` | 12 | 0 | 16 | 8 | 2025, 2026, 2027 | Glomus jugulare tumor, benign | C72.2, C72.3, C72.4, C72.5 | 8690/1: Glomus jugulare tumor, NOS (C75.5) [PRE-2021 ON |
| `8974/3` | 12 | 0 | 4 | 12 | 2026, 2027 | Sialoblastoma, malignant | C07.9, C08.0, C08.1, C08.8, C08.9, C14.8 | 8974/1: Sialoblastoma |
| `9091/3` | 12 | 0 | 4 | 0 | 2024, 2025, 2026, 2027 | Strumal carcinoid, malignant | C56.9, C57.8, C57.9 | 9091/1: Strumal carcinoid (C56.9) |
| `8561/3` | 10 | 0 | 208 | 2 | 2024, 2025 | Warthin tumor, malignant | C07.9, C08.0, C08.1, C08.8, C08.9 | 8561/0: Adenolymphoma (C07._, C08._) |
| `8244/2` | 8 | 0 | 196 | 24 | 2027 | Composite carcinoid, in situ | C25.0, C25.1, C25.2, C25.3, C25.4, C25.7, C25.8, C25.9 | 8244/1: Mixed ductal adenocarcinoma–neuroendocrine tumo |
| `9380/0` | 6 | 0 | 37 | 13 | 2025, 2026, 2027 | Glioma, benign | C71.7, C71.8 | 9380/1: Angiocentric glioma [USE FOR 2015-2017. FOR 201 |
| `8461/2` | 4 | 0 | 224 | 0 | 2024, 2025, 2026, 2027 | Serous surface papillary carcinoma, in situ | C57.0 | 8461/0: Serous surface papilloma (C56.9) | 8461/3: High |
| `8462/3` | 4 | 0 | 224 | 0 | 2024, 2025, 2026, 2027 | Papillary serous cystadenocarcinoma | C56.9 | 8462/1: Serous papillary cystic tumor of borderline mal |
| `9100/2` | 4 | 0 | 4 | 0 | 2024, 2025, 2026, 2027 | Choriocarcinoma in situ, NOS | C58.9 | 9100/0: Hydatidiform mole, NOS (C58.9) | 9100/1: Invasi |
| `9103/3` | 4 | 0 | 40 | 0 | 2024, 2025, 2026, 2027 | Partial hydatidiform mole, malignant | C58.9 | 9103/0: Partial hydatidiform mole (C58.9) |
| `9384/0` | 3 | 0 | 4 | 1 | 2025, 2026, 2027 | Supependymal giant cell astrocytoma, benign | C71.5 | 9384/1: Subependymal giant cell astrocytoma (C71._) |
| `9898/1` | 1 | 0 | 4 | 3 | 2027 | Transient abnormal myelopoiesis | C42.1 | 9898/3: Myeloid leukemia associated with Down Syndrome  |
| `9980/1` | 1 | 0 | 329 | 990 | 2027 | Clonal cytopenia of undetermined significance | C42.1 | 9980/3: Myelodysplastic syndrome with single lineage dy |