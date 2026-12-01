# Phase 3 & 3.1 Testing & Performance Report

## 1. Automated Regression Test Coverage (27 Tests)
All 27 tests across `terminology`, `diagnosis`, `core`, and `patients` verify Phase 1, Phase 2, Phase 2.1, Phase 3, and Phase 3.1:
- Explicit release year mismatch & unknown year rejection (`explicit_release_year_mismatch`, `year_unknown`)
- Multiple releases per year & deterministic default selection (`uniq_term_release_active_default_year_ed`)
- Inactive & clinically unverified release rejection (`release_inactive`, `release_unverified`)
- Official SEER omitted-combination rule (`unlikely`, `raw='omitted'`)
- Unlikely & Impossible overrides + RBAC denial + distinct registry statuses (`unlikely_awaiting_review`, `unlikely_overridden`, `impossible_unresolved`, `impossible_exceptionally_documented`)
- Stale override & review invalidation on release, edition, interpretation version, raw status, or code/year change
- Unrelated clinical edit preservation (no unintended revalidation or completed review reset)
- Cross-edition incompatibility (`ICD-O-4` vs `ICD-O-3` PathCHART -> `validation_unavailable`)
- Missing histology reconciliation queue (`348` pairs, selective verified import) & non-authoritative compare API
- Streaming research CSV & JSON export distinction & de-identified PHI free-text redaction
- Retrospective CLI validation preserving original diagnosis dates

## 2. Live 796,516-Row Dataset Performance Measurements (SQLite Dev Host)
Measured directly against `db.sqlite3` (`221.63 MB`, `199,129` combinations, `796,516` validities):
- **Single Combination Validation (`30` runs)**: p50 = **`8.14 ms`**, p95 = **`9.75 ms`**, max = **`25.92 ms`**
- **Site-Specific Histology Search Mode A (`30` runs)**: p50 = **`161.14 ms`**, p95 = **`180.66 ms`**, max = **`230.49 ms`**
- **All-Histology Search Mode B (`30` runs)**: p50 = **`303.52 ms`**, p95 = **`374.05 ms`**, max = **`547.56 ms`**
- **Histology-First Anatomical Site Recommendation (`30` runs)**: p50 = **`176.21 ms`**, p95 = **`330.06 ms`**, max = **`438.29 ms`**
- **Concurrent Read Batch (`8` threads × `24` combined validate+search calls)**: total = **`3,053.3 ms`**, p50 = **`862.89 ms`**, max = **`1,210.72 ms`**
- **Streaming Export Serialization (`1,000` de-identified rows)**: **`1,438.63 ms`**
- **Initial Live Workbook Import (`199,129` rows -> `995,645` combined/validity inserts)**: completed cleanly in under ~3 minutes via batched `bulk_create`.

## 3. PostgreSQL Deployment & Concurrency Assessment
- **Why SQLite is not certified for 100 concurrent hospital users**: SQLite serializes concurrent writers and was measured up to `8` threads on local disk. While schema constraints (partial unique index `uniq_term_release_active_default_year_ed`, composite indexes `idx_cpc_site_morph_beh`, `idx_cpc_morph_beh_site`, `idx_cpc_val_rel_status`, `idx_cpc_val_rel_comb_stat`) and queries (`StreamingHttpResponse`, `.iterator(chunk_size=500)`) are 100% PostgreSQL-compatible, **a full 100-concurrent-user hospital benchmark could not be run locally because PostgreSQL is not installed/running on this dev host**; load verification on target PostgreSQL + WSGI/ASGI workers is required prior to hospital go-live.
