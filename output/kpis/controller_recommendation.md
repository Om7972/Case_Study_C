# Memo to Corporate Controller — Case C GL Review & Recommendation

**Decision:** NO-GO on Electrical Global callout; MODIFIED PLAN for eMobility

1. **NO-GO on Electrical Global April revenue callout:** Clean April revenue was **$27.01M** (−7.59% MoM vs. March's $29.23M; below H1 avg $27.47M); the apparent spike was an inverted `INR 2026-04` FX rate (`73.828` vs. `0.013545`) that inflated India revenue from **$4.28M** to **$23.32B**.
2. **MODIFIED PLAN on eMobility pricing review:** Gross margin is not declining—it troughed in March (**21.36%**) and rebounded **+535 bps** across three consecutive months to **26.71%** in June. Do not assume a pricing problem without SKU price/volume data; shift to sustaining Q2 margin gains (H1 avg **24.03%** remains lowest in portfolio).
3. **Remediate close & master-data controls:** **10.21%** of journals were manual (401/3,929) and **1.43%** posted late (56/3,929—100% manual, May peak 2.43%), alongside **4** unbalanced `AUTO-INV` journals (**$30,278.63**).

## Key Numbers (Max 5)

| # | Metric | Value | Meaning |
|---|---|---:|---|
| 1 | Electrical Global Apr 2026 Revenue (USD) | **$27,008,352.50** | −7.59% MoM vs. March ($29,227,557.43); raw INR quote `73.828` inflated IN01 ~5,450x |
| 2 | eMobility Gross Margin % (Mar -> Jun 2026) | **21.36% -> 26.71%** | Rebounded **+535 bps** from March trough (H1 avg 24.03%) |
| 3 | Manual Journal Share (Jan–Jun 2026) | **10.21%** | 401 manual entries out of 3,929 distinct journals |
| 4 | Late Posting Rate (Jan–Jun 2026) | **1.43%** | 56 late entries (100% manual; peaked at 2.43% in May) |
| 5 | Material Trial Balance Imbalances | **$30,278.63** | 4 `AUTO-INV` journals (BR01 x1, IN01 x3) credited only 90% of COGS debits |

## Confirmed Findings vs. Data Limitations vs. Recommendations

- **Confirmed Findings:** (a) Electrical Global peaked in March ($29.23M) and declined in April ($27.01M) across CN01 (−13.44%) and IE01 (−6.20%), with IN01 growing +5.21% USD; (b) eMobility GM% rose +535 bps from March (21.36%) to June (26.71%); (c) 100% of 56 late journals are `MANUAL`.
- **Data Limitations:** (a) GL lacks unit prices, volumes, and discount data, so commercial pricing cannot be isolated from mix/cost absorption; (b) `BRL 2026-05` FX is missing (`188` BR01 May lines untranslated in USD; local GM% = 26.39%); (c) 4 `AUTO-INV` JEs are unbalanced ($30,278.63), 4 bank-park lines use unmapped `599999`, and 299 Apr–Jun lines hit closed cost centers.
- **Recommendations:** Withdraw Electrical Global April callout & add FX inversion guardrails; defer reactive eMobility price changes and audit structural H1 margin drivers with sub-ledger price/cost data; obtain official May BRL FX, post correcting entries for 4 `AUTO-INV` JEs, and enforce manual-close cutoffs.
