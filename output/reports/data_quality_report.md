# Case C — Data Profiling, Cleaning & Validation Report

## 1. Row-Count & Financial Reconciliation (Before vs. After Cleaning)

| Table | Rows In (Raw) | Rows Out (Clean) | Rejected | Imputed Added | Reconciled | Notes |
|---|---:|---:|---:|---:|---|---|
| `company_codes` | 10 | 10 | 0 | 0 | True | 100% matched |
| `chart_of_accounts` | 31 | 30 | 1 | 0 | True | 31 raw = 30 clean + 1 duplicate (410000) rejected |
| `cost_centers` | 60 | 60 | 0 | 0 | True | 100% matched; 4 inactive cost centers flagged |
| `fx_rates` | 72 | 72 | 1 | 1 | True | 72 raw - 1 duplicate (EUR 2026-03 consolidated) + 1 imputed (BRL 2026-05) = 72 clean; INR 2026-04 inverted |
| `gl_journal_lines` | 11,239 | 11,229 | 10 | 0 | True | 11,239 raw = 11,229 clean + 10 rejected; signed local total diff = 0.0 |

## 2. Comprehensive Data-Quality Checks & Financial Impact

| Category | Check | Table | Raw Issues | Clean Remaining | Status | Disposition | Financial Value (Local) | Financial Value (USD) |
|---|---|---|---:|---:|---|---|---|---:|
| Missing & Null Values | Blank currency in GL lines | `gl_journal_lines` | 10 | 0 | PASS | CORRECTED: Imputed from company_codes.local_currency | BRL 414,249.98; CAD 491,790.38; EUR 9,670.88; GBP 363,797.65; INR 3,895,251.53; USD 172,545.54 | $1,132,812.58 |
| Missing & Null Values | Missing cost_center on P&L lines (4xxxxx-8xxxxx) | `gl_journal_lines` | 16 | 16 | FLAGGED | FLAGGED: Retained without synthetic cost_center | BRL 2,062,994.68; CAD 206,231.85; CNY 210,567.29; EUR 65,335.66; GBP 85,322.09; INR 2,920,250.03; MXN 555,385.10 | $826,301.25 |
| Duplicates | Exact duplicate GL journal lines / (journal_id, line_no) | `gl_journal_lines` | 10 | 0 | PASS | REJECTED: Preserved in rejected_gl_lines.csv | CAD 39,860.58; CNY 558,433.08; MXN 12,492,908.62; USD 5,978,617.76 | $6,821,890.72 |
| Duplicates | journal_id spanning multiple companies or periods | `gl_journal_lines` | 0 | 0 | PASS | VERIFIED: Zero cross-company/period journal_ids | 0.00 | $0.00 |
| Duplicates | Journal line_no sequence continuity (1..N) | `gl_journal_lines` | 0 | 0 | PASS | VERIFIED: Sequential 1..N | 0.00 | $0.00 |
| Date Formats & Logic | Unparseable posting_date or entry_timestamp | `gl_journal_lines` | 0 | 0 | PASS | VERIFIED: Uniform ISO formats across SAP & ORACLE | 0.00 | $0.00 |
| Date Formats & Logic | posting_date outside fiscal_period (and entry_timestamp < posting_date) | `gl_journal_lines` | 14 | 14 | FLAGGED | FLAGGED: Retained; fiscal_period used per Data Dictionary | BRL 249,237.97; CAD 38,118.90; CNY 43,339.07; EUR 1,371,933.18; INR 5,019,734.34; MXN 2,969,454.72; USD 5,418,360.81 | $7,203,308.85 |
| Debit & Credit Values | Negative debit_amount / credit_amount | `gl_journal_lines` | 6 | 0 | PASS | CORRECTED: Negative debit moved to positive credit | EUR 242,395.39; USD 4,939,905.19 | $5,201,277.49 |
| Debit & Credit Values | Journals with rounding imbalance (|debit - credit| <= 0.05) | `gl_journal_lines` | 519 | 519 | FLAGGED | FLAGGED: Retained (minor +/-0.01 rounding) | BRL -0.11; CAD 0.03; CNY 0.07; EUR 0.31; GBP -0.05; INR -0.06; MXN 0.08; USD 0.08 | $0.51 |
| Debit & Credit Values | Journals with material imbalance (|debit - credit| > 0.05) | `gl_journal_lines` | 4 | 4 | FLAGGED | FLAGGED: Escalate 4 AUTO-INV journals (10% short credit) | BRL 17,618.03; INR 2,025,774.38 | $30,278.63 |
| GL Account Mappings | Malformed gl_account strings (whitespace or trailing '.0') | `gl_journal_lines` | 20 | 0 | PASS | CORRECTED: Trimmed whitespace and stripped '.0' | BRL 4,397,684.36; CAD 138,545.90; CNY 2,062,096.05; EUR 422,905.91; GBP 10,915.78; INR 7,474,988.86; MXN 2,807,860.79; USD 1,552,009.04 | $3,511,510.74 |
| GL Account Mappings | Unmapped gl_account (599999) missing from chart_of_accounts | `gl_journal_lines` | 4 | 4 | FLAGGED | FLAGGED: Retained as Unmapped / Suspense | CNY 82,715.71; EUR 55,108.15; MXN 41,532.71 | $72,624.90 |
| GL Account Mappings | Duplicate gl_account 410000 in chart_of_accounts | `chart_of_accounts` | 1 | 0 | PASS | REJECTED: Duplicate 410000 removed from COA | BRL 9,503,556.37; CAD 2,274,437.80; CNY 21,368,766.36; EUR 5,939,293.73; GBP 2,586,817.66; INR 67,635,798.92; MXN 39,722,211.06; USD 19,830,401.92 | $39,115,892.99 |
| GL Account Mappings | Inconsistent fs_line casing in chart_of_accounts | `chart_of_accounts` | 5 | 0 | PASS | CORRECTED: Canonical fs_line casing applied | N/A | $0.00 |
| Company Codes | Missing or unmapped company_code | `gl_journal_lines` | 0 | 0 | PASS | VERIFIED: All 10 company codes valid | 0.00 | $0.00 |
| Cost Centers | Orphan or cross-company cost_center codes | `gl_journal_lines` | 0 | 0 | PASS | VERIFIED: All non-blank cost centers valid & same-company | 0.00 | $0.00 |
| Cost Centers | Postings to expired/inactive cost centers (after valid_to=2026-03-31) | `gl_journal_lines` | 300 | 299 | FLAGGED | FLAGGED: Retained; escalate master-data control gap | BRL 2,606,933.65; CNY 10,240,285.93; MXN 327,774,130.46; USD 135,055,033.01 | $156,407,208.04 |
| FX Rates | Inverted FX rate (INR 2026-04 = 73.828) | `fx_rates` | 1 | 0 | PASS | CORRECTED: Inverted to 0.013545 (1/73.828) | INR 1,470,968,086.61 | $108,578,707,635.51 |
| FX Rates | Duplicate FX rate (EUR 2026-03: 1.070357 & 1.086412) | `fx_rates` | 2 | 0 | PASS | CORRECTED: Consolidated to arithmetic mean (1.0783845) | EUR 104,730,944.30 | $112,940,227.06 |
| FX Rates | Missing FX rate (BRL 2026-05) | `fx_rates` | 1 | 0 | PASS | CORRECTED: Imputed midpoint of 2026-04 & 2026-06 (0.190364) | BRL 126,021,278.21 | $23,989,914.56 |
| Currencies & Consistency | Non-blank currency != company local_currency or to_currency != USD | `gl_journal_lines / fx_rates` | 0 | 0 | PASS | VERIFIED: All currencies match company local_currency | 0.00 | $0.00 |
| Currencies & Consistency | Source/created_by consistency & minimum 2 lines per journal | `gl_journal_lines` | 0 | 0 | PASS | VERIFIED: All AUTO-* use SYS_BATCH; all journals >= 2 lines | 0.00 | $0.00 |

## 3. Journal-Level Imbalance Breakdown (Clean GL)

- **Total clean journals:** 3,929
- **Balanced journals:** 3,406
- **Minor rounding imbalances (`|diff| <= 0.05`):** 519 journals (all `±0.01` local currency)
- **Material imbalances (`|diff| > 0.05`):** 4 journals (all `AUTO-INV` where Inventory credit = 90% of COGS debits):

| journal_id | company_code | fiscal_period | currency | source | debit_local | credit_local | diff_local | diff_usd |
|---|---|---|---|---|---:|---:|---:|---:|
| `JEBR012026000153` | BR01 | 2026-03 | BRL | AUTO-INV | 176,180.28 | 158,562.25 | 17,618.03 | $3,346.28 |
| `JEIN012026000072` | IN01 | 2026-02 | INR | AUTO-INV | 9,817,702.84 | 8,835,932.55 | 981,770.29 | $12,916.16 |
| `JEIN012026000139` | IN01 | 2026-03 | INR | AUTO-INV | 9,682,682.82 | 8,714,414.54 | 968,268.28 | $12,986.42 |
| `JEIN012026000341` | IN01 | 2026-06 | INR | AUTO-INV | 757,358.08 | 681,622.27 | 75,735.81 | $1,029.77 |

## 4. Output Artifacts Generated

- Cleaned datasets: `output/cleaned/` (`gl_journal_lines_clean.csv`, `chart_of_accounts_clean.csv`, `cost_centers_clean.csv`, `company_codes_clean.csv`, `fx_rates_clean.csv`)
- Exception & audit datasets: `output/exceptions/` (`rejected_gl_lines.csv`, `rejected_reference_records.csv`, `gl_exception_lines.csv`, `dq_audit_log.csv`, `row_reconciliation.csv`)
- Data quality reports: `output/reports/` (`data_quality_summary.csv`, `journal_imbalances.csv`, `data_quality_report.md`)
